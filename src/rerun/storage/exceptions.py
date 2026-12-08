class StorageError(Exception):
    """Base exception for storage-related errors."""


class PayloadError(StorageError):
    """Base exception for payload storage errors."""


class PayloadNotFoundError(PayloadError):
    """Raised when a stored payload does not exist."""


class PayloadReadError(PayloadError):
    """Raised when a payload cannot be read."""


class PayloadWriteError(PayloadError):
    """Raised when a payload cannot be written or deleted."""
