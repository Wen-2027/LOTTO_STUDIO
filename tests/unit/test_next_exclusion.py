"""T-187: research exclusions for the next draw. No draw is made up: the number sets and the
ratings patched or passed in below are parameters chosen here (what a rule would leave out,
how it is rated), as in test_combine; the engine runs without any history, a plan here has no
period, a date is today's, and the page tests with ratings hold no draw at all."""
from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import research_check  # noqa: E402

from lotto_studio.backtest import combine, exclusion  # noqa: E402
from lotto_studio.domain.conditions import CONDITION_IDS  # noqa: E402
from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.ui import (backtest_view, device_store, local_data,  # noqa: E402
                             next_exclusion, pages, records, research_view)

RULES = exclusion.registered("L")
FIRST, SECOND, LAST = RULES[0], RULES[1], RULES[-1]
ODD_ONLY = {"enabled": True, "params": {"range": [6, 6]}}  # S02: six odd numbers
MOST_ODD = tuple(range(1, 42, 2))  # leaves 43 45 47 49 as the only odd numbers
TODAY = date.today().isoformat()


def request(**more) -> dict:
    conditions = {**{cid: {"enabled": False} for cid in CONDITION_IDS}, "S02": ODD_ONLY}
    return {"game": "L", "m": 1, "mode": "auto_relax", "h4_disjoint": True, "seed": 1,
            "conditions": conditions, **more}


def plan(sets: dict, ratings: dict | None = None) -> next_exclusion.Plan:
    rated = {rule: (exclusion.TOO_FEW, 0) for rule in RULES} | (ratings or {})
    return next_exclusion.Plan(
        tuple((rule, tuple(sorted(sets[rule]))) for rule in RULES if rule in sets),
        tuple(rated.items()), "", TODAY)


def solve(asked: dict, sets: dict, **more):
    """With the real engine; also every request it was given."""
    seen = []

    def run(payload):
        seen.append(payload)
        return generate(payload)
    before = json.dumps(asked, sort_keys=True)
    response, record = next_exclusion.solve(asked, plan(sets), run, **more)
    assert json.dumps(asked, sort_keys=True) == before  # never merged into the request
    return response, record, seen


def numbers(response) -> set[int]:
    return {x for ticket in response.tickets for x in ticket.main}


class NextSetTests(unittest.TestCase):
    def test_without_a_past_no_rule_leaves_anything_out(self) -> None:
        for game in ("L", "P"):
            for rule in exclusion.registered(game):
                self.assertEqual(exclusion.next_excluded(game, rule, []), frozenset(), rule)
            sets, got = combine.next_draw(game, 5, exclusion.registered(game), [], hand={1})
            self.assertEqual((set().union(*sets.values()), got.excluded, got.relaxed),
                             (set(), {1}, ()))

    def test_the_real_data_check_covers_the_next_draw(self) -> None:
        masks = {rule: [exclusion.excluded("L", rule, [])] for rule in RULES}
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertTrue(research_check.check_next("L", [[]], masks))
        self.assertIn("下一期排除（5注）: PASS  比對期數=1", said.getvalue())


class SolveTests(unittest.TestCase):
    def test_rules_that_fit_are_applied_and_hand_typed_numbers_stay_apart(self) -> None:
        asked = request(exclude=[1], include=[3])
        response, record, seen = solve(asked, {FIRST: (2, 3), LAST: (4, 5)})
        self.assertEqual(response.status.value, "FEASIBLE")
        self.assertEqual((record.added, record.spared, record.released, record.conditions),
                         ((2, 4, 5), (3,), (), ()))
        self.assertEqual(record.applied, (FIRST, LAST))
        self.assertFalse(numbers(response) & {1, 2, 4, 5})
        self.assertIn(3, numbers(response))
        self.assertEqual([(p["mode"], p["exclude"]) for p in seen], [("strict", [1, 2, 4, 5])])

    def test_a_rule_gives_way_before_any_condition_of_the_users(self) -> None:
        asked = request()
        response, record, seen = solve(asked, {FIRST: (2, 4), LAST: MOST_ODD})
        self.assertEqual((response.status.value, response.relaxation_log), ("FEASIBLE", []))
        self.assertEqual(record.applied, (FIRST,))
        self.assertEqual([rule for rule, _ in record.released], [LAST])
        self.assertIn("衝突或無解", record.released[0][1])
        self.assertTrue(all(x % 2 for x in numbers(response)))
        self.assertEqual({p["mode"] for p in seen}, {"strict"})
        self.assertTrue(all(p["conditions"] == asked["conditions"] for p in seen))

    def test_one_rule_at_a_time_and_a_covered_rule_is_not_called_released(self) -> None:
        response, record, seen = solve(request(), {FIRST: MOST_ODD, SECOND: (2,), LAST: (4,)})
        self.assertEqual([p["exclude"] for p in seen[:-1]],
                         [sorted({*MOST_ODD, 2, 4}), sorted({*MOST_ODD, 2}), list(MOST_ODD)])
        self.assertNotIn("exclude", seen[-1])
        self.assertEqual([rule for rule, _ in record.released], [FIRST, SECOND, LAST])
        self.assertEqual((record.added, record.applied), ((), ()))
        self.assertEqual(response.tickets, generate(request()).tickets)

    def test_the_users_own_conditions_are_relaxed_only_after_every_rule(self) -> None:
        asked = request(exclude=list(range(1, 40, 2)))  # five odd numbers left: S02 cannot be
        response, record, seen = solve(asked, {FIRST: (2,), LAST: (4,)})
        plain = generate(asked)
        self.assertEqual((response.tickets, response.relaxation_log),
                         (plain.tickets, plain.relaxation_log))
        self.assertEqual(record.conditions, ("S02",))
        self.assertEqual([rule for rule, _ in record.released], [FIRST, LAST])
        self.assertEqual(record.added, ())
        self.assertIs(seen[-1], asked)
        self.assertTrue(all(p["mode"] == "strict" for p in seen[:-1]))
        strict, record, _ = solve({**asked, "mode": "strict"}, {FIRST: (2,)})
        self.assertEqual((strict.status.value, record.added), ("INFEASIBLE", ()))

    def test_capacity_gives_way_without_a_try_and_hard_numbers_never_do(self) -> None:
        off = {cid: {"enabled": False} for cid in CONDITION_IDS}
        response, record, seen = solve(request(m=5, conditions=off),
                                       {FIRST: range(2, 21, 2), LAST: range(22, 49, 2)})
        self.assertEqual(record.released, ((LAST, next_exclusion.NO_ROOM),))
        self.assertEqual(seen[0]["exclude"], list(range(2, 21, 2)))
        asked = request(exclude=list(range(1, 45)))
        response, record, seen = solve(asked, {FIRST: (45,)})
        self.assertEqual(record.released, ((FIRST, next_exclusion.HAND_ONLY),))
        self.assertEqual(seen, [asked])
        asked = request(include=[1], exclude=[1])
        response, record, seen = solve(asked, {FIRST: (2,)})
        self.assertEqual((response.status.value, record.added), ("INVALID_REQUEST", ()))
        self.assertEqual(seen, [asked])

    def test_out_of_time_no_rule_is_applied(self) -> None:
        ticks = iter((0.0, next_exclusion.TRIAL_BUDGET_S + 1))
        asked = request()
        _, record, seen = solve(asked, {FIRST: (2,)}, clock=lambda: next(ticks))
        self.assertEqual(record.released, ((FIRST, next_exclusion.OUT_OF_TIME),))
        self.assertEqual(seen, [asked])


class RatingTests(unittest.TestCase):
    def test_every_rule_is_rated_and_re_verification_demotes(self) -> None:
        for game in ("L", "P"):
            rated, _ = research_view.rule_ratings(game, ((),))
            self.assertEqual(rated,
                             dict.fromkeys(exclusion.registered(game), (exclusion.TOO_FEW, 0)))
        with mock.patch.object(research_view, "later_ratings",
                               lambda *_: {FIRST: [exclusion.RETIRED]}):
            rated, _ = research_view.rule_ratings("L", ((),))
        self.assertEqual((rated[FIRST][0], rated[LAST][0]), (exclusion.RETIRED, exclusion.TOO_FEW))

    def test_a_retired_rule_is_not_planned(self) -> None:
        rated = {FIRST: (exclusion.RETIRED, 200), LAST: (exclusion.NOT_BEYOND_CHANCE, 200)}
        with mock.patch.object(combine, "next_excluded", lambda *_: frozenset({5})):
            got = next_exclusion.plan_of("L", 1, [FIRST, LAST], (), rated, "", TODAY)
            self.assertEqual(got.sets, ((LAST, (5,)),))
            self.assertIsNone(
                next_exclusion.plan_of("L", 1, [FIRST], (), rated, "", TODAY))

    def test_what_is_said_follows_the_ratings_and_claims_no_better_odds(self) -> None:
        said = next_exclusion.statement
        self.assertEqual(said(None), next_exclusion.NOT_RATED)
        rated = {FIRST: (exclusion.SUPPORTED, 200), LAST: (exclusion.RETIRED, 200)}
        text = said(rated, TODAY)
        for part in (TODAY, "「證據成立」1 條", "「已淘汰」1 條", "不宣稱",
                     "僅供探索，不推薦、不強制排除"):
            self.assertIn(part, text)
        for text in (said(None), text):
            self.assertIn("中獎機率", text)
            self.assertNotIn("已證實有效", text)
        name = research_view.describe(LAST)
        label = next_exclusion.label(name, (exclusion.NOT_BEYOND_CHANCE, 1234), TODAY)
        self.assertEqual(label, f"{name}｜未見超出隨機（僅供探索）｜1,234 觸發期，截至 {TODAY}")
        self.assertNotIn("僅供探索",
                         next_exclusion.label(name, (exclusion.SUPPORTED, 1234), TODAY))


class RecordTests(unittest.TestCase):
    """A record of an engine result (no history) with the research part of chosen numbers."""

    def made(self) -> list:
        asked = request(exclude=[1])
        response, record, _ = solve(asked, {FIRST: (2, 4), LAST: MOST_ODD})
        return [{**row, "research": record.saved()}
                for row in records.from_result(asked, response)]

    def test_source_and_release_survive_export_and_import(self) -> None:
        rows = self.made()
        self.assertEqual(rows[0]["settings"]["exclude"], [1])
        research = rows[0]["research"]
        self.assertEqual((research["applied"], research["released"], research["excluded"]),
                         ([next_exclusion.rule_id(FIRST)], [next_exclusion.rule_id(LAST)], [2, 4]))
        for rule in [r for game in ("L", "P") for r in exclusion.registered(game)]:
            self.assertRegex(next_exclusion.rule_id(rule), records._RULE_ID)
        text = records.to_json(rows)
        self.assertNotIn("research", json.loads(text)["records"][0])  # beside the rows
        again, problems = records.parse_upload("a.json", text.encode())
        self.assertEqual((problems, again[0]["research"]), ([], research))
        table = records.to_csv(rows)
        note = list(csv.reader(io.StringIO(table)))[-1]
        self.assertEqual(note[0], records.NOTE_MARK)
        for part in ("第 1 筆紀錄", "研究排除號 02 04", "手動排除號 01", "放寬未套用 X10"):
            self.assertIn(part, note[1])
        again, problems = records.parse_upload("a.csv", table.encode())
        self.assertEqual((problems, len(again)), ([], 1))

    def test_a_made_up_research_part_is_refused_and_the_browser_keeps_no_number(self) -> None:
        rows = self.made()
        kept = records.rules_only([device_store.stored_record(rows[0])])[0]
        self.assertNotIn("excluded", kept["research"])
        self.assertEqual(kept["research"]["applied"], rows[0]["research"]["applied"])
        again, problems = records.parse_upload("a.json", records.to_json([kept]).encode())
        self.assertEqual(problems, [])
        self.assertEqual(records.not_held(rows, again), [])
        with mock.patch.object(device_store.records_view, "records", lambda: rows):
            self.assertNotIn('"excluded"', device_store._records())
        plain = {k: v for k, v in rows[0].items() if k != "research"}
        self.assertEqual(records.not_held([plain], rows), rows)  # a different source
        for bad in ({"note": "x"}, {"applied": ["free text"]}, {"excluded": [50]},
                    {"through": "x"}, {"conditions_relaxed": ["S99"]}):
            text = records.to_json([{**rows[0], "research": {**rows[0]["research"], **bad}}])
            got, problems = records.parse_upload("a.json", text.encode())
            self.assertEqual((got, len(problems)), ([], 1), bad)


def menu_page() -> None:
    import streamlit as st

    from lotto_studio.ui import next_exclusion
    st.session_state["out"] = next_exclusion.section(
        {"game": "L", "m": 5, "h4_disjoint": True, "conditions": {}})


class MenuTests(unittest.TestCase):
    """The section as it is with usable data, which is not there: availability and ratings are
    patched in and the history stays empty."""

    def test_ratings_in_the_menu_and_no_retired_rule_to_pick(self) -> None:
        ratings = {**dict.fromkeys(RULES, (exclusion.RETIRED, 150)),
                   LAST: (exclusion.NOT_BEYOND_CHANCE, 321)}
        worked = mock.Mock(return_value=(ratings, None))
        first, last = map(research_view.describe, (FIRST, LAST))
        data = local_data.LocalData(last_date=TODAY)
        with mock.patch.object(local_data, "current", lambda *_, **__: data), \
                mock.patch.object(next_exclusion, "unavailable", lambda *_: ""), \
                mock.patch.object(research_view, "rule_ratings", worked), \
                mock.patch.object(combine, "next_excluded", lambda *_: frozenset({7})):
            app = AppTest.from_function(menu_page, default_timeout=180)
            app.session_state["w_research_rules_L"] = [first]  # retired since it was chosen
            app.run()
            self.assertEqual((app.toggle[0].value, worked.call_count), (False, 0))
            self.assertEqual(app.caption[0].value, next_exclusion.NOT_RATED)
            app.toggle[0].set_value(True).run()
            self.assertEqual(app.multiselect[0].options, [
                f"{last}｜未見超出隨機（僅供探索）｜321 觸發期，截至 {TODAY}"])
            self.assertEqual(app.multiselect[0].value, [])  # nothing is preselected
            self.assertIsNone(app.session_state["out"])
            self.assertTrue(any("先前所選" in w.value and first in w.value for w in app.warning))
            app.multiselect[0].select(last).run()
            self.assertEqual(app.session_state["out"].sets, ((LAST, (7,)),))
            self.assertIn(TODAY, app.caption[0].value)
            app.toggle[0].set_value(False).run()
            self.assertIsNone(app.session_state["out"])
            self.assertEqual(app.multiselect[0].value, [last])
        self.assertEqual(([e.value for e in app.exception], worked.call_count), ([], 1))

    def test_a_switch_left_on_without_usable_data_is_said_outright(self) -> None:
        with mock.patch.object(local_data, "current", lambda *_, **__: None):
            app = AppTest.from_function(menu_page, default_timeout=180)
            app.session_state["w_research_next_L"] = True
            app.run()
        self.assertIsNone(app.session_state["out"])
        self.assertTrue(any(w.value.startswith("研究排除本次未套用") for w in app.warning))


class BacktestSettingsTests(unittest.TestCase):
    def test_the_back_test_is_not_given_the_excluded_numbers(self) -> None:
        with mock.patch.object(backtest_view.st, "session_state", {}):
            backtest_view.remember_settings(request(exclude=[3, 4], m=5))
            kept = backtest_view._saved_settings("L")
        self.assertEqual(kept.get("m"), 5)
        self.assertNotIn("exclude", kept)


class UnavailableTests(unittest.TestCase):
    def test_disabled_without_data_or_when_the_history_is_not_up_to_date(self) -> None:
        here = local_data.LocalData()
        for data, drawn in ((None, ()), (local_data.LocalData(problem="x"), ()), (here, ())):
            self.assertTrue(next_exclusion.unavailable(data, None, drawn))
        for data, newer, drawn in ((local_data.LocalData(newer_unverified=True), None, ()),
                                   (here, None, None), (here, None, (TODAY,)),
                                   (here, {"date": TODAY}, ())):
            self.assertEqual(next_exclusion.unavailable(data, newer, drawn),
                             next_exclusion.NOT_UP_TO_DATE)
        stale = local_data.LocalData(stale=True)
        self.assertEqual(next_exclusion.unavailable(stale, None, ()), next_exclusion.STALE)
        self.assertEqual(next_exclusion.unavailable(here, None, (), (TODAY,)),
                         next_exclusion.MISSING)


class SelectionPageTests(unittest.TestCase):
    """No data is configured: the switch is there only with the flag, and changes nothing."""

    def generated(self, flag: str, switched_on: bool = False):
        with mock.patch.dict(os.environ, {pages.RESEARCH_FLAG: flag,
                                          local_data.ENV_VAR: ""}):
            app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180)
            if switched_on:  # as left from a run that had data
                app.session_state["w_research_next_L"] = True
                app.session_state["w_research_rules_L"] = [research_view.describe(FIRST)]
            app.run()
            toggles = [t for t in app.toggle if t.key == "w_research_next_L"]
            self.assertEqual([t.disabled for t in toggles], [True] if flag else [])
            # off unless the session holds it on: the default is off
            self.assertEqual([t.value for t in toggles], [switched_on] if flag else [])
            next(b for b in app.button if b.label == "產生號碼").click().run()
            self.assertEqual([e.value for e in app.exception], [])
            asked, *_, record = app.session_state["last_result"]
            self.assertIsNone(record)
            return {key: value for key, value in asked.items() if key != "seed"}

    def test_the_request_is_the_same_with_the_flag_and_with_a_switch_left_on(self) -> None:
        plain = self.generated("")
        for flag, on in (("1", False), ("1", True)):
            got = self.generated(flag, on)
            self.assertEqual(repr(got), repr(plain))

    def test_a_planned_result_is_shown_and_saved_with_its_source(self) -> None:
        chosen = plan({FIRST: (2, 4)})
        with mock.patch.dict(os.environ, {pages.RESEARCH_FLAG: "1", local_data.ENV_VAR: ""}), \
                mock.patch.object(next_exclusion, "section", lambda _: chosen):
            app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180)
            app.run()
            next(b for b in app.button if b.label == "產生號碼").click().run()
            asked, response, *_, record = app.session_state["last_result"]
            self.assertNotIn("exclude", asked)
            self.assertEqual(record.added, (2, 4))
            self.assertFalse(numbers(response) & {2, 4})
            next(b for b in app.button if b.label == "存入我的紀錄").click().run()
            self.assertEqual(app.session_state["records"][0]["research"]["excluded"], [2, 4])
            self.assertEqual([e.value for e in app.exception], [])
        self.assertTrue(any("本結果的研究排除" in m.value for m in app.markdown))
        self.assertTrue(any("通過組合比例與回測**不含研究排除**" in c.value for c in app.caption))


if __name__ == "__main__":
    unittest.main()
