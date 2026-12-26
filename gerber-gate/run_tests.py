"""Runs the tests, several files to a process.  python gerber-gate/run_tests.py [part of a file name ...]

A group that fails is run again one file at a time, so the report names the file."""
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKERS = 3
LIMIT = 300


def run(files):
    path = os.pathsep.join(str(p) for p in (HERE, HERE / "tests", HERE / "tools" / "tests"))
    try:
        p = subprocess.run([sys.executable, "-B", "-m", "unittest", *(f.stem for f in files)], cwd=HERE, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=LIMIT, env={**os.environ, "PYTHONPATH": path, "PYTHONUTF8": "1", "GERBER_GATE_NO_KICAD": "1"})
    except subprocess.TimeoutExpired:
        return files, 0, f"TIMEOUT after {LIMIT} s"
    ran = re.findall(r"^Ran (\d+) tests? in", p.stderr, re.M)
    count = int(ran[-1]) if ran else 0
    return files, count, None if p.returncode == 0 and count else p.stderr


def main(names):
    files = sorted((HERE / "tests").glob("test_*.py")) + sorted((HERE / "tools" / "tests").glob("test_*.py"))
    files = [f for f in files if not names or any(n in f.name for n in names)]
    groups = [g for g in (files[i::WORKERS * 4] for i in range(WORKERS * 4)) if g]
    failed, total = [], 0
    with ThreadPoolExecutor(WORKERS) as ex:
        again = []
        for group, count, out in ex.map(run, groups):
            total += count if out is None else 0
            again += [[f] for f in group] if out is not None else []
        for (file,), count, out in ex.map(run, again):
            total += count if out is None else 0
            if out is not None:
                failed.append(file.name)
                print(f"##### {file.name}\n{out[-1500:]}", flush=True)
    print(f"{len(files) - len(failed)} of {len(files)} files OK, {total} tests")
    if failed:
        print("failed:", " ".join(failed))
    return 1 if failed or not files else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
