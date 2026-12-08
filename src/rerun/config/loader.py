from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]
from pydantic import ValidationError

from rerun.config.exceptions import ConfigLoadError, ConfigNotFoundError
from rerun.config.models import RerunConfig

CONFIG_FILENAME = "config.yaml"

def load_config(config_path: Path) -> RerunConfig:
    """
    Load and validate a ReRun configuration file.

    Args:
        config_path: Absolute or relative path to config.yaml.

    Returns:
        Validated RerunConfig instance.

    Raises:
        ConfigNotFoundError: If the file does not exist.
        ConfigLoadError: If YAML parsing or validation fails.
    """

    config_path = config_path.expanduser()

    if not config_path.is_file():
        raise ConfigNotFoundError(
            f"Configuration file not found: {config_path}"
        )

    try:
        with config_path.open("r", encoding="utf-8") as file:
            raw_config: Any = yaml.safe_load(file)

        if not isinstance(raw_config, dict):
            raise ConfigLoadError(
                "Configuration must contain a YAML mapping at its root."
            )

        return RerunConfig.model_validate(raw_config)

    except yaml.YAMLError as exc:
        raise ConfigLoadError(
            f"Invalid YAML configuration: {exc}"
        ) from exc

    except ValidationError as exc:
        raise ConfigLoadError(
            f"Configuration validation failed:\n{exc}"
        ) from exc
