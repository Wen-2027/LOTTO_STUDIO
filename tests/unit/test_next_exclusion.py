"""T-187: research exclusions for the next draw. No draw is made up: the number sets patched in
below are parameters chosen here (what a rule would leave out), as in test_combine."""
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
from lotto_studio.ui import local_data, next_exclusion, pages  # noqa: E402

FIRST, LAST = exclusion.registered("L")[0], exclusion.registered("L")[-1]


def request(**more) -> dict:
    return {"game": "L", "m": 5, "h4_disjoint": True, "conditions": {}, **more}


def merge(asked: dict, sets: dict):
    with mock.patch.object(combine, "next_excluded",
                           lambda game, rule, segment: frozenset(sets[rule])):
        return next_exclusion.merge(asked, list(sets), ())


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
