from collections.abc import Iterable

HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}

def get_connection_nominated_headers(headers: Iterable[tuple[bytes, bytes]]) -> set[bytes]:
    """
    Extract header names nominated by the Connection header.

    Example:
        Connection: keep-alive, x-custom-hop-header

    Both nominated headers must be removed before forwarding.
    """

    nominated: set[bytes] = set()

    for name,value in headers:
        if name.lower() != b"connection":
            continue

        for token in value.split(b","):
            token = token.strip().lower()

            if token:
                nominated.add(token)

    return nominated


def filter_request_headers(
    headers: Iterable[tuple[bytes, bytes]],
) -> list[tuple[bytes, bytes]]:
    """
    Filter hop-by-hop headers from an incoming request.

    Host is removed because HTTPX will construct the upstream
    Host header from the destination URL.
    """

    raw_headers = list(headers)

    excluded = {
        name.encode("ascii")
        for name in HOP_BY_HOP_HEADERS
    }

    excluded.add(b"host")

    excluded.update(
        get_connection_nominated_headers(raw_headers)
    )

    return [
        (name, value)
        for name, value in raw_headers
        if name.lower() not in excluded
    ]


def filter_response_headers(
    headers: Iterable[tuple[bytes, bytes]],
) -> list[tuple[bytes, bytes]]:
    """
    Filter hop-by-hop headers from the upstream response.

    We preserve repeated end-to-end headers such as Set-Cookie.
    """

    raw_headers = list(headers)

    excluded = {
        name.encode("ascii")
        for name in HOP_BY_HOP_HEADERS
    }

    excluded.update(
        get_connection_nominated_headers(raw_headers)
    )

    return [
        (name, value)
        for name, value in raw_headers
        if name.lower() not in excluded
    ]

