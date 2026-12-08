
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rerun.storage.models import Recording, RecordingSession
from rerun.storage.repositories.base import BaseRepository


def _glob_to_like(pattern: str) -> str:
    """Convert a simple '*' wildcard pattern into a SQL LIKE pattern."""
    escaped = (
        pattern
        .replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
        .replace("*", "%")
    )
    return escaped


class RecordingSessionRepository(BaseRepository[RecordingSession]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, RecordingSession)

    async def get_by_project(
        self,
        project_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[RecordingSession]:
        statement = (
            select(RecordingSession)
            .where(RecordingSession.project_id == project_id)
            .order_by(
                RecordingSession.started_at.desc(),
                RecordingSession.id.desc(),
            )
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def count_by_project(self, project_id: str) -> int:
        statement = (
            select(func.count())
            .select_from(RecordingSession)
            .where(RecordingSession.project_id == project_id)
        )
        return int(await self.session.scalar(statement) or 0)


class RecordingRepository(BaseRepository[Recording]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Recording)

    async def get_by_session(
        self,
        session_id: str,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Recording]:
        statement = (
            select(Recording)
            .where(Recording.session_id == session_id)
            .order_by(
                Recording.started_at.asc(),
                Recording.id.asc(),
            )
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def count_by_session(self, session_id: str) -> int:
        statement = (
            select(func.count())
            .select_from(Recording)
            .where(Recording.session_id == session_id)
        )
        return int(await self.session.scalar(statement) or 0)

    async def search(
        self,
        session_id: str,
        *,
        method: str | None = None,
        path: str | None = None,
        status: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Recording]:
        statement = select(Recording).where(
            Recording.session_id == session_id
        )

        if method:
            statement = statement.where(
                Recording.method == method.upper()
            )

        if path:
            statement = statement.where(
                Recording.path.like(
                    _glob_to_like(path),
                    escape="\\",
                )
            )

        if status is not None:
            statement = statement.where(
                Recording.response_status == status
            )

        statement = (
            statement
            .order_by(
                Recording.started_at.asc(),
                Recording.id.asc(),
            )
            .offset(offset)
            .limit(limit)
        )

        result = await self.session.scalars(statement)
        return list(result.all())

    async def count_search(
        self,
        session_id: str,
        *,
        method: str | None = None,
        path: str | None = None,
        status: int | None = None,
    ) -> int:
        statement = (
            select(func.count())
            .select_from(Recording)
            .where(Recording.session_id == session_id)
        )

        if method:
            statement = statement.where(
                Recording.method == method.upper()
            )

        if path:
            statement = statement.where(
                Recording.path.like(
                    _glob_to_like(path),
                    escape="\\",
                )
            )

        if status is not None:
            statement = statement.where(
                Recording.response_status == status
            )

        return int(await self.session.scalar(statement) or 0)
