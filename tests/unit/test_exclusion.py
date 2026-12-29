"""T-83: the exact figures of ARCHITECTURE 6, by counting; no draw is made up.

The rules that read a history are checked on real data by scripts/research_check.py.
"""
from __future__ import annotations

import math
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.backtest import exclusion  # noqa: E402

N = {"L": 49, "P": 38}


def expected(game: str, rule: exclusion.Rule) -> float:
    """Mean number excluded under a fair game, in closed form (independent of the masks)."""
    n, p, a = N[game], 6 / N[game], rule.args
    if rule.code == "X01":
        return n * p ** a[0]
    if rule.code == "X02":
        w, least = int(a[0]), int(a[1])
        return n * sum(comb(w, i) * p ** i * (1 - p) ** (w - i) for i in range(least, w + 1))
    if rule.code == "X04":  # not drawn, and at least one neighbour drawn
        r, total = int(a[0]), 0.0
        for x in range(1, n + 1):
            near = sum(1 for y in range(x - r, x + r + 1) if y != x and 1 <= y <= n)
            total += (comb(n - 1, 6) - comb(n - 1 - near, 6)) / comb(n, 6)
        return total
    if rule.code == "X06":
        return n * (1 - p) ** exclusion.tail_gap(game, a[0])
    return n * (1 - p) ** a[0]  # X07


class ExclusionTests(unittest.TestCase):
    def test_the_registered_rules(self) -> None:
        self.assertEqual({g: len(exclusion.registered(g)) for g in N}, {"L": 27, "P": 26})

    def test_the_design_table_matches_the_closed_forms(self) -> None:
        table = {  # ARCHITECTURE 6.2, in registration order
            "L": [.73, .09, 5.58, 1.26, 4.34, 9.98, 17.78, 23.82, 2.43, .97, .44,
                  25.5, 13.3, 6.9],
            "P": [.95, .15, 7.63, 2.24, 7.53, 9.42, 16.21, 21.03, 1.72, .73, .37,
                  16.1, 6.8, 2.9]}
        for game, figures in table.items():
            rules = [r for r in exclusion.registered(game)
                     if r.code in ("X02", "X04", "X06", "X07")
                     or (r.code == "X01" and r.args[0] <= 3)]
            for rule, figure in zip(rules, figures, strict=True):
                with self.subTest(game=game, rule=rule):
                    places = 1 if rule.code == "X07" else 2
                    self.assertEqual(round(expected(game, rule), places), figure)

    def test_one_period_ratio_has_mean_one_over_the_whole_sample_space(self) -> None:
        for game, n in N.items():
            for theta in exclusion.THETAS:
                table = exclusion.log_ratios(game, theta)
                for k in range(n + 1):
                    mean = math.fsum(
                        float(Fraction(comb(k, h) * comb(n - k, 6 - h), comb(n, 6)))
                        * math.exp(table[k, h]) for h in range(min(k, 6) + 1))
                    self.assertAlmostEqual(mean, 1.0, places=9, msg=(game, theta, k))

    def test_all_false_alarms_together_stay_within_five_percent(self) -> None:
        registered = 81 * Fraction(1, 3240)  # every registered test at c = 81/0.025
        self.assertEqual(registered, Fraction(1, 40))
        self.assertEqual(exclusion.REGISTERED_AT, 3240)
        later = sum(Fraction(1, 40 * 2 ** j) for j in range(1, 60))  # combos added later
        self.assertLess(registered + later, Fraction(1, 20))

    def test_a_rule_is_retired_exactly_from_the_registered_figures(self) -> None:
        """Tally totals set at the registered lines and one step below (T-212); arithmetic
        only, no period stands behind them."""
        support, retire = math.log(3240), math.log(20)
        under_support, under_retire = (math.nextafter(x, 0.0) for x in (support, retire))
        for triggers, peak, worst, rating in (
                (100, support, retire, exclusion.RETIRED),
                (100, under_support, retire, exclusion.RETIRED),
                (100, support, under_retire, exclusion.SUPPORTED),
                (100, under_support, under_retire, exclusion.NOT_BEYOND_CHANCE),
                (99, support, retire, exclusion.TOO_FEW)):
            with self.subTest(triggers=triggers, peak=peak, worst=worst):
                tally = exclusion.Tally()
                tally.triggers = tally.excluded = triggers  # excluded: the divisor
                tally.peak, tally.worst = peak, worst
                self.assertEqual(tally.finding("L").rating, rating)

    def test_retention_baseline_of_the_design(self) -> None:
        got = [round(100 * exclusion.retention_baseline(g, 5), 2) for g in N]
        self.assertEqual(got, [50.48, 40.12])

    def test_no_history_excludes_and_rates_nothing(self) -> None:
        for game in N:
            for rule in exclusion.registered(game):
                mask = exclusion.excluded(game, rule, ())
                self.assertEqual(mask.shape, (0, N[game]))
            h, k = exclusion.outcome(mask, exclusion.appearances(game, ()))
            found = exclusion.assess(game, h, k)
            self.assertEqual((found.triggers, found.success, found.rating),
                             (0, None, exclusion.TOO_FEW))

    def test_the_real_data_check_says_so_when_there_is_no_data(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            done = subprocess.run(
                [sys.executable, "-I", "-B", str(ROOT / "scripts" / "research_check.py"),
                 "--data-dir", folder], capture_output=True, timeout=120, check=False)
        self.assertEqual(done.returncode, 3, done.stderr[-500:])


if __name__ == "__main__":
    unittest.main()
