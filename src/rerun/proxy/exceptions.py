class ReRunError(Exception):
    """Base exception for rerun erros"""


class ProxyError(ReRunError):
    """Base exception for reverse proxy operations."""


class ProxyStartupError(ProxyError):
    """The proxy server could not start."""


class ProxyShutdownError(ProxyError):
    """The proxy server could not shut down cleanly."""


class UpstreamConnectionError(ProxyError):
    """Could not establish a connection to the upstream API."""


class UpstreamTimeoutError(ProxyError):
    """The upstream API did not respond within the configured timeout."""


class UpstreamResponseError(ProxyError):
    """The upstream response could not be processed."""


class RequestForwardingError(ProxyError):
    """An incoming request could not be forwarded."""


class ResponseForwardingError(ProxyError):
    """The upstream response could not be returned to the client."""