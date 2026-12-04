from pathlib import Path

import typer
from rich.console import Console

from rerun.config.exceptions import ConfigAlreadyExistsError
from rerun.config.project import initialize_project

console = Console()

def init_command(
    path: Path = typer.Option(
        Path("."),
        "--path",
        "-p",
        help="Project directory where ReRun should be initialized.",
    ),
) -> None:
    """Initialize ReRun in the current project."""

    try:
        rerun_dir, config = initialize_project(path)

        console.print()
        console.print("[bold green]ReRun initialized successfully![/bold green]")
        console.print()

        console.print(f"Project: [cyan]{config.project.name}[/cyan]")
        console.print(f"Project ID: [dim]{config.project.id}[/dim]")
        console.print(f"Data directory: [cyan]{rerun_dir}[/cyan]")
        console.print()
        console.print("Next steps:")
        console.print("  [bold]rerun info[/bold]")
        console.print("  [bold]rerun config show[/bold]")
        console.print()

    except ConfigAlreadyExistsError as exc:
        console.print(f"[bold red]Initialization failed:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    except OSError as exc:
        console.print(f"[bold red]Filesystem error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc
