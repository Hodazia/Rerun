
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

import httpx

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from rerun.proxy.forwarding import ForwardingClient
from rerun.proxy.handlers import proxy_request
from rerun.proxy.exceptions import (
    UpstreamConnectionError,
    UpstreamTimeoutError,
)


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
) -> Starlette:
    """
    Create the ReRun reverse proxy ASGI application.

    The application owns one shared HTTPX client throughout
    its lifespan.
    """

    @asynccontextmanager
    async def lifespan(
        app: Starlette,
    ) -> AsyncIterator[None]:

        forwarding_client = ForwardingClient(
            target_url=target_url,
            timeout_seconds=timeout_seconds,
            max_connections=max_connections,
            max_keepalive_connections=max_keepalive_connections,
            trust_env=trust_env,
        )

        app.state.forwarding_client = forwarding_client

        try:
            yield

        finally:
            await forwarding_client.close()

    async def health_check(request: Request):
        return JSONResponse(
            {
                "status": "healthy",
                "service": "rerun-proxy",
            }
        )

    async def handle_proxy_error(
        request: Request,
        exc: Exception,
    ):
        if isinstance(exc, UpstreamTimeoutError):
            return JSONResponse(
                {
                    "error": "upstream_timeout",
                    "message": str(exc),
                },
                status_code=504,
            )

        if isinstance(exc, UpstreamConnectionError):
            return JSONResponse(
                {
                    "error": "upstream_connection_failed",
                    "message": str(exc),
                },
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
        Route(
            "/__rerun/health",
            health_check,
            methods=["GET"],
        ),
        Route(
            "/",
            root_proxy,
            methods=SUPPORTED_METHODS,
        ),
        Route(
            "/{path:path}",
            path_proxy,
            methods=SUPPORTED_METHODS,
        ),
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
