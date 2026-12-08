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
    from rerun.storage.models.project import Project
    from rerun.storage.models.replay import ReplayResult, ReplayRun

'''
- RecordingSession: one continuous recording period.
- Recording: one individual HTTP request-response exchange.
A session containing 5,000 requests will have one recording_sessions row and 5,000 recordings rows.
'''


class RecordingSession(Base):
    __tablename__ = "recording_sessions"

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

    name: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )

    version: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )

    target_url: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(32),
        default="recording",
        nullable=False,
        index=True,
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    total_requests: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    persisted_requests: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    dropped_requests: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    total_bytes: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    project: Mapped[Project] = relationship(
        back_populates="recording_sessions",
    )

    recordings: Mapped[list[Recording]] = relationship(
        back_populates="recording_session",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    replay_runs: Mapped[list[ReplayRun]] = relationship(
        back_populates="source_session",
    )

    __table_args__ = (
        Index(
            "ix_recording_sessions_project_started",
            "project_id",
            "started_at",
        ),
    )


class Recording(Base):
    __tablename__ = "recordings"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid4()),
    )

    session_id: Mapped[str] = mapped_column(
        ForeignKey("recording_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    method: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        index=True,
    )

    path: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    query_string: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    request_headers: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
    )

    request_body_path: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    request_size: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    response_status: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        index=True,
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

    content_type: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    latency_ms: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    outcome: Mapped[str] = mapped_column(
        String(32),
        default="completed",
        nullable=False,
    )

    recording_session: Mapped[RecordingSession] = relationship(
        back_populates="recordings",
    )

    replay_results: Mapped[list[ReplayResult]] = relationship(
        back_populates="recording",
    )

    __table_args__ = (
        Index(
            "ix_recordings_session_method_path",
            "session_id",
            "method",
            "path",
        ),
        Index(
            "ix_recordings_session_started",
            "session_id",
            "started_at",
        ),
    )
