import asyncio
import os
import tempfile
from pathlib import Path
from uuid import uuid4

from rerun.storage.exceptions import PayloadReadError,PayloadWriteError

class PayloadStorage:
    """
    Stores and retrieves binary request/response payloads.

    All returned paths are relative to the Rerun storage root.    
    """


    def __init__(self, storage_root: Path) -> None:
        self.storage_root = storage_root.expanduser().resolve()

        self.storage_root.mkdir(
            parents=True,
            exist_ok=True,
        )

    def _resolve_path(self, relative_path: str) -> Path:
        """
        Resolve a relative payload path safely.

        Prevents path traversal outside the storage root.
        """

        candidate = (
            self.storage_root / relative_path
        ).resolve()

        try:
            candidate.relative_to(self.storage_root)
        except ValueError as exc:
            raise PayloadWriteError(
                "Payload path escapes the storage directory."
            ) from exc

        return candidate

    async def save(
        self,
        relative_path: str,
        content: bytes,
    ) -> str:
        """
        Save bytes atomically and return their relative path.

        File I/O runs in a worker thread so it does not block
        the asyncio event loop.
        """

        return await asyncio.to_thread(
            self._save_sync,
            relative_path,
            content,
        )

    def _save_sync(
        self,
        relative_path: str,
        content: bytes,
    ) -> str:
        destination = self._resolve_path(relative_path)

        temporary_path: Path | None = None

        try:
            destination.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=destination.parent,
                prefix=f".{destination.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)

                temporary_file.write(content)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())

            os.replace(
                temporary_path,
                destination,
            )

            temporary_path = None

            return destination.relative_to(
                self.storage_root
            ).as_posix()

        except OSError as exc:
            raise PayloadWriteError(
                f"Could not persist payload: {relative_path}"
            ) from exc

        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    async def read(self, relative_path: str) -> bytes:
        """Read a previously stored payload."""

        return await asyncio.to_thread(
            self._read_sync,
            relative_path,
        )

    def _read_sync(self, relative_path: str) -> bytes:
        try:
            path = self._resolve_path(relative_path)
            return path.read_bytes()

        except FileNotFoundError as exc:
            from rerun.storage.exceptions import PayloadNotFoundError

            raise PayloadNotFoundError(
                f"Payload not found: {relative_path}"
            ) from exc

        except OSError as exc:
            raise PayloadReadError(
                f"Could not read payload: {relative_path}"
            ) from exc

    async def delete(self, relative_path: str) -> None:
        """Delete a stored payload."""

        await asyncio.to_thread(
            self._delete_sync,
            relative_path,
        )

    def _delete_sync(self, relative_path: str) -> None:
        try:
            path = self._resolve_path(relative_path)
            path.unlink(missing_ok=True)

        except OSError as exc:
            raise PayloadWriteError(
                f"Could not delete payload: {relative_path}"
            ) from exc

    async def save_recording_body(
        self,
        session_id: str,
        recording_id: str,
        body_type: str,
        content: bytes,
    ) -> str:
        """Save a request or response body for a recording."""

        if body_type not in {"request", "response"}:
            raise ValueError(
                "body_type must be 'request' or 'response'."
            )

        relative_path = (
            f"recordings/{session_id}/bodies/"
            f"{recording_id}_{body_type}.bin"
        )

        return await self.save(
            relative_path,
            content,
        )

    async def save_replay_response(
        self,
        replay_run_id: str,
        result_id: str,
        content: bytes,
    ) -> str:
        """Save the response body produced by a replay."""

        relative_path = (
            f"replays/{replay_run_id}/bodies/"
            f"{result_id}_response.bin"
        )

        return await self.save(
            relative_path,
            content,
        )
