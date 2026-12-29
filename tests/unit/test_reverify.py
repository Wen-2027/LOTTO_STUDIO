"""T-157, T-171: re-verification (ARCHITECTURE 6.3-6.5.1). No draw is made up: the figures are
exact, the totals are fed counts of excluded and hit numbers (as test_exclusion_state does),
the histories are empty and the dates come from the system clock.

That a real history is cut at the registration date and that a falling item is demoted from
it is not run here: it needs a real history. The wiring is checked from the source.
"""
from __future__ import annotations

import ast
import inspect
import itertools
import math
import sys
import unittest
from datetime import date, timedelta
from fractions import Fraction
from math import comb
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.backtest import condition_ratio, exclusion, reverify  # noqa: E402
from lotto_studio.domain.conditions import CONDITION_IDS  # noqa: E402
from lotto_studio.domain.games import GAMES  # noqa: E402

TODAY = date.today().isoformat()


def everything() -> tuple[reverify.Entry, ...]:
    """One registration of every registered rule and condition, made today."""
    return tuple(reverify.Entry(game, item, TODAY) for game in GAMES
                 for item in (*exclusion.registered(game), *CONDITION_IDS))


class ThresholdTests(unittest.TestCase):
    def test_the_later_tests_share_the_second_half_of_alpha(self) -> None:
        self.assertEqual([reverify.threshold(j) for j in (1, 2, 3)], [80, 160, 320])
        spent = sum(Fraction(1, int(reverify.threshold(j))) for j in range(1, 60))
        self.assertLess(spent, Fraction(1, 40))
        self.assertEqual(spent, Fraction(1, 40) * (1 - Fraction(1, 2 ** 59)))
        with self.assertRaises(ValueError):
            reverify.threshold(0)


class RegistryTests(unittest.TestCase):
    def test_the_shipped_registry_is_well_formed_and_not_ahead_of_today(self) -> None:
        reverify.check_registry(reverify.REGISTERED)
        self.assertTrue(all(e.registered <= TODAY for e in reverify.REGISTERED))

    def test_entries_that_are_refused(self) -> None:
        good = reverify.Entry("L", "S02", TODAY)
        yesterday = (date.today() - timedelta(1)).isoformat()
        for entries in ([reverify.Entry("X", "S02", TODAY)],
                        [reverify.Entry("L", "S99", TODAY)],
                        [reverify.Entry("P", exclusion.Rule("X09"), TODAY)],
                        [reverify.Entry("L", "S02", TODAY.replace("-", ""))],
                        [good, reverify.Entry("L", "S03", yesterday)]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                reverify.check_registry(entries)

    def test_one_number_sequence_over_both_games(self) -> None:
        registry = everything()
        reverify.check_registry(registry)
        got = {game: reverify.review(game, [], registry) for game in GAMES}
        self.assertEqual([r.j for r in got["L"] + got["P"]],
                         list(range(1, len(registry) + 1)))
        self.assertEqual([r.entry for r in got["L"] + got["P"]], list(registry))
        for found in (r.finding for r in got["L"] + got["P"]):
            self.assertEqual((found.triggers, found.rating), (0, exclusion.TOO_FEW))
        self.assertFalse(any(r.demoted for r in got["L"]))
        self.assertEqual(reverify.review("L", [()], registry), got["L"])


def fair_or_tilted(game: str, k: int, odds: float) -> list[float]:
    """P(h) of Fisher's noncentral hypergeometric, counted here (odds 1 is a fair game)."""
    n = GAMES[game].n
    weights = [comb(k, h) * comb(n - k, 6 - h) * odds ** h for h in range(min(k, 6) + 1)]
    return [weight / math.fsum(weights) for weight in weights]


def mean_reciprocal(game: str, k: int, line: float, true: float) -> float:
    """E[1/L(line)] of one period when the odds ratio really is `true`."""
    table = exclusion.log_ratios(game, line)
    return math.fsum(p * math.exp(-table[k, h])
                     for h, p in enumerate(fair_or_tilted(game, k, true)))


class PremiseTests(unittest.TestCase):
    def test_the_reciprocal_is_a_supermartingale_for_any_rule_at_least_that_strong(self) -> None:
        line = exclusion.RETIRE_THETA
        for game, spec in GAMES.items():
            for k in range(spec.n + 1):
                self.assertAlmostEqual(mean_reciprocal(game, k, line, line), 1.0, places=9)
                for true in (0.65, 0.5, 0.1):
                    self.assertLessEqual(mean_reciprocal(game, k, line, true), 1 + 1e-9,
                                         (game, k, true))

    def test_the_same_for_the_weighting_with_at_least_its_weight(self) -> None:
        line = 1 + condition_ratio.S01_BETA
        for game, spec in GAMES.items():
            for k in range(spec.n - 5):
                for true in (line, 2.0, 5.0):
                    self.assertLessEqual(mean_reciprocal(game, k, line, true), 1 + 1e-9,
                                         (game, k, true))

    def test_nothing_of_it_holds_for_a_rule_without_the_effect(self) -> None:
        """Under H0 the reciprocal grows on average: the bound does not speak about it."""
        for game, spec in GAMES.items():
            for k in range(1, spec.n):
                self.assertGreater(mean_reciprocal(game, k, exclusion.RETIRE_THETA, 1.0), 1.0)

    def test_the_bound_of_ville_over_every_sequence_of_hits(self) -> None:
        """Five periods of 25 excluded numbers, all 7^5 sequences: the chance of ever being
        on the line stays within 1/20 for a rule that has the effect."""
        k, line = 25, math.log(exclusion.RETIRE_AT)
        step = -exclusion.log_ratios("L", exclusion.RETIRE_THETA)[k]
        for true in (exclusion.RETIRE_THETA, 0.5):
            chance = fair_or_tilted("L", k, true)
            crossed = []
            for hits in itertools.product(range(7), repeat=5):
                if max(itertools.accumulate(step[h] for h in hits)) >= line:
                    crossed.append(math.prod(chance[h] for h in hits))
            self.assertTrue(crossed)
            self.assertLessEqual(math.fsum(crossed), 1 / exclusion.RETIRE_AT)


def tallied(game: str, periods: int, k: int, h: int) -> exclusion.Tally:
    """The totals after `periods` periods with k numbers excluded and h of them drawn."""
    return exclusion.Tally().add(game, np.full(periods, h), np.full(periods, k))


class LineTests(unittest.TestCase):
    """T-171: on the line of 6.4 a re-verification is 已淘汰, however few its triggers."""

    def rating(self, test, game: str = "L") -> str:
        return reverify.finding_of(game, test, reverify.threshold(1)).rating

    def test_the_line_itself(self) -> None:
        line = math.log(exclusion.RETIRE_AT)
        for worst, wanted in ((line, exclusion.RETIRED),
                              (math.nextafter(line, 0), exclusion.TOO_FEW)):
            self.assertEqual(self.rating(exclusion.Tally({"worst": worst})), wanted)
            self.assertEqual(
                self.rating(condition_ratio.Running("S02", {"worst": worst})), wanted)

    def test_a_rule_is_demoted_at_the_first_period_on_the_line(self) -> None:
        for game in GAMES:
            step = -exclusion.log_ratios(game, exclusion.RETIRE_THETA)[6, 6]
            first = math.ceil(math.log(exclusion.RETIRE_AT) / step)
            self.assertTrue(1 < first < exclusion.MIN_TRIGGERS)
            below, on = tallied(game, first - 1, 6, 6), tallied(game, first, 6, 6)
            self.assertEqual(self.rating(below, game), exclusion.TOO_FEW)
            self.assertEqual(self.rating(on, game), exclusion.RETIRED)
            # the minimum still holds for a rating that is not a re-verification
            self.assertEqual(on.finding(game).rating, exclusion.TOO_FEW)

    def test_a_later_fall_does_not_undo_it(self) -> None:
        test = tallied("L", 3, 6, 6).add("L", np.zeros(20, int), np.full(20, 6))
        now = -test.logs[exclusion.THETAS.index(exclusion.RETIRE_THETA)]
        self.assertLess(now, math.log(exclusion.RETIRE_AT))
        self.assertEqual(self.rating(test), exclusion.RETIRED)

    def test_conditions_and_the_weighting_are_demoted_the_same_way(self) -> None:
        share = condition_ratio.fixed_shares("L", condition_ratio.request_for("L"))["S02"]
        fail = -condition_ratio.log_ratios([0], [share], condition_ratio.RETIRE_PHI)[0]
        no_hit = -exclusion.log_ratios("L", 1 + condition_ratio.S01_BETA)[10, 0]
        for cid, step, passed, seen in (("S02", fail, 0, share), ("S01", no_hit, 0, 10)):
            first = math.ceil(math.log(exclusion.RETIRE_AT) / step)
            self.assertTrue(1 < first < exclusion.MIN_TRIGGERS)
            for periods, wanted in ((first - 1, exclusion.TOO_FEW), (first, exclusion.RETIRED)):
                series = condition_ratio.Series(np.full(periods, passed), np.full(periods, seen))
                test = condition_ratio.Running(cid).add("L", series)
                self.assertEqual(self.rating(test), wanted, (cid, periods))

    def test_evidence_for_a_rule_still_needs_the_minimum(self) -> None:
        for periods, wanted in ((exclusion.MIN_TRIGGERS - 1, exclusion.TOO_FEW),
                                (exclusion.MIN_TRIGGERS, exclusion.SUPPORTED)):
            test = tallied("L", periods, 25, 0)
            self.assertGreaterEqual(test.peak, math.log(reverify.threshold(1)))
            self.assertEqual(self.rating(test), wanted)


class DateTests(unittest.TestCase):
    def test_only_the_days_after_the_registration_count(self) -> None:
        days = [(date.today() + timedelta(shift)).isoformat() for shift in (-1, 0, 1)]
        self.assertEqual([reverify.first_later(days, day) for day in days], [1, 2, 3])
        self.assertEqual(reverify.first_later(days[1:], days[0]), 0)
        self.assertEqual(reverify.first_later([], days[1]), 0)

    def test_the_review_uses_the_boundary_and_the_line(self) -> None:
        """Static only: running it over periods needs real draws."""
        source = ast.unparse(ast.parse(inspect.getsource(reverify._assess)))
        self.assertIn("start = first_later([draw.date for draw in part], entry.registered)",
                      source)
        self.assertIn("return finding_of(game, test, at)", source)


class StandingTests(unittest.TestCase):
    def test_only_a_fall_into_retirement_changes_the_rating(self) -> None:
        others = [exclusion.TOO_FEW, exclusion.NOT_BEYOND_CHANCE, exclusion.SUPPORTED]
        self.assertEqual(reverify.standing(exclusion.SUPPORTED, others), exclusion.SUPPORTED)
        self.assertEqual(reverify.standing(exclusion.SUPPORTED, []), exclusion.SUPPORTED)
        self.assertEqual(reverify.standing(exclusion.SUPPORTED, [*others, exclusion.RETIRED]),
                         exclusion.RETIRED)


if __name__ == "__main__":
    unittest.main()
