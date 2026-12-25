"""Plants the answer key, runs the app on every board of it, and counts what it catches.

    python -m bench.run plant|score|table [--board ID] [--jobs N] [--hidden "reason"]

Every case is scored twice, and the two are never mixed. `auto` is the app with nothing filled in; `told` is
`pcbverify check` with the supply filled in. Planted boards and results are kept in --dir, so that a change to
the app only scores again. Nothing about the geometry of a hidden board is printed.
"""
import argparse
import contextlib
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from itertools import zip_longest
from pathlib import Path

from pcbverify import analyse, copper, kicad_cli
from pcbverify.checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check, fitting, load_setup, verify_physics
from pcbverify.kicad import read_board

from . import boards, plant, score

ROOT = Path(__file__).resolve().parent.parent
LIST = ROOT / "bench" / "boards.toml"
HIDDEN_LOG = ROOT / "bench" / "hidden-runs.md"
APPROVED = ROOT / "bench" / "approved.txt"
STORE = boards.CACHE / "cases"
MODES = ("auto", "told")
TIME_LIMIT = 120        # s for one analysis
AMBIENT = 25            # °C
RISE = 20               # °C of copper heating allowed, in `told`
DROP_LIMIT = 0.05       # of the supply's voltage, the drop allowed at a load in `told`
LINES = 60              # the most the table may take
SOLVER = {True: "direct (SciPy)", False: "step by step, which is slower: SciPy was not found, see docs/superpowers/plans/2026-12-25-speed.md"}
KINDS = ("narrow", "thin_path", "neck_ground", "drop_vias")
RESULTS = ("caught", "flagged", "missed", "wrongly passed", "not checked")
STAGES = ("supply", "connect", "not checked", "current", "heat", "place", "unknown")


class NotFinished(Exception):
    """An analysis that ran out of time or broke, with the reason."""


def _hash(*parts):
    h = hashlib.sha256()
    for p in parts:
        p = p.encode("utf-8") if isinstance(p, str) else p
        h.update(f"{len(p)}:".encode() + p)
    return h.hexdigest()[:16]


def _sources(folder):
    return _hash(*(x for f in sorted(Path(folder).rglob("*")) if f.is_file() and "__pycache__" not in f.parts
                   for x in (f.relative_to(folder).as_posix(), f.read_bytes().replace(b"\r\n", b"\n"))))


def _planter(base):
    """Changes when the board's entry or the code that plants changes, and not when the app does."""
    return _hash(json.dumps(asdict(base), sort_keys=True),
                 *((ROOT / "bench" / f).read_bytes().replace(b"\r\n", b"\n") for f in ("plant.py", "copper.py", "truth.py")))


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode("utf-8"))
    os.replace(part, path)


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


# ---- planting --------------------------------------------------------------------------------------

def save_case(folder, text, fault):
    """The faulty board and its Fault, under the name its text gives."""
    case = _hash(text)
    _write(folder / f"{case}.kicad_pcb", text.encode("utf-8"))
    _write(folder / f"{case}.json", asdict(fault))
    return case


def load_case(folder, case):
    d = _read(folder / f"{case}.json")
    return plant.Fault(**{**d, "refs": tuple(d["refs"]), "xy": tuple(d["xy"])})


@contextlib.contextmanager
def _saving(folder, hidden):
    """plant_all returns only at the end, so each attempt is saved as it is made, and not made again."""
    originals = {k: getattr(plant, k) for k in KINDS}

    def wrap(kind, planting):
        def one(ready, rail, strength, *which):
            attempt = folder / "attempts" / ("-".join(map(str, (rail, kind, *which, strength))) + ".json")
            if attempt.exists():
                said = _read(attempt)
                if "code" in said:
                    raise plant.Skip(said["code"], said["reason"])
                return (folder / f"{said['case']}.kicad_pcb").read_bytes().decode("utf-8"), load_case(folder, said["case"])
            try:
                text, fault = planting(ready, rail, strength, *which)
            except plant.Skip as e:
                said = {"code": e.code, "reason": "" if hidden else str(e)}    # a reason can hold lengths and widths
                if e.code != "kicad_failed":                                    # that one may work next time
                    _write(attempt, said)
                raise plant.Skip(said["code"], said["reason"]) from None
            _write(attempt, {"case": save_case(folder, text, fault)})
            print(f"  {ready.base.id}: {kind} {strength} planted", flush=True)
            return text, fault
        return one

    try:
        for k, f in originals.items():
            setattr(plant, k, wrap(k, f))
        yield
    finally:
        for k, f in originals.items():
            setattr(plant, k, f)


def plant_board(base, store, cli):
    folder, key = Path(store, base.id), _planter(base)
    done = folder / "planted.json"
    if done.exists() and _read(done)["key"] == key:
        print(f"{base.id}: already planted", flush=True)
        return
    mark = folder / "planter.txt"
    if not mark.exists() or mark.read_text(encoding="utf-8") != key:
        shutil.rmtree(folder, ignore_errors=True)
        _write(mark, key.encode())
    with tempfile.TemporaryDirectory(prefix="pcbverify-plant-") as work, _saving(folder, base.hidden):
        ready = plant.ready(base, work, cli)
        _write(folder / f"{_hash(ready.text)}.kicad_pcb", ready.text.encode("utf-8"))
        cases, skips = plant.plant_all(ready)
        _write(done, {"key": key, "ready": _hash(ready.text), "thick": ready.thick,
                      "cases": [_hash(text) for text, _ in cases],
                      "skips": [{**s, "reason": "" if base.hidden else s["reason"]} for s in skips]})
    print(f"{base.id}: {len(cases)} cases, {len(skips)} skipped", flush=True)


# ---- scoring ---------------------------------------------------------------------------------------

def told_setup(rail, thick):
    """The setup file a user would fill in for this supply. Several load pads share the current equally."""
    out = ["[board]", f"ambient_c = {AMBIENT}", f"max_copper_rise_c = {RISE}"]
    if len(set(thick.values())) == 1:       # otherwise the board's own stackup has to say
        out.append(f"copper_um = {1000 * next(iter(thick.values())):g}")
    out += ["[[rail]]", f"net = {json.dumps(rail['net'])}", f"volts = {rail['volts']}",
            f"source = {json.dumps(rail['source'])}"]
    for load in rail["load"]:
        out += ["[[rail.load]]", f"at = {json.dumps(load)}", f"amps = {rail['amps'] / len(rail['load'])}",
                f"max_drop_mv = {1000 * DROP_LIMIT * rail['volts']:g}"]
    return "\n".join(out) + "\n"


def findings(pcb, mode, setup):
    """What the app says about one board. `auto` reads only the board; `told` is `check --no-rules --no-trials`."""
    board = read_board(pcb)
    if mode == "told":
        with tempfile.TemporaryDirectory() as d:
            Path(d, "setup.toml").write_text(setup, encoding="utf-8")
            return verify_physics(board, load_setup(Path(d, "setup.toml"), board))[0]
    seen = set()                            # the app lists a repeated finding once
    return [c for c in analyse.power_only(board, ambient=AMBIENT)
            if (k := (c.suite, c.name, c.where)) not in seen and not seen.add(k)]


def _child(job, answer):
    checks = findings(job["pcb"], job["mode"], job["setup"])
    out = [{**asdict(c), "target": None} for c in checks]
    Path(answer).write_text(json.dumps(out, default=float), encoding="utf-8")


def apart(pcb, mode, setup, limit=TIME_LIMIT):
    """findings() in a process of its own, which can be stopped."""
    with tempfile.TemporaryDirectory(prefix="pcbverify-score-") as d:
        job, answer, said = Path(d, "job.json"), Path(d, "answer.json"), Path(d, "said.txt")
        job.write_text(json.dumps({"pcb": str(pcb), "mode": mode, "setup": setup}), encoding="utf-8")
        with open(said, "wb") as out:
            p = subprocess.Popen([sys.executable, "-B", "-m", "bench.run", "one", str(job), str(answer)], cwd=ROOT,
                                 stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=os.name != "nt",
                                 env={**os.environ, "OPENBLAS_NUM_THREADS": "2", "PYTHONIOENCODING": "utf-8"})
            try:
                p.wait(limit)
            except subprocess.TimeoutExpired:
                if os.name == "nt":         # the whole tree: the analysis starts processes of its own
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
                else:
                    os.killpg(p.pid, 9)
                p.wait()
                raise NotFinished(f"stopped after {limit:g} s") from None
        if p.returncode or not answer.exists():
            tail = said.read_bytes().decode("utf-8", "replace").strip().splitlines()[-1:]
            raise NotFinished(f"stopped with code {p.returncode}: {' '.join(tail)[:200]}")
        return [Check(**c) for c in _read(answer)]


def results(store):
    """key -> saved line. A line cut short by a stopped run is ignored."""
    out, path = {}, Path(store, "results.jsonl")
    if path.exists():
        for line in path.read_text(encoding="utf-8").split("\n"):
            with contextlib.suppress(ValueError, KeyError):
                row = json.loads(line)
                out[row["key"]] = row
    return out


def jobs_for(base, store, app):
    """The analyses one planted board needs: (key, what to run) in order, and which keys each case uses."""
    folder = Path(store, base.id)
    if not (folder / "planted.json").exists():
        return None
    planted, todo, cases = _read(folder / "planted.json"), {}, []

    def job(text_id, mode, setup):
        key = _hash(text_id, mode, setup, "", app, str(AMBIENT))      # "" is the parts list: no base board has one
        todo.setdefault(key, {"board": base.id, "case": text_id, "mode": mode, "setup": setup,
                              "pcb": folder / f"{text_id}.kicad_pcb"})
        return key

    setups = {("auto", n): "" for n in range(1, len(base.rails) + 1)}
    setups.update({("told", n): told_setup(r, planted["thick"]) for n, r in enumerate(base.rails, 1)})
    unchanged = {k: job(planted["ready"], k[0], s) for k, s in setups.items()}
    for case in planted["cases"]:
        fault = load_case(folder, case)
        for mode in MODES:
            n = fault.detail["rail"]
            cases.append((case, fault, mode, unchanged[mode, n], job(case, mode, setups[mode, n])))
    return planted, todo, cases, unchanged


def stale(bases, store):
    """A warning about saved boards that the current planter did not make, or nothing."""
    old = [b for b in bases if (p := Path(store, b.id, "planted.json")).exists() and _read(p)["key"] != _planter(b)]
    shut = sum(b.hidden for b in old)
    names = [b.id for b in old if not b.hidden] + ([f"{shut} hidden"] if shut else [])
    return f"Planted by another planter: {', '.join(names)}. Run `plant` again before trusting these." if old else ""


def score_all(bases, store, run=apart, jobs=1, retry=False):
    """Runs what has no saved result yet, and saves each result at once. Returns how many ran."""
    app, have, todo = _sources(ROOT / "pcbverify"), results(store), {}
    for base in bases:
        got = jobs_for(base, store, app)
        if got is None:
            print(f"{base.id}: not planted", flush=True)
            continue
        todo.update(got[1])
    if warning := stale(bases, store):
        print(warning, flush=True)
    todo = {k: j for k, j in todo.items() if k not in have or retry and "not_finished" in have[k]}
    path, lock = Path(store, "results.jsonl"), threading.Lock()
    if path.exists() and not path.read_bytes().endswith(b"\n"):
        with open(path, "ab") as f:
            f.write(b"\n")

    def one(item):
        key, job = item
        row = {"key": key, "board": job["board"], "case": job["case"], "mode": job["mode"]}
        t = time.monotonic()
        try:
            row["checks"] = [asdict(c) for c in run(job["pcb"], job["mode"], job["setup"])]
        except NotFinished as e:
            row["not_finished"] = str(e)
        except Exception as e:                  # one board that breaks the app must not stop the others
            row["not_finished"] = f"{type(e).__name__}: {e}"
        row["seconds"] = round(time.monotonic() - t, 1)
        with lock, open(path, "ab") as f:
            f.write((json.dumps(row, default=float) + "\n").encode("utf-8"))
        print(f"{job['board']} {job['case']} {job['mode']}: {row['seconds']} s"
              + (", not finished" if "not_finished" in row else ""), flush=True)

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(one, todo.items()))
    return len(todo)


# ---- the table -------------------------------------------------------------------------------------

def _checks(row):
    return None if row is None or "checks" not in row else [Check(**c) for c in row["checks"]]


def judge(fault, mode, before, after):
    """(result, position of the first match). For a harmless change the result says whether it caused a new failure."""
    if before is None or after is None:
        return "not finished", None
    got = score.result(fault, before, after, told=mode == "told")
    if fault.strength == "harmless":
        if score.new_failures(before, after):
            return "new failure", None
        return ("not checked" if got == "not checked" else "no new failure"), None
    return got, score.place(fault, before, after)


def verdict_on(rail, checks):
    """What the app says about one supply of an unchanged board, whose connection the answer key has proved."""
    if checks is None:
        return "not finished"
    mine = [c for c in checks if c.suite in ("power", "current") and
            (score.about_net(c, rail["net"]) or c.name in score.GENERAL)]
    if any("connected to the source" in c.note or "disconnected" in c.note for c in mine):
        return "FALSE: not connected"
    if any(score.cannot_judge(c) for c in mine):
        return "not checked"
    seen = {c.verdict for c in mine}
    return next((v for v in (FAIL, INCONCLUSIVE, PASS, NOT_CHECKED) if v in seen), "nothing said")


def _cut(lines, most):
    return lines if len(lines) <= most else lines[:most - 1] + [f"  ... and {len(lines) - most + 1} more lines"]


def _row(cells, widths):
    return "".join(f"{c:<{w}}" if i == 0 else f"{c:>{w}}" for i, (c, w) in enumerate(zip(cells, widths))).rstrip()


def table(bases, store):
    app, have = _sources(ROOT / "pcbverify"), results(store)
    cases, skips, unplanted, unchanged, failures = [], [], [], [], []
    for base in bases:
        got = jobs_for(base, store, app)
        if got is None:
            unplanted.append(base.id)
            continue
        planted, _, mine, before = got
        cases += [(base, case, fault, mode, have.get(b), have.get(a)) for case, fault, mode, b, a in mine]
        skips += [(base, s) for s in planted["skips"]]
        if base.hidden:
            continue                        # only totals: names and places of findings are geometry
        for n, rail in enumerate(base.rails, 1):
            said = [verdict_on(rail, _checks(have.get(before[m, n]))) for m in MODES]
            unchanged.append(f"  {base.id:<22}{rail['net']:<16}{said[0]:<22}{said[1]}")
        for mode, key in dict.fromkeys((m, k) for (m, _), k in before.items()):
            names = Counter(c.name for c in _checks(have.get(key)) or [] if c.verdict == FAIL)
            if names:
                text = f"  {base.id} {mode}: " + ", ".join(f"{n} x{k}" if k > 1 else n for n, k in names.items())
                failures.append(text if len(text) <= 150 else text[:146] + " ...")

    one = [(f, b) for b, _, f, mode, _, _ in cases if mode == "auto"]
    count = lambda xs: ", ".join(f"{k} {n}" for k, n in xs.items()) or "none"
    by = lambda attr, names: {k: sum(getattr(f, attr) == k for f, _ in one) for k in names
                              if any(getattr(f, attr) == k for f, _ in one)}
    said = APPROVED.read_text(encoding="utf-8").splitlines() if APPROVED.exists() else []
    approved = {line.strip() for line in said if not line.startswith("#")}
    waiting = Counter(f.kind for b, case, f, mode, _, _ in cases
                      if mode == "auto" and case not in approved and f.kind not in approved)
    hidden = sum(b.hidden for _, b in one)
    out = [f"{len(one)} cases" + (f", {hidden} of them on hidden boards" if hidden else "")
           + f". Strength: {count(by('strength', plant.STRENGTHS))}. Method: {count(by('kind', KINDS))}.",
           "Regulators are not covered. Ground faults are barely tested "
           f"({sum(f.kind == 'neck_ground' for f, _ in one)} cases); `told` gives no ground pads.",
           f"Not yet approved by the independent tester: {sum(waiting.values())} of {len(one)} cases"
           + (f" ({count(waiting)})." if waiting else ".")]
    if warning := stale(bases, store):
        out.append(warning)
    if unplanted:
        out.append(f"Not planted yet: {', '.join(unplanted)}.")

    misses, judged = [], []
    for mode in MODES:
        rows, harmless, lost = {}, {}, Counter()
        for base, case, fault, m, before, after in cases:
            if m != mode:
                continue
            got, at = judge(fault, mode, _checks(before), _checks(after))
            k = (KINDS.index(fault.kind), plant.STRENGTHS.index(fault.strength))
            r = (harmless if fault.strength == "harmless" else rows).setdefault(k, Counter())
            r.update(cases=1, **{got: 1})
            r.update(top=at is not None and at <= 5, kicad=bool(fault.detail.get("kicad_new")))
            where = None
            if fault.strength != "harmless" and got not in ("caught", "not finished"):     # unfinished is not a miss
                where = score.stage(
                    fault, base.rails[fault.detail["rail"] - 1], _checks(after), told=mode == "told")
                lost[where] += 1
            judged.append({"board": base.id, "case": case, "mode": mode, "result": got, "place": at, "stage": where})
            if got in ("missed", "wrongly passed") and not base.hidden:
                misses.append((mode, k[1], got != "wrongly passed", f"  {mode}: {base.id} {fault.kind} {fault.strength} ({case}) {got}"))
        widths = (24, 6, 7, 8, 7, 8, 8, 9, 6, 7)
        out += ["", f"Mode {mode}", _row(("faults", "cases", "caught", "flagged", "missed", "wrongly", "not", "not", "top 5", "KiCad"), widths),
                _row(("", "", "", "", "", "passed", "checked", "finished", "", ""), widths)]
        out += [_row((f"{KINDS[k]} {plant.STRENGTHS[s]}", r["cases"], *(r[x] for x in RESULTS), r["not finished"], r["top"], r["kicad"]), widths)
                for (k, s), r in sorted(rows.items())]
        out += [f"{KINDS[k]} harmless: {r['cases']} cases, new failures {r['new failure']}, none {r['no new failure']}, "
                f"not checked {r['not checked']}, not finished {r['not finished']}" for (k, _), r in sorted(harmless.items())]
        if lost:
            out.append("Not caught, by stage: " + ", ".join(f"{s} {lost[s]}" for s in STAGES if lost[s]))

    _write(Path(store, "judged.jsonl"), "".join(json.dumps(j) + "\n" for j in judged).encode("utf-8"))
    by_mode = [[m[-1] for m in sorted(misses) if m[0] == mode] for mode in MODES]
    misses = [m for pair in zip_longest(*by_mode) for m in pair if m]     # the worst of each mode in turn
    codes = Counter((s["code"], s["kind"]) for _, s in skips)
    why = []
    for code, n in Counter(s["code"] for _, s in skips).most_common():
        kinds = ", ".join(f"{k} {m}" for (c, k), m in codes.items() if c == code)
        example = next((s["reason"] for b, s in skips if s["code"] == code and not b.hidden), "")
        text = f"  {code} x{n} ({kinds})" + (f": {example}" if example else "")
        why.append(text if len(text) <= 150 else text[:146] + " ...")

    lists = [("Worst misses", misses[:5]),
             (f"Unchanged boards: {'supply':<22}{'auto':<22}told", unchanged),
             ("Other failures on unchanged boards (listed, not called false)", failures),
             (f"Skipped: {len(skips)}", why)]
    lists = [(title, rows) for title, rows in lists if rows]
    for i, (title, rows) in enumerate(lists):
        room = (LINES - len(out)) // (len(lists) - i) - 2       # a blank line and the title
        out += ["", title.replace("Unchanged boards: supply", f"{'Unchanged boards: supply':<40}")] + _cut(rows, max(1, room))
    return "\n".join(out[:LINES])


# ---- command line ----------------------------------------------------------------------------------

def choose(bases, ids, reason):
    """The boards asked for. Hidden ones are left out unless there is a reason to open them."""
    unknown = set(ids or []) - {b.id for b in bases}
    if unknown:
        raise ValueError(f"no such board: {', '.join(sorted(unknown))}")
    shut = [b.id for b in bases if b.hidden and b.id in (ids or [])]
    if shut and not reason:
        raise ValueError(f"{', '.join(shut)} is hidden; give a reason with --hidden")
    return [b for b in bases if (not ids or b.id in ids) and (reason or not b.hidden)]


def log_hidden(command, chosen, reason):
    """Every run that opens a hidden board is written down."""
    ids = [b.id for b in chosen if b.hidden]
    if not ids:
        return
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    if not HIDDEN_LOG.exists():
        HIDDEN_LOG.write_text("# Runs that opened hidden boards\n\n", encoding="utf-8")
    with open(HIDDEN_LOG, "a", encoding="utf-8") as f:
        f.write(f"- {datetime.date.today()} `{commit or 'unknown'}` {command} {', '.join(ids)}: {' '.join(reason.split())}\n")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["one"]:                 # the child of apart()
        return _child(_read(Path(argv[1])), argv[2])
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="python -m bench.run", description="The answer key: plant, score, table.")
    ap.add_argument("command", choices=("plant", "score", "table"))
    ap.add_argument("--board", action="append", help="only this board; may be repeated")
    ap.add_argument("--jobs", type=int, help="analyses at once; without it two, or one if memory is short")
    ap.add_argument("--hidden", metavar="REASON", help="include the hidden boards, and record why")
    ap.add_argument("--dir", type=Path, default=STORE, help="where planted boards and results are kept")
    ap.add_argument("--retry", action="store_true", help="score again what did not finish")
    a = ap.parse_args(argv)
    try:
        chosen = choose(boards.load(LIST, frozen=True), a.board, a.hidden)
    except ValueError as e:
        print(f"bench: {e}", file=sys.stderr)
        return 2
    if a.hidden:
        log_hidden(a.command, chosen, a.hidden)
    a.dir.mkdir(parents=True, exist_ok=True)
    if a.command == "plant":
        cli = kicad_cli.find_cli()
        if not cli:
            print("bench: KiCad was not found", file=sys.stderr)
            return 2
        failed = 0
        for base in chosen:
            try:
                plant_board(base, a.dir, cli)
            except (OSError, ValueError, RuntimeError, plant.Skip) as e:
                said = getattr(e, "code", type(e).__name__) if base.hidden else str(e)
                print(f"{base.id}: not planted: {said}", flush=True)
                failed = 1
        return failed
    if a.command == "score":
        jobs = a.jobs or fitting(2, 1.5)        # two heavy jobs at once is the most this laptop should run
        print(f"Solver: {SOLVER[bool(copper.splu)]}. {jobs} at once.", flush=True)
        print(f"{score_all(chosen, a.dir, jobs=jobs, retry=a.retry)} analyses run")
        return 0
    print(table(chosen, a.dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
