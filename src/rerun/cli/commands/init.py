import asyncio
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from rerun.config.exceptions import ConfigAlreadyExistsError
from rerun.config.project import initialize_project
from rerun.storage.bootstrap import initialize_project_database

console = Console()


async def initialize_storage(project_root: Path, config) -> None:
    database = await initialize_project_database(project_root, config)
    await database.close()


def init_command(
    path: Annotated[
        Path,
        typer.Option(
            "--path",
            "-p",
            help="Project directory where ReRun should be initialized.",
        ),
    ] = Path("."),
    force: Annotated[
        bool,
        typer.Option("--force", help="Force reinitialization (refuses if existing recordings/data are present)."),
    ] = False,
) -> None:
    """Initialize ReRun in the current project."""
    try:
        rerun_dir, config = initialize_project(path, force=force)
        asyncio.run(initialize_storage(path, config))

        console.print()
        console.print("[bold green]ReRun initialized successfully![/bold green]")
        console.print()
        console.print(f"Project: [cyan]{config.project.name}[/cyan]")
        console.print(f"Project ID: [dim]{config.project.id}[/dim]")
        console.print(f"Data directory: [cyan]{rerun_dir}[/cyan]")
        console.print()
        console.print("Created: config.yaml, rerun.db, recordings/, reports/, exports/, logs/")
        console.print()
        console.print("Next steps:")
        console.print("  [bold]rerun info[/bold]")
        console.print("  [bold]rerun config show[/bold]")
        console.print("  [bold]rerun record start --target http://localhost:8000 --version v1[/bold]")
        console.print()
    except ConfigAlreadyExistsError as exc:
        console.print(f"[bold red]Initialization failed:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc
    except (OSError, PermissionError) as exc:
        console.print(f"[bold red]Filesystem error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc
