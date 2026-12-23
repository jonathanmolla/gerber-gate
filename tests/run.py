"""Runs every test file, three at a time, each in its own process.  python tests/run.py [name ...]"""
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIMIT = 180


def run(name):
    """Output goes to a file and the whole process tree is stopped, so a hung grandchild cannot outlast the limit."""
    t = time.monotonic()
    with tempfile.TemporaryFile() as f:
        p = subprocess.Popen([sys.executable, "-m", "unittest", "discover", "-s", str(HERE), "-p", name], cwd=HERE.parent,
                             stdout=f, stderr=subprocess.STDOUT, env={"OPENBLAS_NUM_THREADS": "2", **os.environ, "PYTHONIOENCODING": "utf-8"},
                             start_new_session=os.name != "nt")
        try:
            ok = p.wait(LIMIT) == 0
        except subprocess.TimeoutExpired:
            ok = None
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            else:
                os.killpg(p.pid, signal.SIGKILL)
            p.wait()
        f.seek(0)
        out = f.read().decode("utf-8", "replace")
    return name, time.monotonic() - t, ok, out


def main(names):
    sys.stdout.reconfigure(errors="replace")
    every = sorted(p.name for p in HERE.glob("test_*.py"))
    chosen = [Path(n).stem + ".py" for n in names] or every
    if unknown := sorted(set(chosen) - set(every)):
        print(f"No such test file: {', '.join(unknown)}. There are: {', '.join(every)}")
        return 2
    failed, tests = [], 0
    with ThreadPoolExecutor(3) as ex:
        for name, secs, ok, out in ex.map(run, chosen):
            # exit code 0 is not enough: it also means no tests found (before 3.12) or a test that left with os._exit(0)
            end = re.search(r"^Ran (\d+) tests? in .*\s+^(OK\b[^\r\n]*)", out, re.M)
            ran = int(end[1]) if end else 0
            tests += ran
            result = f"TIMEOUT after {LIMIT} s" if ok is None else f"{end[2]} ({ran} tests)" if ok and ran else "FAILED"
            ok = ok and ran > 0
            print(f"{name:22}{secs:6.1f} s  {result}", flush=True)
            if not ok:
                failed.append((name, out))
    for name, out in failed:
        print(f"\n===== {name} =====\n{out}")
    print(f"\n{len(chosen) - len(failed)} of {len(chosen)} files OK, {tests} tests")
    return 1 if failed or not chosen else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
