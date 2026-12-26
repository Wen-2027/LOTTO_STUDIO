"""Batch prize check against historical periods (T-54).

Every input is ABSTRACT: made-up Draw objects, and on the page the values of
test_ui_local_data. None of it is a draw record; period numbers only select a rule table.
"""
from __future__ import annotations

import random
import unittest

from streamlit.testing.v1 import AppTest

import test_ui_local_data as fixtures
from test_ui_stats_page import PageBase
from lotto_studio.domain.games import GAMES
from lotto_studio.domain.models import Draw
from lotto_studio.ui import batch_view
from lotto_studio.ui.batch_prize import EXTRA_MISSING, compare
from lotto_studio.ui.prize import BONUS_NOTE, NOT_WON, TIER_UNVERIFIED, match, tier_labels
from lotto_studio.ui.texts import NOT_ENABLED

MAIN = (1, 2, 3, 4, 5, 6)


def ticket(main: tuple[int, ...] = MAIN, second: int | None = None) -> dict:
    return {"game": "L" if second is None else "P", "main": list(main), "second": second,
            "seed": None, "rng_version": None, "history_hash": None, "previous_draw": None,
            "previous_source": None}


class CompareTest(unittest.TestCase):
    def test_agrees_with_the_single_draw_check(self) -> None:
        rng = random.Random(1)
        for game, spec in GAMES.items():
            pool = range(1, spec.n + 1)
            records = [ticket(tuple(sorted(rng.sample(pool, 6))),
                              rng.randint(1, 8) if game == "P" else None) for _ in range(40)]
            draws = []
            for year in (96, 100, 112, 114):  # every rule table and uncovered periods
                for seq in (1, 2, 3, 117, 118):  # year 112 ends at 116 (L) and 104 (P)
                    numbers = rng.sample(pool, 7)
                    extra = numbers[6] if game == "L" else rng.randint(1, 8)
                    draws.append(Draw(f"{year:03d}{seq:06d}", "2001-01-01",
                                      tuple(sorted(numbers[:6])), extra))
            result = compare(game, records, draws)
            rows = list(result.rows(result.matches(0)))
            self.assertEqual(len(rows), 40 * len(draws))
            self.assertEqual(rows[0][:2], (draws[-1], 0))  # newest period first
            for index, draw in enumerate(draws):
                hits, bonus = match(game, records, draw.main, draw.extra)
                tiers = tier_labels(game, draw.period, hits, bonus)
                self.assertEqual(result.hits[:, index].tolist(), hits)
                self.assertEqual(result.bonus[:, index].tolist(), bonus)
                start = (len(draws) - 1 - index) * 40
                self.assertEqual([r[4] for r in rows[start:start + 40]], tiers)

    def test_counts_keep_unverified_and_missing_periods_apart(self) -> None:
        draws = [Draw("112000001", "2001-01-01", MAIN, 7),
                 Draw("112000002", "2001-01-02", MAIN, None),
                 Draw("112000117", "2001-01-03", (1, 2, 3, 10, 11, 12), 4)]
        result = compare("L", [ticket()], draws)
        self.assertEqual(result.period_counts(), (1, 1, 1))
        counts = result.hit_counts()
        self.assertEqual((counts[6], counts[3]), ((0, 1, 1), (1, 0, 0)))
        self.assertEqual(sum(map(sum, counts)), 3)
        tiers = result.tier_counts()
        self.assertEqual({first for first, _, _ in tiers}, {"103000081"})
        self.assertEqual([(name, n) for _, name, n in tiers if n], [("頭獎", 1)])
        self.assertEqual([r[3:] for r in result.rows(result.matches(3))],
                         [("是", TIER_UNVERIFIED), (EXTRA_MISSING, EXTRA_MISSING),
                          ("否", "頭獎")])

    def test_each_period_is_counted_under_its_own_table(self) -> None:
        draws = [Draw(period, f"2001-01-0{day}", MAIN, 7) for day, period in enumerate(
            ("112000116", "112000117", "113000001", "115000050"), 1)]
        result = compare("L", [ticket()], draws)
        self.assertEqual(result.period_counts(), (3, 1, 0))
        self.assertEqual([row for row in result.tier_counts() if row[2]],
                         [("103000081", "頭獎", 1), ("113000001", "頭獎", 2)])

    def test_detail_keeps_every_named_tier(self) -> None:
        # 威力彩: one first-zone number plus the second zone is a tier
        draws = [Draw("112000001", "2001-01-01", (1, 20, 21, 22, 23, 24), 3),
                 Draw("112000002", "2001-01-02", (30, 31, 32, 33, 34, 35), 3)]
        result = compare("P", [ticket(second=3)], draws)
        self.assertEqual([r[4] for r in result.rows(result.matches(6))], ["普獎"])
        self.assertEqual([r[4] for r in result.rows(result.matches(0))], [NOT_WON, "普獎"])

    def test_empty_input_is_refused(self) -> None:
        for records, draws in (([], [Draw("112000001", "d", MAIN, 7)]), ([ticket()], [])):
            with self.assertRaises(ValueError):
                compare("L", records, draws)


class BatchPageTest(PageBase):
    def data(self, count: int = 120, year: int = 999, first: int = 1) -> None:
        fixtures.write(self.root, fixtures.abstract_frame(
            list(range(first, first + count)), year=year))

    def batch(self, app: AppTest, records: list[dict]) -> AppTest:
        app.session_state["records"] = records
        app.radio(key="w_prize_mode").set_value("batch").run()
        self.assert_clean(app)
        return app

    def detail(self, app: AppTest):
        return next(t.value for t in app.table if "開獎號碼" in t.value.columns)

    def test_single_draw_entry_stays_the_default(self) -> None:
        self.data()
        app = self.open("歷史對獎")
        self.assertEqual(app.radio(key="w_prize_mode").value, "single")
        self.assertEqual(app.radio(key="w_prize_game").value, "L")

    def test_range_counts_and_pages(self) -> None:
        self.data(year=112, first=201)  # period ids after 112000116: in no table
        app = self.batch(self.open("歷史對獎"), [ticket(), ticket(second=1)])
        self.assertEqual(app.selectbox(key="w_batch_L_from").value, "112000221")
        self.assertTrue(any("100 期、1 注" in i.value and "其他彩種" in i.value
                            for i in app.info))
        self.assertTrue(any(TIER_UNVERIFIED in w.value for w in app.warning))
        self.assertTrue(any("不是回測" in c.value for c in app.caption))
        self.assertFalse(any("規則表起始期別" in t.value.columns for t in app.table))
        hits = app.table[0].value
        self.assertEqual(sum(int(x) for c in hits.columns[1:] for x in hits[c]), 100)
        self.assertEqual(len(app.download_button), 0)  # nothing holding draws is offered

        app.selectbox(key="w_batch_L_from").set_value("112000201").run()
        app.selectbox(key="w_batch_minimum").set_value(1).run()
        self.assert_clean(app)
        self.assertLessEqual(len(self.detail(app)), batch_view.PAGE_SIZE)
        self.assertEqual({x.split("｜")[-1] for x in self.detail(app)["命中與獎級"]},
                         {TIER_UNVERIFIED})
        self.assertLessEqual(len(self.detail(app).columns), 4)  # a phone shows all of them
        app.number_input(key="w_batch_page").set_value(2).run()
        self.assert_clean(app)
        app.selectbox(key="w_batch_L_to").set_value("112000202").run()  # page shrinks away
        self.assert_clean(app)
        app.selectbox(key="w_batch_L_from").set_value("112000203").run()
        self.assert_clean(app)
        self.assertEqual(len(app.table), 0)
        self.assertTrue(any("起始期別晚於" in e.value for e in app.error))

    def test_verified_periods_show_tiers_and_data_changes_reset_the_range(self) -> None:
        self.data(40, year=112)
        app = self.batch(self.open("歷史對獎"), [ticket((2, 8, 14, 20, 26, 32))])
        tiers = next(t.value for t in app.table if "規則表起始期別" in t.value.columns)
        self.assertEqual(len(tiers), 8)
        self.assertIn(BONUS_NOTE, [c.value for c in app.caption])
        self.assertGreater(sum(int(x) for x in tiers["注期數"]), 0)
        self.assertIn("頭獎", {x.split("｜")[-1] for x in self.detail(app)["命中與獎級"]})
        self.assertTrue(any("規則版本日期 2014-07-22" in c.value and "最後核對日 2026-12-24" in c.value
                            for c in app.caption))
        self.assertEqual(app.session_state["w_batch_L_to"], "112000040")
        self.data(30)
        app.run()
        self.assert_clean(app)
        self.assertEqual(app.session_state["w_batch_L_to"], "999000030")

    def test_no_records_and_no_usable_data(self) -> None:
        self.data()
        app = self.batch(self.open("歷史對獎"), [])
        self.assertTrue(any("沒有可對的大樂透紀錄" in i.value for i in app.info))
        self.assertEqual(len(app.table), 0)
        app.radio(key="w_batch_game").set_value("P").run()
        self.assert_clean(app)
        self.assertTrue(any("缺少 observations/draws_P.csv" in w.value for w in app.warning))

        fixtures.write(self.root, b"broken")
        for configured, address in ((False, "localhost"), (True, "0.0.0.0"), (True, "localhost")):
            with self.subTest(configured=configured, address=address):
                app = self.batch(self.open("歷史對獎", configured, address), [ticket()])
                self.assertEqual(len(app.table), 0)
                self.assertTrue(any(i.value.startswith(NOT_ENABLED) for i in app.info))


if __name__ == "__main__":
    unittest.main()
