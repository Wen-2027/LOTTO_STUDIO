"""T-93: the exclusion totals go on across sessions (ARCHITECTURE 6.9). No draw is made up.

The accumulator is fed every possible number of hits for exact excluded counts; the file
is the one the product writes for an empty history. That going on over a real history
equals one pass, and that a changed history refuses the file, is only checked by
scripts/research_check.py on the Owner's computer.
"""
from __future__ import annotations

import itertools
import json
import math
import sys
import unittest
from fractions import Fraction
from math import comb
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402

from lotto_studio.backtest import (condition_ratio, exclusion, exclusion_state,  # noqa: E402
                                   research_state)

N = {"L": 49, "P": 38}
# numbers excluded by: nothing triggered, X09, X05 (h=3), X03, X07(5) on average
COUNTS = (0, 1, 3, 6, 25)


class TallyTests(unittest.TestCase):
    def test_two_blocks_equal_one_pass_over_every_outcome(self) -> None:
        """Every sequence of hits these counts allow, cut at every place, saved in between.
        Equal to the last bit, and to the sums and maxima taken in one piece."""
        k = np.array(COUNTS)
        for game, n in N.items():
            tables = [exclusion.log_ratios(game, theta) for theta in exclusion.THETAS]
            retire = exclusion.THETAS.index(exclusion.RETIRE_THETA)
            for hits in itertools.product(*(range(min(x, 6) + 1) for x in COUNTS)):
                h = np.array(hits)
                whole = exclusion.Tally().add(game, h, k).kept()
                paths = np.stack([np.cumsum(table[k, h]) for table in tables])
                mean = np.logaddexp.reduce(paths, axis=0) - math.log(len(tables))
                self.assertEqual(whole["logs"], paths[:, -1].tolist())
                self.assertEqual(whole["peak"], max(0.0, float(mean.max())))
                self.assertEqual(whole["worst"], max(0.0, float((-paths[retire]).max())))
                for cut in range(len(COUNTS) + 1):
                    first = exclusion.Tally().add(game, h[:cut], k[:cut]).kept()
                    second = exclusion.Tally(json.loads(json.dumps(first)))
                    self.assertEqual(second.add(game, h[cut:], k[cut:]).kept(), whole,
                                     (game, hits, cut))

    def test_the_counts_are_exact(self) -> None:
        k = np.array(COUNTS)
        h = np.minimum(k, 1)
        for game, n in N.items():
            tally = exclusion.Tally().add(game, h, k)
            found = tally.finding(game)
            used = [x for x in COUNTS if x]
            self.assertEqual(tally.base, sum(comb(n - x, 6) for x in used))
            self.assertEqual(found.retention_base, float(
                sum(Fraction(comb(n - x, 6), comb(n, 6)) for x in used) / len(used)))
            self.assertEqual((found.triggers, found.retention), (len(used), 0.0))
            self.assertEqual(found.success, 1 - len(used) / sum(used))


def empty(game: str = "L") -> bytes:
    return exclusion_state.dump(exclusion_state.go_on(game, ()))


def resealed(**changes) -> bytes:
    """The product's own file with fields changed and the checksum made to match."""
    body = {**json.loads(empty()), **changes}
    del body["checksum"]
    return json.dumps({**body, "checksum": research_state._checksum(body)}).encode()


class StateFileTests(unittest.TestCase):
    def rejected(self, blob: bytes, why: str, game: str = "L") -> None:
        with self.assertRaisesRegex(exclusion_state.Rejected, why):
            exclusion_state.load(blob, game, ())

    def test_an_empty_history_is_written_read_back_and_gone_on_with(self) -> None:
        for game in N:
            state = exclusion_state.go_on(game, ())
            self.assertEqual((state.periods, len(state.totals)),
                             (0, len(exclusion.registered(game))))
            loaded = exclusion_state.load(exclusion_state.dump(state), game, [()])
            self.assertEqual(loaded, state)
            self.assertEqual(list(loaded.totals), list(state.totals))
            self.assertEqual(exclusion_state.go_on(game, (), loaded), state)
            found = exclusion_state.findings(loaded).values()
            self.assertEqual({(f.triggers, f.rating) for f in found}, {(0, exclusion.TOO_FEW)})

    def test_damage_and_other_files_are_refused(self) -> None:
        blob = empty()
        self.rejected(blob[:-1], "無法讀取")
        self.rejected(b"\xff" + blob, "無法讀取")
        self.rejected(b" " * (exclusion_state.MAX_BYTES + 1), "過大")
        self.rejected(b"{}", "格式")
        self.rejected(blob.replace(b'"base": 0', b'"base": 1', 1), "改動")
        self.rejected(resealed(version=exclusion_state.VERSION + 1), "版本")
        _, kept = condition_ratio.go_on("L", (), ("S02",))
        self.rejected(research_state.dump("L", kept), "格式")

    def test_it_belongs_to_one_game_code_and_set_of_rules(self) -> None:
        self.rejected(empty(), "彩種", game="P")
        with mock.patch.object(exclusion_state.np, "__version__", "0"):
            blob = empty()
        self.rejected(blob, "程式已更新")
        rules = json.loads(empty())["rules"]
        self.rejected(resealed(rules=rules[::-1]), "規則")
        self.rejected(resealed(rules=rules[:-1]), "規則")
        self.rejected(resealed(thetas=list(exclusion.THETAS[:-1])), "規則")
        with self.assertRaisesRegex(exclusion_state.Rejected, "彩種"):
            exclusion_state.go_on("P", (), exclusion_state.go_on("L", ()))

    def test_more_periods_than_the_history_has_are_refused(self) -> None:
        self.rejected(resealed(segments=[[1, "0" * 64]]), "比存檔涵蓋的少")

    def test_totals_that_cannot_be_are_refused(self) -> None:
        totals = json.loads(empty())["totals"]
        name = next(iter(totals))
        for field, value in (("triggers", 1), ("drawn", 1), ("retained", 1), ("excluded", -1),
                             ("base", 0.0), ("peak", -1.0), ("logs", [0.0])):
            changed = {**totals, name: {**totals[name], field: value}}
            self.rejected(resealed(totals=changed), "格式")
        self.rejected(resealed(totals={k: v for k, v in totals.items() if k != name}), "格式")


if __name__ == "__main__":
    unittest.main()
