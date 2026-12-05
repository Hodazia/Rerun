from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from sqlalchemy import event
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import ( AsyncSession , async_sessionmaker, create_async_engine, AsyncEngine )
from rerun.storage.base import Base 

class Database:
    """
    
    Manages the asynchronous SQLite DB lifecycle, A DB instance belongs to one initialized ReRun project
    
    """

    def __init__(self, database_path:Path, echo:bool=False) -> None:
        self.database_path = database_path.expanduser().resolve()

        self.database_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        database_url = URL.create(
            drivername="sqlite+aiosqlite",
            database=str(self.database_path),
        )

        
        self.engine: AsyncEngine = create_async_engine(
            database_url,
            echo=echo,
            connect_args={
                "timeout": 30,
            },
        )

        self._configure_sqlite()

        self.session_factory = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )

    def _configure_sqlite(self) -> None:
        """
        Configure SQLite connection-level settings.
        """

        @event.listens_for(self.engine.sync_engine, "connect")
        def configure_connection(
            dbapi_connection,
            connection_record,
        ) -> None:
            cursor = dbapi_connection.cursor()

            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA busy_timeout=30000")
                cursor.execute("PRAGMA synchronous=NORMAL")
                cursor.execute("PRAGMA journal_mode=WAL")
            finally:
                cursor.close()

    async def initialize_schema_for_tests(self) -> None:
        """
        Create all tables.

        This is intended for tests and temporary development databases.
        Normal project databases should be managed through Alembic.
        """

        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """
        Provide a transactional asynchronous database session.

        Commits automatically when the block succeeds.
        Rolls back when an exception occurs.
        """

        async with self.session_factory() as session:
            async with session.begin():
                yield session

    async def close(self) -> None:
        """Dispose all database connections."""
        await self.engine.dispose()
