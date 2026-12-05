from sqlalchemy import select, func

from rerun.storage.models import (
    Recording,
    RecordingSession,
)
from rerun.storage.repositories.base import BaseRepository


class RecordingSessionRepository(
    BaseRepository[RecordingSession]
):
    def __init__(self, session):
        super().__init__(session, RecordingSession)

    async def get_by_project(
        self,
        project_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[RecordingSession]:

        statement = (
            select(RecordingSession)
            .where(
                RecordingSession.project_id == project_id
            )
            .order_by(
                RecordingSession.started_at.desc()
            )
            .offset(offset)
            .limit(limit)
        )

        result = await self.session.scalars(statement)

        return list(result.all())


class RecordingRepository(BaseRepository[Recording]):

    def __init__(self, session):
        super().__init__(session, Recording)

    async def get_by_session(
        self,
        session_id: str,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Recording]:

        statement = (
            select(Recording)
            .where(
                Recording.session_id == session_id
            )
            .order_by(Recording.started_at.asc())
            .offset(offset)
            .limit(limit)
        )

        result = await self.session.scalars(statement)

        return list(result.all())

    async def count_by_session(
        self,
        session_id: str,
    ) -> int:

        statement = (
            select(func.count())
            .select_from(Recording)
            .where(
                Recording.session_id == session_id
            )
        )

        result = await self.session.scalar(statement)

        return result or 0