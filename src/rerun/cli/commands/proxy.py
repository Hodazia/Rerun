import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from rerun.config.discovery import load_project_config, resolve_project_root
from rerun.config.exceptions import ConfigError
from rerun.proxy.server import start_proxy_server

proxy_app = typer.Typer(name="proxy", help="Manage the ReRun reverse proxy.")
console = Console()


def _run_dir(project_root: Path) -> Path:
    d = project_root / ".rerun" / "run"
    d.mkdir(parents=True, exist_ok=True)
    return d


@proxy_app.command("start")
def start_proxy(
    target: Annotated[str, typer.Option("--target", "-t", help="Upstream API URL.")],
    host: Annotated[str | None, typer.Option("--host", help="Address on which the proxy listens.")] = None,
    port: Annotated[int | None, typer.Option("--port", "-p", help="Port on which the proxy listens.")] = None,
    config: Annotated[Path | None, typer.Option("--config", help="Explicit config.yaml path.")] = None,
) -> None:
    """Start the ReRun reverse proxy."""
    try:
        cfg = load_project_config(config_override=config)
        project_root = resolve_project_root(config_override=config)
    except ConfigError as exc:
        console.print(f"[bold red]Configuration error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    effective_host = host or cfg.proxy.host
    effective_port = port or cfg.proxy.port

    if effective_host != "127.0.0.1" and not cfg.security.allow_external_proxy_binding:
        console.print(
            "[bold red]Security policy violation:[/bold red] "
            "External proxy binding is disabled."
        )
        raise typer.Exit(code=1)

    status_file = _run_dir(project_root) / "proxy_status.json"
    status_file.write_text(
        json.dumps(
            {
                "status": "starting",
                "host": effective_host,
                "port": effective_port,
                "target": target,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    console.print()
    console.print("[bold green]Starting ReRun proxy...[/bold green]")
    console.print(f"Listening: [cyan]http://{effective_host}:{effective_port}[/cyan]")
    console.print(f"Upstream:  [cyan]{target}[/cyan]")
    console.print()
    console.print("[dim]Press CTRL+C to stop the proxy.[/dim]")

    try:
        status_file.write_text(
            json.dumps(
                {
                    "status": "running",
                    "host": effective_host,
                    "port": effective_port,
                    "target": target,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        start_proxy_server(
            target_url=target,
            host=effective_host,
            port=effective_port,
            timeout_seconds=cfg.proxy.request_timeout_seconds,
            max_connections=cfg.proxy.max_connections,
            max_keepalive_connections=cfg.proxy.max_keepalive_connections,
            trust_env=cfg.proxy.trust_env,
        )
    except KeyboardInterrupt:
        console.print("\n[yellow]ReRun proxy stopped.[/yellow]")
    except OSError as exc:
        console.print(f"[bold red]Could not start proxy:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc
    finally:
        if status_file.exists():
            status_file.unlink(missing_ok=True)


@proxy_app.command("status")
def proxy_status(
    config: Annotated[Path | None, typer.Option("--config", help="Explicit config.yaml path.")] = None,
) -> None:
    """Show proxy status from local run metadata."""
    try:
        project_root = resolve_project_root(config_override=config)
    except ConfigError as exc:
        console.print(f"[bold red]Configuration error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    status_file = _run_dir(project_root) / "proxy_status.json"
    active_record = _run_dir(project_root) / "active_record.json"

    if not status_file.exists() and not active_record.exists():
        console.print("[yellow]No running proxy status file found.[/yellow]")
        console.print("If the proxy is running in another terminal, health is available at /__rerun/health.")
        return

    if status_file.exists():
        data = json.loads(status_file.read_text(encoding="utf-8"))
        console.print(f"Status:   [cyan]{data.get('status')}[/cyan]")
        console.print(f"Listen:   [cyan]http://{data.get('host')}:{data.get('port')}[/cyan]")
        console.print(f"Target:   [cyan]{data.get('target')}[/cyan]")
    if active_record.exists():
        rec = json.loads(active_record.read_text(encoding="utf-8"))
        console.print(f"Recording session: [cyan]{rec.get('session_id')}[/cyan]")


@proxy_app.command("stop")
def proxy_stop() -> None:
    """Stop guidance for foreground proxy."""
    console.print(
        "The proxy runs in the foreground in this version. Press CTRL+C in the proxy terminal to stop it gracefully."
    )
