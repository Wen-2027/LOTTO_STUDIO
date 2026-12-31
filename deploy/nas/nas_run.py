"""NAS scheduler: run ``data_cli.py update`` then ``snapshot`` once a day, then
``publish --github`` if LOTTO_STUDIO_BUNDLE_REPO is set.

Standard library only. It wakes daily at ``LOTTO_DRAW_TIME`` + ``LOTTO_DELAY_HOURS``
(Asia/Taipei; default 20:30 + 4 h, the Owner's fixed schedule, D-049 -- not an
official verification) and requests nothing unless a draw is due or missing:
normally Tue, Wed, Fri and Sat, plus added draws and catch-up.

If a draw that just became due is still missing, the run is repeated at most
``LOTTO_RETRY_MAX`` times, ``LOTTO_RETRY_MINUTES`` apart. A retry starts only if
the delay plus every command's timeout still ends before the next scheduled run.
Not retried: a refusal (403, robots.txt, rate limit) and a server asking to wait
longer than the retry delay. Where the daily result page is in use there are no such
repeats: the yearly files are requested once per scheduled day, and that page alone is
read again at READ_HOURS while the last draw is missing. A snapshot is
taken even if some files failed to import; the exit code then stays non-zero. A
publish refused because cloud transfer is not authorised is reported and does not fail the run; any other publish
failure does. Publishing also runs after a failed update, to report that failure with
the last good data, and on a day with nothing due or a later wake with nothing to read,
to send what a failed or cut off run left unsent (unchanged data are not sent again).

  nas_run.py                 wait for each scheduled time (container default)
  nas_run.py --once          run now and exit, without retries
  nas_run.py --daily         read the daily page now, if a read is due, and publish;
                             the yearly files are not asked
  nas_run.py --print-digest  digest of this code tree, to pin the audited version
  nas_run.py --data-requirements
                             hash-pinned lines of requirements.txt the NAS needs
"""
from __future__ import annotations

import hashlib
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TAIPEI = timezone(timedelta(hours=8))  # Taiwan has no daylight saving time
CODE_DIRS = ("src", "scripts", "deploy")
COMPOSE_FILE = "deploy/nas/compose.yml"
CODE_FILES = ("requirements.txt", COMPOSE_FILE)  # they decide what runs, too
# shared by install.py and owner_pc.py, which talk across the SSH connection
MARK = "LS-RESULT "  # starts the one line of install.py auto that owner_pc.py run reads
RELEASE = re.compile(r"[0-9]{8}T[0-9]{6}Z(-[0-9]{2})?")  # the name of a snapshot
# The data layer only; the app (Streamlit and friends) is not installed on the NAS.
# cryptography (and what it needs) is for publishing the encrypted bundle.
DATA_PACKAGES = ("numpy", "pandas", "python-dateutil", "tzdata",
                 "cryptography", "cffi", "pycparser")
# exit codes of data_cli.py
NOTHING_DUE, REFUSED, RETRY_USEFUL, PARTIAL, DAILY_USEFUL = 0, 2, 3, 4, 6
READ_HOURS = (0.0, 1.25, 7.0, 12.5)  # same as data/daily.py; a test keeps them equal
DRAW_TIME = "20:30"  # same as data/routine.py; a test keeps them equal
DELAY_HOURS = "4"  # the default of LOTTO_DELAY_HOURS; compose.yml has it too, a test compares
MAX_RETRIES, MIN_RETRY_MINUTES = 6, 30.0  # hard limits on what settings may ask for


def hands_off(now: datetime) -> bool:
    """Whether owner_pc.py run must not start: another project's time from 19:15 to 20:15
    and the updates with their retries from 00:15 to 04:30 (Taipei)."""
    local = now.astimezone(TAIPEI)
    minute = local.hour * 60 + local.minute
    return 19 * 60 + 15 <= minute < 20 * 60 + 15 or 15 <= minute < 4 * 60 + 30


def next_run(now: datetime, draw_time: str, delay_hours: float, later: float = 0.0) -> datetime:
    """The first scheduled moment after ``now`` (which must be timezone-aware), or that
    of the daily page ``later`` hours after it."""
    match = re.fullmatch(r"([01][0-9]|2[0-3]):([0-5][0-9])", draw_time)
    if not match or not 0 <= delay_hours < 24:
        raise ValueError("need LOTTO_DRAW_TIME=HH:MM and 0 <= LOTTO_DELAY_HOURS < 24")
    offset = timedelta(hours=int(match[1]) + delay_hours + later, minutes=int(match[2]))
    local = now.astimezone(TAIPEI)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    run = midnight + offset % timedelta(days=1)
    return run if run > local else run + timedelta(days=1)


def next_wake(now: datetime, draw_time: str, delay_hours: float) -> tuple[datetime, bool]:
    """The next moment to wake, and whether it is the full run or for the daily page only."""
    times = [next_run(now, draw_time, delay_hours, later) for later in READ_HOURS]
    return min(times), min(times) == times[0]


def code_digest(root: Path) -> str:
    """SHA-256 over every .py file under the code directories, then CODE_FILES."""
    digest = hashlib.sha256()
    for path in [*sorted(p for d in CODE_DIRS for p in (root / d).rglob("*.py")),
                 *(root / name for name in CODE_FILES)]:
        rel = path.relative_to(root).as_posix()
        digest.update(f"{rel}\0{hashlib.sha256(path.read_bytes()).hexdigest()}\n".encode())
    return digest.hexdigest()


def data_requirements(text: str) -> str:
    """Cut the data packages, with their hashes, out of the root requirements.txt.

    One source of truth; ``pip --require-hashes`` then fails on anything unlisted.
    """
    blocks: dict[str, list[str]] = {}
    current: list[str] = []
    for line in text.splitlines():
        if line[:1] not in ("", " ", "\t", "#"):
            current = blocks.setdefault(line.split("==")[0].strip(), [])
            current.append(line)
        elif line[:1] in (" ", "\t") and current:
            current.append(line)
        else:
            current = []
    bad = [n for n in DATA_PACKAGES if "--hash=" not in "".join(blocks.get(n, []))]
    if bad:
        raise ValueError(f"requirements.txt has no hash-pinned entry for {bad}")
    return "".join(f"{line}\n" for name in DATA_PACKAGES for line in blocks[name])


def check_code(env: Mapping[str, str], root: Path) -> str:
    """Guard against running another version than the audited one.

    This catches a wrong or edited checkout; it is not a defence against someone
    who can also edit this file or the settings.
    """
    sha = env.get("LOTTO_CODE_SHA", "")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("LOTTO_CODE_SHA must be the full audited commit SHA")
    if code_digest(root) != env.get("LOTTO_CODE_DIGEST", ""):
        raise ValueError("code does not match LOTTO_CODE_DIGEST; refusing to run")
    return sha


def _cli(env: Mapping[str, str], root: Path) -> list[str]:
    return [sys.executable, "-I", "-B", str(root / "scripts" / "data_cli.py"),
            "--data-dir", env.get("LOTTO_DATA_DIR", "/data")]


def _due(env: Mapping[str, str], root: Path) -> list[str]:
    return [*_cli(env, root), "due", "--draw-time", env.get("LOTTO_DRAW_TIME", DRAW_TIME),
            "--delay-hours", str(float(env.get("LOTTO_DELAY_HOURS", DELAY_HOURS)))]


def _run_timeout(env: Mapping[str, str]) -> float:
    return float(env.get("LOTTO_RUN_TIMEOUT", "1800"))


def run_once(
    env: Mapping[str, str], root: Path = ROOT, run: Callable = subprocess.run,
    retry_minutes: float | None = None, again: bool = False,
) -> int:
    sha = check_code(env, root)
    base = _cli(env, root)
    plan = env.get("LOTTO_IMPORT_PLAN")
    update = [*base, "update", *(["--import-plan", plan] if plan else [])]
    # The timeout ends a hung run; the kernel then releases its lock.
    if retry_minutes is not None:
        update += ["--retry-minutes", f"{retry_minutes:g}"]
    if again:
        update.append("--retry")
    timeout = _run_timeout(env)
    code = run(update, timeout=timeout).returncode
    stored = code in (0, PARTIAL)
    if stored:
        snapshot = run([*base, "snapshot", "--code-ref", sha], timeout=timeout).returncode
        if snapshot:
            return snapshot
    # After a failed update too: the app shows that failure with the last good data.
    sent = publish(env, root, run, sha)
    return sent or code if stored else code


def publish(env: Mapping[str, str], root: Path, run: Callable, sha: str) -> int:
    """Does nothing when publishing is off; the command itself skips what was sent already."""
    if not _publishes(env):
        return 0
    sent = run([*_cli(env, root), "publish", "--github", "--code-ref", sha],
               timeout=_run_timeout(env)).returncode
    if sent == REFUSED:
        print("publish refused: cloud transfer is not authorised; nothing was sent. "
              "The update itself is not affected.", file=sys.stderr, flush=True)
        return 0
    return sent


def _publishes(env: Mapping[str, str]) -> bool:
    return bool(env.get("LOTTO_STUDIO_BUNDLE_REPO", "").strip())


def retry_settings(env: Mapping[str, str]) -> tuple[int, float]:
    retries = int(env.get("LOTTO_RETRY_MAX", "3"))
    minutes = float(env.get("LOTTO_RETRY_MINUTES", "60"))
    if not 0 <= retries <= MAX_RETRIES or not minutes >= MIN_RETRY_MINUTES:
        raise ValueError(f"need 0 <= LOTTO_RETRY_MAX <= {MAX_RETRIES} and "
                         f"LOTTO_RETRY_MINUTES >= {MIN_RETRY_MINUTES:g}")
    return retries, minutes


def _due_code(env: Mapping[str, str], root: Path, run: Callable) -> int | None:
    """Exit code of the due check; None if it did not end in time."""
    try:
        return run(_due(env, root), timeout=_run_timeout(env)).returncode
    except subprocess.SubprocessError as exc:
        print(f"due check failed: {exc}", file=sys.stderr, flush=True)
        return None


def run_scheduled(
    env: Mapping[str, str], root: Path = ROOT, run: Callable = subprocess.run,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], datetime] = lambda: datetime.now(TAIPEI),
) -> int:
    """One scheduled run plus its bounded retries. Returns the last exit code."""
    sha = check_code(env, root)  # first: a skipped day must not hide a wrong checkout
    retries, minutes = retry_settings(env)
    draw_time = env.get("LOTTO_DRAW_TIME", DRAW_TIME)
    delay = float(env.get("LOTTO_DELAY_HOURS", DELAY_HOURS))
    deadline = next_run(clock(), draw_time, delay)
    # Skip only on a clear "nothing due": if the check itself fails, update anyway.
    if _due_code(env, root, run) == NOTHING_DUE:
        print("no draw is due or missing; nothing to fetch", flush=True)
        return publish(env, root, run, sha)  # only if an earlier transfer failed
    for attempt in range(retries + 1):
        try:
            code = run_once(env, root, run, retry_minutes=minutes, again=attempt > 0)
        except subprocess.SubprocessError as exc:  # timed out; the lock is released
            print(f"attempt failed: {exc}", file=sys.stderr, flush=True)
            code = 1
        if code == REFUSED or attempt == retries:
            break
        if _due_code(env, root, run) != RETRY_USEFUL:  # a failed check asks for no more
            break
        # Update, snapshot, publish and the due check each have their own timeout.
        commands = 4 if _publishes(env) else 3
        if clock() + timedelta(minutes=minutes, seconds=commands * _run_timeout(env)) >= deadline:
            break
        print(f"a due draw is missing; retry {attempt + 1}/{retries} in {minutes:g} min",
              flush=True)
        sleep(minutes * 60)
    return code


def run_daily(env: Mapping[str, str], root: Path = ROOT, run: Callable = subprocess.run) -> int:
    """A later read of the daily page, if the last draw is still missing and one is left
    (data_cli.py counts them, so a restart adds none). The yearly files are not asked."""
    sha = check_code(env, root)
    due = _due_code(env, root, run)  # a failed check is logged and asks for no read
    if due != DAILY_USEFUL:
        if due is not None:
            print("no read of the daily page is due", flush=True)
        # a run may have stored a draw and then failed or been cut off before sending it
        return publish(env, root, run, sha)
    return run_once(env, root, run, again=True)


def main(argv: list[str]) -> int:
    if argv == ["--print-digest"]:
        print(code_digest(ROOT))
        return 0
    if argv == ["--data-requirements"]:
        print(data_requirements((ROOT / "requirements.txt").read_text("utf-8")), end="")
        return 0
    if argv == ["--once"]:
        return run_once(os.environ)
    if argv == ["--daily"]:  # by hand, under the same limits as the scheduled reads
        return run_daily(os.environ)
    if argv:
        print(__doc__, file=sys.stderr)
        return 2
    draw_time = os.environ.get("LOTTO_DRAW_TIME", DRAW_TIME)
    delay = float(os.environ.get("LOTTO_DELAY_HOURS", DELAY_HOURS))
    check_code(os.environ, ROOT)
    retry_settings(os.environ)
    # As process 1 of the container it would otherwise ignore a stop and be killed later.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    while True:
        target, full = next_wake(datetime.now(TAIPEI), draw_time, delay)
        print(f"next run {target.isoformat()}", flush=True)
        while (left := (target - datetime.now(TAIPEI)).total_seconds()) > 0:
            time.sleep(min(left, 600))  # short naps survive clock changes
        try:
            code = (run_scheduled if full else run_daily)(os.environ)
            print(f"run finished, exit code {code}", flush=True)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            print(f"run failed: {exc}", file=sys.stderr, flush=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
