
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from sqlalchemy import event, text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from rerun.storage.base import Base


CURRENT_SCHEMA_VERSION = 1


class DatabaseError(Exception):
    """Base exception for database initialization and operations."""


class UnsupportedDatabaseVersionError(DatabaseError):
    """Raised when the database schema version is unsupported."""


class Database:
    """
    Manages one ReRun project's asynchronous SQLite database.

    Responsibilities:
        - Create the SQLite database engine.
        - Configure SQLite connection settings.
        - Create the async session factory.
        - Initialize the initial database schema.
        - Manage transactional sessions.
        - Dispose database connections gracefully.

    The Database instance belongs to one initialized ReRun project.
    """

    def __init__(
        self,
        database_path: Path,
        echo: bool = False,
    ) -> None:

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

        Foreign-key enforcement is enabled for every connection.
        WAL mode improves reader/writer concurrency.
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
            finally:
                cursor.close()

    async def initialize(self) -> None:
        """
        Initialize the database schema.

        This is intended for the initial schema and compatible
        development changes. It is not a migration mechanism.
        """

        # Importing the models registers all tables with Base.metadata.
        import rerun.storage.models  # noqa: F401

        async with self.engine.begin() as connection:

            # Enable WAL mode.
            await connection.exec_driver_sql(
                "PRAGMA journal_mode=WAL"
            )

            result = await connection.exec_driver_sql(
                "PRAGMA user_version"
            )

            current_version = result.scalar_one()

            if current_version not in (
                0,
                CURRENT_SCHEMA_VERSION,
            ):
                raise UnsupportedDatabaseVersionError(
                    f"Database schema version {current_version} "
                    f"is not supported. Expected "
                    f"{CURRENT_SCHEMA_VERSION}."
                )

            # Create tables that do not already exist.
            await connection.run_sync(
                Base.metadata.create_all
            )

            if current_version == 0:
                await connection.exec_driver_sql(
                    f"PRAGMA user_version = {CURRENT_SCHEMA_VERSION}"
                )

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """
        Provide a transactional database session.

        Automatically commits on success and rolls back
        when an exception occurs.
        """

        async with self.session_factory() as session:

            async with session.begin():
                yield session

    async def close(self) -> None:
        """Dispose all database connections."""

        await self.engine.dispose()
