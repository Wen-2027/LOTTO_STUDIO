"""T-156: exact chance that at least one ticket of a set wins a prize.

Checked two ways that do not share the method: closed forms, and counting every possible
outcome of one draw (the whole outcome space, not a sample). The tickets are parameters
chosen here or engine candidates; nothing here stands for a draw.
"""
from __future__ import annotations

import os
import sys
import unittest
from itertools import combinations
from math import comb
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.backtest import union_prize as counting  # noqa: E402
from lotto_studio.backtest.union_prize import current_table, union_prize  # noqa: E402
from lotto_studio.domain.prizes import NO_PRIZE  # noqa: E402
from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.engine.combos import iter_blocks  # noqa: E402
from lotto_studio.engine.filters import mask_of  # noqa: E402

FIRST, SECOND = list(range(1, 7)), list(range(7, 13))
# SPEC 4.2: combinations of each tier out of all outcomes
TIERS = {"L": (432_824, 13_983_816), "P": (2_602_320, 22_085_448)}


def pairs(game: str, *mains, seconds=()) -> list:
    if game == "L":
        return [(main, None) for main in mains]
    return list(zip(mains, seconds or [1] * len(mains)))


def every_outcome(game: str, tickets: list) -> int:
    """Winning outcomes, by going through all draws with the current table's own lookup."""
    won = current_table(game).ranks() != NO_PRIZE
    n = 49 if game == "L" else 38
    masks = [(mask_of(np.array(sorted(main))), second) for main, second in tickets]
    total = 0
    for _, draws in iter_blocks(n, numbers=False):
        hits = [(np.bitwise_count(draws & mask), mask, second) for mask, second in masks]
        if game == "L":  # the special number is one of the 43 not drawn
            wins = np.zeros(len(draws), dtype=bool)
            special = np.zeros(len(draws), dtype=np.uint64)
            for count, mask, _ in hits:
                wins |= won[count, 0]
                special |= np.where(won[count, 1], mask, np.uint64(0))
            total += 43 * int(wins.sum()) + int(np.bitwise_count(special & ~draws)[~wins].sum())
        else:
            for z in range(1, 9):
                wins = np.zeros(len(draws), dtype=bool)
                for count, _, second in hits:
                    wins |= won[count, int(second == z)]
                total += int(wins.sum())
    return total


class UnionPrizeTests(unittest.TestCase):
    def assert_share(self, game: str, tickets: list, wins: int, outcomes: int) -> None:
        got = union_prize(game, tickets)
        self.assertEqual(got.wins * outcomes, wins * got.outcomes, (game, tickets))

    def test_no_ticket_wins_nothing(self) -> None:
        for game in "LP":
            self.assertEqual(union_prize(game, []).wins, 0)
            self.assertGreater(union_prize(game, []).outcomes, 0)

    def test_one_ticket_is_the_sum_of_the_tiers(self) -> None:
        for game, (wins, outcomes) in TIERS.items():
            for main in (FIRST, [3, 11, 19, 27, 31, 38]):
                self.assert_share(game, pairs(game, main), wins, outcomes)

    def test_identical_tickets_count_once(self) -> None:
        for game, (wins, outcomes) in TIERS.items():
            self.assert_share(game, pairs(game, FIRST, FIRST, FIRST), wins, outcomes)

    def test_two_disjoint_tickets_of_the_49_game(self) -> None:
        # seven drawn numbers (special included); both win only with 3+3 or 3+4 of them
        total = comb(49, 7)
        one = sum(comb(6, h) * comb(43, 7 - h) for h in range(3, 7))
        both = comb(6, 3) ** 2 * comb(37, 1) + 2 * comb(6, 3) * comb(6, 4)
        self.assert_share("L", pairs("L", FIRST, SECOND), 2 * one - both, total)

    def test_two_tickets_of_the_38_game(self) -> None:
        total = comb(38, 6)
        at_least = [sum(comb(6, h) * comb(32, 6 - h) for h in range(k, 7)) for k in range(7)]
        # same numbers, second numbers 1 and 2: in those two zones one hit is enough
        self.assert_share("P", pairs("P", FIRST, FIRST, seconds=(1, 2)),
                          6 * at_least[3] + 2 * at_least[1], 8 * total)
        # disjoint, different second numbers
        rare = comb(6, 3) ** 2                                              # both 3
        mixed = at_least[3] - sum(comb(6, h) * comb(26, 6 - h) for h in range(3, 7))  # 1+ and 3+
        other = 6 * (2 * at_least[3] - rare)
        own = 2 * (at_least[1] + at_least[3] - mixed)
        self.assert_share("P", pairs("P", FIRST, SECOND, seconds=(1, 2)), other + own, 8 * total)
        # disjoint, same second number
        either = total - comb(26, 6)  # any of the twelve
        self.assert_share("P", pairs("P", FIRST, SECOND, seconds=(5, 5)),
                          7 * (2 * at_least[3] - rare) + either, 8 * total)

    def test_all_tickets_of_a_small_pool(self) -> None:
        # every ticket from 1..8: some ticket wins iff three drawn numbers are in the pool
        tickets = [list(t) for t in combinations(range(1, 9), 6)]
        wins = sum(comb(8, h) * comb(41, 7 - h) for h in range(3, 8))
        self.assert_share("L", pairs("L", *tickets), wins, comb(49, 7))

    def test_overlapping_sets_match_every_outcome(self) -> None:
        sets = ([1, 2, 3, 4, 5, 6], [4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 5, 7], [30, 31, 32, 33, 34, 35],
                [1, 8, 15, 22, 29, 36])
        for game, seconds in (("L", ()), ("P", (1, 2, 1, 8, 2))):
            tickets = pairs(game, *sets, seconds=seconds)
            self.assertEqual(union_prize(game, tickets).wins, every_outcome(game, tickets), game)

    def test_the_largest_sets_of_the_screen_match_every_outcome(self) -> None:
        for request in ({"game": "L", "m": 8}, {"game": "L", "m": 50, "h4_disjoint": False},
                        {"game": "P", "m": 6}, {"game": "P", "m": 50, "h4_disjoint": False,
                                                "h6_second_disjoint": False}):
            response = generate({**request, "seed": 1})
            tickets = [(t.main, t.second) for t in response.tickets]
            self.assertEqual(len(tickets), request["m"])
            got = union_prize(request["game"], tickets)
            self.assertEqual(got.wins, every_outcome(request["game"], tickets), request)
            single = union_prize(request["game"], tickets[:1]).wins
            self.assertTrue(single < got.wins <= single * len(tickets))

    def test_bad_input_is_refused(self) -> None:
        many = [(list(t), None) for t in combinations(range(1, 11), 6)]  # 210 distinct
        for game, tickets in (("X", []), ("L", [(FIRST[:5], None)]), ("L", [([1] * 6, None)]),
                              ("L", [(FIRST, 1)]), ("P", [(FIRST, None)]), ("P", [(FIRST, 9)]),
                              ("P", [([1, 2, 3, 4, 5, 39], 1)]), ("L", many)):
            with self.assertRaises(ValueError):
                union_prize(game, tickets)

    def test_a_table_with_other_thresholds_is_refused(self) -> None:
        """T-195: the counting is right only for the thresholds it was written for."""
        for game, others in (("L", ((2, 1), (3, 3), (4, 3))), ("P", ((3, 2), (2, 1), (4, 1)))):
            for other in others:
                with self.subTest(game=game, other=other), \
                        mock.patch.dict(counting._THRESHOLDS, {game: other}):
                    for call in (lambda: current_table(game), lambda: union_prize(game, [])):
                        with self.assertRaisesRegex(ValueError, "does not fit"):
                            call()

    def test_the_result_page_survives_a_table_that_does_not_fit(self) -> None:
        from streamlit.testing.v1 import AppTest

        with mock.patch.dict(os.environ), \
                mock.patch.dict(counting._THRESHOLDS, {"L": (4, 3)}):
            for name in [n for n in os.environ if n.startswith("LOTTO_")]:
                del os.environ[name]
            app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=60).run()
            next(b for b in app.button if b.label == "產生號碼").click().run()
        self.assertFalse(app.exception)
        self.assertEqual([i.value for i in app.info if "整組中獎機率" in i.value],
                         ["整組中獎機率暫不提供：現行獎級規則與本頁的計算方式不符。選號結果不受影響。"])
        self.assertFalse([m for m in app.metric if "中獎" in m.label])
        self.assertIn("逐注尾數與遺漏（只供描述）", [e.label for e in app.expander])  # drawn after it

    def test_the_screen_shows_it_under_a_result(self) -> None:
        from streamlit.testing.v1 import AppTest

        with mock.patch.dict(os.environ):
            for name in [n for n in os.environ if n.startswith("LOTTO_")]:
                del os.environ[name]
            app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=60).run()
            self.assertNotIn("中獎", "".join(m.label for m in app.metric))
            next(b for b in app.button if b.label == "產生號碼").click().run()
        self.assertFalse(app.exception)
        response = app.session_state["last_result"][1]
        tickets = [(t.main, t.second) for t in response.tickets]
        shown = {m.label: m.value for m in app.metric}
        self.assertEqual(shown[f"這 {len(tickets)} 注至少一注中獎"],
                         f"{union_prize('L', tickets).share:.2%}")
        self.assertEqual(shown["單注中獎（每一注都相同）"], "3.10%")
        self.assertIn("單注中獎機率沒有改變", "".join(c.value for c in app.caption))
        self.assertIn("起始期別屬推定：113000001", "".join(c.value for c in app.caption))  # T-250


if __name__ == "__main__":
    unittest.main()
