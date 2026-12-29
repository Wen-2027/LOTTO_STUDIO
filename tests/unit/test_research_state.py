"""T-83: the research progress file (ARCHITECTURE 6.9). No draw is made up.

The histories here are empty, or hold opaque labels that are never read; the totals are what
the product itself writes. That going on
from a file equals one pass, and that a changed history refuses it, is checked
on real data by scripts/research_check.py.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.backtest import condition_ratio, research_state  # noqa: E402
from lotto_studio.ui.research_view import RATED  # noqa: E402


def saved(game: str = "L") -> bytes:
    _, kept = condition_ratio.go_on(game, (), RATED)
    return research_state.dump(game, kept)


def resealed(**changes) -> bytes:
    """The product's own file with fields changed and the checksum made to match."""
    body = {**json.loads(saved()), **changes}
    del body["checksum"]
    return json.dumps({**body, "checksum": research_state._checksum(body)}).encode()


class ProgressFileTests(unittest.TestCase):
    def rejected(self, blob: bytes, why: str, game: str = "L", ids=RATED) -> None:
        with self.assertRaisesRegex(research_state.Rejected, why):
            research_state.load(blob, game, ids, ())

    def test_what_is_written_is_read_back(self) -> None:
        for game in ("L", "P"):
            _, kept = condition_ratio.go_on(game, (), RATED)
            self.assertEqual(research_state.load(saved(game), game, RATED, ()), kept)

    def test_damage_and_other_files_are_refused(self) -> None:
        blob = saved()
        self.rejected(blob[:-1], "無法讀取")
        self.rejected(b"\xff" + blob, "無法讀取")
        self.rejected(b"[" * research_state.MAX_BYTES, "無法讀取")
        self.rejected(b" " * (research_state.MAX_BYTES + 1), "過大")
        self.rejected(b"{}", "格式")
        self.rejected(blob.replace(b'"segments": []', b'"segments": [1]'), "改動")
        self.rejected(resealed(version=research_state.VERSION + 1), "版本")

    def test_it_belongs_to_one_game_one_code_and_one_history(self) -> None:
        self.rejected(saved(), "彩種", game="P")
        with mock.patch.object(research_state.np, "__version__", "0"):
            blob = saved()
        self.rejected(blob, "程式已更新")
        self.rejected(resealed(segments=[[0, "0" * 64]]), "歷史資料")  # more than there are
        self.rejected(resealed(segments=1), "格式")

    def test_it_is_bound_to_every_segment(self) -> None:
        """Segments without a draw: their number and each one's length and hash."""
        _, kept = condition_ratio.go_on("L", ((), ()), RATED)
        blob = research_state.dump("L", kept)
        self.assertEqual(research_state.load(blob, "L", RATED, ((), ())), kept)
        self.assertEqual(research_state.load(blob, "L", RATED, ((), (), ())), kept)
        with self.assertRaisesRegex(research_state.Rejected, "歷史資料"):
            research_state.load(blob, "L", RATED, ((),))
        segments = json.loads(blob)["segments"]
        for changed in ([[0, "0" * 64], segments[1]], [segments[0], [1, segments[1][1]]]):
            body = {**json.loads(blob), "segments": changed}
            del body["checksum"]
            sealed = json.dumps({**body, "checksum": research_state._checksum(body)}).encode()
            with self.assertRaisesRegex(research_state.Rejected, "歷史資料"):
                research_state.load(sealed, "L", RATED, ((), ()))

    def test_only_the_last_covered_segment_may_have_grown(self) -> None:
        """T-223: the file covers two segments of no period; an opaque label stands for one
        period more, in either. Covering none of it, the file never reads the label."""
        _, kept = condition_ratio.go_on("L", ((), ()), RATED)
        blob = research_state.dump("L", kept)
        self.assertEqual(research_state.load(blob, "L", RATED, ((), ("甲",))), kept)
        with self.assertRaisesRegex(research_state.Rejected, "歷史資料"):
            research_state.load(blob, "L", RATED, (("甲",), ()))

    def test_a_file_of_an_older_version_is_said_to_be_one(self) -> None:
        """T-224: the field names of version 1 and nothing in them."""
        fields = ("game", "code", "periods", "history", "totals", "checksum")
        old = {"kind": research_state.KIND, "version": 1, **dict.fromkeys(fields)}
        self.rejected(json.dumps(old).encode(), "舊版本產生的研究進度檔，需重新計算")
        for other in ({**old, "kind": None}, {**old, "version": True}, {**old, "version": 0},
                      [old], None):
            self.rejected(json.dumps(other).encode(), "格式")

    def test_totals_that_cannot_be_are_refused(self) -> None:
        totals = json.loads(saved())["totals"]
        self.rejected(saved(), "格式", ids=RATED[:1])
        for field, value in (("hits", 1), ("triggers", -1), ("peak", -1.0), ("base", True),
                             ("totals", [])):
            changed = {**totals, "S02": {**totals["S02"], field: value}}
            self.rejected(resealed(totals=changed), "格式")


if __name__ == "__main__":
    unittest.main()
