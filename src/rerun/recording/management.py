from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rerun.storage.database import Database
from rerun.storage.models import Recording, RecordingSession
from rerun.storage.payload_storage import PayloadStorage
from rerun.storage.repositories.recording_repository import (
    RecordingRepository,
    RecordingSessionRepository,
)

logger = logging.getLogger(__name__)


class RecordingManagementError(Exception):
    """Base exception for recording management operations."""


class RecordingNotFoundError(RecordingManagementError):
    """Requested recording or session does not exist."""


@dataclass(frozen=True, slots=True)
class Page:
    items: list[Any]
    total: int
    limit: int
    offset: int

    @property
    def has_more(self) -> bool:
        return self.offset + len(self.items) < self.total


@dataclass(frozen=True, slots=True)
class DeleteResult:
    session_id: str
    deleted_recordings: int
    deleted_payloads: int
    failed_payloads: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SessionDetails:
    session: RecordingSession
    recordings: list[Recording]
    total_recordings: int
    limit: int
    offset: int


class RecordingManagementService:
    """
    Application service for managing recorded HTTP traffic.

    The service is scoped to one initialized ReRun project.
    """

    def __init__(self, database: Database, payload_storage: PayloadStorage, project_id: str) -> None:
        self.database = database
        self.payload_storage = payload_storage
        self.project_id = project_id

    @staticmethod
    def _validate_pagination(limit: int, offset: int) -> None:
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        if offset < 0:
            raise ValueError("offset cannot be negative")

    async def list_sessions(self, *, limit: int = 50, offset: int = 0) -> Page:
        self._validate_pagination(limit, offset)
        async with self.database.session() as session:
            repository = RecordingSessionRepository(session)
            items = await repository.get_by_project(self.project_id, limit=limit, offset=offset)
            total = await repository.count_by_project(self.project_id)
            return Page(items=items, total=total, limit=limit, offset=offset)

    async def inspect_session(self, session_id: str, *, limit: int = 100, offset: int = 0) -> SessionDetails:
        self._validate_pagination(limit, offset)
        async with self.database.session() as session:
            recording_session = await self._get_owned_session(session, session_id)
            repository = RecordingRepository(session)
            recordings = await repository.get_by_session(session_id, limit=limit, offset=offset)
            total = await repository.count_by_session(session_id)
            return SessionDetails(session=recording_session, recordings=recordings, total_recordings=total, limit=limit, offset=offset)

    async def inspect_recording(self, recording_id: str) -> Recording:
        async with self.database.session() as session:
            statement = (
                select(Recording)
                .join(RecordingSession, Recording.session_id == RecordingSession.id)
                .where(Recording.id == recording_id, RecordingSession.project_id == self.project_id)
            )
            result = await session.scalar(statement)
            if result is None:
                raise RecordingNotFoundError(f"Recording '{recording_id}' was not found.")
            return result

    async def search(
        self,
        session_id: str | None = None,
        *,
        method: str | None = None,
        path: str | None = None,
        status: int | None = None,
        from_time: datetime | None = None,
        to_time: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Page:
        self._validate_pagination(limit, offset)
        if status is not None and not 100 <= status <= 599:
            raise ValueError("status must be between 100 and 599")

        async with self.database.session() as session:
            if session_id:
                await self._get_owned_session(session, session_id)

            stmt = select(Recording).join(RecordingSession, Recording.session_id == RecordingSession.id).where(RecordingSession.project_id == self.project_id)
            count_stmt = select(func.count()).select_from(Recording).join(RecordingSession, Recording.session_id == RecordingSession.id).where(RecordingSession.project_id == self.project_id)

            def apply_filters(s):
                if session_id:
                    s = s.where(Recording.session_id == session_id)
                if method:
                    s = s.where(Recording.method == method.upper())
                if path:
                    # support endpoint-style path glob used by repository
                    escaped = path.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_").replace("*", "%")
                    s = s.where(Recording.path.like(escaped, escape="\\"))
                if status is not None:
                    s = s.where(Recording.response_status == status)
                if from_time is not None:
                    s = s.where(Recording.started_at >= from_time)
                if to_time is not None:
                    s = s.where(Recording.started_at <= to_time)
                return s

            stmt = apply_filters(stmt).order_by(Recording.started_at.desc(), Recording.id.desc()).offset(offset).limit(limit)
            count_stmt = apply_filters(count_stmt)
            items = list((await session.scalars(stmt)).all())
            total = int(await session.scalar(count_stmt) or 0)
            return Page(items=items, total=total, limit=limit, offset=offset)

    async def delete_session(self, session_id: str) -> DeleteResult:
        payload_paths: set[str] = set()
        deleted_recordings = 0
        async with self.database.session() as session:
            recording_session = await self._get_owned_session(session, session_id)
            recordings = await session.scalars(select(Recording).where(Recording.session_id == session_id))
            recording_rows = list(recordings.all())
            deleted_recordings = len(recording_rows)
            for recording in recording_rows:
                if recording.request_body_path:
                    payload_paths.add(recording.request_body_path)
                if recording.response_body_path:
                    payload_paths.add(recording.response_body_path)
            await session.delete(recording_session)
            await session.flush()

        deleted_payloads = 0
        failed_payloads: list[str] = []
        for relative_path in payload_paths:
            try:
                await self.payload_storage.delete(relative_path)
                deleted_payloads += 1
            except Exception:
                logger.exception("Failed to delete recording payload %s", relative_path)
                failed_payloads.append(relative_path)

        return DeleteResult(
            session_id=session_id,
            deleted_recordings=deleted_recordings,
            deleted_payloads=deleted_payloads,
            failed_payloads=tuple(failed_payloads),
        )

    async def export_session(self, session_id: str) -> dict[str, Any]:
        """Return manifest and payload map for export."""
        async with self.database.session() as session:
            rec_session = await self._get_owned_session(session, session_id)
            recordings = list((await session.scalars(select(Recording).where(Recording.session_id == session_id).order_by(Recording.started_at.asc()))).all())

        payloads: dict[str, bytes] = {}
        rec_rows = []
        for r in recordings:
            row = {
                "id": r.id,
                "session_id": r.session_id,
                "method": r.method,
                "path": r.path,
                "query_string": r.query_string,
                "request_headers": r.request_headers,
                "request_body_path": r.request_body_path,
                "request_size": r.request_size,
                "response_status": r.response_status,
                "response_headers": r.response_headers,
                "response_body_path": r.response_body_path,
                "response_size": r.response_size,
                "content_type": r.content_type,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "completed_at": r.completed_at.isoformat() if r.completed_at else None,
                "latency_ms": r.latency_ms,
                "outcome": r.outcome,
            }
            rec_rows.append(row)
            for rel in [r.request_body_path, r.response_body_path]:
                if rel and rel not in payloads:
                    try:
                        payloads[rel] = await self.payload_storage.read(rel)
                    except Exception:  # noqa: BLE001, S110
                        # export metadata even if payload missing; manifest caller can decide
                        pass

        manifest = {
            "schema_version": 1,
            "type": "rerun.recording_session_export",
            "session": {
                "id": rec_session.id,
                "project_id": rec_session.project_id,
                "name": rec_session.name,
                "version": rec_session.version,
                "target_url": rec_session.target_url,
                "status": rec_session.status,
                "started_at": rec_session.started_at.isoformat() if rec_session.started_at else None,
                "ended_at": rec_session.ended_at.isoformat() if rec_session.ended_at else None,
                "total_requests": rec_session.total_requests,
                "persisted_requests": rec_session.persisted_requests,
                "dropped_requests": rec_session.dropped_requests,
                "total_bytes": rec_session.total_bytes,
            },
            "recordings": rec_rows,
        }
        return {"manifest": manifest, "payloads": payloads}

    async def import_session(self, manifest: dict[str, Any], payloads: dict[str, bytes]) -> str:
        session_data = manifest["session"]
        recordings = manifest.get("recordings", [])

        # persist payloads first
        for rel, content in payloads.items():
            await self.payload_storage.save(rel, content)

        async with self.database.session() as session:
            existing = await session.get(RecordingSession, session_data["id"])
            if existing is not None:
                raise RecordingManagementError(f"Session '{session_data['id']}' already exists.")

            rec_session = RecordingSession(
                id=session_data["id"],
                project_id=self.project_id,
                name=session_data.get("name"),
                version=session_data.get("version"),
                target_url=session_data["target_url"],
                status=session_data.get("status", "completed"),
                started_at=datetime.fromisoformat(session_data["started_at"]) if session_data.get("started_at") else None,
                ended_at=datetime.fromisoformat(session_data["ended_at"]) if session_data.get("ended_at") else None,
                total_requests=session_data.get("total_requests", 0),
                persisted_requests=session_data.get("persisted_requests", 0),
                dropped_requests=session_data.get("dropped_requests", 0),
                total_bytes=session_data.get("total_bytes", 0),
            )
            session.add(rec_session)
            await session.flush()

            for row in recordings:
                session.add(
                    Recording(
                        id=row["id"],
                        session_id=rec_session.id,
                        method=row["method"],
                        path=row["path"],
                        query_string=row.get("query_string"),
                        request_headers=row.get("request_headers"),
                        request_body_path=row.get("request_body_path"),
                        request_size=row.get("request_size", 0),
                        response_status=row.get("response_status"),
                        response_headers=row.get("response_headers"),
                        response_body_path=row.get("response_body_path"),
                        response_size=row.get("response_size", 0),
                        content_type=row.get("content_type"),
                        started_at=datetime.fromisoformat(row["started_at"]),
                        completed_at=datetime.fromisoformat(row["completed_at"]) if row.get("completed_at") else None,
                        latency_ms=row.get("latency_ms"),
                        outcome=row.get("outcome", "completed"),
                    )
                )
            await session.flush()

        return session_data["id"]

    async def _get_owned_session(self, session: AsyncSession, session_id: str) -> RecordingSession:
        statement = select(RecordingSession).where(
            RecordingSession.id == session_id,
            RecordingSession.project_id == self.project_id,
        )
        recording_session = await session.scalar(statement)
        if recording_session is None:
            raise RecordingNotFoundError(f"Recording session '{session_id}' was not found.")
        return recording_session
