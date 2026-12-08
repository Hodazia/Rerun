
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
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


class RecordingOwnershipError(RecordingManagementError):
    """Requested recording does not belong to this project."""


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

    def __init__(
        self,
        database: Database,
        payload_storage: PayloadStorage,
        project_id: str,
    ) -> None:
        self.database = database
        self.payload_storage = payload_storage
        self.project_id = project_id

    @staticmethod
    def _validate_pagination(limit: int, offset: int) -> None:
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")

        if offset < 0:
            raise ValueError("offset cannot be negative")

    async def list_sessions(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> Page:
        self._validate_pagination(limit, offset)

        async with self.database.session() as session:
            repository = RecordingSessionRepository(session)

            items = await repository.get_by_project(
                self.project_id,
                limit=limit,
                offset=offset,
            )
            total = await repository.count_by_project(
                self.project_id
            )

            return Page(
                items=items,
                total=total,
                limit=limit,
                offset=offset,
            )

    async def inspect_session(
        self,
        session_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> SessionDetails:
        self._validate_pagination(limit, offset)

        async with self.database.session() as session:
            recording_session = await self._get_owned_session(
                session,
                session_id,
            )

            repository = RecordingRepository(session)

            recordings = await repository.get_by_session(
                session_id,
                limit=limit,
                offset=offset,
            )
            total = await repository.count_by_session(session_id)

            return SessionDetails(
                session=recording_session,
                recordings=recordings,
                total_recordings=total,
                limit=limit,
                offset=offset,
            )

    async def inspect_recording(
        self,
        recording_id: str,
    ) -> Recording:
        async with self.database.session() as session:
            statement = (
                select(Recording)
                .join(
                    RecordingSession,
                    Recording.session_id == RecordingSession.id,
                )
                .where(
                    Recording.id == recording_id,
                    RecordingSession.project_id == self.project_id,
                )
            )

            result = await session.scalar(statement)

            if result is None:
                raise RecordingNotFoundError(
                    f"Recording '{recording_id}' was not found."
                )

            return result

    async def search(
        self,
        session_id: str,
        *,
        method: str | None = None,
        path: str | None = None,
        status: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Page:
        self._validate_pagination(limit, offset)

        if status is not None and not 100 <= status <= 599:
            raise ValueError("status must be between 100 and 599")

        async with self.database.session() as session:
            await self._get_owned_session(session, session_id)

            repository = RecordingRepository(session)

            filters = {
                "method": method,
                "path": path,
                "status": status,
            }

            items = await repository.search(
                session_id,
                **filters,
                limit=limit,
                offset=offset,
            )
            total = await repository.count_search(
                session_id,
                **filters,
            )

            return Page(
                items=items,
                total=total,
                limit=limit,
                offset=offset,
            )

    async def delete_session(
        self,
        session_id: str,
    ) -> DeleteResult:
        """
        Delete a session and all of its recording payloads.

        Database deletion is committed before filesystem cleanup.
        A failed cleanup is returned to the caller for visibility.
        """
        payload_paths: set[str] = set()
        deleted_recordings = 0

        async with self.database.session() as session:
            recording_session = await self._get_owned_session(
                session,
                session_id,
            )

            recordings = await session.scalars(
                select(Recording).where(
                    Recording.session_id == session_id
                )
            )

            recording_rows = list(recordings.all())
            deleted_recordings = len(recording_rows)

            for recording in recording_rows:
                if recording.request_body_path:
                    payload_paths.add(recording.request_body_path)

                if recording.response_body_path:
                    payload_paths.add(recording.response_body_path)

            # Delete the parent. The configured ORM cascade removes
            # its child recordings in the same database transaction.
            await session.delete(recording_session)
            await session.flush()

        deleted_payloads = 0
        failed_payloads: list[str] = []

        for relative_path in payload_paths:
            try:
                await self.payload_storage.delete(relative_path)
                deleted_payloads += 1
            except Exception:
                logger.exception(
                    "Failed to delete recording payload %s",
                    relative_path,
                )
                failed_payloads.append(relative_path)

        return DeleteResult(
            session_id=session_id,
            deleted_recordings=deleted_recordings,
            deleted_payloads=deleted_payloads,
            failed_payloads=tuple(failed_payloads),
        )

    async def _get_owned_session(
        self,
        session: AsyncSession,
        session_id: str,
    ) -> RecordingSession:
        statement = select(RecordingSession).where(
            RecordingSession.id == session_id,
            RecordingSession.project_id == self.project_id,
        )

        recording_session = await session.scalar(statement)

        if recording_session is None:
            raise RecordingNotFoundError(
                f"Recording session '{session_id}' was not found."
            )

        return recording_session
