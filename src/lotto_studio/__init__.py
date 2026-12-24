"""LOTTO_STUDIO package.

The first import tunes glibc's allocator. Streamlit runs scripts in separate threads
and the engine allocates large NumPy arrays there; glibc gives threads separate arenas
and keeps what they free, so ten concurrent sessions of a real server peaked above
1 GB, over the 690 MB floor of Community Cloud. Two measures, both needed, both silent
where they do not apply:

* `limit_malloc_arenas()` now: no further arenas are made. It cannot remove arenas that
  the server's threads made before this import, so alone it was not enough (one session
  even peaked higher);
* `release_free_memory()` after each engine request hands the free heap pages back.

Both are run-time calls: the MALLOC_* environment variables are read before the process
starts, which a host may not let us set. A module body runs once per process.
"""
import ctypes

_M_ARENA_MAX = -8   # parameter number in glibc's malloc.h
ARENA_MAX = 2


def _glibc() -> "ctypes.CDLL | None":
    """The C library if it is glibc; other libcs are left alone."""
    try:
        libc = ctypes.CDLL(None)
        libc.gnu_get_libc_version   # only glibc has it
        return libc
    except Exception:  # tuning is optional: never let it stop the app
        return None


_LIBC = _glibc()


def limit_malloc_arenas() -> bool:
    """Stop glibc from making more than ARENA_MAX arenas; False if that was not possible."""
    try:
        return _LIBC.mallopt(_M_ARENA_MAX, ARENA_MAX) == 1
    except Exception:
        return False


def release_free_memory() -> None:
    """Return the free heap pages of every arena to the operating system."""
    try:
        _LIBC.malloc_trim(0)
    except Exception:
        pass


ARENAS_LIMITED = limit_malloc_arenas()
