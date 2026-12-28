"""T-157: re-verification (ARCHITECTURE 6.3-6.5). No draw is made up: the figures are exact,
the histories are empty and the registration dates are today's.

That only later periods are counted, and that a falling one is demoted, is not run here: it
needs a real history.
"""
from __future__ import annotations

import sys
import unittest
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.backtest import exclusion, reverify  # noqa: E402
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


class StandingTests(unittest.TestCase):
    def test_only_a_fall_into_retirement_changes_the_rating(self) -> None:
        others = [exclusion.TOO_FEW, exclusion.NOT_BEYOND_CHANCE, exclusion.SUPPORTED]
        self.assertEqual(reverify.standing(exclusion.SUPPORTED, others), exclusion.SUPPORTED)
        self.assertEqual(reverify.standing(exclusion.SUPPORTED, []), exclusion.SUPPORTED)
        self.assertEqual(reverify.standing(exclusion.SUPPORTED, [*others, exclusion.RETIRED]),
                         exclusion.RETIRED)


if __name__ == "__main__":
    unittest.main()
