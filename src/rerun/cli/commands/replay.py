from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated

import click
import typer
from rich.console import Console

from rerun.config.discovery import load_project_config, resolve_project_root
from rerun.replay.engine import ReplayEngine, ReplayOptions, ReplaySafetyError
from rerun.storage.database import Database
from rerun.storage.payload_storage import PayloadStorage

console = Console()


def _parse_headers(values: list[str] | None) -> dict[str, str]:
    headers: dict[str, str] = {}
    for item in values or []:
        if ":" not in item:
            raise click.ClickException(f"Invalid --header '{item}'. Expected 'Name: Value'.")
        k, v = item.split(":", 1)
        headers[k.strip()] = v.strip()
    return headers


def replay_command(
    session_or_recording: Annotated[str, typer.Argument(help="Session ID or recording ID.")],
    against: Annotated[str, typer.Option("--against", help="Target base URL to replay against.")],
    recording: Annotated[bool, typer.Option("--recording", help="Treat argument as a single recording ID.")] = False,
    endpoint: Annotated[str | None, typer.Option("--endpoint", help="Filter by endpoint METHOD:/path or /path.")] = None,
    method: Annotated[str | None, typer.Option("--method", help="Filter by HTTP method.")] = None,
    status: Annotated[int | None, typer.Option("--status", help="Filter by original response status.")] = None,
    concurrency: Annotated[int | None, typer.Option("--concurrency", min=1, max=1000)] = None,
    rate: Annotated[float | None, typer.Option("--rate", help="Requests per second limit.")] = None,
    timeout: Annotated[float | None, typer.Option("--timeout", help="Per-request timeout seconds.")] = None,
    header: Annotated[list[str] | None, typer.Option("--header", help="Replacement header 'Name: Value' (repeatable).")] = None,
    allow_destructive: Annotated[bool, typer.Option("--allow-destructive", help="Allow destructive HTTP methods.")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Validate and create replay run without sending requests.")] = False,
    config: Annotated[Path | None, typer.Option("--config", help="Explicit config.yaml path.")] = None,
) -> None:
    """Replay a session or a single recording.

    Examples:
      rerun replay session_001 --against http://localhost:9000
      rerun replay rec_001 --recording --against http://localhost:9000
    """
    project_root = resolve_project_root(config_override=config)
    cfg = load_project_config(config_override=config)
    rerun_dir = (project_root / ".rerun").resolve()
    db = Database(rerun_dir / cfg.storage.database_filename)
    payloads = PayloadStorage(rerun_dir)
    engine = ReplayEngine(database=db, payload_storage=payloads, project_id=cfg.project.id)

    method_filter = method
    path_filter = None
    if endpoint:
        if ":" in endpoint:
            m, p = endpoint.split(":", 1)
            method_filter = method_filter or m
            path_filter = p
        else:
            path_filter = endpoint

    options = ReplayOptions(
        target_url=against,
        concurrency=concurrency or cfg.replay.concurrency,
        rate_per_second=rate if rate is not None else cfg.replay.requests_per_second,
        timeout_seconds=timeout if timeout is not None else cfg.replay.timeout_seconds,
        method_filter=method_filter,
        path_filter=path_filter,
        status_filter=status,
        headers=_parse_headers(header),
        allow_destructive=allow_destructive or cfg.replay.allow_destructive_methods,
        allowed_target_prefixes=cfg.replay.allowed_target_prefixes,
        destructive_methods=cfg.replay.destructive_methods,
        dry_run=dry_run,
    )

    async def run():
        await db.initialize()
        try:
            if recording:
                return await engine.replay_recording(session_or_recording, options)
            # Auto-detect: try session first, then single recording.
            try:
                return await engine.replay_session(session_or_recording, options)
            except ValueError:
                return await engine.replay_recording(session_or_recording, options)
        finally:
            await db.close()

    try:
        run_id = asyncio.run(run())
    except ReplaySafetyError as exc:
        raise click.ClickException(str(exc)) from exc
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc

    console.print(f"[green]Replay finished.[/green] replay_id={run_id}")


def register(root_app: typer.Typer) -> None:
    root_app.command(name="replay", help="Replay recorded traffic against a target.")(replay_command)
