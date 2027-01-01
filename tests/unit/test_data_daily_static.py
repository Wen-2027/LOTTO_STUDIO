"""Daily result page: source invariants and rule-driven checks (D-089, T-87).

No page, server answer, draw row, stop reason, date or period is made up.

* ``SourceTest`` is a STATIC check of code structure (order of the guards, what is written
  where). It does not run the parser and cannot see a guard whose condition never holds.
* The other classes call product code with product constants, the announced schedule facts
  kept in schedule.py, the real clock, an empty directory or header-only files.

Neither replaces a replay of real saved pages.
"""
from __future__ import annotations

import ast
import contextlib
import io
import json
import re
import sys
import tempfile
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for extra in ("src", "scripts"):
    sys.path.insert(0, str(ROOT / extra))

import data_cli  # noqa: E402

from lotto_studio.data import daily, draws, due, fetch, routine, schedule  # noqa: E402

DAILY = (ROOT / "src/lotto_studio/data/daily.py").read_text("utf-8")
FETCH = (ROOT / "src/lotto_studio/data/fetch.py").read_text("utf-8")
CLI = (ROOT / "scripts/data_cli.py").read_text("utf-8")
HEADER_ONLY = (",".join(draws.CANONICAL) + "\n").encode()

Rules = dict[str, tuple[int, list[str]]]  # function: (number of returns, code in this order)


def function(source: str, name: str) -> ast.FunctionDef:
    return next(n for n in ast.walk(ast.parse(source))
                if isinstance(n, ast.FunctionDef) and n.name == name)


def pattern(code: str) -> ast.AST:
    """The tree of a piece of code; a line that is only an expression stands for it."""
    if code.startswith("except "):
        return ast.parse("try:\n    pass\n" + code).body[0].handlers[0]
    node = ast.parse(code).body[0]
    return node.value if isinstance(node, ast.Expr) else node


def gap(node: object) -> bool:
    node = node.value if isinstance(node, ast.Expr) else node
    return isinstance(node, ast.Constant) and node.value is Ellipsis


def matches(want: object, got: object) -> bool:
    """Whether two syntax trees agree. In ``want``, ``...`` stands for any expression or
    any run of statements or arguments, a dict names only the entries it must hold, and a
    ``raise`` without ``from`` accepts any cause."""
    if isinstance(want, list):
        if not isinstance(got, list):
            return False
        if not want:
            return not got
        if gap(want[0]):
            return any(matches(want[1:], got[i:]) for i in range(len(got) + 1))
        return bool(got) and matches(want[0], got[0]) and matches(want[1:], got[1:])
    if not isinstance(want, ast.AST):
        return type(want) is type(got) and want == got
    if gap(want):
        return isinstance(got, ast.expr)
    if type(want) is not type(got):
        return False
    if isinstance(want, ast.Dict):
        return all(any(matches(k, key) and matches(v, value)
                       for key, value in zip(got.keys, got.values))
                   for k, v in zip(want.keys, want.values))
    if isinstance(want, ast.Call) and any(map(gap, want.args)):  # other keywords are free
        return (matches(want.func, got.func) and matches(want.args, got.args)
                and all(any(matches(k, other) for other in got.keywords)
                        for k in want.keywords))
    skipped = {"ctx", "kind", "type_comment"}
    if isinstance(want, ast.Raise) and want.cause is None:
        skipped.add("cause")
    return all(matches(getattr(want, name), getattr(got, name))
               for name in want._fields if name not in skipped)


def broken(source: str, rules: Rules) -> list[str]:
    """What of ``rules`` the source no longer shows. Comments and layout do not count."""
    out = []
    for name, (returns, pieces) in rules.items():
        node = function(source, name)
        inside = sorted((n for n in ast.walk(node)
                         if isinstance(n, (ast.stmt, ast.expr, ast.excepthandler))),
                        key=lambda n: (n.lineno, n.col_offset))
        at = (0, 0)
        for piece in pieces:
            want = pattern(piece)
            found = next((n for n in inside if (n.lineno, n.col_offset) > at
                          and matches(want, n)), None)
            if found is None:
                out.append(f"{name}: {piece!r} is missing or out of order")
            else:
                at = found.lineno, found.col_offset
        if sum(isinstance(n, ast.Return) for n in inside) != returns:
            out.append(f"{name}: another number of ways to return")
    return out


RULES: Rules = {
    "parse_page": (1, [
        "text = raw.decode('utf-8-sig')", "raise PageError('the page is not UTF-8')",
        "re.sub('<!--.*?-->', ' ', text, flags=re.S)", "re.sub('<[^>]*>', ' ', text)",
        "for game, name in NAMES.items():\n    ...",
        "if len(starts) != 1:\n    raise PageError(...)",
        "found = re.compile(_ROWS[game], re.ASCII).match(text, starts[0])",
        "if not found:\n    raise PageError(...)",
        "ordered, drawn = (tuple(map(int, found[key].split())) for key in ('sorted', 'drawn'))",
        "if ordered != tuple(sorted(drawn)):\n    raise PageError(...)",
        "day = date(int(found['y']) + 1911, int(found['m']), int(found['d']))",
        "except ValueError as exc:\n    raise PageError(...)",
        "out[game] = Row(found['period'], day, ordered, int(found['extra']))", "return out"]),
    "check_wording": (0, [
        "text = html.unescape(raw.decode('utf-8', errors='replace'))",
        "text = unicodedata.normalize('NFKC', ...).lower()",
        "for part in (text, re.sub('<[^>]*>', '', text)):\n"
        "    if (found := _WORDING.search(re.sub(r'\\s+', '', part))):\n"
        "        raise PageError(...)"]),
    "_checked": (2, [
        "frame = draws.normalise(...)",
        "except draws.DataError as exc:\n    raise PageError(...)",
        "same = known[(known['period'] == row.period) | "
        "(known['draw_date'] == record['draw_date'])]",
        "if len(same):\n"
        "    if set(same['content_sha256']) != set(frame['content_sha256']):\n"
        "        raise PageError(...)\n"
        "    return frame",
        "expects = partial(routine.expects_draw, game, CALENDARS[game], changes=changes)",
        "newest = known.loc[known['draw_date'].astype(str).idxmax()]",
        "if row.day < last:\n    raise PageError(...)",
        "if not expects(row.day) or due_at(row.day, draw_time, 0) > now:\n"
        "    raise PageError(...)",
        "first, number = last + timedelta(days=1), int(newest['period']) % 1_000_000",
        "if row.day.year != last.year:\n    first, number = date(row.day.year, 1, 1), 0",
        "number += sum(expects(first + timedelta(n)) "
        "for n in range((row.day - first).days + 1))",
        "if row.period != f'{row.day.year - 1911:03d}{number:06d}':\n"
        "    raise PageError(...)",
        "return frame"]),
    "_fetch": (1, [
        "rules = robots_rules(fetcher, DAILY_URL)",
        "if rules.crawl_delay > MAX_CRAWL_DELAY or not rules.can_fetch(DAILY_URL):\n"
        "    raise AccessDenied(...)",
        "fetcher.min_interval = max(fetcher.min_interval, rules.crawl_delay)",
        "return fetcher.get(DAILY_URL)"]),
    "run": (4, [
        "days = wanted(data_dir, now, draw_time, delay_hours)",
        "earliest = next_read(data_dir, days, draw_time, delay_hours)",
        "if earliest is None or earliest > now:\n"
        "    return {'status': 'idle', 'stored': []}",
        "known = {game: _known(data_dir, game) for game in NAMES}",
        "log(data_dir, 'started', ...)", "raw = _fetch(fetcher)",
        "asked['page_modified'] = _utc(fetcher.last_modified)", "check_wording(raw)",
        "save_raw(data_dir, raw, SOURCE_ID, DAILY_URL)", "rows = parse_page(raw)",
        "frames = {game: _checked(row, game, known[game], changes[game], now, draw_time) "
        "for game, row in rows.items()}",
        "for game, frame in frames.items():\n    ...",
        "if frame['period'].iloc[0] not in set(known[game]['period']):\n    ...",
        "write_atomic(data_dir / 'daily' / f'draws_{game}.csv', ...)",
        "except OSError as exc:\n    ...", "except Exception as exc:\n    ...",
        "refused = not isinstance(exc, FetchError) or isinstance(exc, AccessDenied) or ("
        "exc.status is not None and 300 <= exc.status < 500) or retry_after == math.inf",
        "own = isinstance(exc, (FetchError, PageError))",
        "asked['until'] = now.timestamp() + min(retry_after, 1e9)",
        "if refused:\n    with contextlib.suppress(OSError):\n"
        "        _stop(data_dir, reason)",
        "status = 'stopped' if refused else 'failed'", "log(data_dir, status, ...)",
        "late = [game for game, day in days.items() if rows[game].day < day]",
        "status = 'not_updated' if late else 'ok'"]),
    "_known": (1, [
        "daily[~daily['period'].isin(mismatched(data_dir, game))]",
        "if not rows:\n    raise ValueError(...)"]),
    "check_rows": (3, [
        "if len(content) > MAX_DAILY:\n    return None, 'size'",
        "rows = draws.load_canonical(content)", "set(rows['game']) <= {game}",
        "rows['period'].str.fullmatch('[0-9]{9}').all()", "rows['period'].is_unique",
        "rows['draw_date'].is_unique", "if not fit:\n    return None, 'unreadable'",
        "return (rows, '') if set(rows['source_id']) <= {SOURCE_ID} else (None, 'source')"]),
    "read": (4, [
        "if not enabled():\n    return None, ''", "handle.read(MAX_DAILY + 1)",
        "except FileNotFoundError:\n    return None, ''",
        "except OSError:\n    return None, 'unreadable'"]),
    "halted": (4, [
        "if not enabled():\n    return ''",
        "if (data_dir / STOP_FILE).exists():\n    return 'stopped'",
        "e['status'] in ('stopped', 'resumed')", "except OSError:\n    return 'unreadable'",
        "return 'stopped' if last[-1:] == ['stopped'] else ''"]),
    "wanted": (1, [
        "due = check(game, stored_dates(data_dir, game), awaiting_dates(data_dir, game), "
        "now, ...)",
        "if not due.no_data and due.overdue and on_page(game, due.overdue[-1], now, ...):\n"
        "    out[game] = due.overdue[-1]"]),
    "next_read": (4, [
        "if not enabled() or not days:\n    return None", "entries = read_log(data_dir)",
        "if halted(data_dir):\n    return None", "e['for'].get(game) == day.isoformat()",
        "if tries < len(READ_HOURS):\n    times.append(due_at(day, draw_time, delay_hours) "
        "+ timedelta(hours=READ_HOURS[tries]))",
        "earliest = min(times)", "e['status'] != 'resumed'",
        "earliest = datetime.fromisoformat(str(reads[-1]['at'])) + MIN_WAIT",
        "return max([earliest, *(_moment(e['until']) for e in entries if 'until' in e)])"]),
    "mismatched": (2, ["quality.compare(rows, ...)[1]['period']"]),
    "extend": (3, [
        "waiting = quality.compare(rows, observations)[0].sort_values('period')",
        "if not runs or runs[-1]['last_period'] != observations['period'].max():\n"
        "    return observations, waiting",
        # T-290: an older unconfirmed row (a gap in the yearly data) is not tried first
        "later = waiting[waiting['period'] > last[0]]",
        "for current in zip(later['period'], later['draw_date']):\n    ...",
        "if not quality.follows(last, current, CALENDARS[game]):\n    break",
        "quality.union(observations, later.head(take))"]),
}


class SourceTest(unittest.TestCase):
    """STATIC: the structure of daily.py. Nothing is parsed, asked or stored."""

    def test_the_guards_are_there_and_in_order(self) -> None:
        self.assertEqual(broken(DAILY, RULES), [])

    def test_the_check_notices_a_changed_source(self) -> None:
        for old, new in (
                ("if len(starts) != 1:", "if len(starts) < 1:"),
                ("if ordered != tuple(sorted(drawn)):", "if ordered != ordered:"),
                ("        out[game] = Row(", "        return out\n        out[game] = Row("),
                ('raise PageError(f"{game}: differs', 'print(f"{game}: differs'),
                ("if row.day < last:", "if row.day < last and False:"),
                ("number += sum(", "number = sum("),
                ('log(data_dir, "started",', 'log(data_dir, "begun",'),
                ("        check_wording(raw)\n", "        pass\n"),
                ("refused = not isinstance(exc, FetchError) or", "refused ="),
                ("tries < len(READ_HOURS)", "tries <= len(READ_HOURS)"),
                ("            break\n        last, take", "            pass\n        last, take"),
                ('waiting[waiting["period"] > last[0]]', "waiting")):
            with self.subTest(new=new):
                self.assertIn(old, DAILY)
                self.assertTrue(broken(DAILY.replace(old, new), RULES))

    def test_nothing_rejected_is_swallowed(self) -> None:
        for name in ("parse_page", "_checked"):
            handlers = [n for n in ast.walk(function(DAILY, name))
                        if isinstance(n, ast.ExceptHandler)]
            self.assertTrue(handlers)
            for handler in handlers:
                with self.subTest(name=name, line=handler.lineno):
                    self.assertEqual([type(s) for s in handler.body], [ast.Raise])
        # no page is skipped over: the loop over the two games has no way around a guard
        self.assertFalse([n for n in ast.walk(function(DAILY, "parse_page"))
                          if isinstance(n, (ast.Continue, ast.Break, ast.Pass))])

    def test_one_request_and_only_after_the_gate(self) -> None:
        tree = ast.parse(DAILY)
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and matches(pattern("_fetch"), n.func)]
        self.assertEqual(len(calls), 1)
        run = function(DAILY, "run")
        for loop in (n for n in ast.walk(run)
                     if isinstance(n, (ast.For, ast.While, ast.ListComp, ast.DictComp))):
            self.assertNotIn(calls[0].lineno, [n.lineno for n in ast.walk(loop)
                                               if isinstance(n, ast.Call)])
        # a read that cannot be counted is not made: its log entry is outside every try
        counted = [s for s in run.body if isinstance(s, ast.Expr)
                   and matches(pattern("log(data_dir, 'started', ...)"), s.value)]
        self.assertEqual(len(counted), 1)
        gets = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                and matches(pattern("fetcher.get"), n.func)]
        self.assertEqual(len(gets), 1)
        self.assertTrue(matches(pattern("fetcher.get(DAILY_URL)"), gets[0]))

    def test_the_yearly_data_are_never_written(self) -> None:
        writes = [n.args[0] for n in ast.walk(ast.parse(DAILY)) if isinstance(n, ast.Call)
                  and matches(pattern("write_atomic"), n.func)]
        self.assertEqual(len(writes), 2)
        for path in ("data_dir / 'daily' / f'draws_{game}.csv'", "data_dir / STOP_FILE"):
            self.assertEqual(sum(matches(pattern(path), w) for w in writes), 1, path)
        methods = {n.func.attr for n in ast.walk(ast.parse(DAILY))
                   if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
        self.assertFalse(methods & {"write_bytes", "write_text", "rename", "rmdir"})

    def test_a_rejection_quotes_no_number(self) -> None:
        shown = [v.value for node in ast.walk(ast.parse(DAILY))
                 if isinstance(node, ast.Call) and matches(pattern("PageError"), node.func)
                 for v in ast.walk(node) if isinstance(v, ast.FormattedValue)]
        # the two counts and names the program makes itself; nothing read from the page
        allowed = [pattern(code) for code in ("game", "exc", "found[0]", "len(starts)")]
        self.assertTrue(shown)
        for value in shown:
            with self.subTest(line=value.lineno):
                self.assertTrue(any(matches(want, value) for want in allowed))

    def test_a_redirect_is_never_followed_for_the_page(self) -> None:
        self.assertEqual(broken(FETCH, {"redirect_request": (1, [
            "check_url(newurl)",
            "{urllib.parse.urlsplit(url).hostname for url in (req.full_url, newurl)}",
            "if DAILY_HOST in hosts:\n    raise AccessDenied(...)"])}), [])

    def test_the_command_line_keeps_the_two_sources_apart(self) -> None:
        self.assertEqual(broken(CLI, {
            "update": (3, [
                "if args.years or not daily.enabled():\n    return _update_yearly(args)",
                "result = daily.run(Fetcher(attempts=1, min_interval=MIN_INTERVAL), ...)",
                "except Exception as exc:\n    ...", "if not args.retry:\n    ...",
                "codes.append(_update_yearly(args))"]),
            "status_cmd": (1, [
                "[f'stale_{game}' for game, result in games.items() if result['late']]",
                "if (why := daily.read(args.data_dir, game)[1]):\n    problems.append(...)\n"
                "elif daily.mismatched(args.data_dir, game):\n    problems.append(...)",
                "if (halted := daily.halted(args.data_dir)):\n"
                "    problems.append(f'daily_{halted}')\n"
                "elif asked and asked['status'] not in ('ok', 'resumed') "
                "and daily.next_read(...) is None:\n"
                "    problems.append(f\"daily_{asked['status']}\")",
                "return 1 if problems else 0"])}), [])


class ConditionTest(unittest.TestCase):
    """Product constants only."""

    def test_the_conditions_of_use(self) -> None:
        self.assertEqual(len(daily.READ_HOURS), 4)  # one read and at most three repeats
        self.assertEqual(daily.READ_HOURS[0], 0.0)
        self.assertTrue(all(timedelta(hours=b - a) >= daily.MIN_WAIT >= timedelta(minutes=60)
                            for a, b in zip(daily.READ_HOURS, daily.READ_HOURS[1:])))

    def test_every_wording_that_stops_is_still_listed(self) -> None:
        self.assertEqual(set(daily._WORDING.pattern.split("|")), set((
            "條款|著作|版權|copyright|©|rightsreserved|智慧財產|侵權|未經|授權|禁止|轉載|轉貼|引用"
            "|複製|重製|爬蟲|機器人|robot|noindex|captcha|驗證碼"
            "|自動(?:化|讀取|擷取|下載|程式|查詢)|requestrejected|accessdenied|supportid"
        ).split("|")))

    def test_the_row_patterns_take_period_date_and_numbers_only(self) -> None:
        for game in daily.NAMES:
            pattern = daily._ROWS[game]
            with self.subTest(game=game):
                self.assertEqual(set(re.compile(pattern, re.ASCII).groupindex),
                                 {"period", "y", "m", "d", "sorted", "extra", "drawn"})
                self.assertIn(r"(?P<period>\d{9})", pattern)
                self.assertIn(r"(?P<sorted>(?:\d\d ){6})", pattern)
                self.assertTrue(pattern.endswith(r"(?P<drawn>(?:\d\d ){6})(?!\d)"))
        self.assertEqual(list(daily.Row.__dataclass_fields__), ["period", "day", "main", "extra"])

    def test_only_that_page_and_a_neutral_name(self) -> None:
        host, page = fetch.DAILY_HOST, fetch.DAILY_URL
        self.assertEqual(fetch.check_url(page), page)
        for url in (f"https://{host}/", f"{page}?x=1", f"{page}l",
                    page.replace("result_all", "news"), page.replace("https:", "http:"),
                    page.replace(host, f"{host}:443")):
            with self.subTest(url=url), self.assertRaises(fetch.AccessDenied):
                fetch.check_url(url)
        self.assertNotIn("lotto", fetch.user_agent(page))
        self.assertEqual(fetch.user_agent(page), fetch.DAILY_USER_AGENT)
        self.assertEqual(fetch.user_agent(f"https://{fetch.CDN_HOST}/robots.txt"),
                         fetch.USER_AGENT)


class PeriodTest(unittest.TestCase):
    """The period-counting statements of ``_checked`` itself, run on the announced
    (date, sequence) facts of schedule.py. No number, row or page: ``_checked`` as a
    whole is not run."""

    def period(self, game: str, day: date, last: date, newest: str) -> str:
        body = function(DAILY, "_checked").body
        start = next(i for i, s in enumerate(body)
                     if matches(pattern("first, number = ..."), s))
        statements = body[start:start + 3]
        compare = body[start + 3]
        self.assertEqual([type(s) for s in statements], [ast.Assign, ast.If, ast.AugAssign])
        env = {"row": types.SimpleNamespace(day=day), "last": last,
               "newest": {"period": newest}, "date": date, "timedelta": timedelta,
               "expects": partial(routine.expects_draw, game, schedule.CALENDARS[game],
                                  changes=routine.Exceptions())}
        exec(compile(ast.Module(statements, []), "daily._checked", "exec"), env)  # noqa: S102
        formula = ast.Expression(compare.test.comparators[0])
        return eval(compile(formula, "daily._checked", "eval"), env)  # noqa: S307

    @staticmethod
    def label(day: date, sequence: int) -> str:
        return f"{day.year - 1911:03d}{sequence:06d}"

    def test_announced_lotto_sequences_within_a_year_and_across_years(self) -> None:
        facts = sorted(f for year in schedule.LOTTO_ADDED for f in schedule.announced(year))
        self.assertGreater(len(facts), 100)
        for (last, before), (day, sequence) in zip(facts, facts[1:]):
            with self.subTest(day=day):
                # within a year this counts on from ``last``; else from 1 January
                self.assertEqual(self.period("L", day, last, self.label(last, before)),
                                 self.label(day, sequence))

    def test_announced_super_lotto_anchors_from_1_january(self) -> None:
        anchors = schedule.CORROBORATION["P"].anchors
        for (earlier, before, _), (period, day, _url) in zip(anchors, anchors[1:]):
            with self.subTest(period=period):
                self.assertEqual(self.period("P", day, before, earlier), period)


class EmptyStateTest(unittest.TestCase):
    """The real clock, the schedule and an empty directory or header-only files."""

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)

    def latest_due(self, game: str, now: datetime) -> date:
        today = now.astimezone(due.TAIPEI).date()
        return next(day for day in (today - timedelta(n) for n in range(60))
                    if routine.expects_draw(game, schedule.CALENDARS[game], day,
                                            routine.Exceptions())
                    and due.due_at(day, routine.DRAW_TIME, routine.DELAY_HOURS) <= now)

    def never(self, url: str, timeout: float) -> None:
        self.fail(f"asked for {url}")

    def test_without_data_nothing_is_asked_or_logged(self) -> None:
        self.assertTrue(daily.enabled())
        now = datetime.now(due.TAIPEI)
        self.assertEqual(daily.wanted(self.data, now, routine.DRAW_TIME, routine.DELAY_HOURS), {})
        fetcher = fetch.Fetcher(opener=self.never, sleep=self.fail, attempts=1)
        self.assertEqual(daily.run(fetcher, self.data, now), {"status": "idle", "stored": []})
        self.assertEqual(list(self.data.iterdir()), [])
        for game in daily.NAMES:
            with self.subTest(game=game), self.assertRaisesRegex(ValueError, "no yearly data"):
                daily._known(self.data, game)
        (self.data / "canonical").mkdir()
        (self.data / "canonical" / "draws_L.csv").write_bytes(HEADER_ONLY)
        with self.assertRaisesRegex(ValueError, "no yearly data"):
            daily._known(self.data, "L")

    def test_the_first_read_is_at_the_due_time_of_the_earlier_draw(self) -> None:
        now = datetime.now(due.TAIPEI)
        settings = routine.DRAW_TIME, routine.DELAY_HOURS
        days = {game: self.latest_due(game, now) for game in daily.NAMES}
        for game, day in days.items():
            with self.subTest(game=game):
                self.assertEqual(daily.next_read(self.data, {game: day}, *settings),
                                 due.due_at(day, *settings))
        self.assertEqual(daily.next_read(self.data, days, *settings),
                         due.due_at(min(days.values()), *settings))
        self.assertIsNone(daily.next_read(self.data, {}, *settings))

    def test_an_unreadable_log_allows_no_read(self) -> None:
        (self.data / daily.LOG_FILE).mkdir()  # a real folder where the file should be
        self.assertEqual(daily.halted(self.data), "unreadable")
        days = {"L": self.latest_due("L", datetime.now(due.TAIPEI))}
        with self.assertRaises(OSError):
            daily.next_read(self.data, days, routine.DRAW_TIME, routine.DELAY_HOURS)

    def cli(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = data_cli.main(["--data-dir", str(self.data), *argv])
        return code, out.getvalue()

    def problems(self) -> list[str]:
        return json.loads(self.cli("status")[1])["problems"]

    def test_an_unfit_daily_file_is_named_and_an_empty_one_is_not(self) -> None:
        self.assertEqual(daily.read(self.data, "L"), (None, ""))
        rows, why = daily.check_rows(HEADER_ONLY, "L")
        self.assertEqual((len(rows), why), (0, ""))
        path = self.data / "daily" / "draws_L.csv"
        path.mkdir(parents=True)
        self.assertEqual(daily.read(self.data, "L"), (None, "unreadable"))
        path.rmdir()
        path.write_bytes(HEADER_ONLY)
        self.assertFalse([p for p in self.problems() if p.startswith("daily_skipped")])
        path.write_bytes(bytes(daily.MAX_DAILY + 1))  # zeros: refused by length, never parsed
        self.assertEqual(daily.check_rows(path.read_bytes(), "L"), (None, "size"))
        self.assertIn("daily_skipped_L_size", self.problems())


if __name__ == "__main__":
    unittest.main()
