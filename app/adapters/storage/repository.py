"""SQLAlchemy repository and LLM cache implementations."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload, sessionmaker

from app.adapters.storage.orm import (
    AnalysisORM,
    CommenterORM,
    LLMCacheORM,
    PostCommentORM,
    PostORM,
    RunORM,
)
from app.domain.models import (
    AccessMethod,
    AnalyzedCommenter,
    CommenterRecord,
    DataLabel,
    DataSufficiency,
    DateSource,
    IndicatorEvidence,
    PostCandidate,
    PostCommentEvidence,
    PostRecord,
    RunRecord,
    RunStatus,
    ScoreBreakdown,
)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


class SqliteLLMCache:
    """Prompt-hash backed LLM response cache stored in SQLite."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get(self, prompt_hash: str) -> tuple[str, str, str, str] | None:
        with self._session_factory() as session:
            row = session.get(LLMCacheORM, prompt_hash)
            if row is None:
                return None
            return (row.response_json, row.provider, row.model, row.model_version)

    def put(
        self,
        prompt_hash: str,
        raw_json: str,
        provider: str,
        model: str,
        model_version: str,
    ) -> None:
        with self._session_factory() as session:
            existing = session.get(LLMCacheORM, prompt_hash)
            now = datetime.now(timezone.utc)
            if existing is None:
                session.add(
                    LLMCacheORM(
                        prompt_hash=prompt_hash,
                        response_json=raw_json,
                        provider=provider,
                        model=model,
                        model_version=model_version,
                        created_at=now,
                    )
                )
            else:
                existing.response_json = raw_json
                existing.provider = provider
                existing.model = model
                existing.model_version = model_version
                existing.created_at = now
            session.commit()


class SqliteRunRepository:
    """SQLite-backed RunRepository enforcing test/real isolation and clean purge."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def _to_run_record(self, row: RunORM) -> RunRecord:
        return RunRecord(
            id=row.id,
            phrase=row.phrase,
            status=RunStatus(row.status),
            data_label=DataLabel(row.data_label),
            created_at=_ensure_utc(row.created_at),
            updated_at=_ensure_utc(row.updated_at),
            error_message=row.error_message,
            meta=json.loads(row.meta_json or "{}"),
        )

    def _to_post_record(self, row: PostORM) -> PostRecord:
        return PostRecord(
            id=row.id,
            run_id=row.run_id,
            url=row.url,
            author=row.author,
            snippet=row.snippet,
            post_date=row.post_date,
            date_source=DateSource(row.date_source),
            access_method=AccessMethod(row.access_method),
            retrieved_at=_ensure_utc(row.retrieved_at),
            expected_comment_count=row.expected_comment_count,
            confirmed=row.confirmed,
            data_label=DataLabel(row.data_label),
        )

    def create_run(self, run_id: str, phrase: str, data_label: DataLabel) -> RunRecord:
        now = datetime.now(timezone.utc)
        with self._session_factory() as session:
            row = RunORM(
                id=run_id,
                phrase=phrase,
                status=RunStatus.CREATED.value,
                data_label=data_label.value,
                created_at=now,
                updated_at=now,
                meta_json="{}",
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return self._to_run_record(row)

    def get_run(self, run_id: str) -> RunRecord | None:
        with self._session_factory() as session:
            row = session.get(RunORM, run_id)
            return self._to_run_record(row) if row is not None else None

    def list_runs(self) -> list[RunRecord]:
        with self._session_factory() as session:
            rows = session.scalars(select(RunORM).order_by(RunORM.created_at.desc())).all()
            return [self._to_run_record(r) for r in rows]

    def update_run_status(
        self,
        run_id: str,
        status: RunStatus,
        error_message: str | None = None,
        data_label: DataLabel | None = None,
        meta_update: dict[str, Any] | None = None,
    ) -> RunRecord:
        with self._session_factory() as session:
            row = session.get(RunORM, run_id)
            if row is None:
                raise KeyError(f"Run {run_id} not found")
            row.status = status.value
            row.error_message = error_message
            if data_label is not None:
                row.data_label = data_label.value
            if meta_update:
                current = json.loads(row.meta_json or "{}")
                current.update(meta_update)
                row.meta_json = json.dumps(current)
            row.updated_at = datetime.now(timezone.utc)
            session.commit()
            session.refresh(row)
            return self._to_run_record(row)

    def _assert_run_label_match(
        self, run: RunORM, labels: set[DataLabel]
    ) -> None:
        if not labels:
            return
        if len(labels) > 1:
            raise ValueError("Mixing REAL and TEST rows in one run is forbidden.")
        item_label = next(iter(labels))
        if item_label.value != run.data_label:
            raise ValueError(
                f"Data label mismatch: run is {run.data_label} but received {item_label.value}."
            )

    def save_candidate_posts(
        self, run_id: str, posts: list[PostCandidate]
    ) -> list[PostRecord]:
        with self._session_factory() as session:
            run = session.get(RunORM, run_id)
            if run is None:
                raise KeyError(f"Run {run_id} not found")
            self._assert_run_label_match(run, {p.data_label for p in posts})

            # Replace unconfirmed candidates while preserving already confirmed if needed
            session.execute(delete(PostORM).where(PostORM.run_id == run_id))
            orm_rows: list[PostORM] = []
            for post in posts:
                orm = PostORM(
                    run_id=run_id,
                    url=post.url,
                    author=post.author,
                    snippet=post.snippet,
                    post_date=post.post_date,
                    date_source=post.date_source.value,
                    access_method=post.access_method.value,
                    retrieved_at=post.retrieved_at,
                    expected_comment_count=post.expected_comment_count,
                    confirmed=post.confirmed,
                    data_label=post.data_label.value,
                )
                session.add(orm)
                orm_rows.append(orm)
            run.updated_at = datetime.now(timezone.utc)
            session.commit()
            for orm in orm_rows:
                session.refresh(orm)
            return [self._to_post_record(r) for r in orm_rows]

    def get_posts(self, run_id: str, confirmed_only: bool = False) -> list[PostRecord]:
        with self._session_factory() as session:
            stmt = select(PostORM).where(PostORM.run_id == run_id)
            if confirmed_only:
                stmt = stmt.where(PostORM.confirmed.is_(True))
            stmt = stmt.order_by(PostORM.id.asc())
            rows = session.scalars(stmt).all()
            return [self._to_post_record(r) for r in rows]

    def confirm_posts(
        self, run_id: str, posts: list[PostCandidate]
    ) -> list[PostRecord]:
        if len(posts) != 5:
            raise ValueError(f"Exactly 5 posts must be confirmed, got {len(posts)}.")
        confirmed_posts = [p.model_copy(update={"confirmed": True}) for p in posts]
        saved = self.save_candidate_posts(run_id, confirmed_posts)
        self.update_run_status(run_id, RunStatus.POSTS_CONFIRMED)
        return saved

    def save_commenters(
        self, run_id: str, commenters: list[CommenterRecord]
    ) -> list[CommenterRecord]:
        with self._session_factory() as session:
            run = session.get(RunORM, run_id)
            if run is None:
                raise KeyError(f"Run {run_id} not found")
            self._assert_run_label_match(run, {c.data_label for c in commenters})

            # Map post URLs in this run to their DB post_id
            posts = session.scalars(select(PostORM).where(PostORM.run_id == run_id)).all()
            post_by_url = {p.url: p for p in posts}

            # Clear prior commenters and analyses for idempotent re-import
            session.execute(delete(AnalysisORM).where(AnalysisORM.run_id == run_id))
            session.execute(delete(CommenterORM).where(CommenterORM.run_id == run_id))
            session.flush()

            for c in commenters:
                c_orm = CommenterORM(
                    run_id=run_id,
                    name=c.name,
                    profile_url=c.profile_url,
                    canonical_profile_url=c.canonical_profile_url,
                    current_role=c.current_role,
                    organisation=c.organisation,
                    location=c.location,
                    access_method=c.access_method.value,
                    retrieved_at=c.retrieved_at,
                    data_label=c.data_label.value,
                )
                session.add(c_orm)
                session.flush()

                for link in c.posts:
                    post_orm = post_by_url.get(link.post_url)
                    if post_orm is None:
                        raise ValueError(
                            f"Commenter references unconfirmed/unknown post URL: {link.post_url}"
                        )
                    session.add(
                        PostCommentORM(
                            post_id=post_orm.id,
                            commenter_id=c_orm.id,
                            comment_snippet=link.comment_snippet[:300],
                        )
                    )

            run.status = RunStatus.COMMENTERS_IMPORTED.value
            run.updated_at = datetime.now(timezone.utc)
            session.commit()

        return self.get_commenters(run_id)

    def get_commenters(self, run_id: str) -> list[CommenterRecord]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(CommenterORM)
                .where(CommenterORM.run_id == run_id)
                .options(joinedload(CommenterORM.post_links).joinedload(PostCommentORM.post))
                .order_by(CommenterORM.id.asc())
            ).unique().all()

            results: list[CommenterRecord] = []
            for row in rows:
                evidences = [
                    PostCommentEvidence(
                        post_id=link.post_id,
                        post_url=link.post.url,
                        post_author=link.post.author,
                        post_date=link.post.post_date,
                        comment_snippet=link.comment_snippet,
                    )
                    for link in row.post_links
                ]
                results.append(
                    CommenterRecord(
                        id=row.id,
                        run_id=row.run_id,
                        name=row.name,
                        profile_url=row.profile_url,
                        canonical_profile_url=row.canonical_profile_url,
                        current_role=row.current_role,
                        organisation=row.organisation,
                        location=row.location,
                        access_method=AccessMethod(row.access_method),
                        retrieved_at=_ensure_utc(row.retrieved_at),
                        data_label=DataLabel(row.data_label),
                        posts=evidences,
                    )
                )
            return results

    def update_commenter_fields(
        self,
        run_id: str,
        updates: list[tuple[int, str | None, str | None, str | None]],
    ) -> list[CommenterRecord]:
        """Update non-null enriched profile fields on existing commenters without dropping post links."""
        if not updates:
            return self.get_commenters(run_id)
        with self._session_factory() as session:
            run = session.get(RunORM, run_id)
            if run is None:
                raise KeyError(f"Run {run_id} not found")
            for commenter_id, role, org, loc in updates:
                row = session.get(CommenterORM, commenter_id)
                if row is not None and row.run_id == run_id:
                    row.current_role = role
                    row.organisation = org
                    row.location = loc
            run.updated_at = datetime.now(timezone.utc)
            session.commit()
        return self.get_commenters(run_id)

    def save_analyses(self, run_id: str, analyses: list[AnalyzedCommenter]) -> None:
        with self._session_factory() as session:
            run = session.get(RunORM, run_id)
            if run is None:
                raise KeyError(f"Run {run_id} not found")
            session.execute(delete(AnalysisORM).where(AnalysisORM.run_id == run_id))
            for item in analyses:
                session.add(
                    AnalysisORM(
                        run_id=run_id,
                        commenter_id=item.commenter_id,
                        rank=item.rank,
                        indicators_json=json.dumps(
                            [ind.model_dump(mode="json") for ind in item.indicators]
                        ),
                        relevance_score=item.relevance_score,
                        breakdown_json=item.score_breakdown.model_dump_json(),
                        explanation=item.explanation,
                        confidence=item.confidence,
                        data_sufficiency=item.data_sufficiency.value,
                        model_name=item.model_name,
                        provider_name=item.provider_name,
                        model_version=item.model_version,
                    )
                )
            run.status = RunStatus.COMPLETED.value
            run.updated_at = datetime.now(timezone.utc)
            session.commit()

    def get_analyses(self, run_id: str) -> list[AnalyzedCommenter]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(AnalysisORM)
                .where(AnalysisORM.run_id == run_id)
                .options(
                    joinedload(AnalysisORM.commenter)
                    .joinedload(CommenterORM.post_links)
                    .joinedload(PostCommentORM.post)
                )
                .order_by(AnalysisORM.rank.asc(), AnalysisORM.relevance_score.desc())
            ).unique().all()

            out: list[AnalyzedCommenter] = []
            for row in rows:
                c = row.commenter
                indicators = [
                    IndicatorEvidence(**item)
                    for item in json.loads(row.indicators_json or "[]")
                ]
                breakdown = ScoreBreakdown.model_validate_json(row.breakdown_json)
                posts = [
                    PostCommentEvidence(
                        post_id=link.post_id,
                        post_url=link.post.url,
                        post_author=link.post.author,
                        post_date=link.post.post_date,
                        comment_snippet=link.comment_snippet,
                    )
                    for link in c.post_links
                ]
                out.append(
                    AnalyzedCommenter(
                        rank=row.rank,
                        commenter_id=c.id,
                        run_id=row.run_id,
                        name=c.name,
                        profile_url=c.profile_url,
                        current_role=c.current_role,
                        organisation=c.organisation,
                        location=c.location,
                        indicators=indicators,
                        relevance_score=row.relevance_score,
                        score_breakdown=breakdown,
                        explanation=row.explanation,
                        confidence=row.confidence,
                        data_sufficiency=DataSufficiency(row.data_sufficiency),
                        posts=posts,
                        access_method=AccessMethod(c.access_method),
                        retrieved_at=_ensure_utc(c.retrieved_at),
                        data_label=DataLabel(c.data_label),
                        model_name=row.model_name,
                        provider_name=row.provider_name,
                        model_version=row.model_version,
                    )
                )
            return out

    def purge_run(self, run_id: str) -> bool:
        with self._session_factory() as session:
            row = session.get(RunORM, run_id)
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True

    def purge_all(self) -> int:
        with self._session_factory() as session:
            runs = session.scalars(select(RunORM)).all()
            count = len(runs)
            for r in runs:
                session.delete(r)
            session.commit()
            return count
