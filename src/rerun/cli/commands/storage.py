from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from rerun.config.discovery import load_project_config, resolve_project_root
from rerun.storage.database import Database
from rerun.storage.payload_storage import PayloadStorage
from rerun.storage.stats import get_storage_stats

app = typer.Typer(name="storage", help="Inspect local ReRun storage usage.")
console = Console()


@app.command("stats")
def stats(
    config: Annotated[Path | None, typer.Option("--config", help="Explicit config.yaml path.")] = None,
) -> None:
    """Display local database and payload storage usage."""
    cfg = load_project_config(config_override=config)
    project_root = resolve_project_root(config_override=config)
    rerun_dir = (project_root / ".rerun").resolve()
    database = Database(rerun_dir / cfg.storage.database_filename)
    payload_storage = PayloadStorage(rerun_dir)

    async def run():
        await database.initialize()
        try:
            return await get_storage_stats(database, payload_storage)
        finally:
            await database.close()

    result = asyncio.run(run())

    def human_size(size: int) -> str:
        value = float(size)
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if value < 1024 or unit == "TB":
                return f"{value:.2f} {unit}"
            value /= 1024
        return f"{value:.2f} TB"

    disk = shutil.disk_usage(rerun_dir)
    table = Table(title="ReRun Storage")
    table.add_column("Component")
    table.add_column("Size", justify="right")
    table.add_row("SQLite database (including WAL/SHM)", human_size(result.database_bytes))
    table.add_row("Payload files", human_size(result.payload_bytes))
    table.add_row("Payload file count", str(result.payload_files))
    table.add_row("[bold]Total[/bold]", f"[bold]{human_size(result.total_bytes)}[/bold]")
    table.add_row("Disk free", human_size(disk.free))
    console.print(table)


def register(root_app: typer.Typer) -> None:
    root_app.add_typer(app)
