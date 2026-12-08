
import typer

from rich.console import Console

from rerun.cli.commands.config import config_app
from rerun.cli.commands.init import init_command
from rerun.cli.commands.proxy import proxy_app
from rerun.config.discovery import load_project_config
from rerun.config.exceptions import ConfigError
from rerun.cli.commands import recordings, storage
# from rerun.recording.management import RecordingManagementService

# management_service = RecordingManagementService(
#     database=database,

# )


app = typer.Typer(
    name="rerun",
    help="API behavioral regression testing and traffic replay engine.",
    no_args_is_help=True,
)

console = Console()

# Register command groups.
app.command(name="init")(init_command)
app.add_typer(config_app, name="config")
app.add_typer(proxy_app, name="proxy")
recordings.register(app)
storage.register(app)


@app.command()
def version() -> None:
    """Display the ReRun version."""

    console.print("[bold green]ReRun v0.1.0[/bold green]")


@app.command()
def info() -> None:
    """Display ReRun and current project information."""

    console.print("[bold]ReRun[/bold]")
    console.print("API Behavioral Regression Testing Engine")
    console.print()

    try:
        config = load_project_config()

        console.print(f"Project: [cyan]{config.project.name}[/cyan]")
        console.print(f"Project ID: {config.project.id}")
        console.print(f"Proxy: {config.proxy.host}:{config.proxy.port}")
        console.print(f"Replay concurrency: {config.replay.concurrency}")

    except ConfigError:
        console.print(
            "[yellow]No initialized ReRun project found in this directory.[/yellow]"
        )
        console.print("Run [bold]rerun init[/bold] to initialize one.")
