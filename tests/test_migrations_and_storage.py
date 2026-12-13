"""Phase 1 tests: versioned SQLite migrations, repository CRUD, isolation, and purge."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.adapters.storage.db import make_engine, make_session_factory
from app.adapters.storage.migrations import run_migrations
from app.adapters.storage.repository import SqliteRunRepository
from app.domain.models import (
    AccessMethod,
    DataLabel,
    DateSource,
    PostCandidate,
    RunStatus,
)


def _make_repo(tmp_path):
    db_url = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    engine = make_engine(db_url)
    applied_first = run_migrations(engine)
    applied_second = run_migrations(engine)
    return SqliteRunRepository(make_session_factory(engine)), applied_first, applied_second


def test_migrations_are_idempotent(tmp_path):
    _, first, second = _make_repo(tmp_path)
    assert first == [1]
    assert second == []


def test_confirm_requires_exactly_five_posts(tmp_path):
    repo, _, _ = _make_repo(tmp_path)
    repo.create_run("run-1", "K12 B2B Sales", DataLabel.TEST)
    posts = [
        PostCandidate(
            url=f"https://example.invalid/posts/test-{i}",
            author=f"Test Author {i}",
            snippet="K12 school outreach post",
            post_date="2026-12-01",
            date_source=DateSource.MANUAL,
            access_method=AccessMethod.TEST_DATA,
            retrieved_at=datetime.now(timezone.utc),
            data_label=DataLabel.TEST,
        )
        for i in range(4)
    ]
    with pytest.raises(ValueError, match="Exactly 5 posts"):
        repo.confirm_posts("run-1", posts)

    posts.append(
        PostCandidate(
            url="https://example.invalid/posts/test-5",
            author="Test Author 5",
            snippet="Fifth post",
            post_date="2026-12-02",
            date_source=DateSource.MANUAL,
            access_method=AccessMethod.TEST_DATA,
            retrieved_at=datetime.now(timezone.utc),
            data_label=DataLabel.TEST,
        )
    )
    confirmed = repo.confirm_posts("run-1", posts)
    assert len(confirmed) == 5
    assert all(p.confirmed for p in confirmed)
    run = repo.get_run("run-1")
    assert run is not None
    assert run.status == RunStatus.POSTS_CONFIRMED


def test_forbids_mixing_real_and_test_data(tmp_path):
    repo, _, _ = _make_repo(tmp_path)
    repo.create_run("run-real", "K12 B2B Sales", DataLabel.REAL)
    mixed = [
        PostCandidate(
            url="https://www.linkedin.com/posts/real-1",
            access_method=AccessMethod.MANUAL_URL,
            data_label=DataLabel.REAL,
        ),
        PostCandidate(
            url="https://example.invalid/posts/test-2",
            access_method=AccessMethod.TEST_DATA,
            data_label=DataLabel.TEST,
        ),
    ]
    with pytest.raises(ValueError, match="Mixing REAL and TEST"):
        repo.save_candidate_posts("run-real", mixed)


def test_purge_run_deletes_data(tmp_path):
    repo, _, _ = _make_repo(tmp_path)
    repo.create_run("run-purge", "K12 B2B Sales", DataLabel.TEST)
    posts = [
        PostCandidate(
            url=f"https://example.invalid/posts/p-{i}",
            access_method=AccessMethod.TEST_DATA,
            data_label=DataLabel.TEST,
        )
        for i in range(5)
    ]
    repo.confirm_posts("run-purge", posts)
    assert len(repo.get_posts("run-purge")) == 5

    assert repo.purge_run("run-purge") is True
    assert repo.get_run("run-purge") is None
    assert repo.get_posts("run-purge") == []
    assert repo.purge_run("run-purge") is False
