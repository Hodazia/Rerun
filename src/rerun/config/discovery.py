from pathlib import Path

from rerun.config.exceptions import ProjectNotInitializedError
from rerun.config.loader import CONFIG_FILENAME, load_config
from rerun.config.models import RerunConfig


RERUN_DIRECTORY = ".rerun"



def find_project_root(start_directory: Path | None = None) -> Path | None:
    """
    Find the nearest initialized ReRun project.

    Searches the current directory and all its parents.
    """

    current = (start_directory or Path.cwd()).expanduser().resolve()

    if current.is_file():
        current = current.parent

    for directory in (current, *current.parents):
        config_path = (
            directory
            / RERUN_DIRECTORY
            / CONFIG_FILENAME
        )

        if config_path.is_file():
            return directory

    return None


def get_project_config_path(
    start_directory: Path | None = None,
) -> Path:
    """
    Find the active project configuration file.
    """

    project_root = find_project_root(start_directory)

    if project_root is None:
        raise ProjectNotInitializedError(
            "No ReRun project found. Run 'rerun init' first."
        )

    return (
        project_root
        / RERUN_DIRECTORY
        / CONFIG_FILENAME
    )


def load_project_config(
    start_directory: Path | None = None,
) -> RerunConfig:
    """
    Discover and load the active project's configuration.
    """

    config_path = get_project_config_path(start_directory)

    return load_config(config_path)