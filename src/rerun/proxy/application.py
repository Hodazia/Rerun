from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from rerun.proxy.exceptions import UpstreamConnectionError, UpstreamTimeoutError
from rerun.proxy.forwarding import ForwardingClient
from rerun.proxy.handlers import proxy_request

SUPPORTED_METHODS = [
    "GET",
    "POST",
    "PUT",
    "PATCH",
    "DELETE",
    "HEAD",
    "OPTIONS",
    "TRACE",
]


def create_proxy_app(
    target_url: str,
    timeout_seconds: float = 30.0,
    max_connections: int = 100,
    max_keepalive_connections: int = 20,
    trust_env: bool = False,
    recording_runtime: Any | None = None,
) -> Starlette:
    """
    Create the ReRun reverse proxy ASGI application.

    The application owns one shared HTTPX client throughout its lifespan.
    """

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        forwarding_client = ForwardingClient(
            target_url=target_url,
            timeout_seconds=timeout_seconds,
            max_connections=max_connections,
            max_keepalive_connections=max_keepalive_connections,
            trust_env=trust_env,
        )
        app.state.forwarding_client = forwarding_client
        app.state.recording_runtime = recording_runtime
        app.state.target_url = target_url
        try:
            if recording_runtime is not None:
                await recording_runtime.start()
            yield
        finally:
            if recording_runtime is not None:
                await recording_runtime.stop()
            await forwarding_client.close()

    async def health_check(request: Request):
        runtime = getattr(request.app.state, "recording_runtime", None)
        payload: dict[str, Any] = {
            "status": "healthy",
            "service": "rerun-proxy",
            "target": getattr(request.app.state, "target_url", None),
        }
        if runtime is not None:
            payload["recording"] = {
                "session_id": runtime.session_id,
                "received": runtime.stats.received,
                "persisted": runtime.stats.persisted,
                "dropped": runtime.stats.dropped,
                "failed": runtime.stats.failed,
                "queue_depth": runtime.queue.qsize(),
            }
        return JSONResponse(payload)

    async def handle_proxy_error(request: Request, exc: Exception):
        if isinstance(exc, UpstreamTimeoutError):
            return JSONResponse(
                {"error": "upstream_timeout", "message": str(exc)},
                status_code=504,
            )
        if isinstance(exc, UpstreamConnectionError):
            return JSONResponse(
                {"error": "upstream_connection_failed", "message": str(exc)},
                status_code=502,
            )
        return JSONResponse(
            {
                "error": "proxy_error",
                "message": "An unexpected proxy error occurred.",
            },
            status_code=502,
        )

    async def root_proxy(request: Request):
        return await proxy_request(request)

    async def path_proxy(request: Request):
        return await proxy_request(request)

    routes = [
        Route("/__rerun/health", health_check, methods=["GET"]),
        Route("/", root_proxy, methods=SUPPORTED_METHODS),
        Route("/{path:path}", path_proxy, methods=SUPPORTED_METHODS),
    ]

    return Starlette(
        debug=False,
        routes=routes,
        lifespan=lifespan,
        exception_handlers={
            UpstreamTimeoutError: handle_proxy_error,
            UpstreamConnectionError: handle_proxy_error,
        },
    )
