from pathlib import Path

from rerun.config.models import RerunConfig
from rerun.storage.database import Database


def create_database(project_root: Path, config: RerunConfig, echo: bool= False) -> Database :
    """
    Create a database instance for an initialized ReRun project.
    """

    storage_root = (
        project_root.resolve()
        / ".rerun"
    )

    database_path = (
        storage_root
        / config.storage.database_filename
    )

    return Database(
        database_path=database_path,
        echo=echo,
    )