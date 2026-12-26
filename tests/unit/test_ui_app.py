"""UI behaviour through streamlit.testing. The only numbers typed in are abstract."""
from __future__ import annotations

import sys
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.domain import CONDITION_IDS, DEFAULT_RELAX_ORDER  # noqa: E402
from lotto_studio.domain.conditions import default_conditions, param_bounds  # noqa: E402
from lotto_studio.domain.games import GAMES  # noqa: E402
from lotto_studio.engine import count_passes, generate as engine_generate  # noqa: E402
from lotto_studio.ui import app as app_module, results  # noqa: E402
from lotto_studio.ui.messages import shortfall  # noqa: E402
from lotto_studio.ui.texts import BUSY_NOTE, FOOTER, NO_DATA_NOTICE, NOT_ENABLED  # noqa: E402

ABSTRACT_PREVIOUS = [1, 2, 3, 4, 5, 6]  # abstract input, not a draw record
NEEDS_DATA = ["S01", "S06", "S07", "S13", "S14"]  # suspended while there is no data


def start(game: str = "L") -> AppTest:
    app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()
    if game != "L":
        app.radio(key="w_game").set_value(game).run()
    return app


def button(app: AppTest, label: str):
    return next(b for b in app.button if b.label == label)


def generate(app: AppTest) -> AppTest:
    button(app, "產生號碼").click()
    return app.run()


def ticket_lines(app: AppTest) -> list[str]:
    return [m.value for m in app.markdown if m.value.startswith("**第 ")]


def walk(node):
    yield node
    for child in getattr(node, "children", {}).values():
        yield from walk(child)


def lock_high_sum(app: AppTest) -> None:
    """A locked sum window that only one 威力彩 ticket at a time can meet."""
    app.checkbox(key="w_P_S03_locked").set_value(True).run()
    app.slider(key="w_P_S03_range").set_range(200, 213).run()


class AppTestCase(unittest.TestCase):
    def assert_clean(self, app: AppTest) -> None:
        self.assertEqual([e.value for e in app.exception], [])

    def assert_footer(self, app: AppTest) -> None:
        self.assertEqual([c.value for c in app.caption].count(FOOTER), 2)  # top and foot

    def test_loads_with_defaults(self) -> None:
        app = start()
        self.assert_clean(app)
        self.assert_footer(app)
        self.assertEqual(app.radio(key="w_game").value, "L")
        self.assertEqual(app.radio(key="w_mode").value, "auto_relax")
        self.assertEqual((app.number_input(key="w_m").value, app.number_input(key="w_m").max), (5, 8))
        for cid in CONDITION_IDS:
            self.assertTrue(app.toggle(key=f"w_L_{cid}_enabled").value, cid)
            self.assertFalse(app.checkbox(key=f"w_L_{cid}_locked").value, cid)
        self.assertEqual(app.number_input(key="w_L_S05_tau").value, 24)
        self.assertEqual(app.session_state["w_L_S05_big"], [2, 3, 4])
        self.assertEqual(app.session_state["relax_order"], list(DEFAULT_RELAX_ORDER))
        self.assertEqual(app.multiselect(key="w_L_previous").value, [])
        self.assertTrue(any("需要上一期號碼" in i.value for i in app.info))

    def test_phone_buttons_are_tall_enough(self) -> None:
        """The heights themselves need a browser; this keeps the rule on every page."""
        app = start()
        for page in app_module.PAGES:
            app.session_state["w_page"] = page
            app.run()
            self.assert_clean(app)
            sheets = [e.proto.body for e in app.get("html")]
            self.assertEqual(sheets, [app_module.TOUCH_STYLE], page)
        self.assertIn("min-height: 44px", sheets[0])

    def test_defaults_without_data_suspend_and_say_so(self) -> None:
        app = generate(start("P"))
        self.assert_clean(app)
        self.assertEqual(len(ticket_lines(app)), 5)
        # suspensions and the check of every condition: nothing was relaxed
        self.assertEqual([list(t.value.columns)[0] for t in app.table], ["條件", "策略"])
        checks = app.table[1].value.set_index("策略")
        self.assertEqual([x.split()[0] for x in checks.index], list(CONDITION_IDS))
        for label, row in checks.iterrows():
            self.assertEqual(row["實際值（①＝第 1 注）"] == "未取得", label.split()[0] in NEEDS_DATA)
        self.assertEqual([x.split()[0] for x in app.table[0].value["條件"]], NEEDS_DATA)
        self.assertTrue(any("不是放寬" in m.value for m in app.markdown))
        self.assertFalse(any("放寬紀錄" in w.value for w in app.warning))

    def test_locked_condition_without_data_stops_the_request(self) -> None:
        app = start("P")
        app.checkbox(key="w_P_S06_locked").set_value(True).run()
        generate(app)
        self.assert_clean(app)
        self.assertEqual(ticket_lines(app), [])
        self.assertIn("DATA_UNAVAILABLE", app.error[0].value)
        self.assertTrue(any("S06 冷熱號需要至少 50 期" in m.value for m in app.markdown))

    def test_saved_records_and_settings_survive_page_switches(self) -> None:
        app = start("P")
        app.number_input(key="w_m").set_value(2).run()
        app.text_input(key="w_seed").set_value("1").run()
        app.toggle(key="w_P_S09_enabled").set_value(False).run()
        generate(app)
        self.assertTrue(all("第二區" in line for line in ticket_lines(app)))
        button(app, "存入我的紀錄").click()
        app.run()
        self.assert_clean(app)
        self.assertEqual(len(app.session_state["records"]), 2)
        self.assertEqual(app.session_state["records"][0]["settings"]["relax_order"],
                         list(DEFAULT_RELAX_ORDER))
        app.segmented_control(key="w_page").set_value("歷史統計").run()
        app.segmented_control(key="w_page").set_value("策略選號").run()
        self.assert_clean(app)
        self.assertEqual(app.radio(key="w_game").value, "P")
        self.assertFalse(app.toggle(key="w_P_S09_enabled").value)
        self.assertEqual(app.number_input(key="w_m").value, 2)
        self.assertEqual(len(app.session_state["records"]), 2)

    def test_manual_previous_draw_is_used_and_labelled(self) -> None:
        app = start("P")
        app.multiselect(key="w_P_previous").set_value(ABSTRACT_PREVIOUS).run()
        generate(app)
        self.assert_clean(app)
        self.assertTrue(ticket_lines(app))
        self.assertEqual([x.split()[0] for x in app.table[0].value["條件"]], ["S06", "S07", "S13"])
        self.assertTrue(any("上期號碼來源：使用者輸入" in c.value for c in app.caption))

    def test_partial_previous_draw_is_refused_with_a_reason(self) -> None:
        app = start("P")
        app.multiselect(key="w_P_previous").set_value(ABSTRACT_PREVIOUS[:3]).run()
        generate(app)
        self.assertEqual(ticket_lines(app), [])
        self.assertIn("INVALID_REQUEST", app.error[0].value)
        self.assertTrue(any("必須剛好 6 個" in m.value for m in app.markdown))

    def test_ticket_cap_follows_the_switches(self) -> None:
        app = start()

        def state() -> tuple[int, int]:
            self.assert_clean(app)
            box = app.number_input(key="w_m")
            return box.value, box.max

        app.toggle(key="w_h4").set_value(False).run()
        self.assertEqual(state(), (5, 50))
        app.number_input(key="w_m").set_value(50).run()
        app.toggle(key="w_h4").set_value(True).run()
        self.assertEqual(state(), (8, 8))
        self.assertTrue(any("調整為目前上限 8" in c.value for c in app.caption))
        app.radio(key="w_game").set_value("P").run()
        self.assertEqual(state(), (6, 6))
        app.toggle(key="w_h4").set_value(False).run()
        self.assertEqual(state(), (6, 8))  # second zone without repeats
        app.toggle(key="w_h6").set_value(False).run()
        self.assertEqual(state(), (6, 50))

    def test_partial_result_shows_numbers_count_and_reason(self) -> None:
        app = start("P")
        app.number_input(key="w_m").set_value(3).run()
        lock_high_sum(app)
        generate(app)
        self.assert_clean(app)
        self.assertEqual(len(ticket_lines(app)), 1)
        warning = next(w.value for w in app.warning if w.value.startswith("部分結果"))
        self.assertIn("要求 3 注，實際 1 注", warning)
        self.assertIn("已證明無解", warning)
        self.assertIn("已證明這是上限", warning)
        self.assertNotIn(BUSY_NOTE, [i.value for i in app.info])  # not a time matter
        self.assertNotIn("maximum", warning)
        order = list(walk(app.main))
        first = next(i for i, n in enumerate(order)
                     if n.type == "markdown" and n.value.startswith("**第 "))
        shown = next(i for i, n in enumerate(order)
                     if n.type == "warning" and n.value.startswith("部分結果"))
        self.assertLess(shown, first)

    def test_unproven_shortfall_is_reported_as_unproven(self) -> None:
        causes, verdict = shortfall(
            "H4 allows at most 6 disjoint tickets, requested 9; stopped by node_limit; "
            "returned 4 of 9 tickets; not proven maximum")
        self.assertIn("未證明已是上限", verdict)
        self.assertEqual(len(causes), 2)
        self.assertIn("節點上限", causes[1])

    def test_relaxation_log_is_above_numbers_and_apart_from_suspensions(self) -> None:
        app = start("P")
        app.number_input(key="w_m").set_value(2).run()
        app.slider(key="w_P_S03_range").set_range(21, 21).run()
        generate(app)
        self.assert_clean(app)
        self.assertEqual(len(ticket_lines(app)), 2)
        self.assertEqual(len(app.table), 4)
        self.assertEqual(list(app.table[0].value.columns), ["條件", "缺少的資料"])
        net = app.table[1].value
        self.assertEqual(list(net.columns), ["策略", "放寬前", "放寬後", "步數"])
        log = app.table[2].value
        self.assertEqual({x: int(n) for x, n in zip(net["策略"], net["步數"])},
                         log["條件"].value_counts().to_dict())
        self.assertEqual(list(log.columns), ["條件", "原值", "新值", "處置"])
        self.assertTrue(any(m.value.startswith("- 原因 1：前一次嘗試無解") for m in app.markdown))
        self.assertTrue(all("（原因 " in x for x in log["處置"]))
        self.assertFalse(set(x.split()[0] for x in log["條件"]) & set(NEEDS_DATA))
        order = list(walk(app.main))
        last_table = [i for i, n in enumerate(order) if n.type in ("table", "arrow_table")][2]
        first = next(i for i, n in enumerate(order)
                     if n.type == "markdown" and n.value.startswith("**第 "))
        self.assertLess(last_table, first)

    def test_strict_mode_without_solution_shows_no_numbers(self) -> None:
        app = start("P")
        app.radio(key="w_mode").set_value("strict").run()
        app.slider(key="w_P_S03_range").set_range(200, 213).run()
        app.number_input(key="w_m").set_value(3).run()
        generate(app)
        self.assert_clean(app)
        self.assertEqual(ticket_lines(app), [])
        self.assertIn("INFEASIBLE", app.error[0].value)
        self.assertTrue(any("可以調整" in m.value for m in app.markdown))

    def test_size_ratio_choices(self) -> None:
        app = start("P")
        app.session_state["w_P_S05_big"] = [3]
        app.run()
        generate(app)
        self.assert_clean(app)
        row = app.table[1].value.set_index("策略").loc["S05 大小比例"]
        self.assertIn("允許的大：小比例 3:3", row["設定值"])
        self.assertEqual([x[2:] for x in row["實際值（①＝第 1 注）"].split()], ["3:3"] * 5)
        app.session_state["w_P_S05_big"] = []
        app.run()
        generate(app)
        self.assertIn("INVALID_REQUEST", app.error[0].value)
        self.assertTrue(any("請至少選 1 種" in m.value for m in app.markdown))

    def test_custom_window_and_order_reach_the_request(self) -> None:
        with mock.patch("lotto_studio.ui.selection.generate", wraps=engine_generate) as engine:
            app = start("P")
            app.selectbox(key="w_P_S06_Wsel").set_value(-1).run()
            app.number_input(key="w_P_S06_Wcustom").set_value(321).run()
            app.selectbox(key="w_order_pick").set_value("S03").run()
            button(app, "移到最前").click()
            app.run()
            button(app, "下移").click()
            app.run()
            self.assert_clean(app)
            self.assertEqual(engine.call_count, 0)  # settings alone never generate
            generate(app)
            sent = engine.call_args.args[0]
            self.assertEqual(sent["conditions"]["S06"]["params"]["W"], 321)
            self.assertEqual(sent["relax_order"][:2], ["S13", "S03"])
            app.selectbox(key="w_P_S06_Wsel").set_value(0).run()
            self.assertEqual(engine.call_count, 1)  # a changed setting does not regenerate
            stale = next(w.value for w in app.warning if "設定已變更" in w.value)
            self.assertIn("依先前設定", stale)
            self.assertIn("已變更：S06 冷熱號", stale)
            self.assertTrue(app.success[0].value.startswith("依先前設定｜"))
            button(app, "還原原順序").click()
            app.run()
            self.assertEqual(app.session_state["relax_order"], list(DEFAULT_RELAX_ORDER))

    def test_no_generation_or_counting_without_a_button(self) -> None:
        with mock.patch("lotto_studio.ui.selection.generate", wraps=engine_generate) as engine, \
                mock.patch("lotto_studio.ui.pass_ratio.count_passes", wraps=count_passes) as count:
            app = start("P")
            app.number_input(key="w_m").set_value(3).run()
            app.segmented_control(key="w_page").set_value("歷史統計").run()
            app.segmented_control(key="w_page").set_value("策略選號").run()
            self.assertEqual((engine.call_count, count.call_count), (0, 0))

    def test_every_parameter_is_on_the_page_and_none_is_collapsed(self) -> None:
        for code, game in GAMES.items():
            app = start(code)
            inside = {id(n) for box in app.expander for n in walk(box)}
            shown = {n.key for n in walk(app.main)
                     if id(n) not in inside and getattr(n, "key", None)}
            for cid, condition in default_conditions(game).items():
                prefix = f"w_{code}_{cid}_"
                for name in ("enabled", "locked", *condition.params):
                    key = prefix + ("Wsel" if (cid, name) == ("S06", "W") else name)
                    self.assertIn(key, shown)
                for name, (low, high) in param_bounds(game, cid).items():
                    boxes = [b for b in [*app.number_input, *app.slider] if b.key == prefix + name]
                    for box in boxes:
                        self.assertEqual((box.min, box.max), (low, high), prefix + name)

    def test_untouched_settings_are_the_engine_defaults(self) -> None:
        with mock.patch("lotto_studio.ui.selection.generate",
                        side_effect=lambda request: engine_generate({})) as engine:
            for code, game in GAMES.items():
                app = generate(start(code))
                self.assert_clean(app)
                sent = engine.call_args.args[0]
                self.assertEqual(sent["conditions"], {
                    cid: c.to_dict() for cid, c in default_conditions(game).items()})

    def test_settings_are_restored_but_not_the_typed_draw_and_seed(self) -> None:
        app = start("P")
        app.number_input(key="w_m").set_value(2).run()
        app.radio(key="w_mode").set_value("strict").run()
        app.toggle(key="w_h6").set_value(False).run()
        app.slider(key="w_P_S03_range").set_range(100, 120).run()
        app.toggle(key="w_P_S09_enabled").set_value(False).run()
        app.checkbox(key="w_P_S02_locked").set_value(True).run()
        app.text_input(key="w_seed").set_value("5").run()
        app.multiselect(key="w_P_previous").set_value(ABSTRACT_PREVIOUS).run()
        button(app, "恢復預設值").click()
        app.run()
        self.assert_clean(app)
        self.assertEqual((app.number_input(key="w_m").value, app.radio(key="w_mode").value,
                          app.toggle(key="w_h6").value), (5, "auto_relax", True))
        self.assertEqual(app.slider(key="w_P_S03_range").value, GAMES["P"].sum_default)
        self.assertTrue(app.toggle(key="w_P_S09_enabled").value)
        self.assertFalse(app.checkbox(key="w_P_S02_locked").value)
        self.assertEqual(app.text_input(key="w_seed").value, "5")
        self.assertEqual(app.multiselect(key="w_P_previous").value, ABSTRACT_PREVIOUS)

    def test_card_states_follow_the_settings_without_solving(self) -> None:
        with mock.patch("lotto_studio.ui.selection.generate", wraps=engine_generate) as engine:
            app = start("P")
            app.toggle(key="w_P_S09_enabled").set_value(False).run()
            app.checkbox(key="w_P_S06_locked").set_value(True).run()
            app.checkbox(key="w_P_S02_locked").set_value(True).run()
            badges = [m.value for m in app.markdown if "-badge[" in m.value]
            self.assertEqual(len(badges), len(CONDITION_IDS))
            by_id = dict(zip(CONDITION_IDS, badges))
            self.assertIn("停用", by_id["S09"])
            self.assertIn("會停止選號", by_id["S06"])
            self.assertIn("本次暫停", by_id["S07"])
            self.assertIn("鎖定", by_id["S02"])
            app.session_state["w_P_S05_big"] = []
            app.run()
            self.assertTrue(any("設定不合法" in w.value and "S05" in w.value for w in app.warning))
            self.assertEqual(engine.call_count, 0)

    def test_result_reports_time_nodes_and_coverage(self) -> None:
        app = generate(start("P"))
        response = app.session_state["last_result"][1]
        shown = {m.label: m.value for m in app.metric}
        self.assertRegex(shown["求解時間"], r"^\d+\.\d\d 秒$")
        self.assertEqual(shown["搜尋節點"], f"{response.diagnostics.nodes:,}")
        self.assertEqual((shown["覆蓋號碼"], shown["兩注最多重疊"], shown["第二區覆蓋"]),
                         ("30／38", "0 個", "5／8"))
        self.assertTrue(any(f"亂數種子：{response.seed}" in c.value for c in app.caption))
        # a result kept without its timing says so instead of making one up
        app.session_state["last_result"] = app.session_state["last_result"][:2]
        app.run()
        self.assert_clean(app)
        self.assertEqual({m.label: m.value for m in app.metric}["求解時間"], "未取得")

    def test_values_carry_the_ticket_number(self) -> None:
        text = results._numbered([str(i) for i in range(1, 51)])
        for index, item in enumerate(text.split(), 1):
            self.assertEqual((unicodedata.numeric(item[0]), item[2:]), (index, str(index)))

    def test_disabled_condition_shows_locked_out_controls(self) -> None:
        app = start()
        app.toggle(key="w_L_S09_enabled").set_value(False).run()
        self.assert_clean(app)
        self.assertTrue(app.checkbox(key="w_L_S09_locked").disabled)
        self.assertTrue(app.number_input(key="w_L_S09_M").disabled)
        self.assertFalse(app.number_input(key="w_L_S01_r").disabled)

    def test_prize_check_uses_only_typed_numbers(self) -> None:
        app = start()
        app.segmented_control(key="w_page").set_value("歷史對獎").run()
        self.assert_clean(app)
        self.assert_footer(app)
        self.assertEqual(app.multiselect(key="w_prize_L_main").value, [])
        self.assertIsNone(app.selectbox(key="w_prize_L_extra").value)
        self.assertEqual(len(app.table), 0)
        # abstract tickets and an abstract "draw", not draw records
        app.session_state["records"] = [
            {"game": "L", "main": [1, 2, 3, 4, 5, 6], "second": None,
             "seed": None, "previous_source": None},
            {"game": "P", "main": [1, 2, 3, 4, 5, 6], "second": 1,
             "seed": None, "previous_source": None},
        ]
        app.multiselect(key="w_prize_L_main").set_value([1, 2, 3, 10, 11, 12]).run()
        self.assertEqual(len(app.table), 0)
        app.selectbox(key="w_prize_L_extra").set_value(4).run()
        self.assert_clean(app)
        shown = app.table[0].value.to_dict("records")
        self.assertEqual(shown, [{"注": 1, "號碼": "01 02 03 04 05 06", "第一區命中": 3,
                                  "含特別號": "是", "獎級": "獎級規則尚未驗證"}])
        # the typed numbers survive a visit to another page
        app.segmented_control(key="w_page").set_value("歷史統計").run()
        app.segmented_control(key="w_page").set_value("歷史對獎").run()
        self.assert_clean(app)
        self.assertEqual(app.selectbox(key="w_prize_L_extra").value, 4)
        self.assertEqual(len(app.table), 1)

    def test_prize_tier_needs_a_verified_period(self) -> None:
        app = start()
        app.segmented_control(key="w_page").set_value("歷史對獎").run()
        self.assertEqual(app.text_input(key="w_prize_L_period").value, "")  # never prefilled
        # abstract ticket and abstract "draw", not draw records
        app.session_state["records"] = [
            {"game": "L", "main": [1, 2, 3, 4, 5, 6], "second": None,
             "seed": None, "previous_source": None}]
        app.multiselect(key="w_prize_L_main").set_value([1, 2, 3, 10, 11, 12]).run()
        app.selectbox(key="w_prize_L_extra").set_value(4).run()

        def shown() -> tuple[str, list[str], list[str]]:
            self.assert_clean(app)
            return (app.table[0].value["獎級"].iloc[0], [w.value for w in app.warning],
                    [e.value for e in app.error])

        tier, warnings, errors = shown()
        self.assertEqual((tier, errors), ("獎級規則尚未驗證", []))
        self.assertIn("未輸入開獎期別", warnings[0])
        app.text_input(key="w_prize_L_period").set_value("112000001").run()
        self.assertEqual(shown(), ("陸獎", [], []))  # three numbers plus the special number
        self.assertTrue(any("限期加碼" in c.value for c in app.caption))
        app.text_input(key="w_prize_L_period").set_value("113000001").run()
        self.assertEqual(shown(), ("陸獎", [], []))
        self.assertTrue(any("規則版本日期 2024-01-01" in i.value and "最後核對日 2026-12-25" in i.value
                            and "變更以中信銀行公告為準" in i.value for i in app.info))
        app.text_input(key="w_prize_L_period").set_value("112000117").run()  # in no table
        tier, warnings, errors = shown()
        self.assertEqual((tier, errors), ("獎級規則尚未驗證", []))
        self.assertIn("112000117 不在已核實範圍", warnings[0])
        app.text_input(key="w_prize_L_period").set_value("11x").run()
        tier, warnings, errors = shown()
        self.assertEqual(tier, "獎級規則尚未驗證")
        self.assertIn("格式不正確", errors[0])
        self.assertIn("格式不正確", warnings[0])
        # the period belongs to its game
        app.radio(key="w_prize_game").set_value("P").run()
        self.assertEqual(app.text_input(key="w_prize_P_period").value, "")

    def test_prize_table_is_paged(self) -> None:
        app = start()
        app.segmented_control(key="w_page").set_value("歷史對獎").run()
        # abstract tickets and an abstract "draw", not draw records
        app.session_state["records"] = [
            {"game": "L", "main": [1, 2, 3, 4, 5, 6], "second": None,
             "seed": None, "previous_source": None}] * 1000
        app.multiselect(key="w_prize_L_main").set_value([1, 2, 3, 10, 11, 12]).run()
        app.selectbox(key="w_prize_L_extra").set_value(4).run()
        self.assert_clean(app)
        self.assertEqual(list(app.table[0].value["注"]), list(range(1, 51)))
        app.number_input(key="w_prize_page").set_value(20).run()
        self.assert_clean(app)
        self.assertEqual(list(app.table[0].value["注"]), list(range(951, 1001)))
        # fewer records than the chosen page: fall back to the last page
        app.session_state["records"] = app.session_state["records"][:60]
        app.run()
        self.assert_clean(app)
        self.assertEqual(list(app.table[0].value["注"]), list(range(51, 61)))

    def test_other_pages_have_no_figures(self) -> None:
        app = start()
        for page in ("歷史統計", "策略回測", "資料健康"):
            with self.subTest(page=page):
                app.segmented_control(key="w_page").set_value(page).run()
                self.assert_clean(app)
                self.assert_footer(app)
                info = [i.value for i in app.info if i.value != NO_DATA_NOTICE]
                self.assertTrue(info)
                self.assertTrue(all(x.startswith(NOT_ENABLED) for x in info))
                self.assertEqual(ticket_lines(app), [])
                self.assertEqual(len(app.dataframe) + len(app.table), 0)


if __name__ == "__main__":
    unittest.main()
