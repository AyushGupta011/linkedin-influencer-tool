"""SQLAlchemy ORM tables for runs, posts, commenters, analyses, and LLM cache."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class RunORM(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    phrase: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    data_label: Mapped[str] = mapped_column(String(16), nullable=False, default="REAL")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    meta_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")

    posts: Mapped[list[PostORM]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    commenters: Mapped[list[CommenterORM]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    analyses: Mapped[list[AnalysisORM]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class PostORM(Base):
    __tablename__ = "posts"
    __table_args__ = (UniqueConstraint("run_id", "url", name="uq_posts_run_url"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    url: Mapped[str] = mapped_column(String(512), nullable=False)
    author: Mapped[str | None] = mapped_column(String(255), nullable=True)
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    post_date: Mapped[str | None] = mapped_column(String(64), nullable=True)
    date_source: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    access_method: Mapped[str] = mapped_column(String(32), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expected_comment_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    data_label: Mapped[str] = mapped_column(String(16), nullable=False, default="REAL")

    run: Mapped[RunORM] = relationship(back_populates="posts")
    comment_links: Mapped[list[PostCommentORM]] = relationship(
        back_populates="post", cascade="all, delete-orphan"
    )


class CommenterORM(Base):
    __tablename__ = "commenters"
    __table_args__ = (
        UniqueConstraint("run_id", "canonical_profile_url", name="uq_commenters_run_profile"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    profile_url: Mapped[str] = mapped_column(String(512), nullable=False)
    canonical_profile_url: Mapped[str] = mapped_column(String(512), nullable=False)
    current_role: Mapped[str | None] = mapped_column(String(512), nullable=True)
    organisation: Mapped[str | None] = mapped_column(String(255), nullable=True)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    access_method: Mapped[str] = mapped_column(String(32), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    data_label: Mapped[str] = mapped_column(String(16), nullable=False, default="REAL")

    run: Mapped[RunORM] = relationship(back_populates="commenters")
    post_links: Mapped[list[PostCommentORM]] = relationship(
        back_populates="commenter", cascade="all, delete-orphan"
    )
    analysis: Mapped[AnalysisORM | None] = relationship(
        back_populates="commenter", cascade="all, delete-orphan", uselist=False
    )


class PostCommentORM(Base):
    __tablename__ = "post_comments"
    __table_args__ = (
        UniqueConstraint("post_id", "commenter_id", name="uq_post_commenter_pair"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    post_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("posts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    commenter_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("commenters.id", ondelete="CASCADE"), nullable=False, index=True
    )
    comment_snippet: Mapped[str] = mapped_column(String(300), nullable=False)

    post: Mapped[PostORM] = relationship(back_populates="comment_links")
    commenter: Mapped[CommenterORM] = relationship(back_populates="post_links")


class AnalysisORM(Base):
    __tablename__ = "analyses"
    __table_args__ = (UniqueConstraint("commenter_id", name="uq_analyses_commenter"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    commenter_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("commenters.id", ondelete="CASCADE"), nullable=False
    )
    rank: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    indicators_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    relevance_score: Mapped[float] = mapped_column(Float, nullable=False)
    breakdown_json: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    data_sufficiency: Mapped[str] = mapped_column(String(32), nullable=False)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    provider_name: Mapped[str] = mapped_column(String(64), nullable=False)
    model_version: Mapped[str] = mapped_column(String(128), nullable=False, default="")

    run: Mapped[RunORM] = relationship(back_populates="analyses")
    commenter: Mapped[CommenterORM] = relationship(back_populates="analysis")


class LLMCacheORM(Base):
    __tablename__ = "llm_cache"

    prompt_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    response_json: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    model_version: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
