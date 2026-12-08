"""Files of one's own collection kept between runs: sticker sets and saved GIFs.

Pictures in messages are never written to disk; these are only what one chose to keep.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

log = logging.getLogger(__name__)
MOST = 300_000_000  # bytes; the least recently used go first
_NAME = re.compile(r"[a-z]+(-[0-9]+){1,3}")


class FileCache:
    def __init__(self, folder: Path, most: int = MOST) -> None:
        self._folder = folder
        self._most = most

    def _path(self, name: str) -> Path:
        if not _NAME.fullmatch(name):
            raise ValueError(f"not a cache name: {name!r}")
        return self._folder / name

    def get(self, name: str) -> bytes | None:
        path = self._path(name)
        try:
            data = path.read_bytes()
            os.utime(path)  # recently used: pruned last
        except OSError:
            return None
        return data or None

    def put(self, name: str, data: bytes) -> None:
        path = self._path(name)
        part = path.with_name(path.name + ".part")
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            part.write_bytes(data)
            part.replace(path)
        except OSError as error:
            log.info("not cached: %s", type(error).__name__)
            part.unlink(missing_ok=True)

    def prune(self) -> None:
        """Down to three quarters of the limit once over it."""
        try:
            files = [(p.stat(), p) for p in self._folder.iterdir() if p.is_file()]
        except OSError:
            return
        total = sum(s.st_size for s, _ in files)
        if total <= self._most:
            return
        for stat, path in sorted(files, key=lambda f: f[0].st_mtime):
            if total <= self._most * 3 // 4:
                break
            try:
                path.unlink()
                total -= stat.st_size
            except OSError:
                continue
