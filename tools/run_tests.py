"""Run tests/unit with one process per test file, in parallel.

Fails if a file fails, or if it ran a different number of tests than were discovered,
so parallel running can never drop a test silently.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import unittest
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from check_repo import pending_summary

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests" / "unit"


def _cases(suite: unittest.TestSuite) -> Iterator[unittest.TestCase]:
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _cases(item)
        else:
            yield item


def main() -> int:
    sys.path.insert(0, str(ROOT / "src"))
    loader = unittest.TestLoader()
    expected = Counter(type(case).__module__ for case in _cases(loader.discover(str(TESTS))))
    if loader.errors or not expected:
        print("\n".join(loader.errors) or "no tests discovered")
        return 1
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(ROOT / "src"))

    def run(module: str) -> tuple[str, int, int, int, str]:
        done = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-v", "-s", str(TESTS), "-p", f"{module}.py"],
            cwd=ROOT, env=env, capture_output=True, text=True)
        ran = re.search(r"^Ran (\d+) tests? ", done.stderr, re.MULTILINE)
        skipped = re.search(r"^(?:OK|FAILED) \(.*?skipped=(\d+)", done.stderr, re.MULTILINE)
        return (module, done.returncode, int(ran.group(1)) if ran else 0,
                int(skipped.group(1)) if skipped else 0, done.stdout + done.stderr)

    # Longest files tend to be the largest: start them first.
    order = sorted(expected, key=lambda name: -(TESTS / f"{name}.py").stat().st_size)
    total, skips, failed = 0, 0, []
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 1) as pool:
        for module, code, ran, skipped, output in pool.map(run, order):
            print(output, flush=True)
            total += ran
            skips += skipped
            if code != 0 or ran != expected[module]:
                failed.append(f"{module}: exit {code}, ran {ran} of {expected[module]}")
    print(f"ran {total} of {sum(expected.values())} tests in {len(order)} files, {skips} skipped")
    print("\n".join(failed) if failed else "OK")
    print(pending_summary(ROOT))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
