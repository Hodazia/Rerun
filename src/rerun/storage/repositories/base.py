from typing import Generic, TypeVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase

ModelType = TypeVar(
    "ModelType",
    bound=DeclarativeBase,
)


class BaseRepository(Generic[ModelType]):
    """
    Base repository containing reusable database operations.

    A repository receives an existing AsyncSession.
    It does not create or commit its own transaction.
    
    """

    def __init__(
        self,
        session: AsyncSession,
        model: type[ModelType],
    ) -> None:
        self.session = session
        self.model = model

    async def get_by_id(
        self,
        record_id: str,
    ) -> ModelType | None:
        return await self.session.get(
            self.model,
            record_id,
        )

    async def get_all(
        self,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ModelType]:
        statement = (
            select(self.model)
            .offset(offset)
            .limit(limit)
        )

        result = await self.session.scalars(statement)

        return list(result.all())

    async def create(
        self,
        **values,
    ) -> ModelType:
        instance = self.model(**values)

        self.session.add(instance)

        await self.session.flush()

        return instance

    async def delete(
        self,
        instance: ModelType,
    ) -> None:
        await self.session.delete(instance)
        await self.session.flush()