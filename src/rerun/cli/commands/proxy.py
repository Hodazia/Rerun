
import typer

from rich.console import Console

from rerun.config.discovery import load_project_config
from rerun.config.exceptions import ConfigError
from rerun.proxy.server import start_proxy_server


proxy_app = typer.Typer(
    name="proxy",
    help="Manage the ReRun reverse proxy.",
)

console = Console()


@proxy_app.command("start")
def start_proxy(
    target: str = typer.Option(
        ...,
        "--target",
        "-t",
        help="Upstream API URL.",
    ),
    host: str | None = typer.Option(
        None,
        "--host",
        help="Address on which the proxy listens.",
    ),
    port: int | None = typer.Option(
        None,
        "--port",
        "-p",
        help="Port on which the proxy listens.",
    ),
) -> None:
    """
    Start the ReRun reverse proxy.
    """

    try:
        config = load_project_config()

    except ConfigError as exc:
        console.print(
            f"[bold red]Configuration error:[/bold red] {exc}"
        )
        raise typer.Exit(code=1) from exc

    effective_host = host or config.proxy.host
    effective_port = port or config.proxy.port

    if effective_host != "127.0.0.1":
        if not config.security.allow_external_proxy_binding:
            console.print(
                "[bold red]Security policy violation:[/bold red] "
                "External proxy binding is disabled."
            )
            raise typer.Exit(code=1)

    console.print()
    console.print("[bold green]Starting ReRun proxy...[/bold green]")
    console.print(f"Listening: [cyan]http://{effective_host}:{effective_port}[/cyan]")
    console.print(f"Upstream:  [cyan]{target}[/cyan]")
    console.print()
    console.print("[dim]Press CTRL+C to stop the proxy.[/dim]")

    try:
        start_proxy_server(
            target_url=target,
            host=effective_host,
            port=effective_port,
            timeout_seconds=config.proxy.request_timeout_seconds,
            max_connections=config.proxy.max_connections,
            max_keepalive_connections=config.proxy.max_keepalive_connections,
            trust_env=config.proxy.trust_env,
        )

    except KeyboardInterrupt:
        console.print("\n[yellow]ReRun proxy stopped.[/yellow]")

    except OSError as exc:
        console.print(
            f"[bold red]Could not start proxy:[/bold red] {exc}"
        )
        raise typer.Exit(code=1) from exc
