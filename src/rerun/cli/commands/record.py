from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from rerun.config.discovery import load_project_config, resolve_project_root
from rerun.config.exceptions import ConfigError
from rerun.proxy.server import start_proxy_server
from rerun.recording.runtime import RecordingFilter, RecordingRuntime
from rerun.storage.database import Database
from rerun.storage.models import RecordingSession
from rerun.storage.payload_storage import PayloadStorage
from rerun.utils.time import utc_now

record_app = typer.Typer(name="record", help="Record HTTP traffic through the proxy.", no_args_is_help=True)
console = Console()


def _run_dir(project_root: Path) -> Path:
    d = project_root / ".rerun" / "run"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _active_record_file(project_root: Path) -> Path:
    return _run_dir(project_root) / "active_record.json"


@record_app.command("start")
def record_start(
    target: Annotated[str, typer.Option("--target", "-t", help="Upstream API URL.")],
    version: Annotated[str | None, typer.Option("--version", help="Version label for this recording session.")] = None,
    host: Annotated[str | None, typer.Option("--host", help="Proxy listen host.")] = None,
    port: Annotated[int | None, typer.Option("--port", "-p", help="Proxy listen port.")] = None,
    name: Annotated[str | None, typer.Option("--name", help="Session name.")] = None,
    include: Annotated[list[str] | None, typer.Option("--include", help="Path glob to include (repeatable).")] = None,
    exclude: Annotated[list[str] | None, typer.Option("--exclude", help="Path glob to exclude (repeatable).")] = None,
    method: Annotated[list[str] | None, typer.Option("--method", help="HTTP method to include (repeatable).")] = None,
    exclude_status: Annotated[list[int] | None, typer.Option("--exclude-status", help="Status code to exclude (repeatable).")] = None,
    sample: Annotated[float, typer.Option("--sample", min=0.1, max=100.0, help="Percent of eligible traffic to record.")] = 100.0,
    config_path: Annotated[Path | None, typer.Option("--config", help="Explicit config.yaml path.")] = None,
) -> None:
    """Start a recording session and the reverse proxy."""
    try:
        config = load_project_config(config_override=config_path)
        project_root = resolve_project_root(config_override=config_path)
    except ConfigError as exc:
        console.print(f"[bold red]Configuration error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    effective_host = host or config.proxy.host
    effective_port = port or config.proxy.port
    if effective_host != "127.0.0.1" and not config.security.allow_external_proxy_binding:
        console.print("[bold red]Security policy violation:[/bold red] External proxy binding is disabled.")
        raise typer.Exit(code=1)

    rerun_dir = (project_root / ".rerun").resolve()
    active_file = _active_record_file(project_root)
    if active_file.exists():
        console.print(f"[bold red]A recording session is already active:[/bold red] {active_file}")
        raise typer.Exit(code=1)

    database = Database(rerun_dir / config.storage.database_filename)
    payload_storage = PayloadStorage(rerun_dir)

    async def create_session() -> str:
        await database.initialize()
        async with database.session() as session:
            rec_session = RecordingSession(
                project_id=config.project.id,
                name=name or version or "recording",
                version=version,
                target_url=target,
                status="recording",
                started_at=utc_now(),
            )
            session.add(rec_session)
            await session.flush()
            return rec_session.id

    session_id = asyncio.run(create_session())
    asyncio.run(database.close())  # runtime will open its own

    # Recreate DB object for runtime (fresh engine)
    database = Database(rerun_dir / config.storage.database_filename)
    filters = RecordingFilter(
        include_paths=list(include or config.recording.included_paths or []),
        exclude_paths=list(exclude or config.recording.excluded_paths or []),
        include_methods=list(method or []),
        exclude_methods=list(config.recording.excluded_methods or []),
        exclude_status_codes=list(exclude_status or config.recording.excluded_status_codes or []),
        include_content_types=list(config.recording.included_content_types or []),
        max_body_size_bytes=config.recording.max_body_size_bytes,
        sample_percent=sample if sample is not None else config.recording.sample_percent,
    )
    runtime = RecordingRuntime(
        database=database,
        payload_storage=payload_storage,
        project_id=config.project.id,
        session_id=session_id,
        filters=filters,
        redact_headers=set(config.security.redact_headers),
        fail_open=(config.recording.failure_policy == "fail_open"),
        max_queue_size=config.recording.max_queue_size,
    )

    active_file.write_text(
        json.dumps(
            {
                "session_id": session_id,
                "target": target,
                "host": effective_host,
                "port": effective_port,
                "version": version,
                "pid": None,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    console.print("[bold green]Starting ReRun recording proxy...[/bold green]")
    console.print(f"Session:   [cyan]{session_id}[/cyan]")
    console.print(f"Listening: [cyan]http://{effective_host}:{effective_port}[/cyan]")
    console.print(f"Upstream:  [cyan]{target}[/cyan]")
    console.print(f"Version:   [cyan]{version or '-'}[/cyan]")
    console.print(f"Sample:    [cyan]{filters.sample_percent}%[/cyan]")
    if filters.include_paths:
        console.print(f"Include:   [cyan]{', '.join(filters.include_paths)}[/cyan]")
    if filters.exclude_paths:
        console.print(f"Exclude:   [cyan]{', '.join(filters.exclude_paths)}[/cyan]")
    console.print("[dim]Press CTRL+C to stop recording. Use 'rerun record stop' from another shell to mark stop intent.[/dim]")

    try:
        start_proxy_server(
            target_url=target,
            host=effective_host,
            port=effective_port,
            timeout_seconds=config.proxy.request_timeout_seconds,
            max_connections=config.proxy.max_connections,
            max_keepalive_connections=config.proxy.max_keepalive_connections,
            trust_env=config.proxy.trust_env,
            recording_runtime=runtime,
        )
    except KeyboardInterrupt:
        console.print("\n[yellow]Stopping recording...[/yellow]")
    finally:
        # finalize session
        async def finalize():
            db = Database(rerun_dir / config.storage.database_filename)
            await db.initialize()
            async with db.session() as session:
                rec_session = await session.get(RecordingSession, session_id)
                if rec_session is not None:
                    rec_session.status = "completed"
                    rec_session.ended_at = utc_now()
                    await session.flush()
            await db.close()
        try:
            asyncio.run(finalize())
        except Exception:  # noqa: BLE001, S110
            pass
        if active_file.exists():
            active_file.unlink(missing_ok=True)
        console.print(f"[green]Recording session finalized:[/green] {session_id}")
        console.print(
            f"Received: {runtime.stats.received}, persisted: {runtime.stats.persisted}, dropped: {runtime.stats.dropped}, failed: {runtime.stats.failed}"
        )


@record_app.command("stop")
def record_stop(
    config_path: Annotated[Path | None, typer.Option("--config", help="Explicit config.yaml path.")] = None,
) -> None:
    """Request stop for the active recording session (best-effort)."""
    try:
        project_root = resolve_project_root(config_override=config_path)
    except ConfigError as exc:
        console.print(f"[bold red]Configuration error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    active_file = _active_record_file(project_root)
    if not active_file.exists():
        console.print("[yellow]No active recording session file found.[/yellow]")
        raise typer.Exit(code=1)

    data = json.loads(active_file.read_text(encoding="utf-8"))
    console.print(
        f"[yellow]Active recording session:[/yellow] {data.get('session_id')}\n"
        "This CLI version runs the proxy in the foreground; press CTRL+C in the recording terminal for graceful shutdown. "
        "The active marker will be removed on shutdown."
    )


def register(root_app: typer.Typer) -> None:
    root_app.add_typer(record_app)
