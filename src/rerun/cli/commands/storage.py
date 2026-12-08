
from __future__ import annotations

import asyncio
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from rerun.cli.commands.recordings import get_management_service
from rerun.storage.stats import get_storage_stats

app = typer.Typer(
    name="storage",
    help="Inspect local ReRun storage usage.",
)

console = Console()


@app.command("stats")
def stats(ctx: typer.Context) -> None:
    """Display local database and payload storage usage."""
    service = get_management_service(ctx)

    async def run():
        return await get_storage_stats(
            service.database,
            service.payload_storage,
        )

    result = asyncio.run(run())

    def human_size(size: int) -> str:
        value = float(size)

        for unit in ("B", "KB", "MB", "GB", "TB"):
            if value < 1024 or unit == "TB":
                return f"{value:.2f} {unit}"
            value /= 1024

        return f"{value:.2f} TB"

    table = Table(title="ReRun Storage")
    table.add_column("Component")
    table.add_column("Size", justify="right")

    table.add_row(
        "SQLite database (including WAL/SHM)",
        human_size(result.database_bytes),
    )
    table.add_row(
        "Payload files",
        human_size(result.payload_bytes),
    )
    table.add_row(
        "Payload file count",
        str(result.payload_files),
    )
    table.add_row(
        "[bold]Total[/bold]",
        f"[bold]{human_size(result.total_bytes)}[/bold]",
    )

    console.print(table)


def register(root_app: typer.Typer) -> None:
    root_app.add_typer(app)
