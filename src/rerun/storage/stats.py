
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

from rerun.storage.database import Database
from rerun.storage.payload_storage import PayloadStorage


@dataclass(frozen=True, slots=True)
class StorageStats:
    database_bytes: int
    payload_bytes: int
    payload_files: int

    @property
    def total_bytes(self) -> int:
        return self.database_bytes + self.payload_bytes


def _directory_stats(
    root: Path,
    excluded_paths: set[Path],
) -> tuple[int, int]:
    total_bytes = 0
    file_count = 0

    if not root.exists():
        return total_bytes, file_count

    for path in root.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue

        try:
            resolved = path.resolve()

            if resolved in excluded_paths:
                continue

            total_bytes += path.stat().st_size
            file_count += 1
        except OSError:
            continue

    return total_bytes, file_count


def _database_files(database_path: Path) -> set[Path]:
    return {
        Path(f"{database_path}{suffix}").resolve()
        for suffix in ("", "-wal", "-shm")
    }


def _database_size(database_path: Path) -> int:
    total = 0

    for path in _database_files(database_path):
        try:
            if path.is_file() and not path.is_symlink():
                total += path.stat().st_size
        except OSError:
            continue

    return total


async def get_storage_stats(
    database: Database,
    payload_storage: PayloadStorage,
) -> StorageStats:
    excluded = _database_files(database.database_path)

    database_bytes, payload_result = await asyncio.gather(
        asyncio.to_thread(
            _database_size,
            database.database_path,
        ),
        asyncio.to_thread(
            _directory_stats,
            payload_storage.storage_root,
            excluded,
        ),
    )

    payload_bytes, payload_files = payload_result

    return StorageStats(
        database_bytes=database_bytes,
        payload_bytes=payload_bytes,
        payload_files=payload_files,
    )
