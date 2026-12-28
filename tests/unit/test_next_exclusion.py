"""T-187: research exclusions for the next draw. No draw is made up: the number sets and the
ratings patched in below are parameters chosen here (what a rule would leave out, how it is
rated), as in test_combine; the page tests with ratings hold no draw at all."""
from __future__ import annotations

import contextlib
import copy
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import research_check  # noqa: E402

from lotto_studio.backtest import combine, exclusion  # noqa: E402
from lotto_studio.ui import (backtest_view, local_data, next_exclusion, pages,  # noqa: E402
                             research_view)

FIRST, LAST = exclusion.registered("L")[0], exclusion.registered("L")[-1]


def request(**more) -> dict:
    return {"game": "L", "m": 5, "h4_disjoint": True, "conditions": {}, **more}


def merge(asked: dict, sets: dict, ratings: dict | None = None):
    with mock.patch.object(combine, "next_excluded",
                           lambda game, rule, segment: frozenset(sets[rule])):
        return next_exclusion.merge(asked, list(sets), (),
                                    ratings or dict.fromkeys(sets, exclusion.TOO_FEW))


class NextSetTests(unittest.TestCase):
    def test_without_a_past_no_rule_leaves_anything_out(self) -> None:
        for game in ("L", "P"):
            for rule in exclusion.registered(game):
                self.assertEqual(exclusion.next_excluded(game, rule, []), frozenset(), rule)
            sets, got = combine.next_draw(game, 5, exclusion.registered(game), [], hand={1})
            self.assertEqual((set().union(*sets.values()), got.excluded, got.relaxed),
                             (set(), {1}, ()))

    def test_the_real_data_check_covers_the_next_draw(self) -> None:
        masks = {rule: [exclusion.excluded("L", rule, [])] for rule in exclusion.registered("L")}
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertTrue(research_check.check_next("L", [[]], masks))
        self.assertIn("下一期排除（5注）: PASS  比對期數=1", said.getvalue())


class MergeTests(unittest.TestCase):
    def test_nothing_to_add_returns_the_very_same_request(self) -> None:
        asked = request(exclude=[1, 2])
        self.assertEqual(merge(asked, {}), (asked, None))
        for sets in ({FIRST: ()}, {FIRST: (1, 2)}):
            got, record = merge(asked, sets)
            self.assertIs(got, asked)
            self.assertEqual(record.added, ())

    def test_added_to_the_excluded_numbers_and_nothing_else_changes(self) -> None:
        asked = request(exclude=[40], include=[3], seed=7)
        before = copy.deepcopy(asked)
        got, record = merge(asked, {LAST: (5, 6), FIRST: (3, 4)})
        self.assertEqual(asked, before)
        self.assertEqual(got, {**before, "exclude": [4, 5, 6, 40]})
        self.assertEqual((record.added, record.spared, record.relaxed), ((4, 5, 6), (3,), ()))
        self.assertEqual([rule for rule, _ in record.sets], [FIRST, LAST])
        self.assertEqual(record.usable, 45)

    def test_a_rule_gives_way_and_the_record_says_so(self) -> None:
        got, record = merge(request(), {FIRST: range(1, 11), LAST: range(11, 31)})
        self.assertEqual((got["exclude"], record.relaxed), (list(range(1, 11)), (LAST,)))
        self.assertTrue(record.feasible)

    def test_hand_typed_numbers_alone_too_many_leaves_the_request(self) -> None:
        asked = request(exclude=list(range(20, 40)))
        got, record = merge(asked, {FIRST: (1,)})
        self.assertIs(got, asked)
        self.assertEqual((record.feasible, record.relaxed), (False, (FIRST,)))

    def test_a_conflict_of_the_users_own_numbers_is_left_to_the_engine(self) -> None:
        asked = request(include=[1], exclude=[1])
        self.assertEqual(merge(asked, {FIRST: (2,)}), (asked, None))


class RatingTests(unittest.TestCase):
    def test_every_rule_is_rated_and_re_verification_demotes(self) -> None:
        for game in ("L", "P"):
            rated, _ = research_view.rule_ratings(game, ((),))
            self.assertEqual(rated, dict.fromkeys(exclusion.registered(game), exclusion.TOO_FEW))
        with mock.patch.object(research_view, "later_ratings",
                               lambda *_: {FIRST: [exclusion.RETIRED]}):
            rated, _ = research_view.rule_ratings("L", ((),))
        self.assertEqual((rated[FIRST], rated[LAST]), (exclusion.RETIRED, exclusion.TOO_FEW))

    def test_a_retired_rule_is_not_applied(self) -> None:
        asked = request()
        ratings = {FIRST: exclusion.RETIRED, LAST: exclusion.NOT_BEYOND_CHANCE}
        got, record = merge(asked, {FIRST: (3,), LAST: (5,)}, ratings)
        self.assertEqual((got["exclude"], [rule for rule, _ in record.sets]), ([5], [LAST]))
        self.assertEqual(merge(asked, {FIRST: (3,)}, ratings), (asked, None))

    def test_what_is_said_follows_the_ratings(self) -> None:
        said = next_exclusion.statement
        self.assertEqual(said(None), next_exclusion.NOT_RATED)
        unproven = {FIRST: exclusion.NOT_BEYOND_CHANCE, LAST: exclusion.RETIRED}
        self.assertEqual(said(unproven), next_exclusion.NONE_SUPPORTED)
        proven = {**unproven, LAST: exclusion.SUPPORTED}
        self.assertNotIn("沒有任何排除規則", said(proven))
        self.assertIn(research_view.describe(LAST), said(proven))
        self.assertNotIn(research_view.describe(FIRST), said(proven))
        for rating, word in ((exclusion.SUPPORTED, "證據成立"),
                             (exclusion.NOT_BEYOND_CHANCE, "未證實有效")):
            record = merge(request(), {LAST: (5,)}, {LAST: rating})[1]
            self.assertIn(word, record.note)


def menu_page() -> None:
    import streamlit as st

    from lotto_studio.ui import next_exclusion
    st.session_state["out"] = next_exclusion.section(
        {"game": "L", "m": 5, "h4_disjoint": True, "conditions": {}})


class MenuTests(unittest.TestCase):
    """The section as it is with usable data, which is not there: availability and ratings are
    patched in and the history stays empty."""

    def test_ratings_in_the_menu_and_no_retired_rule_to_pick(self) -> None:
        rules = exclusion.registered("L")
        ratings = {**dict.fromkeys(rules, exclusion.RETIRED), LAST: exclusion.SUPPORTED}
        worked = mock.Mock(return_value=(ratings, None))
        first, last = map(research_view.describe, (FIRST, LAST))
        with mock.patch.object(local_data, "current", lambda *_, **__: local_data.LocalData()), \
                mock.patch.object(next_exclusion, "unavailable", lambda *_: ""), \
                mock.patch.object(research_view, "rule_ratings", worked), \
                mock.patch.object(combine, "next_excluded", lambda *_: frozenset({7})):
            app = AppTest.from_function(menu_page, default_timeout=180)
            app.session_state["w_research_rules_L"] = [first]  # retired since it was chosen
            app.run()
            self.assertEqual((app.toggle[0].value, worked.call_count), (False, 0))
            self.assertEqual(app.caption[0].value, next_exclusion.NOT_RATED)
            app.toggle[0].set_value(True).run()
            self.assertEqual(app.multiselect[0].options, [f"{last}｜{exclusion.SUPPORTED}"])
            self.assertEqual(app.multiselect[0].value, [])
            self.assertIsNone(app.session_state["out"][1])
            self.assertTrue(any(c.value.startswith(f"「{exclusion.RETIRED}」不可套用") and
                                first in c.value for c in app.caption))
            app.multiselect[0].select(last).run()
            self.assertEqual(app.session_state["out"][0]["exclude"], [7])
            self.assertIn(last, app.caption[0].value)
            app.toggle[0].set_value(False).run()
            self.assertNotIn("exclude", app.session_state["out"][0])
            self.assertEqual(app.multiselect[0].value, [last])
        self.assertEqual(([e.value for e in app.exception], worked.call_count), ([], 1))


class BacktestSettingsTests(unittest.TestCase):
    def test_the_back_test_is_not_given_the_excluded_numbers(self) -> None:
        merged, _ = merge(request(), {FIRST: (3, 4)})
        with mock.patch.object(backtest_view.st, "session_state", {}):
            backtest_view.remember_settings(merged)
            kept = backtest_view._saved_settings("L")
        self.assertEqual((merged["exclude"], kept.get("m")), ([3, 4], 5))
        self.assertNotIn("exclude", kept)


class UnavailableTests(unittest.TestCase):
    def test_disabled_without_data_or_when_the_history_is_not_up_to_date(self) -> None:
        here = local_data.LocalData()
        for data, drawn in ((None, ()), (local_data.LocalData(problem="x"), ()), (here, ())):
            self.assertTrue(next_exclusion.unavailable(data, None, drawn))
        for data, newer, drawn in ((local_data.LocalData(newer_unverified=True), None, ()),
                                   (here, None, None), (here, None, ("2026-01-02",)),
                                   (here, {"date": "2026-01-02"}, ())):
            self.assertEqual(next_exclusion.unavailable(data, newer, drawn),
                             next_exclusion.NOT_UP_TO_DATE)


class SelectionPageTests(unittest.TestCase):
    """No data is configured: the switch is there only with the flag, and changes nothing."""

    def generated(self, flag: str, switched_on: bool = False):
        with mock.patch.dict(os.environ, {pages.RESEARCH_FLAG: flag,
                                          local_data.ENV_VAR: ""}):
            app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180)
            if switched_on:  # as left from a run that had data
                app.session_state["w_research_next_L"] = True
                app.session_state["w_research_rules_L"] = [next_exclusion.describe(FIRST)]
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


if __name__ == "__main__":
    unittest.main()
