"""Data pipeline entry point.

  update [--years 96-115] [--import-plan JSON]
                             one run: index, yearly ZIPs (latest and gappy years
                             again), then import if a plan is given
  probe                      test that the official endpoints answer (saves nothing)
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
Exit codes: 0 ok, 1 failed, 2 access denied (do not retry).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.data.fetch import (  # noqa: E402
    INDEX_URL, METADATA_URL, PLATFORM_INDEX_URL, AccessDenied, FetchError, Fetcher)
from lotto_studio.data.store import save_raw  # noqa: E402


def check_data_dir(path: Path, root: Path = ROOT) -> Path:
    """Resolve ``path`` (symlinks included); inside the repository only data/ is allowed."""
    repo, target = root.resolve(), path.resolve()
    if target.is_relative_to(repo) and not target.is_relative_to(repo / "data"):
        raise ValueError(f"--data-dir inside the repository must be under data/: {target}")
    return target


def probe() -> int:
    """One request per endpoint, no retries."""
    fetcher, code = Fetcher(attempts=1), 0
    for name, url in (("metadata", METADATA_URL), ("index", INDEX_URL)):
        try:
            print(f"{name}: OK, {len(fetcher.get(url))} bytes")
        except AccessDenied as exc:
            print(f"{name}: DENIED, {exc}")
            code = 2
        except FetchError as exc:
            print(f"{name}: FAILED, {exc}")
            code = code or 1
    return code


def index(args: argparse.Namespace) -> int:
    from lotto_studio.data.index import parse_index

    url = INDEX_URL if args.source == "agency" else PLATFORM_INDEX_URL
    raw = args.file.read_bytes() if args.file else Fetcher().get(url)
    frame = parse_index(raw)  # validate before saving
    save_raw(args.data_dir, raw, "data.gov.tw:72921:index", str(args.file or url))
    print(frame[["資料所屬年度", "檔案名稱", "host", "downloadable"]].to_string(index=False))
    print(f"{len(frame)} links, {int(frame['downloadable'].sum())} on authorised hosts")
    return 0


def years(args: argparse.Namespace) -> int:
    from lotto_studio.data import quality
    from lotto_studio.data.download import MIN_INTERVAL, SOURCE_ID, download_years
    from lotto_studio.data.index import parse_index
    from lotto_studio.data.update import parse_years

    if not quality.SOURCES[SOURCE_ID].download_confirmed:
        raise AccessDenied("yearly files: download not confirmed in quality.SOURCES")

    wanted = parse_years(args.years)
    frame = parse_index(Fetcher().get(PLATFORM_INDEX_URL))
    rows = frame[frame["資料所屬年度"].isin([str(y) for y in wanted])]
    if len(rows) != len(wanted) or not rows["downloadable"].all():
        raise ValueError("index does not offer an authorised link for every requested year")
    links = dict(zip(rows["資料所屬年度"], rows["下載連結"]))
    for item in download_years(Fetcher(min_interval=MIN_INTERVAL), links, args.data_dir,
                               frozenset(args.refresh)):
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
    from lotto_studio.data.download import MIN_INTERVAL
    from lotto_studio.data.update import load_plan, log_run, parse_years, run_update

    try:  # a bad plan or year range is logged too, before anything goes online
        plan = load_plan(args.import_plan.read_bytes()) if args.import_plan else None
        wanted = parse_years(args.years) if args.years else None
        # One attempt per request: on a server error the run is logged and ends.
        fetcher = Fetcher(attempts=1, min_interval=MIN_INTERVAL)
        summary = run_update(fetcher, args.data_dir, wanted, plan)
    except (AccessDenied, FetchError, OSError, ValueError) as exc:
        log_run(args.data_dir, "denied" if isinstance(exc, AccessDenied) else "failed", str(exc))
        raise
    log_run(args.data_dir, "ok", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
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
    try:
        if args.command == "probe":
            return probe()
        args.data_dir = check_data_dir(args.data_dir)  # before any network or write
        commands = {"index": index, "years": years, "register": register,
                    "import": import_draws, "update": update}
        return commands[args.command](args)
    except AccessDenied as exc:
        print(f"DENIED: {exc}", file=sys.stderr)
        return 2
    except (FetchError, OSError, ValueError) as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
