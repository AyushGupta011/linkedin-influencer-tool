"""Simple versioned SQLite migration runner."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable

from sqlalchemy import Engine, text

from app.adapters.storage.orm import Base

MigrationFn = Callable[[Engine], None]


def _migration_001_initial(engine: Engine) -> None:
    """Create initial schema tables."""
    Base.metadata.create_all(bind=engine)


MIGRATIONS: list[tuple[int, str, MigrationFn]] = [
    (1, "001_initial_schema", _migration_001_initial),
]


def run_migrations(engine: Engine) -> list[int]:
    """Apply all pending migrations idempotently and return newly applied version numbers."""
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                )
                """
            )
        )
        rows = conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
        applied = {int(r[0]) for r in rows}

    newly_applied: list[int] = []
    for version, name, fn in MIGRATIONS:
        if version in applied:
            continue
        fn(engine)
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO schema_migrations (version, name, applied_at) "
                    "VALUES (:version, :name, :applied_at)"
                ),
                {
                    "version": version,
                    "name": name,
                    "applied_at": datetime.now(timezone.utc).isoformat(),
                },
            )
        newly_applied.append(version)

    return newly_applied
