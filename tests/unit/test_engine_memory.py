"""Allocator tuning at import and after each request (see lotto_studio/__init__.py)."""
from __future__ import annotations

import ctypes
import platform
import unittest
from unittest import mock

from test_engine_support import only

import lotto_studio
from lotto_studio.engine import api, count_passes, generate


class AllocatorTest(unittest.TestCase):
    @unittest.skipUnless(platform.libc_ver()[0] == "glibc", "glibc only")
    def test_arenas_are_limited_on_glibc(self) -> None:
        self.assertIs(lotto_studio.ARENAS_LIMITED, True)

    def test_other_libcs_and_failed_calls_are_silent(self) -> None:
        with mock.patch.object(ctypes, "CDLL", side_effect=OSError):
            self.assertIsNone(lotto_studio._glibc())
        broken = mock.Mock()
        broken.mallopt.side_effect = broken.malloc_trim.side_effect = OSError
        for libc in (None, object(), broken):
            with self.subTest(libc=libc), mock.patch.object(lotto_studio, "_LIBC", libc):
                self.assertIs(lotto_studio.limit_malloc_arenas(), False)
                lotto_studio.release_free_memory()

    def test_each_request_releases_free_memory(self) -> None:
        payload = {"game": "P", "m": 1, "seed": 1, "conditions": only()}
        for call in (generate, count_passes):
            with self.subTest(call=call.__name__), \
                    mock.patch.object(api, "release_free_memory") as release:
                call(payload)
                release.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
