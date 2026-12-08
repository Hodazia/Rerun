from pathlib import Path

from sqlalchemy import select

from rerun.config.models import RerunConfig
from rerun.storage.database import Database
from rerun.storage.models import Project


async def initialize_project_database(project_root: Path, config: RerunConfig) -> Database:
    """
    Initialize the database for an existing ReRun project.

    Steps:
        1. Resolve the project's .rerun directory.
        2. Create the SQLite database.
        3. Initialize its schema.
        4. Register the project in the projects table.
        5. Return the initialized Database instance.

    The caller is responsible for closing the Database instance.
    """


    rerun_directory = (
        project_root.expanduser().resolve() / ".rerun"
    )

    database_path = (
        rerun_directory / config.storage.database_filename
    )

    database = Database(database_path)

    try:
        await database.initialize()

        async with database.session() as session:

            statement = select(Project).where(
                Project.id == config.project.id
            )

            existing_project = await session.scalar(statement)

            if existing_project is None:

                project = Project(
                    id=config.project.id,
                    name=config.project.name,
                    description=config.project.description,
                )

                session.add(project)

                await session.flush()

        return database

    except Exception:
        await database.close()
        raise
