import os
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

from rerun.config.exceptions import ConfigAlreadyExistsError
from rerun.config.models import ProjectConfig, RerunConfig
from rerun.config.writer import save_config

RERUN_DIRECTORY = ".rerun"
GITIGNORE_CONTENT = "*\n!.gitignore\n"


def initialize_project(
    project_root: Path,
    *,
    force: bool = False,
) -> tuple[Path, RerunConfig]:
    """
    Initialize ReRun inside a project directory.

    Creates the .rerun directory, default configuration,
    and the configured storage directories.

    Returns:
        Tuple of (.rerun directory, validated configuration).
    """

    project_root = project_root.expanduser().resolve()
    project_root.mkdir(parents=True, exist_ok=True)

    # Validate directory permissions early.
    if not os.access(project_root, os.W_OK | os.X_OK):
        raise PermissionError(f"Project directory is not writable: {project_root}")

    rerun_dir = project_root / RERUN_DIRECTORY

    if rerun_dir.exists():
        if not rerun_dir.is_dir():
            raise ConfigAlreadyExistsError(
                f"{rerun_dir} exists but is not a directory."
            )

        if any(rerun_dir.iterdir()):
            if not force:
                raise ConfigAlreadyExistsError(
                    f"ReRun is already initialized: {rerun_dir}. "
                    "Use --force to reinitialize (existing recordings may be preserved only if you back them up first)."
                )
            # Force reinit: preserve recordings/payloads by moving them aside.
            backup_dir = project_root / f".rerun.backup-{uuid4().hex[:8]}"
            shutil.move(str(rerun_dir), str(backup_dir))
            # We only preserve recordings/exports/reports/db if present by copying back after init.
            # Simpler/safer: refuse to destroy data-bearing files unless empty.
            [
                rerun_dir if False else backup_dir / "rerun.db",
                backup_dir / "recordings",
            ]
            has_data = (backup_dir / "rerun.db").exists() or any(
                p.is_file() for p in (backup_dir / "recordings").rglob("*") if (backup_dir / "recordings").exists()
            )
            if has_data:
                # Restore original and require explicit manual action.
                if not rerun_dir.exists():
                    shutil.move(str(backup_dir), str(rerun_dir))
                else:
                    shutil.rmtree(backup_dir, ignore_errors=True)
                raise ConfigAlreadyExistsError(
                    "Refusing to force-reinitialize a project with existing recordings/data. "
                    "Back up and remove .rerun/ manually if you really want a fresh project."
                )
            # No data: remove backup and continue with fresh init.
            shutil.rmtree(backup_dir, ignore_errors=True)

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
        storage = config.storage
        directories = [
            storage.recordings_directory,
            storage.replays_directory,
            storage.comparisons_directory,
            storage.reports_directory,
            storage.exports_directory,
            storage.logs_directory,
            "run",
        ]

        for directory in directories:
            (temporary_dir / directory).mkdir(parents=True, exist_ok=True)

        (temporary_dir / ".gitignore").write_text(
            GITIGNORE_CONTENT,
            encoding="utf-8",
        )

        config_path = temporary_dir / "config.yaml"
        save_config(config, config_path)

        if rerun_dir.exists():
            # should only happen for empty dir
            shutil.rmtree(rerun_dir)

        temporary_dir.replace(rerun_dir)

    except Exception:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise

    return rerun_dir, config
