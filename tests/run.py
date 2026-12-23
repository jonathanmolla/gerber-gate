"""Runs every test file, three at a time, each in its own process.  python tests/run.py [name ...]"""
import os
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
                             stdout=f, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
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
            lines = out.strip().splitlines()
            ran = next((int(l.split()[1]) for l in reversed(lines) if l.startswith("Ran ")), 0)
            tests += ran
            result = f"TIMEOUT after {LIMIT} s" if ok is None else f"{lines[-1]} ({ran} tests)" if ok else "FAILED"
            print(f"{name:22}{secs:6.1f} s  {result}", flush=True)
            if not ok:
                failed.append((name, out))
    for name, out in failed:
        print(f"\n===== {name} =====\n{out}")
    print(f"\n{len(chosen) - len(failed)} of {len(chosen)} files OK, {tests} tests")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
