from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

import httpx

from rerun.storage.database import Database
from rerun.storage.models import Recording, RecordingSession, ReplayResult, ReplayRun
from rerun.storage.payload_storage import PayloadStorage
from rerun.utils.time import utc_now


class ReplaySafetyError(Exception):
    pass


@dataclass
class ReplayOptions:
    target_url: str
    concurrency: int = 1
    rate_per_second: float | None = None
    timeout_seconds: float = 15.0
    method_filter: str | None = None
    path_filter: str | None = None
    status_filter: int | None = None
    limit: int | None = None
    headers: dict[str, str] | None = None
    allow_destructive: bool = False
    allowed_target_prefixes: list[str] | None = None
    destructive_methods: list[str] | None = None
    dry_run: bool = False


def _is_target_allowed(target: str, prefixes: list[str]) -> bool:
    return any(target.startswith(p) for p in prefixes)


def _filter_path(pattern: str, path: str) -> bool:
    if pattern.endswith("*"):
        return path.startswith(pattern[:-1])
    return pattern == path


class ReplayEngine:
    def __init__(self, *, database: Database, payload_storage: PayloadStorage, project_id: str) -> None:
        self.database = database
        self.payload_storage = payload_storage
        self.project_id = project_id

    async def replay_session(self, session_id: str, options: ReplayOptions) -> str:
        await self.database.initialize()
        recordings = await self._load_session_recordings(session_id, options)
        return await self._run_replay(session_id=session_id, recording_id=None, recordings=recordings, options=options)

    async def replay_recording(self, recording_id: str, options: ReplayOptions) -> str:
        await self.database.initialize()
        async with self.database.session() as session:
            row = await session.get(Recording, recording_id)
            if row is None:
                raise ValueError(f"Recording not found: {recording_id}")
            # ownership check
            sess = await session.get(RecordingSession, row.session_id)
            if sess is None or sess.project_id != self.project_id:
                raise ValueError(f"Recording not found: {recording_id}")
            recordings = [row]
            session_id = row.session_id
        return await self._run_replay(session_id=session_id, recording_id=recording_id, recordings=recordings, options=options)

    async def _load_session_recordings(self, session_id: str, options: ReplayOptions) -> list[Recording]:
        async with self.database.session() as session:
            sess = await session.get(RecordingSession, session_id)
            if sess is None or sess.project_id != self.project_id:
                raise ValueError(f"Session not found: {session_id}")
            from sqlalchemy import select
            rows = list((await session.scalars(
                select(Recording).where(Recording.session_id == session_id).order_by(Recording.started_at.asc(), Recording.id.asc())
            )).all())
        out = []
        for r in rows:
            if options.method_filter and r.method.upper() != options.method_filter.upper():
                continue
            if options.path_filter and not _filter_path(options.path_filter, r.path):
                continue
            if options.status_filter is not None and r.response_status != options.status_filter:
                continue
            out.append(r)
            if options.limit and len(out) >= options.limit:
                break
        return out

    async def _run_replay(
        self,
        *,
        session_id: str,
        recording_id: str | None,
        recordings: list[Recording],
        options: ReplayOptions,
    ) -> str:
        prefixes = options.allowed_target_prefixes or ["http://localhost", "http://127.0.0.1", "https://localhost", "https://127.0.0.1"]
        if not _is_target_allowed(options.target_url, prefixes):
            raise ReplaySafetyError(
                f"Target '{options.target_url}' is not allowed by safety policy. Allowed prefixes: {prefixes}"
            )

        destructive = {m.upper() for m in (options.destructive_methods or ["POST", "PUT", "PATCH", "DELETE"])}
        if not options.allow_destructive:
            bad = sorted({r.method.upper() for r in recordings if r.method.upper() in destructive})
            if bad:
                raise ReplaySafetyError(
                    f"Refusing to replay destructive methods {bad} without --allow-destructive."
                )

        async with self.database.session() as session:
            run = ReplayRun(
                project_id=self.project_id,
                source_session_id=session_id,
                name=f"replay-{session_id[:8]}",
                target_url=options.target_url,
                status="running",
                concurrency=options.concurrency,
                rate_limit=options.rate_per_second,
                total_requests=len(recordings),
                started_at=utc_now(),
            )
            session.add(run)
            await session.flush()
            run_id = run.id

        if options.dry_run:
            async with self.database.session() as session:
                run_row = await session.get(ReplayRun, run_id)
                if run_row is not None:
                    run_row.status = "dry_run"
                    run_row.ended_at = utc_now()
                    await session.flush()
            return run_id

        sem = asyncio.Semaphore(options.concurrency)
        rate_lock = asyncio.Lock()
        next_allowed = 0.0
        completed = 0
        failed = 0
        skipped = 0

        async def rate_wait():
            nonlocal next_allowed
            if not options.rate_per_second or options.rate_per_second <= 0:
                return
            interval = 1.0 / options.rate_per_second
            async with rate_lock:
                now = time.monotonic()
                if now < next_allowed:
                    await asyncio.sleep(next_allowed - now)
                    now = time.monotonic()
                next_allowed = max(next_allowed, now) + interval

        async with httpx.AsyncClient(timeout=httpx.Timeout(options.timeout_seconds), follow_redirects=False) as client:
            async def do_one(rec: Recording):
                nonlocal completed, failed, skipped
                async with sem:
                    await rate_wait()
                    result = ReplayResult(
                        replay_run_id=run_id,
                        recording_id=rec.id,
                        status="running",
                    )
                    started = time.perf_counter()
                    try:
                        body = b""
                        if rec.request_body_path:
                            try:
                                body = await self.payload_storage.read(rec.request_body_path)
                            except Exception:  # noqa: BLE001
                                body = b""
                        headers = {}
                        for k, vals in (rec.request_headers or {}).items():
                            if k.lower() in {"host", "content-length", "transfer-encoding", "connection"}:
                                continue
                            # skip redacted auth unless overridden
                            if vals == ["<redacted>"] and not (options.headers and k in {hk.lower() for hk in options.headers}):
                                continue
                            headers[k] = vals[-1] if vals else ""
                        if options.headers:
                            headers.update(options.headers)

                        url = options.target_url.rstrip("/") + rec.path
                        if rec.query_string:
                            url = url + "?" + rec.query_string
                        resp = await client.request(rec.method, url, headers=headers, content=body)
                        resp_body = resp.content
                        body_path = await self.payload_storage.save_replay_response(run_id, result.id, resp_body)
                        result.status = "completed"
                        result.response_status = resp.status_code
                        result.response_headers = {k.lower(): [v] for k, v in resp.headers.items()}
                        result.response_body_path = body_path
                        result.response_size = len(resp_body)
                        result.latency_ms = (time.perf_counter() - started) * 1000
                        result.completed_at = utc_now()
                        completed += 1
                    except Exception as exc:  # noqa: BLE001
                        result.status = "failed"
                        result.error_type = type(exc).__name__
                        result.error_message = str(exc)
                        result.latency_ms = (time.perf_counter() - started) * 1000
                        result.completed_at = utc_now()
                        failed += 1

                    async with self.database.session() as session:
                        session.add(result)
                        run_row = await session.get(ReplayRun, run_id)
                        if run_row is not None:
                            run_row.completed_requests = completed
                            run_row.failed_requests = failed
                            run_row.skipped_requests = skipped
                        await session.flush()

            # bounded task creation
            tasks = [asyncio.create_task(do_one(r)) for r in recordings]
            if tasks:
                await asyncio.gather(*tasks)

        async with self.database.session() as session:
            run_row = await session.get(ReplayRun, run_id)
            if run_row is not None:
                run_row.status = "completed" if failed == 0 else "completed_with_failures"
                run_row.completed_requests = completed
                run_row.failed_requests = failed
                run_row.skipped_requests = skipped
                run_row.ended_at = utc_now()
                await session.flush()
        return run_id
