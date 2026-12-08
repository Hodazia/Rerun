import uvicorn

from rerun.proxy.application import create_proxy_app


def start_proxy_server(
    target_url: str,
    host: str = "127.0.0.1",
    port: int = 8080,
    timeout_seconds: float = 30.0,
    max_connections: int = 100,
    max_keepalive_connections: int = 20,
    trust_env: bool = False,
    log_level: str = "info",
    recording_runtime=None,
) -> None:
    """
    Start the ReRun reverse proxy server.

    The proxy binds to localhost by default.
    """
    app = create_proxy_app(
        target_url=target_url,
        timeout_seconds=timeout_seconds,
        max_connections=max_connections,
        max_keepalive_connections=max_keepalive_connections,
        trust_env=trust_env,
        recording_runtime=recording_runtime,
    )

    server_config = uvicorn.Config(
        app=app,
        host=host,
        port=port,
        log_level=log_level,
        access_log=False,
        server_header=False,
        date_header=True,
    )
    uvicorn.Server(server_config).run()
