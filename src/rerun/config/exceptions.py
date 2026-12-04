class ConfigError(Exception):
    """Base exception for configuration-related errors."""


class ConfigNotFoundError(ConfigError):
    """Raised when the configuration file does not exist."""


class ConfigAlreadyExistsError(ConfigError):
    """Raised when attempting to initialize an existing project."""


class ConfigLoadError(ConfigError):
    """Raised when configuration cannot be parsed or validated."""


class ProjectNotInitializedError(ConfigError):
    """Raised when no initialized ReRun project can be found."""