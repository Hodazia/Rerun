import time
from datetime import UTC, datetime

import httpx
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse

from rerun.proxy.exceptions import UpstreamConnectionError, UpstreamTimeoutError
from rerun.proxy.forwarding import ForwardingClient
from rerun.proxy.headers import filter_response_headers
from rerun.recording.runtime import (
    CaptureItem,
    get_or_create_runtime,
    make_recording_id,
)


async def _drain_body(request: Request) -> bytes:
    chunks: list[bytes] = []
    async for chunk in request.stream():
        chunks.append(chunk)
    return b"".join(chunks)


async def proxy_request(request: Request):
    """
    Forward one incoming HTTP request to the configured upstream.

    If recording is enabled on the app, capture request/response metadata and bodies.
    """
    forwarding_client: ForwardingClient = request.app.state.forwarding_client
    runtime = get_or_create_runtime(request)

    started_at = datetime.now(UTC)
    started_perf = time.perf_counter()
    request_id = make_recording_id()
    method = request.method
    raw_path = request.scope.get("raw_path", request.url.path.encode("ascii"))
    path = raw_path.decode("latin-1", errors="ignore")
    query_bytes = request.scope.get("query_string", b"")
    query_string = query_bytes.decode("latin-1", errors="ignore") if query_bytes else None
    req_headers = list(request.headers.raw)

    should_record = False
    if runtime is not None:
        should_record = runtime.should_record_request(method, path, request_id)

    # Buffer body when recording; otherwise stream.
    request_body = b""
    body_iter = request.stream()
    if should_record:
        request_body = await _drain_body(request)

        async def _body_iter():
            yield request_body

        body_iter = _body_iter()

    try:
        upstream_response = await forwarding_client.forward(
            method=method,
            raw_path=raw_path,
            query_string=query_bytes,
            headers=req_headers,
            body=body_iter,
        )
    except httpx.TimeoutException as exc:
        if should_record and runtime is not None:
            await runtime.enqueue(
                CaptureItem(
                    session_id=runtime.session_id,
                    recording_id=request_id,
                    method=method,
                    path=path,
                    query_string=query_string,
                    request_headers=_raw_to_dict(req_headers),
                    request_body=request_body,
                    response_status=None,
                    response_headers=None,
                    response_body=b"",
                    content_type=None,
                    started_at=started_at,
                    completed_at=datetime.now(UTC),
                    latency_ms=(time.perf_counter() - started_perf) * 1000,
                    outcome="upstream_timeout",
                    error_message=str(exc),
                )
            )
        raise UpstreamTimeoutError("The upstream application timed out.") from exc
    except httpx.ConnectError as exc:
        if should_record and runtime is not None:
            await runtime.enqueue(
                CaptureItem(
                    session_id=runtime.session_id,
                    recording_id=request_id,
                    method=method,
                    path=path,
                    query_string=query_string,
                    request_headers=_raw_to_dict(req_headers),
                    request_body=request_body,
                    response_status=None,
                    response_headers=None,
                    response_body=b"",
                    content_type=None,
                    started_at=started_at,
                    completed_at=datetime.now(UTC),
                    latency_ms=(time.perf_counter() - started_perf) * 1000,
                    outcome="upstream_connection_error",
                    error_message=str(exc),
                )
            )
        raise UpstreamConnectionError("Could not connect to the upstream application.") from exc
    except httpx.RequestError as exc:
        if should_record and runtime is not None:
            await runtime.enqueue(
                CaptureItem(
                    session_id=runtime.session_id,
                    recording_id=request_id,
                    method=method,
                    path=path,
                    query_string=query_string,
                    request_headers=_raw_to_dict(req_headers),
                    request_body=request_body,
                    response_status=None,
                    response_headers=None,
                    response_body=b"",
                    content_type=None,
                    started_at=started_at,
                    completed_at=datetime.now(UTC),
                    latency_ms=(time.perf_counter() - started_perf) * 1000,
                    outcome="upstream_request_error",
                    error_message=str(exc),
                )
            )
        return JSONResponse(
            {"error": "upstream_request_failed", "message": str(exc)},
            status_code=502,
        )

    response_headers = filter_response_headers(upstream_response.headers.raw)
    content_type = upstream_response.headers.get("content-type")

    async def response_stream():
        body = bytearray()
        try:
            async for chunk in upstream_response.aiter_raw():
                body.extend(chunk)
                yield bytes(chunk)
        finally:
            await upstream_response.aclose()
            if should_record and runtime is not None:
                await runtime.enqueue(
                    CaptureItem(
                        session_id=runtime.session_id,
                        recording_id=request_id,
                        method=method,
                        path=path,
                        query_string=query_string,
                        request_headers=_raw_to_dict(req_headers),
                        request_body=request_body,
                        response_status=upstream_response.status_code,
                        response_headers=_raw_to_dict(list(upstream_response.headers.raw)),
                        response_body=bytes(body),
                        content_type=content_type,
                        started_at=started_at,
                        completed_at=datetime.now(UTC),
                        latency_ms=(time.perf_counter() - started_perf) * 1000,
                        outcome="completed",
                    )
                )

    response = StreamingResponse(
        response_stream(),
        status_code=upstream_response.status_code,
        background=BackgroundTask(upstream_response.aclose),
    )
    response.raw_headers = response_headers
    return response


def _raw_to_dict(headers: list[tuple[bytes, bytes]]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for k, v in headers:
        key = k.decode("latin-1", errors="ignore").lower()
        out.setdefault(key, []).append(v.decode("latin-1", errors="ignore"))
    return out


def create_error_response(status_code: int, error: str, message: str):
    return JSONResponse({"error": error, "message": message}, status_code=status_code)
