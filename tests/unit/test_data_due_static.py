"""Due and overdue draws: source invariants and rule-driven checks (D-089, T-87).

No draw row, stored date, run record, server answer or hand-typed date is used. Every day
and moment comes from the schedule rules in schedule.py and routine.py or the real clock;
the stored data are always the empty state.

``SourceTest`` is a STATIC check of code structure; it runs nothing and does not replace
the checks with stored draws, which stay registered as unverified.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts", "deploy/nas", "tests/unit"):
    sys.path.insert(0, str(ROOT / extra))

import data_cli  # noqa: E402
import nas_run  # noqa: E402
import owner_report  # noqa: E402
from test_data_daily_static import Rules, broken  # noqa: E402

from lotto_studio.data import due, lock, routine, runs, update  # noqa: E402
from lotto_studio.data.schedule import CALENDARS  # noqa: E402
from lotto_studio.ui import health_view  # noqa: E402

DUE = (ROOT / "src/lotto_studio/data/due.py").read_text("utf-8")
ROUTINE = (ROOT / "src/lotto_studio/data/routine.py").read_text("utf-8")
NAS = (ROOT / "deploy/nas/nas_run.py").read_text("utf-8")
UPDATE = (ROOT / "src/lotto_studio/data/update.py").read_text("utf-8")
CLI = (ROOT / "scripts/data_cli.py").read_text("utf-8")
RUNS = (ROOT / "src/lotto_studio/data/runs.py").read_text("utf-8")
LOCAL = (ROOT / "src/lotto_studio/ui/local_data.py").read_text("utf-8")
VIEW = (ROOT / "src/lotto_studio/ui/health_view.py").read_text("utf-8")
SETTINGS = routine.DRAW_TIME, routine.DELAY_HOURS
NONE = routine.Exceptions()

RULES: Rules = {
    "due_at": (1, ["if not match or not 0 <= delay_hours < 24:\n    raise ValueError(...)",
                   "return at + timedelta(hours=delay_hours)"]),
    "overdue": (1, [
        "if now.tzinfo is None:\n    raise ValueError(...)",
        "have, held = set(stored), set(waiting)", "held |= have",
        "today = now.astimezone(TAIPEI).date()",
        "first = today - timedelta(days=lookback_days)",
        "if have:\n    first = max(min(first, max(have) + timedelta(days=1)), min(have))",
        "days = [d for d in days if due_at(d, draw_time, delay_hours) <= now]",
        "d not in held and (expects(d) if expects else scheduled)",
        "recent = [due_at(d, draw_time, delay_hours) > now - FRESH for d in missing]",
        "return Due(..., fresh=any(recent), no_data=not have, late=not all(recent))",
        "scheduled is None and d not in held"]),
    "year_end_draw": (1, ["new_year = date(year + 1, 1, 1)",
                          "(new_year - timedelta(n) for n in range(1, 32))"]),
    "unfinished_years": (1, [  # every earlier year with stored draws, not only the last
        "[year for year in sorted({day.year for day in stored if day.year < before})\n"
        " if (end := year_end_draw(expects, year)) and end not in stored]"]),
    "_lookback": (2, [
        "years = unfinished_years(stored, expects, today.year)",
        "if not years:\n    return LOOKBACK_DAYS",
        "last = max(day for day in stored if day.year == years[0])",
        "return max(LOOKBACK_DAYS, (today - last).days - 1)"]),
    "check": (1, [
        "calendar, have = CALENDARS[game], set(stored)",
        "expects = partial(routine.expects_draw, game, calendar, changes=changes)",
        "lookback = _lookback(have, expects, now.astimezone(TAIPEI).date())",
        "return overdue(calendar, have, now, draw_time, delay_hours, lookback, "
        "expects=expects, waiting=waiting)"]),
    "awaiting_dates": (2, [
        "rows, yearly = read(data_dir, game)[0], "
        "data_dir / 'observations' / f'draws_{game}.csv'",
        "if rows is None:\n    return set()",
        "rows = quality.compare(rows, draws.load_canonical(yearly.read_bytes()))[0]",
        "return {date.fromisoformat(d) for d in rows['draw_date']}"]),
    "stored_dates": (2, ["path = data_dir / 'canonical' / f'draws_{game}.csv'",
                         "if not path.is_file():\n    return []"]),
    "report": (1, [
        "waiting = awaiting_dates(data_dir, game)",
        "due = check(game, stored_dates(data_dir, game), waiting, now, ...)",
        "[d.isoformat() for d in due.overdue if not calendar.is_draw_day(d)]",
        "due.fresh", "due.late"]),
    "status": (1, [
        "flags = {'NO_DATA': self.no_data, 'STALE': bool(self.overdue), "
        "'SCHEDULE_UNVERIFIED': bool(self.unverified)}",
        "return [name for name, on in flags.items() if on] or ['OK']"]),
}
PRECEDENCE: Rules = {"expects_draw": (3, [
    "if day in changes.cancelled:\n    return False",
    "if day in changes.added:\n    return True",
    "official = calendar.is_draw_day(day)",
    "return day.weekday() in WEEKDAYS[game] if official is None else official"])}
NEW_YEAR: Rules = {
    "_unfinished_year": (1, [
        "new_year = date(latest + 1911, 1, 1)",
        "previous, found = new_year.year - 1, set()",
        "stored = set(stored_dates(data_dir, game))",
        "unfinished_years(stored, expects, previous)",
        "if today >= new_year and last and last not in stored:\n    found.add(latest - 1)",
        "return found"]),
    "run_update": (2, [
        "except FetchError as exc:\n    ...",
        "if isinstance(exc, AccessDenied) or exc.status == 429 or exc.retry_after is not None:\n"
        "    raise",
        "available, later = _saved_links(data_dir, year)",
        "if not available:\n    raise",
        "if year > listed:\n    ...",  # also in a run for years given by hand
        "if not link and since_new_year > NEW_YEAR_GRACE:\n    problem = 'unlisted'",
        "problem = 'failed'",
        "if problem:\n    summary['new_year_problem'] = problem",
        "summary |= {'index_problem': 'failed'}"]),
    "_saved": (0, [
        "for entry in reversed(read_manifest(data_dir)):\n    ...",
        "(entry.get('source_id'), entry.get('origin')) == (INDEX_SOURCE, origin)",
        "if intact(path, entry['sha256']):\n    yield path.read_bytes()"]),
    "_saved_links": (1, [
        "listed = _links(parse_index(raw))",
        "link = parse_year_link(raw, wanted)",
        "return listed, later"]),
    "new_year_problem": (2, [
        "word = json.loads(_last_line(data_dir) or '{}')['detail']['new_year_problem']",
        "return word if word in NEW_YEAR_PROBLEMS else ''"]),
}
STATUS: Rules = {
    "status_cmd": (1, [
        "if word := new_year_problem(args.data_dir):\n"
        "    problems.append(f'new_year_{word}')",
        "if 'index_failed' in read_run(args.data_dir).problems:\n"
        "    problems.append('index_failed')",
        "return 1 if problems else 0"]),
}
RETRIES: Rules = {
    "run_scheduled": (2, [
        "sha = check_code(env, root)", "retries, minutes = retry_settings(env)",
        "deadline = next_run(clock(), draw_time, delay)",
        "if _due_code(env, root, run) == NOTHING_DUE:\n    ...\n"
        "    return publish(env, root, run, sha)",
        "for attempt in range(retries + 1):\n    ...",
        "except subprocess.SubprocessError as exc:\n    ...\n    code = 1",
        "if code == REFUSED or attempt == retries:\n    break",
        "if _due_code(env, root, run) != RETRY_USEFUL:\n    break",
        "commands = 4 if _publishes(env) else 3",
        "if clock() + timedelta(minutes=minutes, seconds=commands * _run_timeout(env)) "
        ">= deadline:\n    break", "sleep(minutes * 60)"]),
    "run_daily": (2, [
        "sha = check_code(env, root)",
        "due = _due_code(env, root, run)",
        "if due != DAILY_USEFUL:\n    ...\n    return publish(env, root, run, sha)",
        "return run_once(env, root, run, again=True)"]),
}

KEPT: Rules = {  # T-225: the run record takes the problem codes along
    "read_run": (3, ["return RunState(..., _problems(lines[-1]))"]),
    "to_json": (1, ["if run.problems:\n    out['problems'] = list(run.problems)",
                    "return out"]),
    "from_json": (1, ["return RunState(..., tuple(found))"]),
}
HANDED: Rules = {"_update_facts": (1, ["{'run_problems': run.problems}"])}
SHOWN: Rules = {  # T-225: the health page names them and never says plain success
    "_attempt_result": (2, [
        "if not health.run_problems:\n    return text",
        "named = '、'.join(RUN_PROBLEM_TEXT[code][0] for code in health.run_problems)",
        "return f\"{'未完全成功' if health.attempt == 'ok' else text}：{named}\""]),
    "_verdicts": (2, [
        "for code in any_one.run_problems:\n"
        "    name, meaning = RUN_PROBLEM_TEXT[code]\n"
        "    out.append(('error', f'{name}（{_taipei(any_one.attempt_at)}）：{meaning}'))",
        "why = ... if h.attempt == 'ok' and not (h.run_missing or h.run_problems) else ''",
        "if out:\n    return out"]),
    "_overview": (2, [
        "verdicts = _verdicts(reports)",
        "for level, text in verdicts:\n    getattr(st, level)(text)",
        "('NAS：年度檔嘗試結果', _attempt_result(one))",
        "right.table([{'更新狀態': name, '內容': value} for name, value in facts], "
        "hide_index=True)"]),
    "render": (2, ["_overview(reports)"]),
}


class SourceTest(unittest.TestCase):
    """STATIC: the structure of due.py, routine.expects_draw, the NAS repeats, the
    new year's problem code, and the way the run problems reach the health page (that
    needs a really failed lookup to run)."""

    def test_the_rules_are_there_and_in_order(self) -> None:
        for source, rules in ((DUE, RULES), (ROUTINE, PRECEDENCE), (NAS, RETRIES),
                              (UPDATE, NEW_YEAR), (CLI, STATUS), (RUNS, KEPT),
                              (LOCAL, HANDED), (VIEW, SHOWN)):
            self.assertEqual(broken(source, rules), [])

    def test_the_check_notices_a_changed_source(self) -> None:
        for source, rules, old, new in (
                (DUE, RULES, "if due_at(d, draw_time, delay_hours) <= now]",
                 "if due_at(d, draw_time, 0) <= now]"),
                (DUE, RULES, "held |= have", "held = have"),
                (DUE, RULES, "max(have) + timedelta(days=1)", "max(have)"),
                (DUE, RULES, "late=not all(recent)", "late=False"),
                (DUE, RULES, "quality.compare(rows, draws.load_canonical(yearly.read_bytes()))[0]",
                 "quality.compare(rows, draws.load_canonical(yearly.read_bytes()))[1]"),
                (DUE, RULES, "and end not in stored]", "and end in stored]"),
                (DUE, RULES, "if day.year < before})", "if day.year == before - 1})"),
                (UPDATE, NEW_YEAR, "if today >= new_year and",
                 "if new_year <= today <= new_year + timedelta(days=35) and"),
                (UPDATE, NEW_YEAR, "if year > listed:", "if wanted is None and year > listed:"),
                (UPDATE, NEW_YEAR, "isinstance(exc, AccessDenied) or exc.status == 429 or ", ""),
                (CLI, STATUS, 'problems.append(f"new_year_{word}")', "pass"),
                (ROUTINE, PRECEDENCE, "if official is None else official",
                 "if not official else official"),
                (NAS, RETRIES, "if code == REFUSED or attempt == retries:",
                 "if attempt == retries:"),
                (NAS, RETRIES, ">= deadline:", "> deadline:"),
                (RUNS, KEPT, 'out["problems"] = list(run.problems)', "pass"),
                (RUNS, KEPT, "_problems(lines[-1]))", "())"),
                (RUNS, KEPT, "tuple(found))", "())"),
                (LOCAL, HANDED, '"run_problems": run.problems,', ""),
                (VIEW, SHOWN, "if not health.run_problems:", "if True:"),
                (VIEW, SHOWN, "'未完全成功' if health.attempt == 'ok' else text", "text"),
                (VIEW, SHOWN, 'out.append(("error", f"{name}（', 'str(("error", f"{name}（'),
                (VIEW, SHOWN, "(h.run_missing or h.run_problems)", "h.run_missing"),
                (VIEW, SHOWN, "getattr(st, level)(text)", "pass"),
                (VIEW, SHOWN, "_attempt_result(one))", "ATTEMPT_TEXT.get(one.attempt))"),
                (VIEW, SHOWN, "    _overview(reports)\n", "")):
            with self.subTest(new=new):
                self.assertIn(old, source)
                self.assertTrue(broken(source.replace(old, new), rules))


def first_unruled_week(game: str) -> list[date]:
    """Monday to Sunday, the first full week after the last official rule of the game."""
    after = CALENDARS[game].rules[-1].end + timedelta(days=1)
    monday = after + timedelta(days=-after.weekday() % 7)
    return [monday + timedelta(n) for n in range(7)]


def draw_days(game: str, first: date, last: date) -> list[date]:
    return [d for d in (first + timedelta(n) for n in range((last - first).days + 1))
            if routine.expects_draw(game, CALENDARS[game], d, NONE)]


class ScheduleTest(unittest.TestCase):
    def test_the_setting_gives_the_update_moments_of_the_ruling(self) -> None:
        for game, updates in (("L", [2, 5]), ("P", [1, 4])):  # Wed Sat / Tue Fri
            with self.subTest(game=game):
                week = first_unruled_week(game)
                self.assertEqual([CALENDARS[game].is_draw_day(d) for d in week], [None] * 7)
                moments = [due.due_at(d, *SETTINGS) for d in draw_days(game, week[0], week[-1])]
                self.assertEqual([m.weekday() for m in moments], updates)
                self.assertEqual({(m.hour, m.minute, m.utcoffset()) for m in moments},
                                 {(0, 30, timedelta(hours=8))})

    def test_the_setting_does_not_verify_any_date(self) -> None:
        calendar, today = CALENDARS["P"], datetime.now(due.TAIPEI).date()
        first = calendar.rules[-1].end + timedelta(days=1)
        days = [first + timedelta(n) for n in range((today - first).days + 60)]
        self.assertGreater(len(days), 700)
        self.assertEqual({calendar.is_draw_day(d) for d in days}, {None})
        self.assertTrue(draw_days("P", days[0], days[6]))  # expected, yet not verified
        self.assertEqual(nas_run.DRAW_TIME, routine.DRAW_TIME)

    def test_the_official_verdict_outranks_the_setting(self) -> None:
        lotto, power = CALENDARS["L"], CALENDARS["P"]
        added = [d for d in lotto.added if d.weekday() not in routine.WEEKDAYS["L"]]
        self.assertTrue(added)
        self.assertTrue(all(routine.expects_draw("L", lotto, d, NONE) for d in added))
        launch = power.launch  # the setting's weekdays before the launch are not draw days
        before = [d for d in (launch - timedelta(n) for n in range(1, (launch - date(
            launch.year, 1, 1)).days + 1)) if d.weekday() in routine.WEEKDAYS["P"]]
        self.assertTrue(before)
        self.assertFalse(any(routine.expects_draw("P", power, d, NONE) for d in before))

    def test_every_time_of_day_and_every_refused_setting(self) -> None:
        today = datetime.now(due.TAIPEI).date()
        midnight = datetime.combine(today, datetime.min.time(), due.TAIPEI)
        for minute in range(24 * 60):
            text = f"{minute // 60:02d}:{minute % 60:02d}"
            self.assertEqual(due.due_at(today, text, 0), midnight + timedelta(minutes=minute))
        for draw_time, delay in (("", 4), ("24:00", 4), ("20:60", 4), (routine.DRAW_TIME, 24),
                                 (routine.DRAW_TIME, -1)):
            with self.subTest(draw_time=draw_time, delay=delay), self.assertRaises(ValueError):
                due.due_at(today, draw_time, delay)

    def test_the_next_due_moment_is_the_earliest_one(self) -> None:
        now = datetime.now(due.TAIPEI)
        for games in (("L",), ("P",), ("L", "P")):
            with self.subTest(games=games):
                got = due.next_due(now, {}, games)
                today = now.astimezone(due.TAIPEI).date()
                self.assertEqual(got, min(
                    m for game in games for d in draw_days(
                        game, today - timedelta(2), today + timedelta(20))
                    if (m := due.due_at(d, *SETTINGS)) > now))
        self.assertIsNone(due.next_due(now, {}, ()))

    def test_in_a_week_without_rules_something_falls_due_on_four_days(self) -> None:
        week = first_unruled_week("L")  # the Super Lotto rules end earlier
        moment, days = due.due_at(week[0] - timedelta(1), *SETTINGS), []
        while (moment := due.next_due(moment, {})) < due.due_at(week[-1], *SETTINGS):
            days.append(moment.weekday())
        self.assertEqual(days, [1, 2, 4, 5])

    def test_the_wakes_are_the_due_time_and_the_read_hours_after_it(self) -> None:
        start = due.next_due(datetime.now(due.TAIPEI), {})
        moment, woke = start - timedelta(minutes=1), []
        for _ in nas_run.READ_HOURS:
            moment, full = nas_run.next_wake(moment, *SETTINGS)
            woke.append((moment - start, full))
        self.assertEqual(woke, [(timedelta(hours=h), h == 0) for h in nas_run.READ_HOURS])


class EmptyDataTest(unittest.TestCase):
    """No stored date at all, checked at moments taken from the schedule."""

    def test_no_data_and_bad_settings(self) -> None:
        calendar = CALENDARS["L"]
        end = calendar.rules[-1].end  # the last day every day of the window is ruled
        now = due.due_at(end, *SETTINGS)
        result = due.overdue(calendar, [], now, *SETTINGS, lookback_days=8)
        first = now.date() - timedelta(8)
        expected = tuple(d for d in (first + timedelta(n) for n in range(8))
                         if calendar.is_draw_day(d))
        self.assertGreaterEqual(len(expected), 2)
        self.assertEqual((result.first_checked, result.last_checked), (first, end))
        self.assertEqual((result.overdue, result.status), (expected, ["NO_DATA", "STALE"]))
        for draw_time, delay, moment in (("", 4, now), (routine.DRAW_TIME, 24, now),
                                         (routine.DRAW_TIME, 4, now.replace(tzinfo=None))):
            with self.subTest(draw_time=draw_time, delay=delay), self.assertRaises(ValueError):
                due.overdue(calendar, [], moment, draw_time, delay)

    def report(self, now: datetime) -> dict[str, dict[str, object]]:
        with tempfile.TemporaryDirectory() as tmp:
            return due.report(Path(tmp), now, *SETTINGS)

    def test_the_report_uses_the_registered_calendars(self) -> None:
        lotto, power = CALENDARS["L"], CALENDARS["P"]
        # the last Tuesday both official rules cover, after a Monday of the other game
        day = next(d for d in (power.rules[-1].end - timedelta(n) for n in range(60))
                   if d.weekday() == 1 and lotto.is_draw_day(d)
                   and power.is_draw_day(d - timedelta(1)))
        now = due.due_at(day, *SETTINGS) + due.REPORT_GRACE
        out = self.report(now)
        for game, last, useful in (("L", day, True), ("P", day - timedelta(1), False)):
            with self.subTest(game=game, moment="both ruled"):
                got = out[game]
                self.assertEqual(got["overdue"][-1], last.isoformat())
                self.assertEqual((got["retry_useful"], got["late"]), (useful, True))
                self.assertEqual((got["status"], got["overdue_by_owner_setting"]),
                                 (["NO_DATA", "STALE"], []))
                self.assertEqual(got["calendar_version"], CALENDARS[game].version)
                self.assertEqual((got["awaiting_yearly"], got["unverified_days"]), ([], 0))
        end = lotto.rules[-1].end  # Lotto is still ruled, Super Lotto no longer
        out = self.report(due.due_at(end, *SETTINGS) + due.REPORT_GRACE)
        self.assertEqual(out["P"]["overdue"][-1],
                         draw_days("P", end - timedelta(6), end)[-1].isoformat())
        self.assertEqual(out["L"]["overdue_by_owner_setting"], [])
        self.assertEqual(out["P"]["status"], ["NO_DATA", "STALE", "SCHEDULE_UNVERIFIED"])
        self.assertTrue(out["P"]["overdue"])
        self.assertEqual(out["P"]["overdue_by_owner_setting"], out["P"]["overdue"])

    def test_due_only_from_draw_time_plus_delay(self) -> None:
        now = datetime.now(due.TAIPEI)
        for game in CALENDARS:
            with self.subTest(game=game):
                moment = due.next_due(now, {}, (game,))
                day = (moment - timedelta(hours=routine.DELAY_HOURS)).date()
                before = due.check(game, [], [], moment - timedelta(microseconds=1), NONE)
                after = due.check(game, [], [], moment, NONE)
                self.assertNotIn(day, before.overdue)
                self.assertEqual((after.overdue[-1], after.fresh), (day, True))
                self.assertEqual(due.check(game, [], [], moment.astimezone(timezone.utc), NONE),
                                 after)

    def test_days_no_rule_judges_are_reported_not_guessed(self) -> None:
        calendar = CALENDARS["P"]
        now = due.due_at(first_unruled_week("P")[-1] + timedelta(days=60), *SETTINGS)
        result = due.overdue(calendar, [], now, *SETTINGS)
        self.assertEqual((result.overdue, result.status), ((), ["NO_DATA", "SCHEDULE_UNVERIFIED"]))
        self.assertEqual(result.unverified[0], result.first_checked)
        self.assertEqual(result.unverified[-1], result.last_checked)

    def test_the_command_line_and_the_run_record(self) -> None:
        now = datetime.now(due.TAIPEI)
        self.assertFalse(due.run_missing((), None, now))
        overdue = [date.fromisoformat(d) for d in self.report(now)["L"]["overdue"]]
        self.assertTrue(due.run_missing(overdue, None, now))
        with tempfile.TemporaryDirectory() as tmp:
            codes = []
            for argv in (["due"], ["due", "--draw-time", ""], ["status"]):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    codes.append(data_cli.main(["--data-dir", tmp, *argv]))
            self.assertEqual(codes, [5, 1, 1])
            self.assertEqual(json.loads(out.getvalue())["problems"],
                             ["never_ran", "stale_L", "stale_P"])


class NewYearProblemTest(unittest.TestCase):
    def test_every_run_problem_has_its_code_and_text(self) -> None:
        """T-216, T-219: the codes of `status`, of the bundle, of the health page and of
        the report are the same ones."""
        codes = ("index_failed", *(f"new_year_{word}" for word in update.NEW_YEAR_PROBLEMS))
        self.assertEqual(runs.PROBLEMS, codes)
        self.assertEqual(set(health_view.RUN_PROBLEM_TEXT), set(codes))
        self.assertLessEqual(set(codes), set(owner_report.PROBLEMS))

    def test_only_known_run_problems_are_read(self) -> None:
        """T-225, on the real record of an empty directory: the field is left out when
        there is nothing to say (an app from before it still reads that), and anything
        but known codes, each once and in their order, is refused."""
        with tempfile.TemporaryDirectory() as tmp:
            clear = runs.to_json(runs.read_run(Path(tmp)))
        self.assertNotIn("problems", clear)
        self.assertEqual(runs.from_json(clear).problems, ())
        first, last = runs.PROBLEMS[0], runs.PROBLEMS[-1]
        for found in ([], None, first, ["unknown"], [first, "unknown"], [first, first],
                      [last, first]):
            with self.subTest(found=found), \
                    self.assertRaisesRegex(ValueError, "unknown run problem"):
                runs.from_json(clear | {"problems": found})

    def test_an_empty_directory_has_no_saved_link_list(self) -> None:
        """T-219: without one a failed index fetch still ends the run; nothing is guessed."""
        with tempfile.TemporaryDirectory() as tmp:
            year = datetime.now(due.TAIPEI).year - 1911
            self.assertEqual(update._saved_links(Path(tmp), year), ({}, {}))
            self.assertEqual(runs.read_run(Path(tmp)).problems, ())

    def test_a_run_that_never_looked_up_the_new_year_names_no_problem(self) -> None:
        """T-209, the silent side only, on a real record: an update refused because the
        directory is locked. A record of a failed lookup is not made up (D-090)."""
        with tempfile.TemporaryDirectory() as tmp:
            data, out = Path(tmp), io.StringIO()
            self.assertEqual(update.new_year_problem(data), "")
            with lock.data_lock(data), contextlib.redirect_stderr(io.StringIO()), \
                    mock.patch.object(data_cli, "Fetcher", side_effect=AssertionError):
                data_cli.main(["--data-dir", tmp, "--lock-timeout", "0", "update"])
            self.assertEqual(update.last_run(data)["status"], "failed")
            self.assertEqual(update.new_year_problem(data), "")
            with contextlib.redirect_stdout(out):
                data_cli.main(["--data-dir", tmp, "status"])
            self.assertEqual(json.loads(out.getvalue())["problems"],
                             ["last_run_failed", "stale_L", "stale_P"])


class SettingsTest(unittest.TestCase):
    """The NAS run refuses before any command: ``run`` is a probe that must stay uncalled."""

    class Called(Exception):
        pass

    def scheduled(self, **settings: str) -> None:
        def probe(command: list[str], **_: object) -> None:
            raise self.Called(command)

        with tempfile.TemporaryDirectory() as tmp:
            env = {"LOTTO_CODE_SHA": "0" * 40, "LOTTO_CODE_DIGEST": nas_run.code_digest(ROOT),
                   "LOTTO_DRAW_TIME": nas_run.DRAW_TIME, "LOTTO_DATA_DIR": tmp, **settings}
            nas_run.run_scheduled(env, ROOT, probe)

    def test_settings_have_hard_limits(self) -> None:
        with self.assertRaises(self.Called):  # accepted settings do reach the probe
            self.scheduled()
        for settings in ({"LOTTO_RETRY_MAX": "7"}, {"LOTTO_RETRY_MAX": "-1"},
                         {"LOTTO_RETRY_MINUTES": "1"}, {"LOTTO_RETRY_MINUTES": "nan"},
                         {"LOTTO_DRAW_TIME": ""}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                self.scheduled(**settings)

    def test_wrong_code_is_refused_before_anything_is_asked(self) -> None:
        for settings in ({"LOTTO_CODE_DIGEST": "0" * 64}, {"LOTTO_CODE_SHA": "abc"}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                self.scheduled(**settings)


if __name__ == "__main__":
    unittest.main()
