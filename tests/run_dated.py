"""Run tests on other days: month ends, Feb 29, New Year's Eve — the days that broke date code before.

    python tests/run_dated.py                          all test files on every day of DAYS
    python tests/run_dated.py --only "staff|finance"   the files whose name matches
    python tests/run_dated.py --at 2028-02-29T10:00 --at 2026-12-31T23:59:30

Each test runs in a fresh process with tests/fakeclock on PYTHONPATH and DD_CLOCK_SHIFT in the environment, so the
test, the app code and the computers in miniature it starts all see the same shifted clock (see
tests/fakeclock/sitecustomize.py). The clock keeps ticking: 2026-12-31T23:59:30 crosses midnight while the test runs.
Exit code 1 if any test failed on any day."""
import argparse
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLOCK = ROOT / "tests" / "fakeclock"

DAYS = [
    "2026-11-30T12:00:00",  # the end of a 30-day month
    "2027-01-31T12:00:00",  # the end of a 31-day month; February is short
    "2027-02-28T12:00:00",  # the end of February, not a leap year
    "2028-02-29T12:00:00",  # Feb 29
    "2026-12-31T12:00:00",  # New Year's Eve
    "2027-01-01T00:00:30",  # New Year's Day, just after midnight
    "2026-12-31T23:59:30",  # Dec 31 → Jan 1 while the test runs
]


def shift_to(at: str) -> float:
    """Seconds to add to the real clock so that local time reads `at` now."""
    return time.mktime(datetime.fromisoformat(at).timetuple()) - time.time()


def run(test: Path, at: str, timeout: int):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", DD_CLOCK_SHIFT=f"{shift_to(at):.3f}",
               PYTHONPATH=os.pathsep.join(filter(None, [str(CLOCK), os.environ.get("PYTHONPATH", "")])))
    t0 = time.monotonic()
    try:
        p = subprocess.run([sys.executable, "-W", "ignore", str(test)], cwd=ROOT, capture_output=True, timeout=timeout,
                           env=env)
        rc, out = p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:
        rc, out = "timeout", ((e.stdout or b"") + (e.stderr or b"")).decode("utf-8", "replace")
    return rc, time.monotonic() - t0, [x for x in out.strip().splitlines() if x.strip()][-15:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--at", action="append", help="local date and time, ISO (repeatable); default: DAYS")
    ap.add_argument("--only", help="regex on the test file name")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--out", help="also write the log here")
    a = ap.parse_args()
    days = a.at or DAYS
    files = sorted((ROOT / "tests").glob("test_*.py"))
    if a.only:
        files = [f for f in files if re.search(a.only, f.stem)]
    log = open(a.out, "w", encoding="utf-8") if a.out else None

    def say(s):
        print(s, flush=True)
        if log:
            log.write(s + "\n")
            log.flush()

    # the clock itself: a child process must see the day asked for
    probe = "import datetime, time; print(datetime.date.today(), time.strftime('%Y-%m-%d'), datetime.datetime.now().isoformat()[:16])"
    for at in days:
        env = dict(os.environ, DD_CLOCK_SHIFT=f"{shift_to(at):.3f}", PYTHONPATH=str(CLOCK))
        got = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, env=env).stdout.split()
        if got[:2] != [at[:10]] * 2 or got[2] != at[:16]:
            say(f"CLOCK NOT SHIFTED for {at}: {got}")
            return 2
    failed = []
    for at in days:
        say(f"== {at}")
        for f in files:
            rc, secs, tail = run(f, at, a.timeout)
            if rc != 0:
                failed.append((at, f.stem))
                say(f"FAIL {f.stem} ({rc}, {secs:.0f} s)")
                for ln in tail:
                    say("    " + ln[:240])
            else:
                say(f"PASS {f.stem} ({secs:.0f} s)")
    say(f"\nSUMMARY: {len(failed)} failures on {len(days)} days × {len(files)} files")
    for at, name in failed:
        say(f"  {at}  {name}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
