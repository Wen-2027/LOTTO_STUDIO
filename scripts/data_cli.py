"""Data pipeline entry point.

  update [--years 96-115] [--import-plan JSON] [--retry-minutes N]
                             one run: index, yearly ZIPs (latest and gappy years
                             again), then import (official layout unless a plan
                             is given). If the daily result page is in use, it is
                             read as well, once per draw; the two do not affect
                             each other
  daily-resume               allow requests to the daily page again after a stop
                             (`status`: daily_stopped); read the reason first
  due [--draw-time 20:30] [--delay-hours 4]
                             overdue draw dates; exit 6 if the daily page may be
                             read now, 3 if a retry is useful (only without the daily
                             page), 5 if something is missing or unconfirmed, 0 if none
  status                     last update and overdue draws; exit 1 if it needs a look
  accept --zips DIR --decision ISSUE_COMMENT_URL [--backtest-periods N] [--report FILE]
                             register, import and analyse yearly ZIPs; writes an
                             aggregates-only report (D-044)
  recheck [--game P] [--backtest-periods N] [--report FILE]
                             analyse the data already imported by accept again
                             (default: game P only, D-052); no ZIPs, no import,
                             writes nothing but the report
  snapshot [--code-ref SHA]  versioned copy of data/ with SHA256SUMS
  publish (--to DIR | --github [--force]) [--code-ref SHA]
                             encrypted bundle of the observations (key in
                             LOTTO_BUNDLE_KEY); refused for every source until
                             cloud transfer rights are confirmed. --github writes
                             to the private repository LOTTO_STUDIO_BUNDLE_REPO
                             (token in LOTTO_STUDIO_BUNDLE_WRITE_TOKEN) and skips
                             unchanged data unless --force. Prints verify_key, the
                             public key for the app's settings (not a secret)
  unpack --bundle FILE --to NEW_DIR
                             decrypt a bundle (key in LOTTO_BUNDLE_KEY) and restore its
                             observations: recovery and drills
  verify --snapshot DIR [--expect SUMS_SHA256]
  restore --snapshot DIR [--to NEW_DIR]
                             without --to: drill in a temporary directory
  probe                      test that the official endpoints answer (saves no data)
  index [--source platform|agency] [--file PATH]
                             download (or read) the 72921 index; default is the
                             data.gov.tw converted copy
  years [--years 96-115] [--refresh 115]
                             download the yearly ZIPs (robots.txt first); private
                             use only (D-031), rights not fully verified
  register --zip PATH --url URL --owner-supplied --decision ISSUE_COMMENT_URL
                             record a yearly ZIP the Owner fetched by hand
  import --game L (--archive SHA256 --member NAME | --file CSV --source-id ID)
         --mapping JSON --date-format FMT [--first-period YYYNNNNNN]
                             validate one authorised draw file, add it to the
                             observations, rebuild canonical and quarantine

The same ``import`` command does the first load and every incremental update.
--data-dir may be outside the repository or under its git-ignored data/ only.
Year boundaries stay GAP_UNVERIFIED until an official draw calendar is
registered. Conflicting periods are quarantined, never overwritten.
probe, index and years ask nothing while a source's refusal or wait is running
(request_hold.json), and a refusal they get starts one, as in update.
Commands that write data take an exclusive lock (--lock-timeout seconds).
Exit codes: 0 ok, 1 failed, 2 refused or asked to wait (do not retry),
4 updated, but some files could not be fetched or imported (the rest is stored).
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))  # -I does not add it

from lotto_studio.data.routine import DELAY_HOURS, DRAW_TIME  # noqa: E402
from lotto_studio.data.fetch import (  # noqa: E402
    INDEX_URL, METADATA_URL, PLATFORM_INDEX_URL, AccessDenied, FetchError, Fetcher)
from lotto_studio.data.store import save_raw, write_atomic  # noqa: E402

PUBLISH_STATE = "publish_state.json"  # in the data directory: last publish --github


def check_data_dir(path: Path, root: Path = ROOT) -> Path:
    """Resolve ``path`` (symlinks included); inside the repository only data/ is allowed."""
    repo, target = root.resolve(), path.resolve()
    if target.is_relative_to(repo) and not target.is_relative_to(repo / "data"):
        raise ValueError("--data-dir (likewise --zips, --report) inside the repository "
                         f"must be under data/: {target}")
    return target


def probe(data_dir: Path) -> int:
    """One request per endpoint (robots.txt first at the agency), no retries."""
    from lotto_studio.data.due import TAIPEI
    from lotto_studio.data.update import ask_agency, request_hold

    fetcher, code = Fetcher(attempts=1), 0
    year = datetime.now(TAIPEI).year - 1911
    for name, ask in (
            ("metadata", lambda: f"{len(fetcher.get(METADATA_URL))} bytes"),
            ("agency year index", lambda: f"{year} " + (
                "listed" if ask_agency(fetcher, year)[0] else "not listed"))):
        start = time.monotonic()
        try:
            with request_hold(data_dir):
                text = f"OK, {ask()}"
        except AccessDenied as exc:
            text, code = f"DENIED, {exc}", 2
        except (FetchError, ValueError) as exc:
            text, code = f"FAILED, {exc}", code or 1
        print(f"{name}: {text} ({time.monotonic() - start:.0f} s)")
    return code


def index(args: argparse.Namespace) -> int:
    from lotto_studio.data.index import parse_index
    from lotto_studio.data.update import request_hold

    url = INDEX_URL if args.source == "agency" else PLATFORM_INDEX_URL
    if args.file:
        raw = args.file.read_bytes()
    else:
        with request_hold(args.data_dir):
            raw = Fetcher().get(url)
    frame = parse_index(raw)  # validate before saving
    save_raw(args.data_dir, raw, "data.gov.tw:72921:index", str(args.file or url))
    print(frame[["資料所屬年度", "檔案名稱", "host", "downloadable"]].to_string(index=False))
    print(f"{len(frame)} links, {int(frame['downloadable'].sum())} on authorised hosts")
    return 0


def years(args: argparse.Namespace) -> int:
    from lotto_studio.data import quality
    from lotto_studio.data.download import MIN_INTERVAL, SOURCE_ID, download_years
    from lotto_studio.data.index import parse_index
    from lotto_studio.data.update import parse_years, request_hold

    if not quality.SOURCES[SOURCE_ID].download_confirmed:
        raise AccessDenied("yearly files: download not confirmed in quality.SOURCES")

    wanted = parse_years(args.years)
    with request_hold(args.data_dir):
        raw = Fetcher().get(PLATFORM_INDEX_URL)
    frame = parse_index(raw)
    rows = frame[frame["資料所屬年度"].isin([str(y) for y in wanted])]
    if len(rows) != len(wanted) or not rows["downloadable"].all():
        raise ValueError("index does not offer an authorised link for every requested year")
    links = dict(zip(rows["資料所屬年度"], rows["下載連結"]))
    with request_hold(args.data_dir):
        items = download_years(Fetcher(min_interval=MIN_INTERVAL), links, args.data_dir,
                               frozenset(args.refresh))
    for item in items:
        print(json.dumps(item, ensure_ascii=False))
    return 0


def register(args: argparse.Namespace) -> int:
    from lotto_studio.data.download import register_owner_supplied

    path = register_owner_supplied(args.data_dir, args.zip.read_bytes(), args.url,
                                   args.decision)
    print(json.dumps({"sha256": path.stem, "acquired_by": "Owner",
                      "claimed_url": args.url}, ensure_ascii=False))
    return 0


def _import_input(args: argparse.Namespace) -> tuple[bytes, str, str]:
    """Registered (official) ids only for bytes this program downloaded."""
    from lotto_studio.data import quality
    from lotto_studio.data.archive import read_members
    from lotto_studio.data.download import read_recorded

    if args.archive:
        if args.file or args.source_id or not args.member:
            raise ValueError("--archive takes --member only (no --file / --source-id)")
        raw, source_id = read_recorded(args.data_dir, args.archive)
        members = read_members(raw)
        if args.member not in members:
            raise ValueError(f"no member {args.member!r}; has {sorted(members)}")
        return members[args.member], source_id, f"{args.archive}!{args.member}"
    if not args.file or not args.source_id or args.member:
        raise ValueError("give --archive with --member, or --file with --source-id")
    if args.source_id in quality.SOURCES:
        raise ValueError(f"{args.source_id} is reserved for downloaded archives")
    return args.file.read_bytes(), args.source_id, args.file.name


def import_draws(args: argparse.Namespace) -> int:
    from lotto_studio.data.update import import_csv

    raw, source_id, origin = _import_input(args)
    mapping = json.loads(args.mapping.read_text(encoding="utf-8"))
    report, _ = import_csv(args.data_dir, args.game, raw, source_id, origin, mapping,
                        args.date_format, args.first_period)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def update(args: argparse.Namespace) -> int:
    """The daily page and the yearly files, neither waiting for the other."""
    from lotto_studio.data import daily
    from lotto_studio.data.download import MIN_INTERVAL
    from lotto_studio.data.update import timing

    if args.years or not daily.enabled():
        return _update_yearly(args)
    codes = []
    try:
        result = daily.run(Fetcher(attempts=1, min_interval=MIN_INTERVAL), args.data_dir,
                           datetime.now(timezone.utc), *timing())
        if result["status"] != "idle":
            print("daily page: " + json.dumps(result, ensure_ascii=False), file=sys.stderr)
            codes.append({"failed": 1, "stopped": 2}.get(str(result["status"]), 0))
    except Exception as exc:  # boundary: nothing here may hold up the yearly files
        codes.append(_failed(exc))
        with contextlib.suppress(Exception):
            daily.log(args.data_dir, "failed", detail=f"{type(exc).__name__}: {exc}")
    if not args.retry:  # within one night only the daily page can have changed
        try:
            codes.append(_update_yearly(args))
        except (FetchError, OSError, ValueError) as exc:
            codes.append(_failed(exc))
    if len(set(codes)) < 2:
        return codes[0] if codes else 0
    return 4 if {0, 4} & set(codes) else 1


def _failed(exc: Exception) -> int:
    refused = isinstance(exc, AccessDenied)
    print(f"{'DENIED' if refused else 'FAILED'}: {exc}", file=sys.stderr)
    return 2 if refused else 1


def _update_yearly(args: argparse.Namespace) -> int:
    from lotto_studio.data.download import MIN_INTERVAL
    from lotto_studio.data.update import (
        load_plan, log_run, official_plan, parse_years, run_update)

    try:  # a bad plan or year range is logged too, before anything goes online
        plan = load_plan(args.import_plan.read_bytes()) if args.import_plan else official_plan()
        wanted = parse_years(args.years) if args.years else None
        # One attempt per request. A server error is logged and ends the run, except where
        # run_update goes on without that answer (e.g. with saved link lists, T-219).
        fetcher = Fetcher(attempts=1, min_interval=MIN_INTERVAL)
        summary = run_update(fetcher, args.data_dir, wanted, plan)
    except (AccessDenied, FetchError, OSError, ValueError) as exc:
        # A server asking us to slow down is not retried before the next schedule either.
        limited = isinstance(exc, FetchError) and exc.status == 429
        status = "denied" if isinstance(exc, AccessDenied) else (
            "rate_limited" if limited else "failed")
        # The caller's retry would come sooner than the server asked for.
        wait = getattr(exc, "retry_after", None)
        too_soon = (wait is not None and args.retry_minutes is not None
                    and wait > args.retry_minutes * 60)
        if too_soon and not limited:
            status = "wait_requested"
        log_run(args.data_dir, status, str(exc))
        if limited or too_soon:
            raise AccessDenied(f"asked to wait, not retrying: {exc}") from exc
        raise
    result = summary["import"]
    failures = result["failures"] if isinstance(result, dict) else []
    missed = summary.get("download_failures", [])
    if missed:  # not every file arrived; a text detail, as the NAS report reads it
        log_run(args.data_dir, "failed", "; ".join(f"{m['year']} {m['error']}" for m in missed))
    else:
        log_run(args.data_dir, "partial" if failures else "ok", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for item in missed:
        print(f"download failed: {item['year']} {item['error']}", file=sys.stderr)
    for item in failures:
        print("import failed: " + " ".join(filter(None, (
            item["year"], item["game"], item["error"], item["reason"]))), file=sys.stderr)
    return 4 if failures or missed else 0


def _one_view(args: argparse.Namespace) -> argparse.Namespace:
    """``args`` whose data directory is read once per file, for a command that only reads."""
    from lotto_studio.data.readview import ReadView

    return argparse.Namespace(**{**vars(args), "data_dir": ReadView(args.data_dir)})


def due_cmd(args: argparse.Namespace) -> int:
    from lotto_studio.data import daily
    from lotto_studio.data.due import TAIPEI, report

    args = _one_view(args)
    now, settings = datetime.now(TAIPEI), (args.draw_time, args.delay_hours)
    result = report(args.data_dir, now, *settings)
    print(json.dumps(result, ensure_ascii=False))
    if daily.enabled():  # it has its own times; the yearly files are not asked every hour
        with contextlib.suppress(OSError):  # no log, no read: `status` names it
            if daily.may_read(args.data_dir, now, *settings):
                return 6
    elif any(game["retry_useful"] for game in result.values()):
        return 3
    return 5 if any(game["overdue"] or game["awaiting_yearly"] for game in result.values()) else 0


def daily_resume(args: argparse.Namespace) -> int:
    from lotto_studio.data import daily

    print("resumed" if daily.resume(args.data_dir) else "the daily source was not stopped")
    return 0


def status_cmd(args: argparse.Namespace) -> int:
    """For a task scheduler: a non-zero exit is the notification. Sends nothing."""
    from lotto_studio.data import daily
    from lotto_studio.data.due import TAIPEI, report
    from lotto_studio.data.runs import read_run
    from lotto_studio.data.update import last_run, new_year_problem

    args = _one_view(args)
    last = last_run(args.data_dir)
    now, settings = datetime.now(TAIPEI), (args.draw_time, args.delay_hours)
    games = report(args.data_dir, now, *settings)
    problems = ["never_ran"] if last is None else []
    if last is not None and last["status"] != "ok":
        problems.append(f"last_run_{last['status']}")
    if word := new_year_problem(args.data_dir):
        problems.append(f"new_year_{word}")
    if "index_failed" in read_run(args.data_dir).problems:
        problems.append("index_failed")
    try:  # plain JSON: status must work without the packages publishing needs
        sent = json.loads((args.data_dir / PUBLISH_STATE).read_text("utf-8"))["ok"]
    except (OSError, ValueError, KeyError, TypeError):
        sent = None
    if sent is False:
        problems.append("publish_failed")
    elif sent is not True and os.environ.get("LOTTO_STUDIO_BUNDLE_REPO", "").strip():
        problems.append("publish_unknown")  # on (as nas_run._publishes), nothing shows a send
    # A draw that became due within the last day may simply not be published yet.
    problems += [f"stale_{game}" for game, result in games.items() if result["late"]]
    for game in games:
        if why := daily.read(args.data_dir, game)[1]:
            problems.append(f"daily_skipped_{game}_{why}")
        elif daily.mismatched(args.data_dir, game):
            problems.append(f"daily_mismatch_{game}")
    asked = None
    with contextlib.suppress(OSError):  # halted() then says so
        asked = next(iter(daily.read_log(args.data_dir)[-1:]), None)
    if daily.enabled():
        if halted := daily.halted(args.data_dir):
            problems.append(f"daily_{halted}")
        elif asked and asked["status"] not in ("ok", "resumed") and daily.next_read(
                args.data_dir, daily.wanted(args.data_dir, now, *settings), *settings) is None:
            # no read left for this draw; before that, the page may simply not be updated yet
            problems.append(f"daily_{asked['status']}")
    files = {}  # to compare with the health page: equal hashes mean equal draws
    for game in games:
        path = args.data_dir / "observations" / f"draws_{game}.csv"
        if path.is_file():
            files[game] = hashlib.sha256(path.read_bytes()).hexdigest()
    print(json.dumps({"problems": problems, "last_run": last, "games": games,
                      "daily": asked, "observations_sha256": files},
                     ensure_ascii=False))
    return 1 if problems else 0


def accept(args: argparse.Namespace) -> int:
    import owner_acceptance  # next to this file

    check_data_dir(args.zips)  # real files must not sit inside the repository
    target = check_data_dir(args.report) if args.report else None
    report = owner_acceptance.run(args.data_dir, args.zips, args.decision,
                                  args.backtest_periods)
    return _finish(args.data_dir, report, target)


def recheck(args: argparse.Namespace) -> int:
    import owner_acceptance

    target = check_data_dir(args.report) if args.report else None
    games = tuple(dict.fromkeys(args.game or ["P"]))
    report = owner_acceptance.recheck(args.data_dir, games, args.backtest_periods)
    return _finish(args.data_dir, report, target)


def _finish(data_dir: Path, report: dict, target: Path | None) -> int:
    import owner_acceptance

    path = owner_acceptance.write_report(data_dir, report, target)
    print(f"report (aggregates only): {path}")
    for failure in report["failures"]:
        print(" ".join(filter(None, failure.values())), file=sys.stderr)
    return 1 if report["failures"] else 0


def snapshot_cmd(args: argparse.Namespace) -> int:
    from lotto_studio.data.snapshot import create

    print(json.dumps(create(args.data_dir, args.code_ref), ensure_ascii=False))
    return 0


def publish_cmd(args: argparse.Namespace) -> int:
    from lotto_studio.data import publish as publishing
    from lotto_studio.data.blobstore import DirectoryStore
    from lotto_studio.data.bundle import BundleError

    state, target = None, ""
    if args.github:
        state = args.data_dir / PUBLISH_STATE
        if args.force:
            state.unlink(missing_ok=True)
    try:
        if args.github:  # settings from the environment only, never the command line
            from lotto_studio.data.githubstore import GitHubWriter

            # T-146: settings an earlier deploy-on left must not write plaintext
            if os.environ.get("LOTTO_STUDIO_DEPLOY_REPO", "").strip():
                print("部署庫設定已忽略：簽章分離啟用前不寫出未加密的部署檔（T-146）。"
                      "清除請在 NAS 執行 publish-off，再重新 publish-on。", file=sys.stderr)
            target = os.environ.get("LOTTO_STUDIO_BUNDLE_REPO", "")
            store = GitHubWriter(target, os.environ.get("LOTTO_STUDIO_BUNDLE_WRITE_TOKEN", ""))
        else:
            store = DirectoryStore(check_data_dir(args.to))
        result = publishing.publish(args.data_dir, store, os.environ.get("LOTTO_BUNDLE_KEY", ""),
                                    args.code_ref, state, target)
    except publishing.TransferDenied as exc:
        print(f"DENIED: {exc}", file=sys.stderr)
        if state is None or not publishing.CLOUD_TRANSFER_ALLOWED:
            return 2  # nothing is authorised yet: no fault of this run
        # some sources are authorised, these rows are not: the app would go stale unseen
        write_atomic(state, b'{"ok": false}')
        return 1
    except (BundleError, OSError, ValueError) as exc:
        if state is None:  # --to: fail as before
            raise
        write_atomic(state, b'{"ok": false}')  # `status` reports it; the next run sends
        # BundleError and OSError hold no key, token, repository or URL; others might
        reason = f": {exc}" if isinstance(exc, (BundleError, OSError)) else ""
        print(f"FAILED: publish: {type(exc).__name__}{reason}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


def unpack_cmd(args: argparse.Namespace) -> int:
    from lotto_studio.data.bundle import MAX_BUNDLE, BundleError, parse_key, unpack
    from lotto_studio.data.draws import load_canonical

    target = check_data_dir(args.to)
    if target.exists():
        raise ValueError("--to must not exist yet; nothing is overwritten")
    try:
        with args.bundle.open("rb") as handle:
            blob = handle.read(MAX_BUNDLE + 1)
        # any age is wanted here; the date is printed for the reader to judge
        opened = unpack(blob, parse_key(os.environ.get("LOTTO_BUNDLE_KEY", "")),
                        "0001-01-01T00:00:00Z")
        rows = {name: len(load_canonical(content)) for name, content in opened.members.items()}
    except BundleError as exc:
        print(f"FAILED: unpack: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    for name, content in opened.members.items():
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        write_atomic(target / name, content)
    print(json.dumps({"created_at": opened.created_at, "code_sha": opened.code_sha,
                      "rows": rows, "daily_skipped": opened.daily_skipped}))
    return 0


def _verdict(errors: list[str]) -> int:
    for error in errors:
        print(error, file=sys.stderr)
    print(json.dumps({"ok": not errors, "errors": len(errors)}))
    return 1 if errors else 0


def verify_cmd(args: argparse.Namespace) -> int:
    from lotto_studio.data.snapshot import verify

    return _verdict(verify(args.snapshot, args.expect))


def restore_cmd(args: argparse.Namespace) -> int:
    from lotto_studio.data.snapshot import restore

    if args.to:
        return _verdict(restore(args.snapshot, check_data_dir(args.to), args.expect))
    args.data_dir.mkdir(parents=True, exist_ok=True)  # same volume, room enough
    with tempfile.TemporaryDirectory(dir=args.data_dir, prefix=".drill-") as tmp:
        return _verdict(restore(args.snapshot, Path(tmp) / "restored", args.expect))


# Commands that change the data directory, or must read it unchanged, and so lock it.
WRITERS = frozenset({"index", "years", "register", "import", "update", "snapshot", "accept",
                     "publish", "daily-resume"})


def _locked(args: argparse.Namespace, command) -> int:  # type: ignore[no-untyped-def]
    from lotto_studio.data.lock import LockTimeout, data_lock
    from lotto_studio.data.update import log_run

    try:
        with data_lock(args.data_dir, args.lock_timeout):
            return command(args)
    except LockTimeout as exc:
        if args.command == "update":
            log_run(args.data_dir, "failed", str(exc))
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--lock-timeout", type=float, default=600.0)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("probe")
    idx = sub.add_parser("index")
    idx.add_argument("--file", type=Path)
    idx.add_argument("--source", choices=("platform", "agency"), default="platform")
    yrs = sub.add_parser("years")
    yrs.add_argument("--years", default="96-115")
    yrs.add_argument("--refresh", action="append", default=[], help="download this year again")
    reg = sub.add_parser("register")
    reg.add_argument("--zip", type=Path, required=True)
    reg.add_argument("--url", required=True, help="official URL the Owner says it came from")
    reg.add_argument("--owner-supplied", action="store_true", required=True)
    reg.add_argument("--decision", required=True,
                     help="Issue comment URL recording the Owner's hand-over (D-030)")
    upd = sub.add_parser("update")
    upd.add_argument("--years", help="ROC year or range; default: every year in the index")
    upd.add_argument("--import-plan", type=Path)
    upd.add_argument("--retry-minutes", type=float,
                     help="the caller's retry delay; a longer server wait exits 2")
    upd.add_argument("--retry", action="store_true",
                     help="a repeat within the same night: if the daily page is in use, "
                          "ask only that")
    sub.add_parser("daily-resume")
    for name in ("due", "status"):
        command = sub.add_parser(name)
        command.add_argument("--draw-time", default=DRAW_TIME)
        command.add_argument("--delay-hours", type=float, default=DELAY_HOURS)
    acc = sub.add_parser("accept")
    acc.add_argument("--zips", type=Path, required=True)
    acc.add_argument("--decision", required=True,
                     help="Issue comment URL recording this hand-over (D-030)")
    acc.add_argument("--backtest-periods", type=int, default=100)
    acc.add_argument("--report", type=Path)
    rck = sub.add_parser("recheck")
    rck.add_argument("--game", choices=("L", "P"), action="append", help="default: P")
    rck.add_argument("--backtest-periods", type=int, default=100)
    rck.add_argument("--report", type=Path)
    snp = sub.add_parser("snapshot")
    snp.add_argument("--code-ref", default=os.environ.get("LOTTO_CODE_SHA", "unknown"))
    pub = sub.add_parser("publish")
    where = pub.add_mutually_exclusive_group(required=True)
    where.add_argument("--to", type=Path)
    where.add_argument("--github", action="store_true", help="the private repository")
    pub.add_argument("--force", action="store_true", help="send even if the data is unchanged")
    pub.add_argument("--code-ref", default=os.environ.get("LOTTO_CODE_SHA", ""))
    unp = sub.add_parser("unpack")
    unp.add_argument("--bundle", type=Path, required=True)
    unp.add_argument("--to", type=Path, required=True)
    for name in ("verify", "restore"):
        check = sub.add_parser(name)
        check.add_argument("--snapshot", type=Path, required=True)
        check.add_argument("--expect", help="SHA-256 of SHA256SUMS noted earlier")
        if name == "restore":
            check.add_argument("--to", type=Path)
    imp = sub.add_parser("import")
    imp.add_argument("--game", choices=("L", "P"), required=True)
    imp.add_argument("--file", type=Path)
    imp.add_argument("--archive", help="sha256 of a downloaded ZIP")
    imp.add_argument("--member", help="file name inside the ZIP")
    imp.add_argument("--mapping", type=Path, required=True)
    imp.add_argument("--date-format", required=True)
    imp.add_argument("--source-id")
    imp.add_argument("--first-period", help="launch period; without it: GAP_UNVERIFIED")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # a Windows console may not be UTF-8
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    try:
        args.data_dir = check_data_dir(args.data_dir)  # before any network or write
        if args.command == "probe":
            return probe(args.data_dir)
        commands = {"index": index, "years": years, "register": register,
                    "import": import_draws, "update": update, "snapshot": snapshot_cmd,
                    "verify": verify_cmd, "restore": restore_cmd, "accept": accept,
                    "recheck": recheck,
                    "due": due_cmd, "status": status_cmd, "daily-resume": daily_resume,
                    "publish": publish_cmd, "unpack": unpack_cmd}
        if args.command not in WRITERS:
            return commands[args.command](args)
        return _locked(args, commands[args.command])
    except AccessDenied as exc:
        print(f"DENIED: {exc}", file=sys.stderr)
        return 2
    except (FetchError, OSError, ValueError) as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
