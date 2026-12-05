class ConfigPayloadError(Exception):
    """Base exception for configuration-related errors."""


class PayloadReadError(ConfigPayloadError):
    """Raised when the configuration file does not exist."""

class PayloadWriteError(ConfigPayloadError):
    """   """