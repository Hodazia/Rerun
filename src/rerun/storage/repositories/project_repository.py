from sqlalchemy import select

from rerun.storage.models import Project
from rerun.storage.repositories.base import BaseRepository


class ProjectRepository(BaseRepository[Project]):

    def __init__(self, session):
        super().__init__(session, Project)

    async def get_by_name(
        self,
        name: str,
    ) -> Project | None:
        statement = select(Project).where(
            Project.name == name
        )

        result = await self.session.scalar(statement)

        return result

    async def get_or_create(
        self,
        name: str,
        description: str | None = None,
    ) -> Project:
        existing = await self.get_by_name(name)

        if existing is not None:
            return existing

        return await self.create(
            name=name,
            description=description,
        )