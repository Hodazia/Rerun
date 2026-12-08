import os
import tempfile
from pathlib import Path

import yaml  # type: ignore[import-untyped]

from rerun.config.models import RerunConfig


def save_config(config: RerunConfig, config_path: Path) -> None:
    """
    Persist configuration atomically.

    Writes to a temporary file first and replaces the destination
    only after the complete YAML has been written.
    """

    config_path = config_path.expanduser()
    config_path.parent.mkdir(parents=True, exist_ok=True)

    serialized_config = yaml.safe_dump(
        config.model_dump(mode="json"),
        sort_keys=False,
        allow_unicode=True,
    )

    temporary_path: Path | None = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=config_path.parent,
            prefix=".config-",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)

            temporary_file.write(serialized_config)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())

        os.replace(temporary_path, config_path)
        temporary_path = None

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)