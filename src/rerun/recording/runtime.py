from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import uuid4

from starlette.requests import Request

from rerun.storage.database import Database
from rerun.storage.models import Recording, RecordingSession
from rerun.storage.payload_storage import PayloadStorage

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _headers_to_dict(headers: list[tuple[bytes, bytes]]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for k, v in headers:
        key = k.decode("latin-1").lower()
        out.setdefault(key, []).append(v.decode("latin-1"))
    return out


def _redact_headers(
    headers: dict[str, list[str]], redact: set[str]
) -> dict[str, list[str]]:
    redacted: dict[str, list[str]] = {}
    for k, values in headers.items():
        if k.lower() in redact:
            redacted[k] = ["<redacted>"] * len(values)
        else:
            redacted[k] = values
    return redacted


def _match_path(pattern: str, path: str) -> bool:
    # simple glob: '*' matches any suffix/prefix segment
    if pattern == path:
        return True
    if pattern.endswith("*"):
        return path.startswith(pattern[:-1])
    if pattern.startswith("*"):
        return path.endswith(pattern[1:])
    return False


@dataclass
class RecordingStats:
    received: int = 0
    persisted: int = 0
    dropped: int = 0
    failed: int = 0
    bytes_total: int = 0


@dataclass
class RecordingFilter:
    include_paths: list[str] = field(default_factory=list)
    exclude_paths: list[str] = field(default_factory=list)
    include_methods: list[str] = field(default_factory=list)
    exclude_methods: list[str] = field(default_factory=list)
    exclude_status_codes: list[int] = field(default_factory=list)
    include_content_types: list[str] = field(default_factory=list)
    max_body_size_bytes: int = 10 * 1024 * 1024
    sample_percent: float = 100.0

    def allows_request(self, method: str, path: str) -> bool:
        m = method.upper()
        if self.include_methods and m not in {x.upper() for x in self.include_methods}:
            return False
        if m in {x.upper() for x in self.exclude_methods}:
            return False
        if self.include_paths and not any(_match_path(p, path) for p in self.include_paths):
            return False
        return not any(_match_path(p, path) for p in self.exclude_paths)

    def allows_response(self, status: int | None, content_type: str | None) -> bool:
        if status is not None and status in self.exclude_status_codes:
            return False
        if self.include_content_types:
            ct = (content_type or "").lower()
            if not any(token.lower() in ct for token in self.include_content_types):
                return False
        return True

    def sample_allows(self, key: str) -> bool:
        pct = max(0.0, min(100.0, float(self.sample_percent)))
        if pct >= 100.0:
            return True
        if pct <= 0.0:
            return False
        # deterministic by key
        bucket = sum(ord(c) for c in key) % 100
        return bucket < int(pct)


@dataclass
class CaptureItem:
    session_id: str
    recording_id: str
    method: str
    path: str
    query_string: str | None
    request_headers: dict[str, list[str]]
    request_body: bytes
    response_status: int | None
    response_headers: dict[str, list[str]] | None
    response_body: bytes
    content_type: str | None
    started_at: datetime
    completed_at: datetime | None
    latency_ms: float | None
    outcome: str
    error_message: str | None = None


class RecordingRuntime:
    """In-process recording pipeline owned by the proxy app."""

    def __init__(
        self,
        *,
        database: Database,
        payload_storage: PayloadStorage,
        project_id: str,
        session_id: str,
        filters: RecordingFilter,
        redact_headers: set[str],
        fail_open: bool = True,
        max_queue_size: int = 1000,
    ) -> None:
        self.database = database
        self.payload_storage = payload_storage
        self.project_id = project_id
        self.session_id = session_id
        self.filters = filters
        self.redact_headers = {h.lower() for h in redact_headers}
        self.fail_open = fail_open
        self.queue: asyncio.Queue[CaptureItem | None] = asyncio.Queue(maxsize=max_queue_size)
        self.stats = RecordingStats()
        self._worker: asyncio.Task[None] | None = None
        self._stopping = False

    async def start(self) -> None:
        await self.database.initialize()
        self._worker = asyncio.create_task(self._run(), name=f"rerun-record-{self.session_id}")

    async def stop(self) -> None:
        self._stopping = True
        if self._worker is None:
            return
        # sentinel to drain
        await self.queue.put(None)
        await self._worker
        self._worker = None
        await self.database.close()

    def should_record_request(self, method: str, path: str, request_key: str) -> bool:
        if self._stopping:
            return False
        if not self.filters.allows_request(method, path):
            return False
        return self.filters.sample_allows(request_key)

    async def enqueue(self, item: CaptureItem) -> bool:
        self.stats.received += 1
        try:
            self.queue.put_nowait(item)
            return True
        except asyncio.QueueFull:
            self.stats.dropped += 1
            msg = f"Recording queue full; dropping recording {item.method} {item.path}"
            if self.fail_open:
                logger.warning(msg)
                return False
            raise RuntimeError(msg)

    async def _run(self) -> None:
        while True:
            item = await self.queue.get()
            if item is None:
                self.queue.task_done()
                break
            try:
                await self._persist(item)
                self.stats.persisted += 1
            except Exception:
                self.stats.failed += 1
                logger.exception("Failed to persist recording %s", item.recording_id)
            finally:
                self.queue.task_done()

    async def _persist(self, item: CaptureItem) -> None:
        req_path: str | None = None
        resp_path: str | None = None
        if item.request_body and len(item.request_body) <= self.filters.max_body_size_bytes:
            req_path = await self.payload_storage.save_recording_body(
                item.session_id, item.recording_id, "request", item.request_body
            )
        if item.response_body and len(item.response_body) <= self.filters.max_body_size_bytes:
            resp_path = await self.payload_storage.save_recording_body(
                item.session_id, item.recording_id, "response", item.response_body
            )

        # Apply response filters before persisting as completed recording.
        if not self.filters.allows_response(item.response_status, item.content_type):
            # still count as dropped-by-filter at capture stage? easiest: skip persistence
            self.stats.dropped += 1
            self.stats.persisted -= 1  # caller increments; compensate
            return

        request_size = len(item.request_body)
        response_size = len(item.response_body)
        self.stats.bytes_total += request_size + response_size

        async with self.database.session() as session:
            rec = Recording(
                id=item.recording_id,
                session_id=item.session_id,
                method=item.method.upper(),
                path=item.path,
                query_string=item.query_string,
                request_headers=_redact_headers(item.request_headers, self.redact_headers),
                request_body_path=req_path,
                request_size=request_size,
                response_status=item.response_status,
                response_headers=_redact_headers(item.response_headers or {}, self.redact_headers),
                response_body_path=resp_path,
                response_size=response_size,
                content_type=item.content_type,
                started_at=item.started_at,
                completed_at=item.completed_at,
                latency_ms=item.latency_ms,
                outcome=item.outcome,
            )
            session.add(rec)

            db_session = await session.get(RecordingSession, item.session_id)
            if db_session is not None:
                db_session.total_requests = (db_session.total_requests or 0) + 1
                db_session.persisted_requests = (db_session.persisted_requests or 0) + 1
                db_session.total_bytes = (db_session.total_bytes or 0) + request_size + response_size
                if item.completed_at is not None:
                    db_session.ended_at = item.completed_at
            await session.flush()


def make_recording_id() -> str:
    return str(uuid4())


def get_or_create_runtime(request: Request) -> RecordingRuntime | None:
    return getattr(request.app.state, "recording_runtime", None)
