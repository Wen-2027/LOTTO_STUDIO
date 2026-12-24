"""One writer at a time on a data directory.

``flock`` is held by the kernel: it is released when the process exits, is killed
or the machine restarts, so a leftover ``.lock`` file never blocks anybody and is
never deleted. A live but stuck holder is not broken into; waiting times out.
Reliable on a local volume only, not on a network share (SMB/NFS).
"""
from __future__ import annotations

import fcntl
import json
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from .store import now_utc

LOCK_NAME = ".lock"
DEFAULT_TIMEOUT = 600.0


class LockTimeout(RuntimeError):
    """Another process kept the data directory locked for too long."""


@contextmanager
def data_lock(
    data_dir: Path, timeout: float = DEFAULT_TIMEOUT, poll: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> Iterator[None]:
    data_dir.mkdir(parents=True, exist_ok=True)
    handle = os.open(data_dir / LOCK_NAME, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        deadline = clock() + timeout
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if clock() >= deadline:
                    holder = os.pread(handle, 200, 0).decode("utf-8", "replace").strip()
                    raise LockTimeout(
                        f"data directory locked for over {timeout:g}s; holder: {holder or '?'}"
                    ) from None
                sleep(poll)
        # Informational only: shown to whoever times out.
        os.ftruncate(handle, 0)
        os.pwrite(handle, json.dumps({"pid": os.getpid(), "since": now_utc()}).encode(), 0)
        yield
    finally:
        os.close(handle)  # releases the lock
