"""Time requests on the Owner's real data, alone and at the same moment (T-50, D-046).

    .venv\\Scripts\\python -I -B scripts\\timing_check.py --data-dir DIR [--one-core]

DIR is the --data-dir of scripts/data_cli.py; it is only read, and nothing is sent.
Every condition is on with its default parameters, as the app starts. For each game:
requests one at a time (default and largest ticket count), then one largest request with
three one-ticket requests started while it runs. --one-core keeps the process on a single
processor core, so that the requests share it as they would on a small server.

Printed: seconds, statuses, counts and the peak physical memory of this process over the
whole run ("unknown" where the system does not say) only. No period, date or drawn number.
These are one computer's figures, not the cloud's: they do not pass or fail T-50.

Exit codes: 0 both games measured, 2 could not run, 3 there is no data for one game or both
(what was measured is still printed).
"""
from __future__ import annotations

import argparse
import os
import statistics
import sys
import threading
import time
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))  # -I does not add it

from real_data_checks import Skip, items, latest  # noqa: E402

from lotto_studio.domain.games import GAMES  # noqa: E402
from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.ui.limits import DEFAULT_TICKETS, ticket_cap  # noqa: E402

SHORT_REQUESTS, SHORT_DELAY_S = 3, 0.5


def one_core() -> None:
    """Keep this process, and the threads it starts from now on, on one core."""
    if hasattr(os, "sched_setaffinity"):
        os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
        return
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetProcessAffinityMask.argtypes = (wintypes.HANDLE, ctypes.c_size_t)
    if not kernel.SetProcessAffinityMask(kernel.GetCurrentProcess(), 1):
        raise OSError(ctypes.get_last_error(), "cannot set the affinity")


def peak_memory() -> int | None:
    """The most physical memory this process has held at once, in bytes; None if unknown."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("rest", ctypes.c_size_t * 7)]

            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.GetCurrentProcess.restype = wintypes.HANDLE
            kernel.K32GetProcessMemoryInfo.argtypes = (
                wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
            counters = Counters(cb=ctypes.sizeof(Counters))
            if not kernel.K32GetProcessMemoryInfo(
                    kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
                return None
            return counters.PeakWorkingSetSize or None
        # Linux; elsewhere the file is absent: unknown
        for row in Path("/proc/self/status").read_text("ascii", "replace").splitlines():
            if row.startswith("VmHWM:"):  # in kB; starts anew at exec, unlike ru_maxrss
                return int(row.split()[1]) * 1024
        return None
    except Exception:  # a figure that cannot be had must not stop the measurement
        return None


def memory_line(peak: int | None) -> str:
    said = "unknown" if peak is None else f"{peak / 2**20:.0f} MiB"
    return f"行程記憶體峰值 {said}（整次量測的本行程；只代表這台電腦，不判定 T-50）"


def request(game: str, history: list, m: int, seed: int) -> dict:
    """One request; what is kept of the answer holds no number."""
    payload = {"game": game, "m": m, "seed": seed, "history": history}
    start = time.perf_counter()
    response = generate(payload)
    return {"seconds": time.perf_counter() - start, "status": response.status.value,
            "tickets": len(response.tickets), "relaxed": bool(response.relaxation_log),
            "limit": response.diagnostics.limit_hit}


def together(game: str, history: list, cap: int, turn: int) -> tuple[list[dict], bool]:
    """The long request first; the short ones join after SHORT_DELAY_S.

    The long request of turn t has the seed of run t alone, so the two compare; every short
    request has its own. Returns [long, short, ...] and whether the long one was still
    running when the short ones started.
    """
    answers: list = [None] * (1 + SHORT_REQUESTS)

    def run(slot: int, m: int, seed: int) -> None:
        try:
            answers[slot] = request(game, history, m, seed)
        except BaseException as exc:  # re-raised below, by the caller's thread
            answers[slot] = exc

    threads = [threading.Thread(target=run, args=(0, cap, turn + 1))]
    threads[0].start()
    time.sleep(SHORT_DELAY_S)
    overlapped = threads[0].is_alive()
    threads += [threading.Thread(target=run, args=(i, 1, turn * SHORT_REQUESTS + i))
                for i in range(1, 1 + SHORT_REQUESTS)]
    for thread in threads[1:]:
        thread.start()
    for thread in threads:
        thread.join()
    for answer in answers:
        if isinstance(answer, BaseException):
            raise answer
    return answers, overlapped


def line(label: str, answers: list[dict], m: int) -> str:
    seconds = [a["seconds"] for a in answers]
    statuses = " ".join(f"{s}={c}" for s, c in sorted(Counter(a["status"] for a in answers).items()))
    return (f"{label} m={m}：次數 {len(answers)}，中位 {statistics.median(seconds):.1f} 秒，"
            f"最慢 {max(seconds):.1f} 秒，{statuses}，注數不足 {sum(a['tickets'] < m for a in answers)}，"
            f"有放寬 {sum(a['relaxed'] for a in answers)}，撞上限 {sum(bool(a['limit']) for a in answers)}")


def measure(game: str, history: list, runs: int) -> list[str]:
    cap, out = ticket_cap(GAMES[game], True, True), []
    for m in (DEFAULT_TICKETS, cap):
        answers = [request(game, history, m, seed) for seed in range(1, runs + 1)]
        out.append(line(f"{game} 單獨", answers, m))
    groups = [together(game, history, cap, turn) for turn in range(runs)]
    out.append(line(f"{game} 併發組的長請求", [g[0] for g, _ in groups], cap))
    out.append(line(f"{game} 併發組的短請求", [a for g, _ in groups for a in g[1:]], 1)
               + f"，送出時長請求仍在跑 {sum(o for _, o in groups)}／{runs} 組")
    return out


def ending(without: Sequence[str]) -> tuple[str, int]:
    """The closing line and exit code; ``without`` names the games that had no data."""
    if not without:
        return "", 0
    return f"未全部量測（{'、'.join(without)} 沒有資料），未全部核對", 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--one-core", action="store_true")
    parser.add_argument("--runs", type=int, default=5, choices=range(1, 51), metavar="1-50")
    args = parser.parse_args(argv)
    without = []
    try:
        if args.one_core:
            one_core()
        print(f"處理器核心 {os.cpu_count()}，限單核 {'是' if args.one_core else '否'}，每種 {args.runs} 次")
        for game in GAMES:
            path = args.data_dir / "observations" / f"draws_{game}.csv"
            if not path.is_file():
                print(f"{game}: 沒有資料檔")
                without.append(game)
                continue
            try:
                history = latest(args.data_dir, game)
            except Skip:  # a header alone, for one: no data, not a failure to run
                if not path.stat().st_size:  # not even a header: a broken file
                    raise
                print(f"{game}: 沒有已驗證的連續區段")
                without.append(game)
                continue
            for text in measure(game, items(history), args.runs):
                print(text, flush=True)
    except Exception as exc:  # a message or a traceback could quote a row: the kind only
        print(f"無法量測（{type(exc).__name__}）")
        return 2
    print(memory_line(peak_memory()))
    closing, code = ending(without)
    if closing:
        print(closing)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
