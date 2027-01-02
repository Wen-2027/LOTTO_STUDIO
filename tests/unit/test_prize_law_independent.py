"""T-236：獎級張數分布的獨立推導，對照 backtest/baseline.py（不含任何開獎資料，D-089）。

推導只用組合計數與 domain.prizes 的獎級定義（hits、extra），不用 baseline 的逐注遞推、
ranks() 查表或浮點摺積。m 注第一區互不重疊（H4），開出 6 號在各注的顆數 x_j、不在任何注
的顆數 r = 6 - sum(x_j)，方法數 prod C(6, x_j) * C(n - 6m, r)。大樂透特別號是未開出的
n - 6 號之一，落在第 j 注有 6 - x_j 種，不在任何注有 n - 6 - sum(6 - x_j) 種；威力彩第二
區各注相異（H6），8 個值中第 j 注中有 1 種，都不中有 8 - m 種。K = 中該獎級的注數。

過去期決定號碼、本期開獎均勻且獨立於過去時，上式與選出哪幾注無關（號碼可改名），所以各期
K 獨立同分布，T 期合計 V 的機率母函數為 (a_0 + a_1 z + ... + a_d z^d)^T / D^T。係數 b_k
由 B' A = T A' B 逐項比較得 k a_0 b_k = sum_{i=1..d} ((T + 1) i - k) a_i b_{k-i}，全部
是整數運算，只在最後相除一次。

下面的觀測值是擁有者全歷史回測的彙總（Issue #1 留言 8186590405；三段普獎／陸獎見
8239558413），不是逐期資料。「第一區中 3」分段數＝同段普獎＋陸獎，是事後分解，不取代
原先固定的檢定。
"""
from __future__ import annotations

import sys
import unittest
from collections import Counter
from itertools import product
from math import comb, prod
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lotto_studio.backtest.baseline import (binomial_two_sided, grouped_baseline,  # noqa: E402
                                           period_pmf)
from lotto_studio.domain.prizes import TABLES  # noqa: E402

M = 5  # tickets per period of the run
N = {"L": 49, "P": 38}
PERIODS = {"L": 2191, "P": 1968}
L_TABLES = [t for t in TABLES if t.game == "L"]


def outcomes(game: str, m: int):
    """(x, y, ways) over every way a draw can meet m disjoint tickets, and their total."""
    n = N[game]
    rows = []
    for x in product(range(7), repeat=m):
        if sum(x) > 6:
            continue
        first = prod(comb(6, v) for v in x) * comb(n - 6 * m, 6 - sum(x))
        if game == "L":
            holders = [6 - v for v in x] + [n - 6 - sum(6 - v for v in x)]
        else:
            holders = [1] * m + [8 - m]
        for who, ways in enumerate(holders):  # who == m: on no ticket
            rows.append((x, tuple(int(j == who) for j in range(m)), first * ways))
    return rows, comb(n, 6) * (n - 6 if game == "L" else 8)


def tier_law(game: str, tier, m: int) -> list[int]:
    """Numerators of P(K = 0..m) over the total of `outcomes`."""
    rows, total = outcomes(game, m)
    law = [0] * (m + 1)
    for x, y, ways in rows:
        law[sum(a == tier.hits and (tier.extra is None or b == tier.extra)
                for a, b in zip(x, y))] += ways
    assert sum(law) == total
    return law


def two_sided(a: list[int], periods: int, observed: int) -> float:
    """Doubled smaller tail of the sum of `periods` i.i.d. variables with law a / sum(a)."""
    b = [a[0] ** periods]
    for k in range(1, observed + 1):
        quotient, rest = divmod(sum(((periods + 1) * i - k) * a[i] * b[k - i]
                                    for i in range(1, min(k, len(a) - 1) + 1)), k * a[0])
        assert rest == 0
        b.append(quotient)
    total, lower = sum(a) ** periods, sum(b)
    return min(1.0, 2 * min(lower / total, (total - lower + b[observed]) / total))


def periods_for(expected: float, chance: float) -> list[int]:
    return [t for t in range(1, PERIODS["L"] + 1) if round(M * t * chance, 2) == expected]


# (table's first period, observed 普獎, expected as printed, p as printed)
FLAGGED = (("103000081", 54, 84.72, 0.0003), ("113000001", 48, 28.32, 0.0005))


class TierLawTest(unittest.TestCase):
    def test_every_tier_of_both_games_agrees_with_the_baseline(self) -> None:
        for table in TABLES:
            for rank, tier in enumerate(table.tiers, 1):
                with self.subTest(game=table.game, first=table.first_period, tier=tier.name):
                    law = tier_law(table.game, tier, M)
                    values = (table.ranks() == rank).astype(int)
                    np.testing.assert_allclose(
                        period_pmf(table.game, M, values),
                        [v / sum(law) for v in law], rtol=1e-12, atol=0)

    def test_the_last_tier_is_one_definition_per_game(self) -> None:
        for table in TABLES:
            last = table.tiers[-1]
            self.assertEqual((last.name, last.hits, last.extra),
                             ("普獎", 3, False) if table.game == "L" else ("普獎", 1, True))

    def test_closed_form_of_the_l_last_tier(self) -> None:
        """K is 0, 1 or 2: two tickets need all six drawn numbers, three each."""
        total = comb(49, 6) * 43
        both = comb(M, 2) * comb(6, 3) ** 2 * (43 - 6)
        one = comb(6, 3) * comb(43, 3) * 40  # one given ticket
        self.assertEqual(tier_law("L", L_TABLES[0].tiers[-1], M)[:3],
                         [total - M * one + both, M * one - 2 * both, both])
        self.assertEqual((total, one, both), (601304088, 9872800, 148000))


class OwnerAggregatesTest(unittest.TestCase):
    def test_the_two_flagged_p_values(self) -> None:
        law = tier_law("L", L_TABLES[0].tiers[-1], M)
        chance = comb(6, 3) * comb(42, 3) / comb(49, 6)
        tables = {t.first_period: t for t in L_TABLES}
        judged = {}
        for first, observed, expected, printed in FLAGGED:
            found = periods_for(expected, chance)
            self.assertEqual(len(found), 1, found)
            judged[first] = found[0]
            p = two_sided(law, found[0], observed)
            self.assertEqual(round(p, 4), printed)
            theirs = grouped_baseline("L", Counter({(M, tables[first], True): found[0]}),
                                      [(first, "普獎")]).tiers[first, "普獎"]
            self.assertAlmostEqual(theirs.p_value(observed) / p, 1.0, places=9)
            # the script's level: 0.05 / (25 tests of this game x 2 games)
            self.assertLess(p, 0.05 / (25 * 2))
        self.assertEqual(judged, {"103000081": 1032, "113000001": 345})
        self.assertEqual(PERIODS["L"] - sum(judged.values()), 814)  # the earliest table
        self.assertEqual([2 + sum(len(t.tiers) for t in TABLES if t.game == g)
                          for g in ("L", "P")], [25, 31])

    def test_the_four_totals(self) -> None:
        # (game, one period's law as counts, the baseline's law, observed, p as printed)
        def hits(n: int) -> list[int]:
            return [comb(6 * M, s) * comb(n - 6 * M, 6 - s) for s in range(7)]

        for game, law, total, observed, printed in (
                ("L", hits(49), "total_hits", 8009, 0.4598),
                ("L", [49 - 6 * M, 6 * M], "extra_hits", 1351, 0.6918),
                ("P", hits(38), "total_hits", 9367, 0.2811),
                ("P", [8 - M, M], "extra_hits", 1245, 0.5003)):
            with self.subTest(game=game, total=total):
                p = two_sided(law, PERIODS[game], observed)
                self.assertEqual(round(p, 4), printed)
                table = [t for t in TABLES if t.game == game][-1]
                theirs = grouped_baseline(
                    game, Counter({(M, table, True): PERIODS[game]}), [])
                self.assertAlmostEqual(getattr(theirs, total).p_value(observed) / p, 1.0,
                                       places=9)


# (judged periods, 普獎, 陸獎) of the three L tables, oldest first (comment 8239558413)
BY_TABLE = ((814, 75, 6), (1032, 54, 10), (345, 48, 2))


class FirstZoneThreeTest(unittest.TestCase):
    """中 3 counts first-zone matches only: no special number, prize table or rank enters."""

    def test_the_flagged_directions_do_not_need_the_special_number(self) -> None:
        rows, total = outcomes("L", M)
        law = [0] * 3  # at most two of the disjoint tickets can hold three of the six
        for x, _, ways in rows:
            law[sum(a == 3 for a in x)] += ways
        self.assertEqual(sum(law), total)
        chance = comb(6, 3) * comb(43, 3) / comb(49, 6)
        judged = [t for t, _, _ in BY_TABLE] + [PERIODS["L"]]
        seen = [a + b for _, a, b in BY_TABLE]
        seen.append(sum(seen))
        self.assertEqual((sum(judged[:3]), seen), (PERIODS["L"], [81, 64, 50, 195]))
        self.assertEqual([round(M * t * chance, 2) for t in judged],
                         [71.84, 91.08, 30.45, 193.36])
        self.assertEqual([round(two_sided(law, t, k), 4) for t, k in zip(judged, seen)],
                         [0.2869, 0.0024, 0.0008, 0.9236])

    def test_ignoring_the_dependence_between_tickets_changes_no_verdict(self) -> None:
        """Independent tickets would give Bin(5T, p); the joint law has a smaller variance."""
        chance = comb(6, 3) * comb(42, 3) / comb(49, 6)
        law = tier_law("L", L_TABLES[0].tiers[-1], M)
        for periods, observed, independent in ((1032, 54, 0.00044), (345, 48, 0.00059)):
            wide = binomial_two_sided(observed, M * periods, chance)
            self.assertEqual(round(wide, 5), independent)
            self.assertLess(two_sided(law, periods, observed), wide)
            self.assertLess(wide, 0.05 / (25 * 2))


if __name__ == "__main__":
    unittest.main()
