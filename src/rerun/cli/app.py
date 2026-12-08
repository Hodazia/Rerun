from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from rerun.cli.commands import record as record_cmd
from rerun.cli.commands import recordings, replay, storage
from rerun.cli.commands.config import config_app
from rerun.cli.commands.init import init_command
from rerun.cli.commands.proxy import proxy_app
from rerun.config.discovery import load_project_config
from rerun.config.exceptions import ConfigError

app = typer.Typer(
    name="rerun",
    help="API behavioral regression testing and traffic replay engine.",
    no_args_is_help=True,
)

console = Console()

# Register command groups / commands.
app.command(name="init")(init_command)
app.add_typer(config_app, name="config")
app.add_typer(proxy_app, name="proxy")
app.add_typer(record_cmd.record_app, name="record")
recordings.register(app)
replay.register(app)
storage.register(app)


@app.command()
def version() -> None:
    """Display the ReRun version."""
    console.print("[bold green]ReRun v0.1.0[/bold green]")


@app.command()
def info(
    config: Annotated[Path | None, typer.Option("--config", help="Explicit config.yaml path.")] = None,
) -> None:
    """Display ReRun and current project information."""
    console.print("[bold]ReRun[/bold]")
    console.print("API Behavioral Regression Testing Engine")
    console.print()

    try:
        cfg = load_project_config(config_override=config)
        console.print(f"Project: [cyan]{cfg.project.name}[/cyan]")
        console.print(f"Project ID: {cfg.project.id}")
        console.print(f"Proxy: {cfg.proxy.host}:{cfg.proxy.port}")
        console.print(f"Replay concurrency: {cfg.replay.concurrency}")
    except ConfigError:
        console.print("[yellow]No initialized ReRun project found in this directory.[/yellow]")
        console.print("Run [bold]rerun init[/bold] to initialize one.")
