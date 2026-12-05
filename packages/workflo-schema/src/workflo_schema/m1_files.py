"""Bounded reads and write-once publication for local M1 handoff directories."""

import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile


def read_regular(path: Path, limit: int) -> bytes:
    metadata = path.lstat()
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > limit:
        raise ValueError("publication is not a bounded regular file")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (metadata.st_dev, metadata.st_ino):
            raise ValueError("publication changed during open")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("publication exceeds its byte limit")
    return data


def publish_once(path: Path, data: bytes) -> None:
    """Publish fully written bytes without replacing any existing file."""
    with NamedTemporaryFile(dir=path.parent, prefix=".m1-", delete=False) as stream:
        pending = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            try:
                os.link(pending, path)
            except FileExistsError:
                if read_regular(path, len(data)) != data:
                    raise ValueError("publication already contains different bytes") from None
        finally:
            stream.close()
            pending.unlink(missing_ok=True)
