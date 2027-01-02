"""UI behaviour through streamlit.testing. No draw is typed in or loaded (D-086)."""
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
from lotto_studio.domain.conditions import S06_MAX_W, S06_MIN_W, default_conditions, param_bounds  # noqa: E402
from lotto_studio.domain import models  # noqa: E402
from lotto_studio.domain.games import GAMES  # noqa: E402
from lotto_studio.engine import count_passes, generate as engine_generate  # noqa: E402
from lotto_studio.ui import (analysis, app as app_module, charts, panel, results,  # noqa: E402
                             selection)
from lotto_studio.ui.messages import shortfall  # noqa: E402
from lotto_studio.ui.texts import (BUSY_NOTE, CUSTOM_WINDOW, DOWNLOAD_HINT, FOOTER,  # noqa: E402
                                    NO_DATA_NOTICE, NOT_ENABLED)

NEEDS_DATA = ["S01", "S06", "S07", "S13", "S14"]  # suspended while there is no data


def page(app: AppTest, name: str) -> AppTest:
    return app.segmented_control(key="w_page").set_value(name).run()


def layer(app: AppTest, name: str) -> AppTest:
    return app.segmented_control(key="w_layer").set_value(name).run()


def start(game: str = "L", mode: str = "advanced") -> AppTest:
    app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180).run()
    if mode != "simple":
        layer(app, mode)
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


# the fixed bar's rules: a narrow window, and a touch screen of any size and way up (T-268)
PHONE_BAR = "(max-width: 640px), (pointer: coarse)"


def media_rules(query: str) -> str:
    """The rules inside the one @media block with exactly this query."""
    head, tail = app_module.TOUCH_STYLE.split(f"@media {query} {{")
    depth = 1
    for index, char in enumerate(tail):
        depth += {"{": 1, "}": -1}.get(char, 0)
        if not depth:
            return tail[:index]
    raise AssertionError(f"unclosed @media {query}")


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
        self.assertEqual((app.number_input(key="w_m").value, app.number_input(key="w_m").label), (5, "注數（目前上限 8）"))
        for cid in CONDITION_IDS:
            self.assertTrue(app.toggle(key=f"w_L_{cid}_enabled").value, cid)
            self.assertFalse(app.checkbox(key=f"w_L_{cid}_locked").value, cid)
        self.assertEqual(app.number_input(key="w_L_S05_tau").value, 24)
        self.assertEqual(app.session_state["w_L_S05_big"], [2, 3, 4])
        self.assertTrue(any("需要上一期號碼" in i.value for i in app.info))
        page(app, "設定")
        self.assert_clean(app)
        self.assertEqual(app.session_state["relax_order"], list(DEFAULT_RELAX_ORDER))
        self.assertEqual(app.multiselect(key="w_L_previous").value, [])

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

    def test_phone_rule_enlarges_the_small_close_buttons(self) -> None:
        """T-90: sizes need a browser; this only keeps the rules."""
        for rule in ('[data-testid="stMultiSelect"] [data-tag] button',
                     '[data-testid="stToast"] button',
                     '[data-testid="stElementToolbar"] button::after'):
            self.assertIn(rule, app_module.TOUCH_STYLE)

    def test_phone_text_sizes_stay(self) -> None:
        """T-229, T-235: rendered sizes need a browser; this keeps the rules in their queries."""
        root = ":root { font-size: 16px; }"  # body 16px, small print 14px
        self.assertIn(root, media_rules("(max-width: 640px), (pointer: coarse)"))
        self.assertEqual(app_module.TOUCH_STYLE.count(":root"), 1)
        self.assertIn('[data-testid="stBottom"] p { font-size: 0.875rem;',
                      media_rules(PHONE_BAR))

    def test_phone_action_bar_stays_low(self) -> None:
        """T-35: heights and overlap need a browser; this keeps the rules: nothing in the bar
        is cut or scrolls by itself, and blank room is left for the platform's controls."""
        rules = media_rules(PHONE_BAR)
        for rule in ("padding-bottom: 48px;", "min-height: 44px; min-width: 44px;",
                     '[data-testid="stMarkdownContainer"] { margin-bottom: 0; }'):
            self.assertIn(rule, rules)
        for word in ("max-height", "overflow", "display: none"):
            self.assertNotIn(word, rules)

    def test_phone_on_its_side_gets_the_low_bar(self) -> None:
        """T-251, T-268, T-35: heights and overflow need a browser; this keeps a touch screen
        wider than 640px (a phone on its side, a tablet) under the rules that give 44px links,
        and a short one with the blank room beside the bar's content."""
        self.assertIn('[data-testid="stBottom"] a { display: inline-flex;', media_rules(PHONE_BAR))
        self.assertIn("padding-bottom: 16px; padding-right: 10rem;", media_rules(
            "(pointer: coarse) and (orientation: landscape) and (max-height: 500px)"))

    def test_the_bar_holds_no_summary_and_links_to_it(self) -> None:
        """T-35: the whole summary is on the page; the bar says only what data keeps from
        running, and its link lands on the summary's heading."""
        app = generate(start("P"))
        self.assert_clean(app)
        bar = [m.value for m in app.get("bottom")[0].get("markdown")]
        self.assertIn(f"(#{selection.IN_EFFECT})", bar[0])
        self.assertEqual(bar[1:], ["缺資料本次不執行：S01、S06、S07、S13、S14"])
        self.assertIn(selection.IN_EFFECT, [h.proto.anchor for h in app.subheader])
        self.assertTrue(any(m.value.startswith("威力彩｜") for m in app.markdown))

    def test_number_cells_use_the_small_print_size(self) -> None:
        """T-244: the specification only; widths were measured in a browser. A note too wide
        for a cell keeps the smaller size."""
        cells = {x: {"fill": charts.EMPTY, "ink": charts.INK, "note": note}
                 for x, note in enumerate(("·", "注1", "10次", "未出現"), 1)}
        with mock.patch.object(charts, "st") as page:
            charts.board(cells, (), "")
        spec = page.vega_lite_chart.call_args.args[0]
        self.assertEqual([row["size"] for row in spec["data"]["values"]], [14, 14, 14, 11])
        number, note = spec["layer"][1:]
        self.assertEqual((number["mark"]["fontSize"], note["mark"]["fontSize"]), (14, 14))
        self.assertEqual(note["encoding"]["size"],
                         {"field": "size", "type": "quantitative", "scale": None})

    def test_print_leaves_out_the_fixed_bar(self) -> None:
        """T-231, T-235: the printed page needs a browser; this keeps the rule."""
        self.assertIn('[data-testid="stBottom"] { display: none; }', media_rules("print"))

    def test_a_multiselect_keeps_its_height_on_blur(self) -> None:
        """T-208: the shift needs a browser; this keeps the rule, for every width."""
        always = app_module.TOUCH_STYLE.split("@media")[0]
        self.assertIn('[data-testid="stMultiSelect"] input { min-width: 3rem; }', always)

    def test_every_download_says_what_a_restart_does_to_it(self) -> None:
        """T-115: the link of an old page is dead and the click never reaches the server."""
        def hints(app: AppTest) -> int:
            self.assert_clean(app)
            return [c.value for c in app.caption].count(DOWNLOAD_HINT)

        app = start()
        self.assertEqual(hints(app), 0)  # no records yet: nothing to download
        generate(app)
        button(app, "存入我的紀錄").click()
        app.run()
        self.assertEqual(hints(app), 1)
        self.assertEqual(hints(page(app, "我的購號")), 1)
        self.assertEqual(hints(page(app, "設定")), 1)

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
        self.assertIn("資料不足", app.error[0].value)
        self.assertTrue(any("S06 冷熱號需要至少 50 期" in m.value for m in app.markdown))

    def test_saved_records_and_settings_survive_page_switches(self) -> None:
        app = start("P")
        app.number_input(key="w_m").set_value(2).run()
        page(app, "設定").text_input(key="w_seed").set_value("1").run()
        page(app, "策略選號")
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

    def test_ticket_cap_follows_the_switches(self) -> None:
        app = start()

        def state() -> tuple[int, int]:
            self.assert_clean(app)
            box = app.number_input(key="w_m")
            return box.value, int(box.label.split("上限 ")[1].rstrip("）"))

        def over(limit: int) -> None:  # the box has no max: a larger number is brought back
            app.number_input(key="w_m").set_value(limit + 1).run()
            self.assertEqual(state(), (limit, limit))

        app.toggle(key="w_h4").set_value(False).run()
        self.assertEqual(state(), (5, 50))
        app.number_input(key="w_m").set_value(50).run()
        app.toggle(key="w_h4").set_value(True).run()
        self.assertEqual(state(), (8, 8))
        self.assertTrue(any("調整為目前上限 8" in c.value for c in app.caption))
        over(8)
        app.radio(key="w_game").set_value("P").run()
        self.assertEqual(state(), (6, 6))
        over(6)
        app.toggle(key="w_h4").set_value(False).run()
        self.assertEqual(state(), (6, 8))  # second zone without repeats
        over(8)
        app.toggle(key="w_h6").set_value(False).run()
        self.assertEqual(state(), (8, 50))
        over(50)

    def test_a_typed_number_above_the_limit_is_capped_and_said(self) -> None:
        """T-109: the old value must not stay silently; the request of the same run is held
        to the limit too, so no invalid-settings warning appears."""
        app = start()

        def typed(key: str, value: int, limit: int, name: str) -> None:
            app.number_input(key=key).set_value(value).run()
            self.assert_clean(app)
            self.assertEqual(app.number_input(key=key).value, limit, key)
            self.assertIn(f"{name}已調整為目前上限 {limit}。", [c.value for c in app.caption])
            # hot_n + cold_n and cmax <= W are rules of their own, said by the engine
            self.assertFalse([w.value for w in app.warning if "設定不合法" in w.value
                              and not any(rule in w.value for rule in ("合計", "統計期數"))], key)

        typed("w_m", 999, 8, "注數")
        game = GAMES["L"]
        for cid, condition in default_conditions(game).items():
            for name in condition.params:
                key = f"w_L_{cid}_{name}"
                if key not in [box.key for box in app.number_input]:
                    continue
                high = param_bounds(game, cid)[name][1]
                label = app.number_input(key=key).label
                typed(key, high + 1, high, label)
                app.number_input(key=key).set_value(condition.params[name]).run()
        app.selectbox(key="w_L_S06_Wsel").set_value(CUSTOM_WINDOW).run()
        typed("w_L_S06_Wcustom", S06_MAX_W + 1, S06_MAX_W, "自訂期數")

    def test_a_typed_number_below_the_limit_is_raised_and_said(self) -> None:
        """T-142: as above, for the lower limit; other pages read the raised value too."""
        app = start()

        def typed(key: str, limit: int, name: str) -> None:
            app.number_input(key=key).set_value(limit - 1).run()
            self.assert_clean(app)
            self.assertEqual(app.number_input(key=key).value, limit, key)
            self.assertIn(f"{name}已調整為下限 {limit}。", [c.value for c in app.caption])
            # range against hot_n + cold_n and cmax <= W are rules of their own
            self.assertFalse([w.value for w in app.warning if "設定不合法" in w.value
                              and not any(rule in w.value for rule in ("合計", "統計期數"))], key)

        typed("w_m", 1, "注數")
        game = GAMES["L"]
        for cid, condition in default_conditions(game).items():
            for name in condition.params:
                key = f"w_L_{cid}_{name}"
                if key not in [box.key for box in app.number_input]:
                    continue
                low = param_bounds(game, cid)[name][0]
                typed(key, low, app.number_input(key=key).label)
                app.number_input(key=key).set_value(condition.params[name]).run()
        app.selectbox(key="w_L_S06_Wsel").set_value(CUSTOM_WINDOW).run()
        typed("w_L_S06_Wcustom", S06_MIN_W, "自訂期數")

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

    def test_an_unproven_shortfall_of_a_real_run(self) -> None:
        response = engine_generate({"game": "P", "m": 3, "seed": 1, "node_limit": 1})
        causes, verdict = shortfall(response.shortfall_reason)
        self.assertIn("未證明已是上限", verdict)
        self.assertTrue(any("節點上限" in cause for cause in causes))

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
        self.assertIn("無解", app.error[0].value)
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
        self.assertIn("設定有誤", app.error[0].value)
        self.assertTrue(any("請至少選 1 種" in m.value for m in app.markdown))

    def test_custom_window_and_order_reach_the_request(self) -> None:
        with mock.patch("lotto_studio.ui.selection.generate", wraps=engine_generate) as engine:
            app = start("P")
            app.selectbox(key="w_P_S06_Wsel").set_value(-1).run()
            app.number_input(key="w_P_S06_Wcustom").set_value(321).run()
            page(app, "設定").selectbox(key="w_order_pick").set_value("S03").run()
            button(app, "移到最前").click()
            app.run()
            button(app, "下移").click()
            app.run()
            page(app, "策略選號")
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
            button(page(app, "設定"), "還原原順序").click()
            app.run()
            self.assertEqual(app.session_state["relax_order"], list(DEFAULT_RELAX_ORDER))

    def test_a_result_of_the_other_game_is_folded_away(self) -> None:
        """T-121: after a change of game the old result is not on the page; it comes back
        with its game and the saved records stay."""
        app = generate(start("P"))
        shown = ticket_lines(app)
        button(app, "存入我的紀錄").click()
        app.run()
        app.radio(key="w_game").set_value("L").run()
        self.assert_clean(app)
        self.assertEqual(ticket_lines(app), [])
        self.assertEqual([*app.success, *app.error], [])
        self.assertFalse(any("依先前設定" in w.value for w in app.warning))
        self.assertTrue(any("威力彩的上一次結果已收起" in c.value for c in app.caption))
        self.assertEqual(len(app.session_state["records"]), 5)
        app.radio(key="w_game").set_value("P").run()
        self.assertEqual(ticket_lines(app), shown)
        self.assertFalse(any("結果已收起" in c.value for c in app.caption))

    def test_no_generation_or_counting_without_a_button(self) -> None:
        with mock.patch("lotto_studio.ui.selection.generate", wraps=engine_generate) as engine, \
                mock.patch("lotto_studio.ui.pass_ratio.count_passes", wraps=count_passes) as count:
            app = start("P")
            app.number_input(key="w_m").set_value(3).run()
            app.segmented_control(key="w_page").set_value("歷史統計").run()
            app.segmented_control(key="w_page").set_value("策略選號").run()
            self.assertEqual((engine.call_count, count.call_count), (0, 0))

    def test_the_advanced_layer_holds_every_parameter_folded(self) -> None:
        for code, game in GAMES.items():
            app = start(code)
            folded = {n.key for box in app.expander for n in walk(box) if getattr(n, "key", None)}
            for cid, condition in default_conditions(game).items():
                prefix = f"w_{code}_{cid}_"
                for name in ("enabled", "locked", *condition.params):
                    key = prefix + ("Wsel" if (cid, name) == ("S06", "W") else name)
                    self.assertIn(key, folded)
                for name, (low, high) in param_bounds(game, cid).items():
                    for box in [b for b in app.slider if b.key == prefix + name]:
                        self.assertEqual((box.min, box.max), (low, high), prefix + name)
                    # a number box has no bound of its own: capped_input holds it (T-109, T-142)
                    if any(b.key == prefix + name for b in app.number_input):
                        app.number_input(key=prefix + name).set_value(low - 1).run()
                        self.assertEqual(app.number_input(key=prefix + name).value, low,
                                         prefix + name)

    def test_the_simple_layer_has_at_most_eight_main_controls(self) -> None:
        """Page navigation is not counted; the second zone is one folded control."""
        kinds = ("segmented_control", "radio", "number_input", "selectbox", "multiselect",
                 "toggle", "checkbox", "slider", "text_input", "button")
        for code in GAMES:
            app = start(code, "simple")
            self.assert_clean(app)
            folded = {id(n) for box in app.expander for n in walk(box)}
            settings_file = {n.key for box in app.expander if "設定檔" in box.label
                             for n in walk(box) if getattr(n, "key", None)}
            shown = [n for n in walk(app._tree) if n.type in kinds and id(n) not in folded
                     and n.key != "w_page" and n.key not in settings_file]
            keys = [n.key or n.label for n in shown if not str(n.key).startswith("w_bt")]
            second = 1 if code == "P" else 0      # the folded second zone
            self.assertLessEqual(len([k for k in keys if k not in ("import_file",)]) + second, 8,
                                 keys)

    def test_a_setting_stays_in_effect_when_its_layer_is_not_drawn(self) -> None:
        with mock.patch("lotto_studio.ui.selection.generate", wraps=engine_generate) as engine:
            app = start("P")
            app.toggle(key="w_P_S09_enabled").set_value(False).run()
            app.radio(key="w_mode").set_value("strict").run()
            app.toggle(key="w_h6").set_value(False).run()
            layer(app, "simple")
            self.assert_clean(app)
            generate(app)
            sent = engine.call_args.args[0]
            self.assertEqual((sent["conditions"]["S09"], sent["mode"], sent["h6_second_disjoint"]),
                             ({"enabled": False}, "strict", False))
            self.assertNotIn("include", sent)
            self.assertEqual(app.selectbox(key="w_preset").value, "custom")
            self.assertTrue(any("嚴格" in m.value and "H6 關" in m.value for m in app.markdown))

    def test_the_summary_names_what_is_set_on_other_layers(self) -> None:
        """L-A07 PR 181 P2: a setting out of sight must not act unseen."""
        def summary(app: AppTest) -> str:
            return next(m.value for m in app.markdown if m.value.startswith("威力彩｜"))

        app = start("P")
        for word in ("種子", "上期：手動", "放寬順序", "停用", "鎖定"):
            self.assertNotIn(word, summary(app))
        app.toggle(key="w_P_S09_enabled").set_value(False).run()
        app.checkbox(key="w_P_S02_locked").set_value(True).run()
        page(app, "設定").text_input(key="w_seed").set_value("5").run()
        app.selectbox(key="w_order_pick").set_value("S03").run()
        button(app, "移到最前").click()
        app.run()
        layer(page(app, "策略選號"), "simple")
        self.assert_clean(app)
        for word in ("停用 S09", "鎖定 S02", "種子 5", "放寬順序：自訂"):
            self.assertIn(word, summary(app))

    def test_the_summary_shortens_a_long_number_list(self) -> None:
        """T-206: the bar is fixed over the page; the control keeps the whole list."""
        def summary(app: AppTest) -> str:
            return next(m.value for m in app.markdown if m.value.startswith("大樂透｜"))

        app = start("L", "simple")
        app.multiselect(key="w_L_exclude").set_value(list(range(1, 11))).run()
        self.assertIn("排除 1、2、3、4、5、6、7、8、9、10", summary(app))
        self.assertNotIn("…", summary(app))
        app.multiselect(key="w_L_exclude").set_value(list(range(1, 41))).run()
        self.assert_clean(app)
        self.assertIn("排除 1、2、3、4、5、6、7、8、9、10…等 40 個", summary(app))
        self.assertNotIn("、11", summary(app))
        self.assertEqual(app.multiselect(key="w_L_exclude").value, list(range(1, 41)))

    def test_every_setting_that_can_change_has_a_name(self) -> None:
        """T-207: else the "已變更：" warning is left empty."""
        self.assertEqual(selection.changed_settings({"previous_from": "none", "conditions": {}},
                                                    {"conditions": {}}), ["上期判定"])
        unnamed = models._REQUEST_KEYS - set(selection._SETTING_NAMES)
        self.assertEqual(unnamed, {"conditions", "node_limit", "time_limit_ms"})

    def test_the_summary_tells_switched_on_from_run_when_data_are_missing(self) -> None:
        """L-A00 8117375816: without history "14／14" must not read as fourteen run."""
        def summary(app: AppTest) -> str:
            return next(m.value for m in app.markdown if m.value.startswith("威力彩｜"))

        app = start("P", "simple")
        self.assert_clean(app)
        self.assertIn("策略開啟 14／14", summary(app))
        self.assertIn("缺資料本次不執行：S01、S06、S07、S13、S14", summary(app))
        layer(app, "advanced")
        app.checkbox(key="w_P_S07_locked").set_value(True).run()
        self.assertIn("缺資料且鎖定：S07（會停止選號）", summary(app))
        for cid in ("S01", "S06", "S07", "S13", "S14"):
            app.toggle(key=f"w_P_{cid}_enabled").set_value(False).run()
        self.assert_clean(app)
        self.assertNotIn("缺資料", summary(app))

    def test_excluded_tails_become_excluded_numbers(self) -> None:
        for n in (49, 38):
            for mask in range(1 << 10):     # every set of tails
                tails = [d for d in range(10) if mask >> d & 1]
                got = panel.tail_numbers(n, tails)
                self.assertEqual(got, sorted(set(got)))
                self.assertTrue(all((a in got) == (a % 10 in tails) for a in range(1, n + 1)))

        def summary(app: AppTest) -> str:
            return next(m.value for m in app.markdown if m.value.startswith("威力彩｜"))

        app = start("P")
        app.multiselect(key="w_P_exclude").set_value([2]).run()
        app.multiselect(key="w_P_tails").set_value([1, 0]).run()
        layer(app, "simple")                # kept and named while the control is out of sight
        self.assertIn("排除尾數 0、1｜排除 2", summary(app))
        button(app, "產生號碼").click()
        app.run()
        self.assert_clean(app)
        request, response = app.session_state["last_result"][:2]
        self.assertEqual(request["exclude"], [1, 2, 10, 11, 20, 21, 30, 31])
        self.assertTrue(response.tickets)
        for ticket in response.tickets:
            self.assertFalse(set(ticket.main) & set(request["exclude"]))
        app.multiselect(key="w_P_include").set_value([3, 11]).run()
        self.assertTrue(any("必選號 11 的尾數" in w.value for w in app.warning))
        page(app, "設定")
        button(app, "恢復預設值").click()
        app.run()
        page(app, "策略選號")
        self.assert_clean(app)
        self.assertNotIn("排除", summary(app))

    def test_presets_apply_and_are_named_from_what_is_in_effect(self) -> None:
        app = start("P", "simple")
        self.assertEqual(app.selectbox(key="w_preset").value, "default")
        for preset, on in (("shape", ["S02", "S03", "S04", "S05"]), ("random", []),
                           ("default", list(CONDITION_IDS))):
            app.selectbox(key="w_preset").set_value(preset).run()
            self.assert_clean(app)
            generate(app)
            used = app.session_state["last_result"][0]["conditions"]
            self.assertEqual([c for c, v in used.items() if v["enabled"]], on, preset)
            self.assertEqual(app.selectbox(key="w_preset").value, preset)

    def test_included_and_excluded_numbers_reach_the_tickets(self) -> None:
        app = start("P", "simple")
        app.multiselect(key="w_P_include").set_value([3, 17]).run()
        app.multiselect(key="w_P_exclude").set_value([1, 2]).run()
        app.multiselect(key="w_P_include2").set_value([4]).run()
        generate(app)
        self.assert_clean(app)
        used, response = app.session_state["last_result"][:2]
        drawn = {x for t in response.tickets for x in t.main}
        self.assertEqual((used["include"], used["exclude"], used["include_second"]),
                         ([3, 17], [1, 2], [4]))
        self.assertTrue({3, 17} <= drawn and not {1, 2} & drawn)
        self.assertIn(4, [t.second for t in response.tickets])
        self.assertTrue(any("必選 3、17" in m.value for m in app.markdown))
        app.multiselect(key="w_P_exclude").set_value([3]).run()
        self.assertTrue(any("不能同時必選與排除" in w.value for w in app.warning))

    def test_one_ticket_is_explained_at_a_time(self) -> None:
        app = start("P")
        app.multiselect(key="w_P_include").set_value([3, 17]).run()
        app.toggle(key="w_P_S09_enabled").set_value(False).run()
        generate(app)
        response = app.session_state["last_result"][1]
        def chosen():
            return next(x for x in app.selectbox if x.label == "查看哪一注")

        for index in (0, len(response.tickets) - 1):
            chosen().set_value(index).run()
            self.assert_clean(app)
            lines = next(m.value for m in app.markdown if m.value.startswith("- S01 ")).split("\n")
            self.assertEqual([x.split()[1] for x in lines],  # the switched-off one is left out
                             [cid for cid in CONDITION_IDS if cid != "S09"])
            total = sum(response.tickets[index].main)
            self.assertIn(f"本注 {total}　✓", lines[2])
            held = [x for x in response.tickets[index].main if x in (3, 17)]
            expected = "必選號 " + "、".join(map(str, held)) if held else "沒有必選號"
            self.assertIn(f"本注含：{expected}", [m.value for m in app.markdown])
        app.number_input(key="w_m").set_value(2).run()  # fewer tickets than the one looked at
        generate(app)
        self.assert_clean(app)
        self.assertEqual(chosen().value, 0)

    def test_untouched_settings_are_the_engine_defaults(self) -> None:
        with mock.patch("lotto_studio.ui.selection.generate",
                        wraps=engine_generate) as engine:
            for code, game in GAMES.items():
                app = generate(start(code))
                self.assert_clean(app)
                sent = engine.call_args.args[0]
                self.assertEqual(sent["conditions"], {
                    cid: c.to_dict() for cid, c in default_conditions(game).items()})

    def test_settings_are_restored_but_not_the_seed(self) -> None:
        app = start("P")
        app.number_input(key="w_m").set_value(2).run()
        app.radio(key="w_mode").set_value("strict").run()
        app.toggle(key="w_h6").set_value(False).run()
        app.slider(key="w_P_S03_range").set_range(100, 120).run()
        app.toggle(key="w_P_S09_enabled").set_value(False).run()
        app.checkbox(key="w_P_S02_locked").set_value(True).run()
        page(app, "設定").text_input(key="w_seed").set_value("5").run()
        button(app, "恢復預設值").click()
        app.run()
        self.assert_clean(app)
        self.assertEqual(app.text_input(key="w_seed").value, "5")
        page(app, "策略選號")
        self.assertEqual((app.number_input(key="w_m").value, app.radio(key="w_mode").value,
                          app.toggle(key="w_h6").value), (5, "auto_relax", True))
        self.assertEqual(app.slider(key="w_P_S03_range").value, GAMES["P"].sum_default)
        self.assertTrue(app.toggle(key="w_P_S09_enabled").value)
        self.assertFalse(app.checkbox(key="w_P_S02_locked").value)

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

    def test_values_carry_the_ticket_number(self) -> None:
        text = results._numbered([str(i) for i in range(1, 51)])
        for index, item in enumerate(text.split(), 1):
            self.assertEqual((unicodedata.numeric(item[0]), item[2:]), (index, str(index)))

    def test_many_tickets_keep_the_actual_value_cells_short(self) -> None:
        app = start("P")
        app.toggle(key="w_h4").set_value(False).run()
        app.toggle(key="w_h6").set_value(False).run()
        for count in (results.SHOWN_VALUES, 50):
            app.number_input(key="w_m").set_value(count).run()
            generate(app)
            self.assert_clean(app)
            found = analysis.analyse(*app.session_state["last_result"][:2])
            rows = app.table[1].value
            for check, cell in zip(found.checks, rows["實際值（①＝第 1 注）"]):
                if check.actual is None:
                    self.assertEqual(cell, results.NOT_AVAILABLE)
                    continue
                shown = results._numbered(check.actual[:results.SHOWN_VALUES])
                more = "" if count == results.SHOWN_VALUES else f" …（共 {count} 注）"
                self.assertEqual(cell, shown + more)
            said = any(c.value.startswith("「實際值」只列前") for c in app.caption)
            self.assertEqual(said, count > results.SHOWN_VALUES)
        # what the table leaves out is read ticket by ticket, up to the last one
        box = next(b for b in app.selectbox if b.label == "查看哪一注")
        box.set_value(49).run()
        found = analysis.analyse(*app.session_state["last_result"][:2])
        lines = next(m.value for m in app.markdown
                     if m.value.startswith("- ") and "：本注 " in m.value)
        for check in found.checks:
            if check.actual is not None:
                self.assertIn(f"：本注 {check.actual[49]}　", lines)

    def test_disabled_condition_shows_locked_out_controls(self) -> None:
        app = start()
        app.toggle(key="w_L_S09_enabled").set_value(False).run()
        self.assert_clean(app)
        self.assertTrue(app.checkbox(key="w_L_S09_locked").disabled)
        self.assertTrue(app.number_input(key="w_L_S09_M").disabled)
        self.assertFalse(app.number_input(key="w_L_S01_r").disabled)

    def test_each_game_keeps_its_own_last_settings(self) -> None:
        app = start()
        next(b for b in app.button if b.label == "產生號碼").click().run()
        first = dict(app.session_state["selection_settings"]["L"])
        app.radio(key="w_game").set_value("P").run()
        next(b for b in app.button if b.label == "產生號碼").click().run()
        self.assert_clean(app)
        kept = app.session_state["selection_settings"]
        self.assertEqual(sorted(kept), ["L", "P"])
        self.assertEqual(kept["L"], first)
        self.assertNotIn("history", kept["P"])

    def test_prize_check_starts_empty(self) -> None:
        app = start()
        app.segmented_control(key="w_page").set_value("我的購號").run()
        self.assert_clean(app)
        self.assertEqual(len(app.multiselect), 0)  # off until asked for
        app.toggle(key="w_show_prize").set_value(True).run()
        self.assert_clean(app)
        self.assert_footer(app)
        self.assertEqual(app.multiselect(key="w_prize_L_main").value, [])
        self.assertIsNone(app.selectbox(key="w_prize_L_extra").value)
        self.assertEqual(app.text_input(key="w_prize_L_period").value, "")  # never prefilled
        self.assertEqual(len(app.table), 0)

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
