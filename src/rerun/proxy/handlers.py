import json
import httpx

from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse

from rerun.proxy.exceptions import UpstreamConnectionError, UpstreamTimeoutError
from rerun.proxy.forwarding import ForwardingClient
from rerun.proxy.headers import filter_response_headers


async def proxy_request(request: Request):
    """
    Forward one incoming HTTP request to the configured upstream.

    Processing:
        1. Read the ASGI request metadata.
        2. Stream the request body to the upstream.
        3. Receive the upstream response.
        4. Stream the upstream response to the client.
        5. Close the upstream response after streaming completes.
    """

    forwarding_client: ForwardingClient = (
        request.app.state.forwarding_client
    )

    try:

        upstream_response = await forwarding_client.forward(
            method=request.method,
            raw_path=request.scope.get(
                "raw_path",
                request.url.path.encode("ascii"),
            ),
            query_string=request.scope.get(
                "query_string",
                b"",
            ),
            headers=list(request.headers.raw),
            body=request.stream(),
        )

    except httpx.TimeoutException as exc:

        raise UpstreamTimeoutError(
            "The upstream application timed out."
        ) from exc

    except httpx.ConnectError as exc:

        raise UpstreamConnectionError(
            "Could not connect to the upstream application."
        ) from exc

    except httpx.RequestError as exc:

        return JSONResponse(
            {
                "error": "upstream_request_failed",
                "message": str(exc),
            },
            status_code=502,
        )

    response_headers = filter_response_headers(
        upstream_response.headers.raw
    )

    async def response_stream():
        try:
            async for chunk in upstream_response.aiter_raw():
                yield chunk

        finally:
            await upstream_response.aclose()

    response = StreamingResponse(
        response_stream(),
        status_code=upstream_response.status_code,
        background=BackgroundTask(upstream_response.aclose),
    )

    # Assign raw headers directly to preserve repeated headers
    # such as multiple Set-Cookie values.
    response.raw_headers = response_headers

    return response


def create_error_response(
    status_code: int,
    error: str,
    message: str,
):
    return JSONResponse(
        {
            "error": error,
            "message": message,
        },
        status_code=status_code,
    )
