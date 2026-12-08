from pathlib import Path

from rerun.config.exceptions import ProjectNotInitializedError
from rerun.config.loader import CONFIG_FILENAME, load_config
from rerun.config.models import RerunConfig

RERUN_DIRECTORY = ".rerun"


def find_project_root(start_directory: Path | None = None) -> Path | None:
    """Find the nearest initialized ReRun project."""
    current = (start_directory or Path.cwd()).expanduser().resolve()
    if current.is_file():
        current = current.parent
    for directory in (current, *current.parents):
        config_path = directory / RERUN_DIRECTORY / CONFIG_FILENAME
        if config_path.is_file():
            return directory
    return None


def get_project_config_path(start_directory: Path | None = None) -> Path:
    """Find the active project configuration file."""
    project_root = find_project_root(start_directory)
    if project_root is None:
        raise ProjectNotInitializedError(
            "No ReRun project found. Run 'rerun init' first."
        )
    return project_root / RERUN_DIRECTORY / CONFIG_FILENAME


def resolve_config_path(
    start_directory: Path | None = None,
    config_override: Path | None = None,
) -> Path:
    """Resolve the config path, honoring an explicit --config override."""
    if config_override is not None:
        path = config_override.expanduser().resolve()
        if not path.is_file():
            raise ProjectNotInitializedError(f"Config file not found: {path}")
        return path
    return get_project_config_path(start_directory)


def load_project_config(
    start_directory: Path | None = None,
    config_override: Path | None = None,
) -> RerunConfig:
    """Discover and load the active project's configuration."""
    return load_config(resolve_config_path(start_directory, config_override))


def resolve_project_root(
    start_directory: Path | None = None,
    config_override: Path | None = None,
) -> Path:
    """Resolve the project root for an explicit config or discovered project."""
    if config_override is not None:
        config_path = config_override.expanduser().resolve()
        if config_path.parent.name == RERUN_DIRECTORY:
            return config_path.parent.parent
        return config_path.parent

    project_root = find_project_root(start_directory)
    if project_root is None:
        raise ProjectNotInitializedError(
            "No ReRun project found. Run 'rerun init' first."
        )
    return project_root
