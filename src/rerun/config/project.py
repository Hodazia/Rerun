import shutil
import tempfile
from pathlib import Path

from rerun.config.exceptions import ConfigAlreadyExistsError
from rerun.config.models import ProjectConfig, RerunConfig
from rerun.config.writer import save_config

RERUN_DIRECTORY = ".rerun"
GITIGNORE_CONTENT = "*\n!.gitignore\n"


def initialize_project(project_root: Path) -> tuple[Path, RerunConfig]:
    """
    Initialize ReRun inside a project directory.

    Creates the .rerun directory, default configuration,
    and the configured storage directories.

    Returns:
        Tuple of (.rerun directory, validated configuration).
    """

    project_root = project_root.expanduser().resolve()
    project_root.mkdir(parents=True, exist_ok=True)

    rerun_dir = project_root / RERUN_DIRECTORY

    if rerun_dir.exists():
        if not rerun_dir.is_dir():
            raise ConfigAlreadyExistsError(
                f"{rerun_dir} exists but is not a directory."
            )

        if any(rerun_dir.iterdir()):
            raise ConfigAlreadyExistsError(
                f"ReRun is already initialized or the directory is not empty: "
                f"{rerun_dir}"
            )

    project_name = project_root.name or "rerun-project"

    config = RerunConfig(
        project=ProjectConfig(name=project_name)
    )

    temporary_dir = Path(
        tempfile.mkdtemp(
            prefix=".rerun-init-",
            dir=project_root,
        )
    )

    try:
        # Create storage directories.
        storage = config.storage

        directories = [
            storage.recordings_directory,
            storage.replays_directory,
            storage.comparisons_directory,
            storage.reports_directory,
            storage.logs_directory,
        ]

        for directory in directories:
            (temporary_dir / directory).mkdir(
                parents=True,
                exist_ok=True,
            )

        # Prevent accidentally committing local recordings and data.
        (temporary_dir / ".gitignore").write_text(
            GITIGNORE_CONTENT,
            encoding="utf-8",
        )

        # Persist the initial configuration.
        config_path = temporary_dir / "config.yaml"
        save_config(config, config_path)

        # Publish the complete directory in one rename.
        if rerun_dir.exists():
            rerun_dir.rmdir()

        temporary_dir.replace(rerun_dir)

    except Exception:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise

    return rerun_dir, config
