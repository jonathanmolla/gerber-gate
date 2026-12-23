"""Runs ngspice without a window, explains failures by net name, and judges results against locked limits.

  spice run deck.cir --limits limits.toml        spice status deck.cir --limits limits.toml

limits.toml:
  [[check]]
  name = "Output at DC"
  analysis = "op"             # op, dc, ac or tran; the deck must contain that analysis
  expr = "v(out)"             # any ngspice expression
  take = "final"              # final, min, max, pp (peak to peak), at, phase_margin
  at = 1e3                    # for take = "at": the frequency or time
  min = 3.2
  max = 3.4
"""
import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

from ..kicad_cli import find_cli
from .common import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check, Refused, finish, lock_limits, main

HINTS = [
    (r"singular matrix:?\s+check nodes? (\S+)(?: and (\S+))?", "No DC path at {0}",
     "Give this net a DC path to ground, for example a load or a large resistor, and look for a missing connection."),
    (r"timestep too small.*?(?:trouble with node \"?([^\"\s]+)|cause unrecorded|$)", "Transient stopped: step too small near {0}",
     "Look for an ideal switch, a source edge with zero rise time, or a loop with no resistance at this net."),
    (r"(?:unknown subckt|could not find.*?subcircuit|unknown subcircuit)[:\s]*(.*)", "Model missing: {0}", "Add the .include or .lib file for this part."),
    (r"(?:unable to find definition of model|could not find a valid modelname|can't find model)\s*'?\"?(\S*)", "Model missing: {0}", "Add the .model or .include for this part."),
    (r"iteration limit reached|no convergence|convergence problem|source stepping failed|gmin stepping failed", "No operating point found",
     "Check supply polarity and bias, then add .nodeset for the regulated nets."),
    (r"no such vector|vector \S+ is not available|not available or has zero length", "A limit refers to something that is not in the circuit", "Check the net name in the limits file."),
]


def find_ngspice():
    if p := os.environ.get("NGSPICE_DLL"):
        return p
    cli = find_cli()
    for n in ("ngspice.dll", "../Frameworks/libngspice.0.dylib"):
        if cli and Path(cli).parent.joinpath(n).exists():
            return str(Path(cli).parent / n)
    import ctypes.util
    return ctypes.util.find_library("ngspice")


def worker():
    """Child process: ngspice can take the whole process down with it."""
    import ctypes as C
    job = json.loads(sys.stdin.read())
    if os.name == "nt":
        os.add_dll_directory(str(Path(job["dll"]).parent))
    lib = C.CDLL(job["dll"])

    class Cx(C.Structure):
        _fields_ = [("re", C.c_double), ("im", C.c_double)]

    class Vec(C.Structure):
        _fields_ = [("name", C.c_char_p), ("type", C.c_int), ("flags", C.c_short), ("re", C.POINTER(C.c_double)),
                    ("cx", C.POINTER(Cx)), ("n", C.c_int)]

    log, res = [], {"vectors": {}, "plots": []}
    S = C.CFUNCTYPE(C.c_int, C.c_char_p, C.c_int, C.c_void_p)
    X = C.CFUNCTYPE(C.c_int, C.c_int, C.c_bool, C.c_bool, C.c_int, C.c_void_p)
    say = S(lambda s, i, u: log.append(s.decode(errors="replace").split(" ", 1)[-1]) or 0)
    stat = S(lambda s, i, u: 0)

    def done():
        res["log"] = log
        sys.stdout.write("\n@@RESULT@@" + json.dumps(res))
        sys.stdout.flush()
        os._exit(0)

    ex = X(lambda *a: done() or 0)
    lib.ngGet_Vec_Info.restype = C.POINTER(Vec)
    lib.ngSpice_AllPlots.restype = C.POINTER(C.c_char_p)
    lib.ngSpice_Init(say, stat, ex, None, None, None, None)
    lines = job["deck"]
    arr = (C.c_char_p * (len(lines) + 1))(*[l.encode() for l in lines], None)
    cmd = lambda c: lib.ngSpice_Command(c.encode())
    if lib.ngSpice_Circ(arr) == 0:
        cmd("run")
        p = lib.ngSpice_AllPlots()
        i = 0
        while p and p[i]:
            res["plots"].append(p[i].decode())
            i += 1

        def vec(n):
            v = lib.ngGet_Vec_Info(n.encode())
            if not v or v.contents.n <= 0:
                return None
            v = v.contents
            return [[v.cx[k].re, v.cx[k].im] for k in range(v.n)] if v.cx else [v.re[k] for k in range(v.n)]

        for k, (kind, expr) in enumerate(job["want"]):
            plot = next((q for q in res["plots"] if re.fullmatch(kind + r"\d+", q)), None)
            if plot:
                cmd(f"setplot {plot}")
                cmd(f"let pcbv{k} = {expr}")
                scale = {"tran": "time", "ac": "frequency"}.get(kind)
                res["vectors"][str(k)] = {"y": vec(f"{plot}.pcbv{k}"), "x": vec(f"{plot}.{scale}") if scale else None}
    done()


MICRO = re.compile(r"(?<![\w.])((?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?)[\u00b5\u03bc]", re.I)    # a number, then either micro sign


def cards(text):
    """Logical lines without the title: continuations joined, comments dropped, micro signs written as u.
    ngspice ignores a Greek mu without a word, so it and value() must both be given u."""
    out = []
    for l in text.splitlines()[1:]:
        l = re.split(r"\s[;$]\s?", l)[0].rstrip()
        if l.startswith("+") and out:
            out[-1] += " " + l[1:].strip()
        elif l.strip() and not l.lstrip().startswith("*"):
            out.append(l.strip())
    return [l if re.match(r"\.(include|inc|lib)\b", l, re.I) else MICRO.sub(r"\1u", l) for l in out]    # file names stay as written


def value(s):
    m = re.match(r"([-+]?[\d.]+(?:e[-+]?\d+)?)(meg|mil|[tgkmunpf])?", s.lower())
    if not m:
        return None
    return float(m[1]) * {None: 1, "t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "mil": 25.4e-6, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}[m[2]]


def floating(cs):
    """Nets with no DC path to ground, and nets that touch one pin only. Top level only."""
    par, count, depth = {}, {}, 0

    def find(a):
        par.setdefault(a, a)
        while par[a] != a:
            a = par[a]
        return a

    pins = {"r": 2, "l": 2, "v": 2, "e": 2, "h": 2, "b": 2, "d": 2, "c": 2, "i": 2, "g": 2, "f": 2, "q": 3, "m": 4, "j": 3, "s": 2, "t": 4}
    for c in cs:
        low = c.lower()
        if low.startswith(".subckt"):
            depth += 1
        elif low.startswith(".ends"):
            depth -= 1
        elif depth == 0 and c[0].isalpha():
            w, k = low.split(), low[0]
            if k == "x":
                body = [x for x in w[1:] if "=" not in x and x != "params:"][:-1]
            else:
                body = w[1:1 + pins.get(k, 0)]
            for n in body:
                count[n] = count.get(n, 0) + 1
            if k in "xqmjtrlvehbds":
                for n in (body[2:] if k == "m" else body[1:]):      # a MOSFET gate conducts no DC
                    par[find(n)] = find(body[0])
    ground = find("0")
    find("gnd")
    par[find("gnd")] = ground
    skip = {"0", "gnd"}
    return sorted(n for n in count if n not in skip and find(n) != find("0")), sorted(n for n, k in count.items() if k == 1 and n not in skip)


def reduce(y, x, c):
    take = c.get("take", "final")
    if take == "phase_margin":
        if not isinstance(y[0], list):
            raise Refused(f"{c['name']}: phase_margin needs a complex loop gain from an ac analysis")
        f = [v[0] if isinstance(v, list) else v for v in x]
        mag = [math.hypot(*v) for v in y]
        ph, last = [], None
        for re_, im in y:
            p = math.degrees(math.atan2(im, re_))
            while last is not None and p - last > 180:
                p -= 360
            while last is not None and p - last < -180:
                p += 360
            ph.append(p)
            last = p
        if abs(ph[0]) > 135:
            raise Refused(f"{c['name']}: the loop gain starts at {ph[0]:.0f} degrees. Write expr so that negative feedback starts near 0")
        cross = [i for i in range(1, len(f)) if mag[i - 1] >= 1 > mag[i]]
        if not cross:
            return None
        out = []
        for i in cross:
            t = math.log(mag[i - 1]) / (math.log(mag[i - 1]) - math.log(mag[i]))
            out.append(180 + ph[i - 1] + t * (ph[i] - ph[i - 1]))
        return min(out)
    y = [math.hypot(*v) if isinstance(v, list) else v for v in y]
    if take == "at":
        x = [v[0] if isinstance(v, list) else v for v in x]
        if not x[0] <= c["at"] <= x[-1]:
            return None
        i = next(i for i, v in enumerate(x) if v >= c["at"])
        return y[i] if i == 0 or x[i] == x[i - 1] else y[i - 1] + (c["at"] - x[i - 1]) / (x[i] - x[i - 1]) * (y[i] - y[i - 1])
    return {"final": lambda: y[-1], "min": lambda: min(y), "max": lambda: max(y), "pp": lambda: max(y) - min(y)}[take]()


def simulate(deck, checks, timeout=60):
    text = Path(deck).read_text(encoding="utf-8")
    here = Path(deck).resolve().parent
    if re.search(r"^\s*\.control\b|^\s*\.?shell\b", text, re.I | re.M):
        raise Refused("the deck has a .control or shell block, which can run commands. Remove it and use the limits file.")
    cs = cards(text)
    dll = find_ngspice()
    if not dll:
        return None, [Check("spice", "Simulation", NOT_CHECKED, note="ngspice was not found. KiCad includes it; or set NGSPICE_DLL.")], ""
    out = []
    loose, single = floating(cs)
    for n in loose:
        out.append(Check("spice", f"No DC path at {n}", FAIL, where=f"net {n}",
                         note="Only capacitors, current sources or control inputs connect it to ground, so its voltage is undefined.",
                         fix="Give it a DC path, or restore the missing connection."))
    for n in single:
        out.append(Check("spice", f"Net {n} touches one pin only", INCONCLUSIVE, where=f"net {n}", note="Often a misspelt net name."))
    lines = [text.splitlines()[0] or "deck"]
    for c in cs:                       # paths are relative to the deck, not to where the command runs
        m = re.match(r"(\.(?:include|inc|lib))\s+[\"']?([^\"'\s]+)[\"']?(.*)", c, re.I)
        if m and here.joinpath(m[2]).exists():
            c = f'{m[1]} "{here.joinpath(m[2]).as_posix()}"{m[3]}'
        lines.append(c)
    if lines[-1].lower() != ".end":
        lines.append(".end")
    job = {"dll": dll, "deck": lines, "want": [[c["analysis"], c["expr"]] for c in checks]}
    # -P keeps files beside the deck from being imported; -E without -I leaves the user's own packages (NumPy) visible
    boot = "import sys; sys.path.insert(0, sys.argv[1]); from pcbverify.gates.spice import worker; worker()"
    try:
        p = subprocess.run([sys.executable, "-E", "-P", "-X", "utf8", "-c", boot, str(Path(__file__).resolve().parents[2])], input=json.dumps(job),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, cwd=here)
    except subprocess.TimeoutExpired:
        return None, out + [Check("spice", "Simulation", INCONCLUSIVE, note=f"Stopped after {timeout} s. Shorten the run or raise --timeout.")], ""
    if "@@RESULT@@" not in p.stdout:
        return None, out + [Check("spice", "Simulation", FAIL, note=f"ngspice crashed (exit {p.returncode}). {p.stderr[-200:]}")], p.stderr
    res = json.loads(p.stdout.split("@@RESULT@@")[1])
    log = "\n".join(res["log"])
    seen = set()
    for pat, name, fix in HINTS:
        for m in re.finditer(pat, log, re.I | re.M):
            g = [x or "?" for x in m.groups()] or ["?"]
            t = name.format(*g)
            if t not in seen and t not in {c.name for c in out} and not (name.startswith("No operating") and res["vectors"] and all(v["y"] for v in res["vectors"].values())):
                seen.add(t)
                out.append(Check("spice", t, FAIL, note=m[0].strip()[:160], fix=fix))
    for c in cs:
        w = c.lower().split()
        if w[0] == ".tran":
            stop = value(w[2])
            x = next((v["x"] for k, v in res["vectors"].items() if checks[int(k)]["analysis"] == "tran" and v["x"]), None)
            if x and stop and x[-1] < stop * 0.999:
                out.append(Check("spice", "Transient did not reach the end", FAIL, note=f"It stopped at {x[-1]:.3g} s of {stop:.3g} s."))
    if not res["plots"] or res["plots"] == ["const"]:
        err = [l for l in res["log"] if re.search("error|fatal|unknown", l, re.I)]
        if not seen:
            out.append(Check("spice", "Simulation did not run", FAIL, note="; ".join(err[:3])[:300]))
    return res, out, log


def judge_all(res, checks):
    out = []
    for k, c in enumerate(checks):
        v = (res or {}).get("vectors", {}).get(str(k))
        got = reduce(v["y"], v["x"], c) if v and v["y"] else None
        if got is None or not math.isfinite(got):
            out.append(Check("spice", c["name"], INCONCLUSIVE, note=f"No {c['analysis']} result for {c['expr']}."))
            continue
        lo, hi = c.get("min", -math.inf), c.get("max", math.inf)
        ok = lo <= got <= hi
        near = hi if got > hi or lo == -math.inf or (ok and hi - got < got - lo) else lo
        out.append(Check("spice", c["name"], PASS if ok else FAIL, value=got, limit=near, unit=c.get("unit", ""),
                         where=f"{c['analysis']}, {c['expr']}"))
    return out


def cli(argv=None):
    ap = argparse.ArgumentParser(prog="spice", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("run", "status"):
        p = sub.add_parser(n)
        p.add_argument("deck", type=Path)
        p.add_argument("--limits", type=Path, required=True)
        p.add_argument("--accept-limits", metavar="REASON")
        p.add_argument("--timeout", type=float, default=60)
        p.add_argument("--json")
    a = ap.parse_args(argv)
    limits, lsha = lock_limits(a.limits, a.accept_limits)
    checks = limits.get("check", [])
    if not checks:
        raise Refused("the limits file has no [[check]]")
    for c in checks:
        if not {"name", "analysis", "expr"} <= set(c) or not {"min", "max"} & set(c):
            raise Refused(f"{c.get('name', 'a check')}: needs name, analysis, expr, and min or max")
        if c["analysis"] not in ("op", "dc", "ac", "tran") or c.get("take", "final") not in ("final", "min", "max", "pp", "at", "phase_margin"):
            raise Refused(f"{c['name']}: unknown analysis or take")
        if c.get("take") == "at" and ("at" not in c or c["analysis"] not in ("ac", "tran")):
            raise Refused(f"{c['name']}: take = \"at\" needs 'at' and an ac or tran analysis")
    dsha = hashlib.sha256(a.deck.read_bytes()).hexdigest()
    log = a.deck.with_name(a.deck.name + ".simlog.jsonl")
    past = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    if a.cmd == "status":
        ok = past and past[-1]["deck"] == dsha and past[-1]["limits"] == lsha and past[-1]["verdict"] == PASS
        print(f"{len(past)} runs. " + ("The current deck passed its last run." if ok else "The current deck has NOT passed. Run it again."))
        return 0 if ok else 1
    res, out, _ = simulate(a.deck, checks, a.timeout)
    out += judge_all(res, checks) if res else []
    code = finish(out, f"{a.deck.name}, run {len(past) + 1}", a.json)
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"deck": dsha, "limits": lsha, "verdict": [PASS, FAIL, INCONCLUSIVE][code],
                            "failed": [c.name for c in out if c.verdict == FAIL]}) + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main(cli))
