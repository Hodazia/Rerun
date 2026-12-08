from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    DateTime,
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
    from rerun.storage.models.replay import ReplayRun
    from rerun.storage.models.report import ReportArtifact


class ComparisonReport(Base):
    __tablename__ = "comparison_reports"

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

    status: Mapped[str] = mapped_column(
        String(32),
        default="completed",
        nullable=False,
    )

    total: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    matched: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    different: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    failed: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    skipped: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    critical_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    high_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    medium_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    low_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    replay_run: Mapped[ReplayRun] = relationship(
        back_populates="comparison_reports",
    )

    differences: Mapped[list[ComparisonDifference]] = relationship(
        back_populates="comparison_report",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    artifacts: Mapped[list[ReportArtifact]] = relationship(
        back_populates="comparison_report",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        Index(
            "ix_comparison_reports_replay_created",
            "replay_run_id",
            "created_at",
        ),
    )


class ComparisonDifference(Base):
    __tablename__ = "comparison_differences"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid4()),
    )

    report_id: Mapped[str] = mapped_column(
        ForeignKey("comparison_reports.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    recording_id: Mapped[str] = mapped_column(
        ForeignKey("recordings.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    replay_result_id: Mapped[str] = mapped_column(
        ForeignKey("replay_results.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    difference_type: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    severity: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        index=True,
    )

    json_path: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    expected_value: Mapped[Any | None] = mapped_column(
        JSON,
        nullable=True,
    )

    actual_value: Mapped[Any | None] = mapped_column(
        JSON,
        nullable=True,
    )

    message: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    comparison_report: Mapped[ComparisonReport] = relationship(
        back_populates="differences",
    )
