from collections.abc import AsyncIterator

import httpx

from rerun.proxy.headers import filter_request_headers


class ForwardingClient:
    """
    Manages the reusable httpx client used by the reverse proxy,

    A single client is reused across incoming requests to benefit from HTTP 
    cnnection pooling and keep-alive
    
    """


    def __init__(
        self,
        target_url: str,
        timeout_seconds: float = 30.0,
        max_connections: int = 100,
        max_keepalive_connections: int = 20,
        trust_env: bool = False,
    ) -> None:

        self.target = httpx.URL(target_url)

        if self.target.scheme not in {"http", "https"}:
            raise ValueError("Target URL must use HTTP or HTTPS.")

        if not self.target.host:
            raise ValueError("Target URL must include a hostname.")

        if self.target.query or self.target.fragment:
            raise ValueError(
                "Target URL must not contain a query string or fragment."
            )

        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            limits=httpx.Limits(
                max_connections=max_connections,
                max_keepalive_connections=max_keepalive_connections,
            ),
            follow_redirects=False,
            trust_env=trust_env,
        )

    def build_target_url(
        self,
        raw_path: bytes,
        query_string: bytes,
    ) -> httpx.URL:
        """
        Construct the upstream URL.

        Preserves the raw encoded path and query string.
        """

        base_path = self.target.path.rstrip("/")
        incoming_path = raw_path.decode("ascii")

        combined_path = base_path + incoming_path

        return self.target.copy_with(
            path=combined_path,
            query=query_string,
        )

    async def forward(
        self,
        method: str,
        raw_path: bytes,
        query_string: bytes,
        headers: list[tuple[bytes, bytes]],
        body: AsyncIterator[bytes],
    ) -> httpx.Response:
        """
        Build and send an upstream request.

        The incoming request body is streamed rather than
        loaded entirely into memory.
        """

        target_url = self.build_target_url(
            raw_path=raw_path,
            query_string=query_string,
        )

        filtered_headers = filter_request_headers(headers)

        request = self.client.build_request(
            method=method,
            url=target_url,
            headers=filtered_headers,
            content=body,
        )

        return await self.client.send(
            request,
            stream=True,
        )

    async def close(self) -> None:
        """Close the shared HTTPX client."""

        await self.client.aclose()
