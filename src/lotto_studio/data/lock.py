"""One writer at a time on a data directory.

The lock is held by the operating system (``flock``; ``msvcrt.locking`` on
Windows): it goes away when the process exits, is killed or the machine restarts,
so a leftover ``.lock`` file never blocks anybody and is never deleted. A live but
stuck holder is not broken into; waiting times out. Reliable on a local volume
only, not on a network share (SMB/NFS).
"""
from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from .store import now_utc

LOCK_NAME = ".lock"
DEFAULT_TIMEOUT = 600.0

if os.name == "nt":  # not covered by CI: Linux only
    import msvcrt

    # Windows locks are mandatory: lock one byte far away so the holder info stays readable.
    _OFFSET = 1 << 30

    def _try_lock(handle: int) -> bool:
        os.lseek(handle, _OFFSET, os.SEEK_SET)
        try:
            msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _unlock(handle: int) -> None:
        os.lseek(handle, _OFFSET, os.SEEK_SET)
        msvcrt.locking(handle, msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _try_lock(handle: int) -> bool:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def _unlock(handle: int) -> None:
        fcntl.flock(handle, fcntl.LOCK_UN)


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
    locked = False
    try:
        deadline = clock() + timeout
        while not (locked := _try_lock(handle)):
            if clock() >= deadline:
                os.lseek(handle, 0, os.SEEK_SET)
                holder = os.read(handle, 200).decode("utf-8", "replace").strip()
                raise LockTimeout(
                    f"data directory locked for over {timeout:g}s; holder: {holder or '?'}")
            sleep(poll)
        # Informational only: shown to whoever times out.
        os.lseek(handle, 0, os.SEEK_SET)
        os.ftruncate(handle, 0)
        os.write(handle, json.dumps({"pid": os.getpid(), "since": now_utc()}).encode())
        yield
    finally:
        if locked:
            _unlock(handle)
        os.close(handle)  # releases the lock
