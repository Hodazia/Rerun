from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from rerun.storage.base import Base
from rerun.utils.time import utc_now

if TYPE_CHECKING:
    from rerun.storage.models.comparison import ComparisonReport
    from rerun.storage.models.project import Project
    from rerun.storage.models.recording import Recording, RecordingSession


class ReplayRun(Base):
    __tablename__ = "replay_runs"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid4()),
    )

    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    source_session_id: Mapped[str] = mapped_column(
        ForeignKey("recording_sessions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    name: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )

    target_url: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(32),
        default="pending",
        nullable=False,
        index=True,
    )

    concurrency: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
    )

    rate_limit: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    total_requests: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    completed_requests: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    failed_requests: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    skipped_requests: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    project: Mapped[Project] = relationship(
        back_populates="replay_runs",
    )

    source_session: Mapped[RecordingSession] = relationship(
        back_populates="replay_runs",
    )

    results: Mapped[list[ReplayResult]] = relationship(
        back_populates="replay_run",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    comparison_reports: Mapped[list[ComparisonReport]] = relationship(
        back_populates="replay_run",
    )

    __table_args__ = (
        Index(
            "ix_replay_runs_project_created",
            "project_id",
            "created_at",
        ),
    )


class ReplayResult(Base):
    __tablename__ = "replay_results"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid4()),
    )

    replay_run_id: Mapped[str] = mapped_column(
        ForeignKey("replay_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    recording_id: Mapped[str] = mapped_column(
        ForeignKey("recordings.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )

    response_status: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    response_headers: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
    )

    response_body_path: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    response_size: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    latency_ms: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    error_type: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    replay_run: Mapped[ReplayRun] = relationship(
        back_populates="results",
    )

    recording: Mapped[Recording] = relationship(
        back_populates="replay_results",
    )

    __table_args__ = (
        Index(
            "ix_replay_results_run_recording",
            "replay_run_id",
            "recording_id",
            unique=True,
        ),
    )
