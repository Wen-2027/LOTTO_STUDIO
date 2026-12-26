"""Source records of dataset 72921 (T-82): the state without any record (D-089).

Manifest lines, hashes, addresses and times are not made up; the checks that needed them are
preserved, not run, under the pending register.
"""
from __future__ import annotations

import unittest

import test_ui_local_data as fixtures
from lotto_studio.data import provenance


class ManifestTest(fixtures.Base):
    def test_no_manifest_and_unreadable_manifest(self) -> None:
        """No manifest only; an unreadable one is not made up."""
        self.assertEqual(provenance.read_facts(self.root), ((), False))


if __name__ == "__main__":
    unittest.main()
