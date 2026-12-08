from __future__ import annotations

import asyncio
import json
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Annotated

import click
import typer
from rich.console import Console
from rich.table import Table

from rerun.config.discovery import load_project_config, resolve_project_root
from rerun.recording.management import (
    RecordingManagementError,
    RecordingManagementService,
)

app = typer.Typer(
    name="recordings",
    help="Inspect, search and manage recorded HTTP traffic.",
    no_args_is_help=True,
)

console = Console()


def _service(ctx: typer.Context, config_override: Path | None = None) -> RecordingManagementService:
    if not isinstance(ctx.obj, dict):
        ctx.obj = {}
    svc = ctx.obj.get("recording_management_service")
    if isinstance(svc, RecordingManagementService):
        return svc

    from rerun.storage.database import Database
    from rerun.storage.payload_storage import PayloadStorage

    project_root = resolve_project_root(config_override=config_override)
    config = load_project_config(config_override=config_override)
    rerun_dir = (project_root / ".rerun").resolve()
    database = Database(rerun_dir / config.storage.database_filename)
    payload_storage = PayloadStorage(rerun_dir)
    svc = RecordingManagementService(database=database, payload_storage=payload_storage, project_id=config.project.id)
    ctx.obj["recording_management_service"] = svc
    ctx.obj["project_root"] = project_root
    ctx.obj["config"] = config
    return svc


async def _close_service(service: RecordingManagementService) -> None:
    await service.database.close()


def _run(ctx: typer.Context, config_override: Path | None, fn):
    service = _service(ctx, config_override)

    async def runner():
        await service.database.initialize()
        try:
            return await fn(service)
        finally:
            await _close_service(service)

    return asyncio.run(runner())


def format_datetime(value: datetime | None) -> str:
    if value is None:
        return "-"
    return value.astimezone().strftime("%Y-%m-%d %H:%M:%S")


def register(root_app: typer.Typer) -> None:
    root_app.add_typer(app)


@app.command("list")
def list_sessions(
    ctx: typer.Context,
    limit: Annotated[int, typer.Option("--limit", min=1, max=500)] = 20,
    offset: Annotated[int, typer.Option("--offset", min=0)] = 0,
    config: Annotated[Path | None, typer.Option("--config", help="Explicit config.yaml path.")] = None,
) -> None:
    """List recording sessions in the current project."""
    try:
        page = _run(ctx, config, lambda svc: svc.list_sessions(limit=limit, offset=offset))
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc

    table = Table(title="Recording Sessions")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Version")
    table.add_column("Requests", justify="right")
    table.add_column("Bytes", justify="right")
    table.add_column("Started")
    table.add_column("Status")
    for item in page.items:
        table.add_row(item.id, item.version or "-", str(item.persisted_requests), str(item.total_bytes), format_datetime(item.started_at), item.status)
    console.print(table)
    console.print(f"Showing {len(page.items)} of {page.total} sessions (offset={page.offset}).")


@app.command("inspect")
def inspect(
    ctx: typer.Context,
    record_id: Annotated[str, typer.Argument(help="Session ID or recording ID.")],
    limit: Annotated[int, typer.Option("--limit", min=1, max=500)] = 50,
    offset: Annotated[int, typer.Option("--offset", min=0)] = 0,
    config: Annotated[Path | None, typer.Option("--config", help="Explicit config.yaml path.")] = None,
) -> None:
    """Inspect a recording session or an individual recording."""
    async def run(svc: RecordingManagementService):
        try:
            return await svc.inspect_session(record_id, limit=limit, offset=offset)
        except RecordingManagementError:
            return await svc.inspect_recording(record_id)

    try:
        result = _run(ctx, config, run)
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc

    if hasattr(result, "session"):
        session = result.session
        console.print(f"[bold]Session:[/bold] {session.id}")
        console.print(f"Name: {session.name or '-'}")
        console.print(f"Version: {session.version or '-'}")
        console.print(f"Target: {session.target_url}")
        console.print(f"Status: {session.status}")
        console.print(f"Started: {format_datetime(session.started_at)}")
        console.print(f"Ended: {format_datetime(session.ended_at)}")
        console.print(f"Persisted requests: {session.persisted_requests}")
        console.print(f"Dropped requests: {session.dropped_requests}")
        console.print(f"Total bytes: {session.total_bytes}")
        table = Table(title="Recorded Requests")
        table.add_column("ID", style="cyan", no_wrap=True)
        table.add_column("Method")
        table.add_column("Path")
        table.add_column("Status", justify="right")
        table.add_column("Latency", justify="right")
        for recording in result.recordings:
            latency = f"{recording.latency_ms:.2f} ms" if recording.latency_ms is not None else "-"
            table.add_row(recording.id, recording.method, recording.path, str(recording.response_status or "-"), latency)
        console.print(table)
        console.print(f"Showing {len(result.recordings)} of {result.total_recordings} requests.")
        return

    r = result
    console.print(f"[bold]Recording:[/bold] {r.id}")
    console.print(f"Session: {r.session_id}")
    console.print(f"Request: {r.method} {r.path}")
    console.print(f"Query: {r.query_string or '-'}")
    console.print(f"Request headers: {json.dumps(r.request_headers or {}, ensure_ascii=False)}")
    console.print(f"Response status: {r.response_status or '-'}")
    console.print(f"Response headers: {json.dumps(r.response_headers or {}, ensure_ascii=False)}")
    console.print(f"Request size: {r.request_size} bytes")
    console.print(f"Response size: {r.response_size} bytes")
    console.print(f"Content type: {r.content_type or '-'}")
    console.print(f"Outcome: {r.outcome}")
    console.print(f"Latency: {r.latency_ms or '-'} ms")
    console.print(f"Started: {format_datetime(r.started_at)}")
    console.print(f"Completed: {format_datetime(r.completed_at)}")


@app.command("search")
def search(
    ctx: typer.Context,
    session: Annotated[str | None, typer.Option("--session", help="Session ID.")] = None,
    method: Annotated[str | None, typer.Option("--method")] = None,
    path: Annotated[str | None, typer.Option("--path")] = None,
    status: Annotated[int | None, typer.Option("--status", min=100, max=599)] = None,
    endpoint: Annotated[str | None, typer.Option("--endpoint", help="METHOD:/path form, e.g. POST:/payments")] = None,
    from_time: Annotated[str | None, typer.Option("--from", help="ISO timestamp lower bound.")] = None,
    to_time: Annotated[str | None, typer.Option("--to", help="ISO timestamp upper bound.")] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=500)] = 50,
    offset: Annotated[int, typer.Option("--offset", min=0)] = 0,
    config: Annotated[Path | None, typer.Option("--config", help="Explicit config.yaml path.")] = None,
) -> None:
    """Search requests. Provide --session for session-scoped search, or omit for project-wide search."""
    if endpoint:
        if ":" not in endpoint:
            raise click.ClickException("--endpoint must be in METHOD:/path format")
        m, p = endpoint.split(":", 1)
        method = method or m
        path = path or p

    from_dt = datetime.fromisoformat(from_time) if from_time else None
    to_dt = datetime.fromisoformat(to_time) if to_time else None

    try:
        page = _run(
            ctx,
            config,
            lambda svc: svc.search(
                session_id=session,
                method=method,
                path=path,
                status=status,
                from_time=from_dt,
                to_time=to_dt,
                limit=limit,
                offset=offset,
            ),
        )
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc

    table = Table(title="Matching Recordings")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Session")
    table.add_column("Method")
    table.add_column("Path")
    table.add_column("Status", justify="right")
    table.add_column("Latency", justify="right")
    for item in page.items:
        latency = f"{item.latency_ms:.2f} ms" if item.latency_ms is not None else "-"
        table.add_row(item.id, item.session_id, item.method, item.path, str(item.response_status or "-"), latency)
    console.print(table)
    console.print(f"Found {page.total} matching requests; showing {len(page.items)}.")


@app.command("delete")
def delete_session(
    ctx: typer.Context,
    session_id: Annotated[str, typer.Argument()],
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Skip confirmation.")] = False,
    config: Annotated[Path | None, typer.Option("--config", help="Explicit config.yaml path.")] = None,
) -> None:
    """Delete a recording session and its stored payloads."""
    if not yes:
        confirmed = typer.confirm(f"Delete recording session {session_id} and all its requests?")
        if not confirmed:
            raise typer.Abort()
    try:
        result = _run(ctx, config, lambda svc: svc.delete_session(session_id))
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc
    console.print(f"[green]Deleted session {result.session_id}.[/green]")
    console.print(f"Recordings deleted: {result.deleted_recordings}")
    console.print(f"Payload files deleted: {result.deleted_payloads}")
    if result.failed_payloads:
        console.print("[yellow]Some payload files could not be deleted:[/yellow]")
        for path in result.failed_payloads:
            console.print(f"  {path}")


@app.command("export")
def export_session(
    ctx: typer.Context,
    session_id: Annotated[str, typer.Argument()],
    output: Annotated[Path, typer.Option("--output", "-o", help="Output .zip path.")],
    config: Annotated[Path | None, typer.Option("--config", help="Explicit config.yaml path.")] = None,
) -> None:
    """Export a recording session to a portable archive."""
    try:
        result = _run(ctx, config, lambda svc: svc.export_session(session_id))
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc

    manifest = result["manifest"]
    payloads: dict[str, bytes] = result["payloads"]
    output = output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        for rel, content in payloads.items():
            zf.writestr(rel, content)
    console.print(f"[green]Exported session to {output}[/green]")


@app.command("import")
def import_session(
    ctx: typer.Context,
    archive: Annotated[Path, typer.Argument(help="Path to exported .zip archive.")],
    config: Annotated[Path | None, typer.Option("--config", help="Explicit config.yaml path.")] = None,
) -> None:
    """Import a recording session archive."""
    archive = archive.expanduser().resolve()
    if not archive.is_file():
        raise click.ClickException(f"Archive not found: {archive}")

    def _safe_name(name: str) -> str:
        p = Path(name)
        if p.is_absolute() or ".." in p.parts or name.startswith("/"):
            raise ValueError(f"Unsafe archive path: {name}")
        return name

    with zipfile.ZipFile(archive, "r") as zf:
        names = zf.namelist()
        for name in names:
            _safe_name(name)
        if "manifest.json" not in names:
            raise click.ClickException("Invalid archive: missing manifest.json")
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        schema_version = manifest.get("schema_version")
        if schema_version != 1:
            raise click.ClickException(f"Unsupported schema_version: {schema_version}")
        if manifest.get("type") != "rerun.recording_session_export":
            raise click.ClickException("Invalid archive manifest type")

        payloads = {name: zf.read(name) for name in names if name != "manifest.json"}

    try:
        session_id = _run(ctx, config, lambda svc: svc.import_session(manifest, payloads))
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc

    console.print(f"[green]Imported session:[/green] {session_id}")
