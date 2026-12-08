
from __future__ import annotations

from datetime import datetime
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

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


def get_management_service(ctx: typer.Context) -> RecordingManagementService:
    """
    Resolve the management service from the initialized CLI context.

    Expected ctx.obj keys:
        recording_management_service

    Wire this key in your existing CLI context/project initializer.
    """
    if not isinstance(ctx.obj, dict):
        raise typer.BadParameter(
            "ReRun project context is not initialized."
        )

    service = ctx.obj.get("recording_management_service")

    if not isinstance(service, RecordingManagementService):
        raise typer.BadParameter(
            "Recording management service is unavailable. "
            "Initialize the project context first."
        )

    return service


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
) -> None:
    """List recording sessions in the current project."""
    import asyncio

    service = get_management_service(ctx)

    try:
        page = asyncio.run(
            service.list_sessions(limit=limit, offset=offset)
        )
    except RecordingManagementError as exc:
        raise typer.ClickException(str(exc)) from exc

    table = Table(title="Recording Sessions")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Name")
    table.add_column("Status")
    table.add_column("Requests", justify="right")
    table.add_column("Dropped", justify="right")
    table.add_column("Started")

    for item in page.items:
        table.add_row(
            item.id,
            item.name or "-",
            item.status,
            str(item.persisted_requests),
            str(item.dropped_requests),
            format_datetime(item.started_at),
        )

    console.print(table)
    console.print(
        f"Showing {len(page.items)} of {page.total} sessions "
        f"(offset={page.offset})."
    )


@app.command("inspect")
def inspect(
    ctx: typer.Context,
    record_id: Annotated[str, typer.Argument(help="Session ID or recording ID.")],
    limit: Annotated[int, typer.Option("--limit", min=1, max=500)] = 50,
    offset: Annotated[int, typer.Option("--offset", min=0)] = 0,
) -> None:
    """Inspect a recording session or an individual recording."""
    import asyncio

    service = get_management_service(ctx)

    async def run():
        try:
            return await service.inspect_session(
                record_id,
                limit=limit,
                offset=offset,
            )
        except RecordingManagementError:
            # It may be an individual recording ID.
            return await service.inspect_recording(record_id)

    try:
        result = asyncio.run(run())
    except RecordingManagementError as exc:
        raise typer.ClickException(str(exc)) from exc

    if hasattr(result, "session"):
        session = result.session

        console.print(f"[bold]Session:[/bold] {session.id}")
        console.print(f"Name: {session.name or '-'}")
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
            latency = (
                f"{recording.latency_ms:.2f} ms"
                if recording.latency_ms is not None
                else "-"
            )

            table.add_row(
                recording.id,
                recording.method,
                recording.path,
                str(recording.response_status or "-"),
                latency,
            )

        console.print(table)
        console.print(
            f"Showing {len(result.recordings)} of "
            f"{result.total_recordings} requests."
        )
        return

    recording = result

    console.print(f"[bold]Recording:[/bold] {recording.id}")
    console.print(f"Session: {recording.session_id}")
    console.print(f"Request: {recording.method} {recording.path}")
    console.print(f"Query: {recording.query_string or '-'}")
    console.print(f"Response status: {recording.response_status or '-'}")
    console.print(f"Request size: {recording.request_size} bytes")
    console.print(f"Response size: {recording.response_size} bytes")
    console.print(f"Content type: {recording.content_type or '-'}")
    console.print(f"Outcome: {recording.outcome}")
    console.print(f"Latency: {recording.latency_ms or '-'} ms")
    console.print(
        f"Started: {format_datetime(recording.started_at)}"
    )
    console.print(
        f"Completed: {format_datetime(recording.completed_at)}"
    )


@app.command("search")
def search(
    ctx: typer.Context,
    session_id: Annotated[str, typer.Option("--session", help="Session ID.")],
    method: Annotated[str | None, typer.Option("--method")] = None,
    path: Annotated[str | None, typer.Option("--path")] = None,
    status: Annotated[int | None, typer.Option("--status", min=100, max=599)] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=500)] = 50,
    offset: Annotated[int, typer.Option("--offset", min=0)] = 0,
) -> None:
    """Search requests within a recording session."""
    import asyncio

    service = get_management_service(ctx)

    try:
        page = asyncio.run(
            service.search(
                session_id,
                method=method,
                path=path,
                status=status,
                limit=limit,
                offset=offset,
            )
        )
    except (RecordingManagementError, ValueError) as exc:
        raise typer.ClickException(str(exc)) from exc

    table = Table(title="Matching Recordings")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Method")
    table.add_column("Path")
    table.add_column("Status", justify="right")
    table.add_column("Latency", justify="right")

    for item in page.items:
        latency = (
            f"{item.latency_ms:.2f} ms"
            if item.latency_ms is not None
            else "-"
        )

        table.add_row(
            item.id,
            item.method,
            item.path,
            str(item.response_status or "-"),
            latency,
        )

    console.print(table)
    console.print(
        f"Found {page.total} matching requests; "
        f"showing {len(page.items)}."
    )


@app.command("delete")
def delete_session(
    ctx: typer.Context,
    session_id: Annotated[str, typer.Argument()],
    yes: Annotated[
        bool,
        typer.Option("--yes", "-y", help="Skip confirmation."),
    ] = False,
) -> None:
    """Delete a recording session and its stored payloads."""
    import asyncio

    service = get_management_service(ctx)

    if not yes:
        confirmed = typer.confirm(
            f"Delete recording session {session_id} and all its requests?"
        )
        if not confirmed:
            raise typer.Abort()

    try:
        result = asyncio.run(
            service.delete_session(session_id)
        )
    except RecordingManagementError as exc:
        raise typer.ClickException(str(exc)) from exc

    console.print(
        f"[green]Deleted session {result.session_id}.[/green]"
    )
    console.print(f"Recordings deleted: {result.deleted_recordings}")
    console.print(f"Payload files deleted: {result.deleted_payloads}")

    if result.failed_payloads:
        console.print(
            "[yellow]Some payload files could not be deleted:[/yellow]"
        )
        for path in result.failed_payloads:
            console.print(f"  {path}")
