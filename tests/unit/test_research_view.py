"""T-83 research page without data: hidden by default, no figures. No draw is made up."""
from __future__ import annotations

import ast
import inspect
import itertools
import math
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.backtest import (condition_ratio, exclusion, incremental, metrics,  # noqa: E402
                                    reverify)
from lotto_studio.ui import local_data, research_view  # noqa: E402
from lotto_studio.ui.texts import PROGRESS_DOWNLOAD_HINT  # noqa: E402


def start() -> AppTest:
    return AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()


class ResearchPageTests(unittest.TestCase):
    def test_hidden_unless_switched_on(self) -> None:
        for value, offered in (("", False), ("0", False), ("1", True)):
            with mock.patch.dict(os.environ, {research_view.FLAG: value}):
                app = start()
                options = app.segmented_control(key="w_page").options
                self.assertEqual(research_view.PAGE in options, offered, value)

    def test_without_data_no_figures(self) -> None:
        with mock.patch.dict(os.environ, {research_view.FLAG: "1"}):
            app = start().segmented_control(key="w_page").set_value(research_view.PAGE).run()
        self.assertEqual([e.value for e in app.exception], [])
        self.assertEqual((len(app.dataframe), len(app.button)), (0, 0))
        self.assertEqual(len([i for i in app.info if i.value.startswith("尚未啟用")]), 1)

    def test_an_empty_history_rates_nothing(self) -> None:
        for game in ("L", "P"):
            table, states = research_view.rows(game, ())
            self.assertEqual([state.draws for state in states], [()])
            self.assertEqual(len(table), len(exclusion.registered(game)))
            self.assertEqual({(r["觸發期數"], r["評級"], r["誤排率"], r["隨機一注中3以上"])
                              for r in table}, {(0, exclusion.TOO_FEW, "—", "—")})

    def test_an_empty_history_rates_no_condition(self) -> None:
        for game in ("L", "P"):
            table, (seen, totals) = research_view.condition_rows(game, ())
            self.assertEqual(len(table), 13)
            self.assertEqual({row["可判期數"] for row in table}, {0})
            self.assertEqual({row["可偵測效果"] for row in table}, {"—"})
            self.assertEqual({row["評級"] for row in table}, {exclusion.TOO_FEW})
            self.assertEqual((seen, set(totals)), ((), set(research_view.RATED)))
            self.assertNotIn("S13", research_view.RATED)

    def test_totals_already_kept_are_carried_on(self) -> None:
        """Every pass/fail sequence of three periods, no draw: all kept, none new."""
        share = condition_ratio.fixed_shares("L", condition_ratio.request_for("L"))["S02"]
        for outcomes in itertools.product((0, 1), repeat=3):
            kept = condition_ratio.Running("S02").add("L", condition_ratio.Series(
                np.array(outcomes), np.full(3, share))).kept()
            table, (_, totals) = research_view.condition_rows("L", (), ((), {"S02": kept}))
            self.assertEqual(totals["S02"], kept)
            self.assertEqual([row["可判期數"] for row in table[:2]], [0, 3])

    def test_the_condition_button_shows_a_table_and_says_how_long(self) -> None:
        def page() -> None:
            from lotto_studio.ui import research_view
            research_view._conditions("L", ())

        app = AppTest.from_function(page, default_timeout=60).run()
        self.assertFalse(app.dataframe)
        app.button(key="research_conditions_run").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.dataframe[0].value), 13)
        self.assertIn("本次計算 0 期", app.caption[-2].value)
        self.assertEqual(len(app.get("download_button")), 1)

    def test_the_progress_download_says_what_a_restart_does_to_it(self) -> None:
        def page() -> None:
            from lotto_studio.ui import research_view
            research_view._conditions("L", ())

        app = AppTest.from_function(page, default_timeout=60).run()
        app.button(key="research_conditions_run").click().run()
        self.assertEqual(len(app.get("download_button")), 1)
        self.assertTrue(app.caption[-1].value.startswith(PROGRESS_DOWNLOAD_HINT))

    def test_blocks_end_at_the_last_period(self) -> None:
        """Counts only: from where a run stopped, to the end of the history."""
        ends = research_view.block_ends
        self.assertEqual(ends(0, 0), [0])
        self.assertEqual(ends(250, 250), [250])
        self.assertEqual(ends(0, 250), [100, 200, 250])
        self.assertEqual(ends(200, 2191)[:2], [300, 400])
        self.assertEqual(ends(200, 2191)[-1], 2191)

    def test_a_result_of_this_session_stays_over_reruns(self) -> None:
        def page() -> None:
            from lotto_studio.ui import research_view
            research_view._rules("L", ())
            research_view._conditions("L", ())

        app = AppTest.from_function(page, default_timeout=60).run()
        app.button[0].click().run()
        app.button(key="research_conditions_run").click().run()
        app.run()  # no button is down now
        self.assertFalse(app.exception)
        self.assertEqual([len(d.value) for d in app.dataframe],
                         [len(exclusion.registered("L")), 13])
        self.assertFalse([w for w in app.warning if "依先前設定" in w.value])
        app.number_input[0].set_value(1).run()
        self.assertEqual(len(app.dataframe), 2)
        self.assertEqual(len([w for w in app.warning if "依先前設定" in w.value]), 1)

    def test_the_tables_show_with_something_registered(self) -> None:
        """An empty history, so nothing is rated: only that the page's path runs."""
        def page() -> None:
            from lotto_studio.ui import research_view
            research_view._rules("L", ())
            research_view._conditions("L", ())

        today = date.today().isoformat()
        registry = tuple(reverify.Entry("L", item, today)
                         for item in (exclusion.registered("L")[0], "S02"))
        with mock.patch.object(reverify, "REGISTERED", registry):
            app = AppTest.from_function(page, default_timeout=60).run()
            app.button[0].click().run()
            app.button(key="research_conditions_run").click().run()
        self.assertFalse(app.exception)
        self.assertEqual([len(d.value) for d in app.dataframe],
                         [len(exclusion.registered("L")), 13])
        self.assertFalse([c for c in app.caption if c.value.startswith("重新驗證")])

    def test_a_demotion_reaches_both_tables_and_their_notes(self) -> None:
        """T-176: the rating constant stands in for what the re-verification found. One
        earlier segment without a draw: what each table asks about must include it."""
        def page() -> None:
            from lotto_studio.ui import research_view
            research_view._rules("L", (), ((),))
            research_view._conditions("L", (), ((),))

        rule = exclusion.registered("L")[0]
        asked = []

        def fallen(game, parts, items):
            asked.append((game, parts))
            return {"S02" if "S02" in items else rule: [exclusion.RETIRED]}

        with mock.patch.object(research_view, "later_ratings", fallen):
            app = AppTest.from_function(page, default_timeout=60).run()
            app.button[0].click().run()
            app.button(key="research_conditions_run").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(asked)
        self.assertEqual([a for a in asked if a != ("L", ((), ()))], [])
        for shown in app.dataframe:
            self.assertEqual(list(shown.value["評級"]).count(exclusion.RETIRED), 1)
        self.assertEqual(len(app.dataframe), 2)
        notes = [c.value for c in app.caption if c.value.startswith("重新驗證")]
        self.assertEqual(len(notes), 2)
        self.assertIn(research_view.describe(rule), notes[0])
        self.assertIn("S02", notes[1])

    def test_every_segment_is_read_entry_or_not(self) -> None:
        """T-210: what the page asks the data for; it is answered "not configured" (None).
        A rating over the latest segment alone would turn 已淘汰 into 資料不足 after a gap."""
        def page() -> None:
            from lotto_studio.ui import research_view
            research_view.render()

        entry = reverify.Entry("L", "S02", date.today().isoformat())
        for registry in ((), (entry,)):
            with mock.patch.object(reverify, "REGISTERED", registry), \
                    mock.patch.object(local_data, "configured", return_value=True), \
                    mock.patch.object(local_data, "current", return_value=None) as current:
                app = AppTest.from_function(page, default_timeout=60).run()
            self.assertFalse(app.exception)
            current.assert_called_once_with("L", every_segment=True)

    def test_both_ratings_run_one_tally_through_every_segment(self) -> None:
        """T-210: empty segments. Each is worked out by itself (nothing is read across a
        gap) and none is left out; the latest is not picked out."""
        parts = ((), (), ())
        with mock.patch.object(incremental, "update", wraps=incremental.update) as rules:
            _, states = research_view.rule_ratings("L", parts)
            research_view.rows("L", parts, states=states)
        self.assertEqual([call.args[2] for call in rules.call_args_list], [()] * 6)
        self.assertEqual(len(states), 3)
        with mock.patch.object(condition_ratio, "observe",
                               wraps=condition_ratio.observe) as observe:
            _, (seen, _) = research_view.condition_rows("L", parts)
        self.assertEqual((observe.call_count, seen), (3, parts))
        for function in (research_view.rows, research_view.rule_ratings,
                         research_view.segment_states, research_view.outcomes,
                         research_view.condition_rows, research_view._conditions):
            self.assertNotIn("parts[-1]", inspect.getsource(function))

    def test_kept_totals_go_on_only_from_the_same_segments(self) -> None:
        """Segments without a draw: only how many there are and their order can differ."""
        self.assertTrue(condition_ratio.extends((), ((), ())))
        self.assertTrue(condition_ratio.extends(((),), ((), ())))
        self.assertTrue(condition_ratio.extends(((), ()), ((), ())))
        self.assertFalse(condition_ratio.extends(((), ()), ((),)))
        self.assertEqual(condition_ratio.upto(((), ()), 0), ())

    def test_only_the_last_kept_segment_may_have_grown(self) -> None:
        """T-223: opaque labels stand for periods; only whether they are equal is read."""
        seen = (("甲",), ("乙",))
        for parts, goes_on in (
                (seen, True), ((("甲",), ("乙", "丙")), True), ((*seen, ("丙",)), True),
                ((("丙",), ("乙",)), False), ((("甲", "丙"), ("乙",)), False),
                (((), ("乙",)), False), ((("甲",), ("丙",)), False), ((("甲",), ()), False)):
            self.assertIs(condition_ratio.extends(seen, parts), goes_on, parts)

    def test_the_rule_tally_gets_every_segment_in_order(self) -> None:
        """T-223: opaque labels stand for what each segment settled; no draw and no count."""
        count = len(exclusion.registered("L"))
        states = tuple(SimpleNamespace(draws=name, masks=[f"{name}{i}" for i in range(count)])
                       for name in "甲乙丙")

        def outcome(mask: str, seen: str) -> tuple[np.ndarray, np.ndarray]:
            return np.array([f"h{mask}{seen}"]), np.array([f"k{mask}{seen}"])

        with mock.patch.object(exclusion, "appearances", lambda game, draws: draws), \
                mock.patch.object(exclusion, "outcome", outcome):
            got = research_view.outcomes("L", states)
        self.assertEqual([(h.tolist(), k.tolist()) for h, k in got],
                         [([f"h{name}{i}{name}" for name in "甲乙丙"],
                           [f"k{name}{i}{name}" for name in "甲乙丙"]) for i in range(count)])
        with mock.patch.object(research_view, "outcomes",
                               wraps=research_view.outcomes) as tally:  # empty segments
            _, held = research_view.rule_ratings("L", ((), (), ()))
            research_view.rows("L", ((), (), ()), states=held)
        self.assertEqual([len(call.args[1]) for call in tally.call_args_list], [3, 3])

    def test_the_condition_tally_gets_every_segment_in_order(self) -> None:
        """T-223: opaque labels stand for periods and for what was observed of them."""
        added: list[str] = []

        class Tally:
            def __init__(self, cid: str, kept: object = None) -> None:
                pass

            def add(self, game: str, series: condition_ratio.Series) -> None:
                added.extend(series.passed.tolist())

            def kept(self) -> dict:
                return {}

        def observe(game, part, ids, start=0):
            return {cid: condition_ratio.Series(np.array(part), np.array(part)) for cid in ids}

        parts = (("甲", "乙"), ("丙",), ("丁",))
        with mock.patch.object(condition_ratio, "observe", observe), \
                mock.patch.object(condition_ratio, "Running", Tally):
            condition_ratio.go_on("L", parts, ("S02",))
            self.assertEqual(added, ["甲", "乙", "丙", "丁"])
            added.clear()  # going on: only what the kept totals do not cover yet
            condition_ratio.go_on("L", parts, ("S02",), ((("甲",),), {"S02": {}}))
            self.assertEqual(added, ["乙", "丙", "丁"])

    def test_the_earlier_segments_are_handed_on(self) -> None:
        """T-176, static only: a history of two segments needs real draws."""
        def source(function: object) -> str:
            return ast.unparse(ast.parse(inspect.getsource(function)))  # type: ignore[arg-type]

        render = source(research_view.render)
        self.assertIn("_rules(game, data.draws, data.earlier)", render)
        self.assertIn("_conditions(game, data.draws, data.earlier)", render)
        read = source(local_data._read)
        self.assertIn("earlier = tuple((_segment(resolved.clean, s, game)[2].history "
                      "for s in report['segments'][:-1])) if every_segment else ()", read)
        self.assertIn("earlier=earlier", read)
        self.assertIn("game, _daily(path, game)[0], every_segment)", source(local_data.load))
        current = source(local_data.current)
        self.assertIn("_daily_member(opened, game)[0], every_segment)", current)
        self.assertIn("return load(_setting(ENV_VAR), game, every_segment)", current)

    def test_only_a_rule_with_evidence_is_recommended(self) -> None:
        """The function reads ratings only: the four rating constants as arguments."""
        ratings = (exclusion.TOO_FEW, exclusion.NOT_BEYOND_CHANCE, exclusion.SUPPORTED,
                   exclusion.RETIRED)
        said = research_view.recommendation(list(zip("甲乙丙丁", ratings)))
        self.assertIn("丙", said)
        for name in "甲乙丁":
            self.assertNotIn(name, said.split("。")[0])
        table, _ = research_view.rows("L", ())
        empty = research_view.recommendation([(r["排除規則"], r["評級"]) for r in table])
        self.assertIn("不啟用", empty)

    def test_nothing_registered_changes_no_row(self) -> None:
        self.assertEqual(reverify.REGISTERED, ())  # revisit this test at the first entry
        for game in ("L", "P"):
            rules = exclusion.registered(game)
            later = research_view.later_ratings(game, [()], rules)
            self.assertEqual(later, {})
            self.assertEqual(research_view.rows(game, (), later=later)[0],
                             research_view.rows(game, ())[0])
            self.assertEqual(
                research_view.condition_rows(game, (), later=later)[0],
                research_view.condition_rows(game, ())[0])
        self.assertEqual(research_view.demoted_note([]), "")

    def test_a_demoted_item_reads_retired_and_only_it(self) -> None:
        """Rating constants as arguments, over an empty history."""
        rule = exclusion.registered("L")[0]
        later = {rule: [exclusion.TOO_FEW, exclusion.RETIRED]}
        table, _ = research_view.rows("L", (), later=later)
        self.assertEqual([row["評級"] for row in table],
                         [exclusion.RETIRED] + [exclusion.TOO_FEW] * (len(table) - 1))
        table, _ = research_view.condition_rows("L", (), later={"S02": [exclusion.RETIRED]})
        self.assertEqual([row["條件"][:3] for row in table if row["評級"] == exclusion.RETIRED],
                         ["S02"])

    def test_a_withdrawal_is_said_and_not_recommended(self) -> None:
        """T-171: rating constants as arguments."""
        note = research_view.demoted_note(["甲"])
        for words in ("甲", "撤回推薦", f"不必滿 {exclusion.MIN_TRIGGERS} 觸發期", "證據成立"):
            self.assertIn(words, note)
        shown = reverify.standing(exclusion.SUPPORTED, [exclusion.RETIRED])
        said = research_view.recommendation([("甲", shown)])
        self.assertIn("不啟用", said)
        self.assertNotIn("甲", said)

    def test_later_ratings_are_of_the_registered_items_asked_for(self) -> None:
        """Registrations of today over an empty history: nothing is rated."""
        rule = exclusion.registered("L")[0]
        today = date.today().isoformat()
        registry = tuple(reverify.Entry("L", item, today) for item in (rule, "S13", "S02"))
        with mock.patch.object(reverify, "REGISTERED", registry):
            self.assertEqual(research_view.later_ratings("L", [()], research_view.RATED),
                             {"S02": [exclusion.TOO_FEW]})
            self.assertEqual(research_view.later_ratings("L", [()], exclusion.registered("L")),
                             {rule: [exclusion.TOO_FEW]})
            self.assertEqual(research_view.later_ratings("P", [()], research_view.RATED), {})
        # the number j stays the position in the whole registry
        self.assertEqual([r.j for r in reverify.review("L", [], registry, {"S02"})], [3])

    def test_the_two_rules_that_leave_out_half_say_so(self) -> None:
        for game in ("L", "P"):
            marked = [r for r in exclusion.registered(game)
                      if "約一半" in research_view.describe(r)]
            self.assertEqual([(r.code, r.args) for r in marked], [("X04", (3,)), ("X07", (5,))])

    def test_an_effect_is_named_only_where_chance_was_not_beaten(self) -> None:
        for rating in (exclusion.TOO_FEW, exclusion.SUPPORTED, exclusion.RETIRED):
            self.assertEqual(research_view.effect("L", rating, np.full(10, 5)), "—")
        few = research_view.effect("L", exclusion.NOT_BEYOND_CHANCE, np.full(100, 5))
        many = research_view.effect("L", exclusion.NOT_BEYOND_CHANCE, np.full(2000, 5))
        self.assertEqual((few, many), ("連 0.5 都測不出", "約可測出 0.8 以下"))

    def test_a_condition_effect_is_named_only_where_chance_was_not_beaten(self) -> None:
        """Counts and a pass probability as arguments; no draw."""
        def said(cid: str, rating: str, periods: int) -> str:
            found = exclusion.Finding(periods, None, None, 0.5, 0.0, rating)
            return research_view.condition_effect("L", cid, (), found)

        for rating in (exclusion.TOO_FEW, exclusion.SUPPORTED, exclusion.RETIRED):
            self.assertEqual({said(cid, rating, 500) for cid in ("S01", "S02")}, {"—"})
        chance = exclusion.NOT_BEYOND_CHANCE
        self.assertEqual(said("S01", chance, 500), "不適用")
        self.assertEqual([said("S02", chance, t) for t in (100, 500, 2000, 3000)],
                         ["連 2 都測不出", "約可測出 2 以上", "約可測出 1.5 以上",
                          "約可測出 1.25 以上"])

    def test_the_approximation_agrees_with_the_exact_binomial(self) -> None:
        """One pi for every period: the passes are Binomial(T, rho) if the odds are phi, so
        the chance of crossing 3c is an exact sum. Where the page first names phi it is 80%."""
        line = math.log(len(condition_ratio.PHIS) * exclusion.REGISTERED_AT)
        for pi, phi in itertools.product((0.2, 0.5, 0.8), condition_ratio.PHIS):
            low, high = 1, 100_000
            while low < high:  # the first T at which phi or a smaller one is detectable
                middle = (low + high) // 2
                named = metrics.detectable_ratio(np.full(middle, pi))
                low, high = ((low, middle) if named is not None and named <= phi
                             else (middle + 1, high))
            scale = 1 + (phi - 1) * pi
            rho = phi * pi / scale
            need = math.ceil((line + low * math.log(scale)) / math.log(phi))
            power = math.fsum(math.exp(
                math.lgamma(low + 1) - math.lgamma(h + 1) - math.lgamma(low - h + 1)
                + h * math.log(rho) + (low - h) * math.log1p(-rho))
                for h in range(need, low + 1))
            self.assertAlmostEqual(power, 0.8, delta=0.03, msg=(pi, phi, low))

    def test_periods_that_say_nothing_show_nothing(self) -> None:
        for shares in ((), np.ones(500), np.zeros(500), np.full(500, math.nan)):
            self.assertIsNone(metrics.detectable_ratio(shares))
        with self.assertRaises(ValueError):
            metrics.detectable_ratio(np.full(3, 1.5))

    def test_every_rule_has_its_own_wording(self) -> None:
        for game in ("L", "P"):
            names = [research_view.describe(r) for r in exclusion.registered(game)]
            self.assertEqual(len(set(names)), len(names))


if __name__ == "__main__":
    unittest.main()
