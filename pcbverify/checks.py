"""Turns a board plus your limits into PASS / FAIL / INCONCLUSIVE / NOT CHECKED."""
import math
import os
import re
import tomllib
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, replace

import numpy as np

from .copper import RHO_20C, TCR, NetModel, SolveError
from .thermal import Plate, ipc_area, ipc_rise

PASS, FAIL, INCONCLUSIVE, NOT_CHECKED = "PASS", "FAIL", "INCONCLUSIVE", "NOT CHECKED"
IPC_SPREAD = 0.30            # combined copper tolerance and scatter of the IPC-2221 fit
MODEL = 0.20                 # scatter of the heat model against published measurements (references/README.md)
BOARD_LIMIT = 85.0           # copper temperature that a drop is shown at when the real one is not known; it decides nothing
COARSE = 1.4                 # second grid, to measure the pour solver's own error


def free_memory():
    """Free memory in GB, or None if the system does not say."""
    try:
        if os.name == "nt":
            import ctypes
            buf = (ctypes.c_ulonglong * 8)()                 # MEMORYSTATUSEX: two 32-bit fields, then seven 64-bit ones
            ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint32))[0] = 64
            return buf[2] / 2**30 if ctypes.windll.kernel32.GlobalMemoryStatusEx(buf) else None
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**30
    except (OSError, ValueError, AttributeError):
        return None


def fitting(most, each):
    """How many processes of a given size (GB) fit in the free memory, at least one."""
    free = free_memory()
    return max(1, min(most, os.cpu_count() or 1, int(free / each) if free is not None else most))


class SetupError(ValueError):
    pass


@dataclass
class Check:
    suite: str
    name: str
    verdict: str
    value: float = None
    limit: float = None
    u: float = 0.0
    unit: str = ""
    where: str = ""
    note: str = ""
    fix: str = ""
    xy: tuple = None
    target: dict = None          # what a trial would change


def judge(value, u, limit):
    """The only place a verdict is made. All limits are maximums."""
    if value is None or limit is None or not all(map(math.isfinite, (value, u, limit))):
        return INCONCLUSIVE
    if value + u <= limit:
        return PASS
    return FAIL if value - u > limit else INCONCLUSIVE


# ------------------------------------------------------------------ setup file

_KEYS = {"board": {"ambient_c", "max_board_c", "max_copper_rise_c", "film_w_m2k", "copper_tolerance",
                   "via_plating_um", "copper_um"},
         "rail": {"net", "volts", "source", "ground", "load"},
         "load": {"at", "ground", "amps", "max_drop_mv"},
         "part": {"ref", "watts", "theta_jb", "max_tj_c"}}


def _table(d, kind, need=()):
    if bad := set(d) - _KEYS[kind]:
        raise SetupError(f"[{kind}] has unknown setting {sorted(bad)}")
    if miss := set(need) - set(d):
        raise SetupError(f"[{kind}] is missing {sorted(miss)}")
    for k, v in d.items():
        if k not in ("net", "source", "ground", "at", "ref", "load") and \
                (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                 or (v < 0 and k != "ambient_c")):
            raise SetupError(f"[{kind}] {k} must be a number, zero or more")
    return d


def load_setup(path, board):
    with open(path, "rb") as f:
        try:
            s = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            raise SetupError(f"{path}: {e}") from None
    if bad := set(s) - {"board", "rail", "part"}:
        raise SetupError(f"unknown section {sorted(bad)}")
    s.setdefault("board", {}), s.setdefault("rail", []), s.setdefault("part", [])
    _table(s["board"], "board")
    for r in s["rail"]:
        _table(r, "rail", ("net", "source"))
        r["source"] = pads(board, r["source"], r["net"])
        r["ground"] = pads(board, r["ground"]) if r.get("ground") else []
        r.setdefault("load", [])
        for l in r["load"]:
            _table(l, "load", ("at", "amps"))
            l["name"] = l["at"] if isinstance(l["at"], str) else l["at"][0]
            l["at"] = pads(board, l["at"], r["net"])
            l["ground"] = pads(board, l["ground"]) if l.get("ground") else []
    for p in s["part"]:
        _table(p, "part", ("ref", "watts"))
        if p["ref"] not in board.parts:
            raise SetupError(f"part {p['ref']} is not on the board")
    return s


def pads(board, names, net=None):
    out = []
    for n in [names] if isinstance(names, str) else names:
        found = board.find_pads(n)
        if not found:
            raise SetupError(f"pad {n} is not on the board (write it as REF.PAD, such as U1.3)")
        for p in found:
            if net and p.net != net:
                raise SetupError(f"pad {n} is on net {p.net}, not {net}")
        out += found
    if len({p.net for p in out}) > 1:
        raise SetupError(f"pads {names} are on different nets")
    return out


# ------------------------------------------------------------------ copper jobs

def _job(args):
    """Solve one net at one grid size (runs in its own process)."""
    board, net, thickness, plating, scale, budget, source, loads, returns, want = args
    P = {(p.name, p.uuid, p.at): p for p in board.pads if p.net == net}
    get = lambda ks: [P[k] for k in ks]
    try:
        m = NetModel(board, net, 20, thickness, plating, scale, budget)
        r = m.solve(get(source), {n: (get(k), a) for n, (k, a) in loads.items()},
                    [(get(k), a) for k, a in returns])
    except SolveError as e:
        return {"error": (e.status, str(e))}
    out = {"drop": r.drop, "volts": {k: r.volts.get(id(p)) for k, p in P.items()}, "nodes": r.nodes, "broken": r.broken}
    if scale != 1.0:
        return out
    A, B, G, *_ = m._net
    n = len(m.el)
    watt = (m._x[A] - m._x[B]) ** 2 * G
    xyz = np.array(m.u.xyz)
    heat = {}
    spots, group = [], [np.arange(n)]                # where each piece of copper lies, and the piece that every edge of the network belongs to
    for e, w in zip(m.el, watt[:n]):
        x, y = ((e.p[0] + e.q[0]) / 2, (e.p[1] + e.q[1]) / 2)
        ls = e.layer.split("-")                        # a via piece is named after the two layers it joins
        for l in ls:
            heat[round(x), round(y), l] = heat.get((round(x), round(y), l), 0.0) + float(w) / len(ls)
        k = math.ceil(math.dist(e.p, e.q)) + 1       # every millimetre along a track
        spots.append([(e.p[0] + (e.q[0] - e.p[0]) * (i + .5) / k, e.p[1] + (e.q[1] - e.p[1]) * (i + .5) / k, l) for i in range(k) for l in ls])
    at, dense = n, (0.0, None, "")
    flow = {}                                      # layer -> {mm cell: [jx sum, count, jy sum, count]}, A/mm2
    ends = [p.at for p in get(source)] + [p.at for k, _ in loads.values() for p in get(k)]
    for layer, i, _, g in m.pour_edges:
        w = watt[at:at + len(i)]
        q = np.rint(xyz[i, :2]).astype(int)
        for (x, y), v in zip(*_sum_by(q, w)):
            heat[int(x), int(y), layer] = heat.get((int(x), int(y), layer), 0.0) + float(v)
        if want:
            own, inv = np.unique(q, axis=0, return_inverse=True)
            group.append(len(spots) + inv.ravel())
            spots += [[(int(x), int(y), layer)] for x, y in own]
        face = g * m.rho / thickness[layer]
        amps = np.abs(m._x[A[at:at + len(i)]] - m._x[B[at:at + len(i)]]) * g
        h = m.grids[layer].h
        j = B[at:at + len(i)]
        signed = (m._x[A[at:at + len(i)]] - m._x[j]) * g / (np.maximum(face, 0.4) * h * thickness[layer])
        step = np.asarray(xyz[_, :2]) - xyz[i, :2]
        level = np.abs(step[:, 0]) >= np.abs(step[:, 1])
        for k0, along, s in ((0, level, np.sign(step[:, 0])), (2, ~level, np.sign(step[:, 1]))):
            cell = flow.setdefault(layer, {})
            u, inv = np.unique(q[along], axis=0, return_inverse=True)
            tot, cnt = np.bincount(inv.ravel(), (signed * s)[along], len(u)), np.bincount(inv.ravel(), minlength=len(u))
            for (x, y), v, c in zip(u, tot, cnt):
                e = cell.setdefault((int(x), int(y)), [0.0, 0, 0.0, 0])
                e[k0] += float(v)
                e[k0 + 1] += int(c)
        ok = face > 0.4
        for ex, ey in ends:
            ok &= (xyz[i, 0] - ex) ** 2 + (xyz[i, 1] - ey) ** 2 > 2.25
        if ok.any():
            d = np.where(ok, amps / (np.maximum(face, 0.4) * h * thickness[layer]), 0)
            k = int(d.argmax())
            if d[k] > dense[0]:
                dense = (float(d[k]), (float(xyz[i[k], 0]), float(xyz[i[k], 1])), layer)
        at += len(i)
    out["heat"] = [(x, y, l, w) for (x, y, l), w in heat.items()]
    out["dense"] = dense
    out["flow"] = {l: [(x, y, e[0] / max(1, e[1]), e[2] / max(1, e[3])) for (x, y), e in c.items()] for l, c in flow.items()}
    out["runs"] = _runs(m, r)
    if want:
        out["shares"], out["local"], out["spots"] = {}, {}, spots
        group = np.concatenate(group)
        for name in want:
            if name in r.broken:
                continue
            v, ohms = m.losses(name)
            el, pours = m.shares(name, v)
            out["local"][name] = (np.bincount(group, v, len(spots)), ohms)       # volts of this load's drop lost in every piece
            out["shares"][name] = ([sum(el[k] for k in run["els"]) for run in out["runs"]],
                                   sum(v for k, v in el.items() if m.el[k].kind == "via"), pours)
    return out


def _sum_by(q, w):
    u, inv = np.unique(q, axis=0, return_inverse=True)
    return u, np.bincount(inv.ravel(), w, len(u))


def _runs(m, r):
    """Join track pieces of one width and layer that carry the same current; keep vias single."""
    root = m.u.find
    by, parent = {}, list(range(len(m.el)))

    def top(i):
        while parent[i] != i:
            i = parent[i]
        return i

    I = np.abs(r.current)
    for i, e in enumerate(m.el):
        if e.kind != "track" or root(e.a) == root(e.b):
            continue
        for n in (root(e.a), root(e.b)):
            for j in by.get((n, e.layer, e.width), ()):
                if abs(I[i] - I[j]) <= 1e-6 * max(I[i], 1e-9):
                    parent[max(top(i), top(j))] = min(top(i), top(j))
            by.setdefault((n, e.layer, e.width), []).append(i)
    groups = {}
    for i, e in enumerate(m.el):
        if root(e.a) != root(e.b):
            groups.setdefault(top(i), []).append(i)
    out = []
    for els in groups.values():
        e = m.el[els[0]]
        pts = [p for k in els for p in (m.el[k].p, m.el[k].q)]
        far = max(((a, b) for a in pts for b in pts[:40]), key=lambda t: math.dist(*t)) if len(pts) < 400 else (pts[0], pts[-1])
        way = lambda k: (m.el[k].p, m.el[k].q, *(m.u.xyz[n][2] for n in (m.el[k].a, m.el[k].b))) if r.current[k] >= 0 else (m.el[k].q, m.el[k].p, *(m.u.xyz[n][2] for n in (m.el[k].b, m.el[k].a)))
        out.append({"kind": e.kind, "layer": e.layer, "width": e.width, "amps": float(I[els].max()), "moves": [(*way(k), float(I[k])) for k in els],
                    "ends": far, "els": els, "uuids": sorted({m.el[k].uuid for k in els})})
    return out


def _where(run):
    (x1, y1), (x2, y2) = run["ends"]
    if run["kind"] == "via":
        return f"via at ({x1:.2f}, {y1:.2f})"
    return f"{run['width']:g} mm track on {run['layer']}, ({x1:.2f}, {y1:.2f}) to ({x2:.2f}, {y2:.2f})"


# ------------------------------------------------------------------ the checks

def verify_physics(board, setup, workers=None):
    b = setup["board"]
    out, maps = [], {}
    tol = b.get("copper_tolerance", 0.10)
    plating = b.get("via_plating_um", 20) / 1000
    thick = dict(board.thickness)
    if "copper_um" in b:
        thick = {l: b["copper_um"] / 1000 for l in board.copper}
    if not setup["rail"]:
        out.append(Check("power", "Voltage drop and current", NOT_CHECKED,
                         note="No rails in the setup file. Add each supply, its loads and their limits."))
    missing = [l for l in board.copper if not thick.get(l)]
    if missing:
        out.append(Check("power", "Copper thickness", INCONCLUSIVE,
                         note=f"The board file gives no thickness for {', '.join(missing)}. "
                              "Set it in KiCad's board stackup, or as copper_um in the setup file."))
        return out, maps
    absent = [l for l in board.copper if l not in board.z]
    if absent:
        out.append(Check("power", "Copper thickness", INCONCLUSIVE, where=", ".join(absent),
                         note=f"The board's stackup does not list {', '.join(absent)}: it gives no thickness for it and not how deep it lies, so voltage drop and temperature were not worked out.",
                         fix="Open Board Setup > Physical Stackup in KiCad, check the layers and save the board."))
        return out, maps

    key = lambda ps: [(p.name, p.uuid, p.at) for p in ps]
    lean = replace(board, text="", outline=[])
    jobs, seen = {}, {}
    for r in setup["rail"]:
        if r["net"] in seen:
            raise SetupError(f"net {r['net']} has two rails; give it one source")
        seen[r["net"]] = r
        if not r["load"]:
            out.append(Check("power", f"{r['net']} voltage drop", NOT_CHECKED, note="No loads listed."))
            continue
        loads = {l["name"]: (key(l["at"]), l["amps"]) for l in r["load"]}
        if len(loads) != len(r["load"]):
            raise SetupError(f"{r['net']} lists the same load pad twice")
        want = [l["name"] for l in r["load"] if "max_drop_mv" in l]
        jobs[r["net"]] = [r["source"], loads, [], want]
    # Every rail's return current shares its ground net, so solve them together.
    grounds = {}
    for r in setup["rail"]:
        gl = [l for l in r["load"] if l["ground"]]
        if r["ground"] and gl:
            g = grounds.setdefault(r["ground"][0].net, {"src": [], "loads": {}})
            g["src"].append((r["ground"], sum(l["amps"] for l in gl)))
            for l in gl:
                if l["ground"][0].net != r["ground"][0].net:
                    raise SetupError(f"{l['name']} and its supply use different ground nets")
                g["loads"][r["net"] + "|" + l["name"]] = (key(l["ground"]), l["amps"])
    for net, g in grounds.items():
        if net in jobs:
            raise SetupError(f"{net} is both a rail and a ground")
        jobs[net] = [g["src"][0][0], g["loads"], [(key(p), a) for p, a in g["src"][1:]], []]

    def slim(net):
        f = lambda xs: [x for x in xs if x.net == net]
        return replace(lean, tracks=f(board.tracks), vias=f(board.vias), pads=f(board.pads),
                       fills=f(board.fills), parts={})

    todo = [(n, s) for n in jobs for s in (1.0, COARSE)]
    args = [(slim(n), n, thick, plating, s, setup.get("cells"), key(jobs[n][0]), *jobs[n][1:]) for n, s in todo]
    if len(todo) > 2 and sum(len(f.pts) for f in board.fills) > 2000:
        try:
            with ProcessPoolExecutor(workers or fitting(4, 1.2)) as ex:
                res = dict(zip(todo, ex.map(_job, args)))
        except (BrokenProcessPool, MemoryError):             # usually too little free memory: go again, one at a time
            with ProcessPoolExecutor(1) as ex:
                res = dict(zip(todo, ex.map(_job, args)))
    else:
        res = {t: _job(a) for t, a in zip(todo, args)}

    good = [n for n in jobs if "error" not in res[n, 1.0] and "error" not in res[n, COARSE]]
    heat = [((x, y), w, l) for n in good for x, y, l, w in res[n, 1.0]["heat"]]
    cold = [n for n in jobs if n not in good or res[n, 1.0]["broken"]] + setup.get("cold", [])       # supplies whose current heats nothing in the model
    # A supply cannot lose more in its copper than all its power. With that power at each of its pads, the temperature is an upper limit: a pass may rest on it, a fail may not.
    bound = {n: w for n, w in setup.get("bound", {}).items() if n in cold}
    extra = [(p.at, w / min(1, 1 + TCR * ((b.get("ambient_c") or 0) - 20)), p.layers[0]) for n, w in bound.items() for p in board.pads if p.net == n]
    mine, upper, top = [], [], None
    if extra:
        top = _temperatures(board, setup, thick, heat + extra, [n for n in cold if n not in bound], upper, {})
        if top[2] is None:                                   # no upper limit either
            top = None
    *hottest, warm, why = _temperatures(board, setup, thick, heat, [n for n in cold if not (top and n in bound)], mine, maps)
    if top:
        said = " Not solved, so all their power was put at each of their pads: " + ", ".join(f"{n} ({w:.2g} W)" for n, w in bound.items()) + "."
        mine = [replace(y, verdict=INCONCLUSIVE if y.verdict == FAIL else y.verdict, note=y.note + said) if y.value is not None and x.verdict != FAIL else x for x, y in zip(mine, upper)]
    out += mine
    table = lambda warm: {n: np.array([max(warm(*p) for p in ps) for ps in res[n, 1.0]["spots"]]) for n in good if "spots" in res[n, 1.0]} if warm else {}
    piece, over = table(warm), table(top and top[2])

    # Voltage drop, supply plus return
    for r in setup["rail"]:
        net = r["net"]
        if net not in jobs:
            continue
        for l in r["load"]:
            title = f"{net} drop at {l['name']}"
            if "max_drop_mv" not in l:
                out.append(Check("power", title, NOT_CHECKED, note="No max_drop_mv set for this load."))
                continue
            limit = l["max_drop_mv"]
            nets = [net] + ([r["ground"][0].net] if r["ground"] and l["ground"] else [])
            err = [res[n, s]["error"] for n in nets for s in (1.0, COARSE) if "error" in res[n, s]]
            if err:
                out.append(Check("power", title, FAIL if err[0][0] == "open" else INCONCLUSIVE,
                                 limit=limit, unit="mV", note=err[0][1] + "."))
                continue
            way = lambda piece, whole: _local(res[net, 1.0], l["name"], piece[net]) if net in piece and l["name"] in res[net, 1.0]["local"] else whole
            copper_c, factor = way(piece, hottest)
            low, ground = factor, hottest[1]
            if top:
                copper_c, factor = way(over, top[:2])
                ground = top[1]
            if why:                                          # shown with hot copper; any assumed temperature can be too low, so this never passes
                copper_c = max(BOARD_LIMIT, hottest[0], copper_c)
                factor = ground = 1 + TCR * (copper_c - 20)
            keys = [l["name"], net + "|" + l["name"]]
            broken = {k: v for n in nets for k, v in res[n, 1.0]["broken"].items()}
            mine = [broken[k] for k in keys if k in broken]
            if mine or broken:
                out.append(Check("power", title, FAIL if mine else INCONCLUSIVE, limit=limit, unit="mV",
                                 note=mine[0] + "." if mine else "Another load on this path is disconnected, "
                                 "so the current here is not realistic. Fix that first."))
                continue
            if any(k in res[n, COARSE]["broken"] for n in nets for k in keys):      # without the second grid the error is unknown
                out.append(Check("power", title, INCONCLUSIVE, limit=limit, unit="mV",
                                 note=f"Only the finer of two grids finds copper all the way to {l['name']}, so a very narrow "
                                 "spot may be on the way, such as a track that barely touches a pour. Look at it."))
                continue
            parts = []
            for s in (1.0, COARSE):
                fwd = res[net, s]["drop"][l["name"]]
                ret = 0.0
                if len(nets) == 2:
                    v = res[nets[1], s]["volts"]
                    there = [v[k] for k in key(l["ground"]) if v.get(k) is not None]
                    here = [v[k] for k in key(r["ground"]) if v.get(k) is not None]
                    ret = max(there) - np.mean(here) if there and here else math.nan      # not reached: undecided, never a pass
                parts.append((fwd * factor * 1e3, float(ret) * ground * 1e3))        # ground is shared by every load: its hottest copper counts
            total = sum(parts[0])
            u = tol * total + abs(total - sum(parts[1]))
            note = f"Supply path {parts[0][0]:.1f} mV" + (
                f", ground return {parts[0][1]:.1f} mV" if len(nets) == 2 else
                "; ground return not included because no ground pads were given") + f", copper at {copper_c:.0f} °C."
            c = Check("power", title, judge(total, u, limit), total, limit, u, "mV", note=note)
            if c.verdict != PASS:
                _explain_drop(c, res[net, 1.0], l["name"], factor, tol, abs(total - sum(parts[1])), parts[0][1], net)
            if top:
                c.note += said
            if why:
                c.note += (f" This holds only if the copper stays under {copper_c:.0f} °C." if c.verdict == PASS else "") + f" The copper temperature could not be worked out: {why}"
            if why or top:
                f, g = zip(*parts)
                least = [x * low / factor + y * hottest[1] / ground for x, y in zip(f, g)]
                c.verdict = FAIL if judge(least[0], tol * least[0] + abs(least[0] - least[1]), limit) == FAIL else PASS if c.verdict == PASS and not why else INCONCLUSIVE
            out.append(c)

    # Current and self-heating of each track run and via
    limit = b.get("max_copper_rise_c")
    for n in good:
        worst = {}
        for run in res[n, 1.0]["runs"]:
            if run["kind"] == "via":
                drill = next(v.drill for v in board.vias if v.uuid == run["uuids"][0] and v.at == run["ends"][0])
                area, outer = math.pi * plating * (drill - plating), False
            else:
                area = run["width"] * thick[run["layer"]]
                outer = run["layer"] in (board.copper[0], board.copper[-1])
            rise = ipc_rise(run["amps"], area, outer)
            row = (rise, run, area, outer)
            if limit is not None and judge(rise, IPC_SPREAD * rise, limit) != PASS:
                worst.setdefault("bad", []).append(row)
            if rise > worst.get(run["kind"], (-1,))[0]:
                worst[run["kind"]] = row
        rows = sorted(worst.get("bad", []), key=lambda t: -t[0])
        rows += [worst[k] for k in ("track", "via") if k in worst and not any(t[1]["kind"] == k for t in rows)]
        for rise, run, area, outer in rows:
            c = Check("current", f"{n} {run['kind']} heating", NOT_CHECKED, rise, limit, IPC_SPREAD * rise, "°C",
                      _where(run), f"Carries {run['amps']:.2f} A, {run['amps'] / area:.0f} A/mm². IPC-2221 estimate.",
                      xy=run["ends"][0])
            if limit is None:
                c.note += " No max_copper_rise_c set."
            else:
                c.verdict = judge(rise, c.u, limit)
                if c.verdict != PASS and limit > 0:
                    need = ipc_area(run["amps"], limit / (1 + IPC_SPREAD), outer)
                    if run["kind"] == "track":
                        w = math.ceil(need / thick[run["layer"]] * 10) / 10
                        c.fix = f"Widen this track from {run['width']:g} to {w:g} mm, or use a pour."
                        c.target = {"net": n, "uuids": run["uuids"], "width": w}
                    else:
                        k = math.ceil(need / area)
                        c.fix = f"Share the current across at least {k} vias of this size."
            out.append(c)
        d, xy, layer = res[n, 1.0]["dense"]
        if xy and d > 0.05:
            out.append(Check("current", f"{n} pour, peak current density", NOT_CHECKED, d, unit="A/mm²",
                             where=f"{layer} at ({xy[0]:.1f}, {xy[1]:.1f})", xy=xy,
                             note="Shown for review; no limit is applied to pours yet."))
    maps["res"] = {n: res[n, 1.0] for n in good}
    return out, maps


def _local(r, load, a):
    """Mean temperature of the copper on the way to a load, by the voltage lost in it, and its resistance factor. a: the factor of every piece.

    Uneven heat also moves current to colder copper. The last term is the most that this can add to the drop:
    s^2 / (1 - s) sqrt(P R), for a resistance that varies by up to a share s around its middle, P watts in the net and R ohms to the load."""
    volts, ohms = r["local"][load]
    drop = float(volts.sum())
    if drop <= 0:                                            # no copper between them, so there is nothing to scale
        return 20.0, 1.0
    lo, hi = float(a.min()), float(a.max())
    s = (hi - lo) / (hi + lo)
    f = float(volts @ a) / drop + (hi + lo) / 2 * s * s / (1 - s) * math.sqrt(sum(h[3] for h in r["heat"]) * ohms) / drop
    return 20 + (f - 1) / TCR, f


def _temperatures(board, setup, thick, heat, cold, out, maps):
    """Board and junction temperature. cold: supplies whose heat is not in `heat`.

    Returns (hottest copper temperature, its resistance factor, the factor at (x, y, layer), why the copper may be hotter than that). Without a temperature: the air's, its factor, None, the reason."""
    b, alpha = setup["board"], lambda t: 1 + TCR * (t - 20)
    amb = b.get("ambient_c")
    hot = [p for p in setup["part"] if p["watts"] > 0]
    bare = [p["ref"] for p in hot if not any(q.ref == p["ref"] for q in board.pads)]       # no pad to put its heat into
    hot = [p for p in hot if p["ref"] not in bare]
    why = ("No ambient_c set." if amb is None else
           "No part power listed. Add [[part]] entries for regulators, power switches and other hot parts." if not hot and not bare and not (heat and setup.get("cells")) else
           f"The board outline (Edge.Cuts) has a shape that cannot be read: {', '.join(sorted(set(board.unread)))}." if board.unread else
           "The board outline (Edge.Cuts) is missing." if not board.outline else "")

    def unknown(why, xy=None):
        out.append(Check("thermal", "Board temperature", NOT_CHECKED, xy=xy, where="" if xy is None else f"({xy[0]:.2f}, {xy[1]:.2f})",
                         note=why))
        air = 25 if amb is None else amb
        return air, alpha(air), None, why

    if why:
        return unknown(why)
    if board.loose:
        d, a, e = min((math.dist(p, q), p, q) for i, p in enumerate(board.loose) for q in board.loose[:i])
        return unknown(f"The board outline (Edge.Cuts) does not close: the ends at ({a[0]:.2f}, {a[1]:.2f}) and ({e[0]:.2f}, {e[1]:.2f}) are {d:.3g} mm apart. Join them in KiCad.", a)
    p = Plate(board, thick, cells=5000)
    joule = [([c] if (c := p.place(*at)) else [], w, l) for at, w, l in heat]
    pads = [[q for q in board.pads if q.ref == x["ref"]] for x in hot]
    parts = [(q, x["watts"]) for q, x in zip(pads, hot)]
    film = b.get("film_w_m2k")                               # without it, cooling follows from the temperature
    runs = []
    for k in (1.0, 0.8, 1.25):
        r = p.settle(board, parts, joule, amb, k, alpha, film)
        r["any"] = r["layers"].max(0)                        # an inner layer can be the hottest
        runs.append(r)
    gone, every = runs[0]["lost"], sum(w for _, w in parts) + sum(w for _, w, _ in joule)
    if gone > 1e-5 * every:                                  # the solver's own tolerance: anything above it is heat, not rounding
        w, at, what = max([(w, at, f"copper on {l}") for (at, w, l), (c, _, _) in zip(heat, joule) if not c] + [(w, q[0].at, q[0].ref) for q, w in parts if not p.part_cells(q)])
        return unknown(f"{1e3 * gone:.3g} mW of {1e3 * every:.3g} mW of heat falls outside the board outline, most of it from {what} at ({at[0]:.2f}, {at[1]:.2f}), so the outline is wrong or incomplete.", at)
    if not all(r["settled"] for r in runs):
        return unknown("The temperature did not settle.")
    base = runs[0]["any"]
    peak = amb + float(base.max())
    spread = lambda f: max(abs(f(r) - f(runs[0])) for r in runs[1:]) + MODEL * f(runs[0])
    i, j = np.unravel_index(int(base.argmax()), base.shape)
    xy = (p.x0 + (i + .5) * p.h, p.y0 + (j + .5) * p.h)
    copper = sum(w * alpha(amb + float(runs[0]["layers"][(runs[0]["level"][l], *c[0])])) for c, w, l in joule if c)
    total = sum(w for _, w in parts) + copper
    note = (f"{total:.2f} W in total, {copper * 1e3:.0f} mW of it in copper. "
            f"Estimate for still air at {amb:g} °C; the range covers airflow and the model's own error against measured boards.")
    lim = b.get("max_board_c")
    u = spread(lambda r: float(r["any"].max()))
    core = re.search(r'\(material "[^"]*(alumin|metal|copper core|IMS)[^"]*"', board.text, re.I)
    if core:
        out.append(Check("thermal", "Metal-core board", INCONCLUSIVE, note="The heat model does not include the metal core, so real temperatures will be lower than shown."))
    v = judge(peak, u, lim) if lim is not None else NOT_CHECKED
    few = lambda xs: ", ".join(xs[:8]) + (" and more" if len(xs) > 8 else "")
    missing = (setup.get("unheated") or []) if setup.get("cells") else []
    lost = ([f"The heat of these parts has no place, because they have no connected pad: {few(bare)}."] if bare else [])
    lost = " ".join(lost + ([f"The copper heat of these supplies is missing, because they could not be solved: {few(cold)}."] if cold else []))
    left = " ".join(([f"Left out, because their power is not known: {few(missing)}."] if missing else []) + ([lost] if lost else [])) or ("No part that makes heat was recognised." if setup.get("cells") and not hot else "")
    unsure = lambda v: INCONCLUSIVE if v == PASS and left else v       # missing heat only makes it hotter, so a fail stands
    if unsure(v) != v or lost:
        note += " " + left
    v = unsure(v)
    out.append(Check("thermal", "Hottest point on the board", v,
                     peak, lim, u, "°C", f"({xy[0]:.1f}, {xy[1]:.1f})",
                     note + ("" if lim is not None else " No max_board_c set."), xy=xy,
                     fix="" if lim is None or judge(peak, u, lim) == PASS else
                     "Add copper area and thermal vias near the hottest part, reduce its power, or add airflow."))
    for x, (q, w) in zip(hot, parts):
        cells, face = p.part_cells(q), "top" if "F.Cu" in q[0].layers else "bottom"
        at = lambda r: max(r[face][c] for c in cells)
        name = f"{x['ref']} junction temperature"
        if "theta_jb" not in x or "max_tj_c" not in x:
            out.append(Check("thermal", name, NOT_CHECKED, note="Needs theta_jb and max_tj_c from its datasheet."))
            continue
        tj, uj = amb + at(runs[0]) + w * x["theta_jb"], spread(at) + 0.1 * w * x["theta_jb"]
        v = unsure(judge(tj, uj, x["max_tj_c"]))
        q = next(q for q in board.pads if q.ref == x["ref"])
        out.append(Check("thermal", name, v, tj, x["max_tj_c"], uj, "°C", x["ref"],
                         f"Board under it {amb + at(runs[0]):.0f} °C, plus {w:g} W through {x['theta_jb']:g} °C/W." + (" " + left if left else ""), xy=q.at,
                         fix="" if v == PASS else "Add copper and thermal vias under the part, lower its power, or use a package that sheds heat better."))
    maps["plate"] = (p, base + amb)
    maps["faces"] = {k: runs[0][k] + amb for k in ("top", "bottom")}
    maps["hot"] = {x["ref"]: amb + float(t) for x, t in zip(hot, runs[0]["parts"])}
    near = np.pad(np.max([r["layers"] for r in runs], 0) + MODEL * runs[0]["layers"], ((0, 0), (1, 1), (1, 1)))     # the top of the range: a drop has no other margin for temperature
    near = np.max([near[:, 1 + i:p.nx + 1 + i, 1 + j:p.ny + 1 + j] for i in (-1, 0, 1) for j in (-1, 0, 1)], 0)       # the hottest of the cells around it: positions are rounded to 1 mm
    level = runs[0]["level"]

    def warm(x, y, l):
        c = p.place(x, y)
        return alpha(amb + float(near[(level[l], *c)])) if c else alpha(peak)
    return peak, alpha(peak), warm, lost


def _explain_drop(c, r, load, factor, tol, mesh, ret, net):
    shares, vias, pours = r["shares"][load]
    order = sorted(((v * factor * 1e3, run) for v, run in zip(shares, r["runs"]) if run["kind"] == "track"),
                   key=lambda t: -t[0])
    tops = [f"{v / c.value:.0%} {_where(run)}" for v, run in order[:3] if v > 0.05 * c.value]
    pour = sum(pours.values()) * factor * 1e3
    if pour > 0.05 * c.value:
        tops.append(f"{pour / c.value:.0%} poured copper on {max(pours, key=pours.get)}")
    if vias * factor * 1e3 > 0.05 * c.value:
        tops.append(f"{vias * factor * 1e3 / c.value:.0%} vias")
    if ret > 0.05 * c.value:
        tops.append(f"{ret / c.value:.0%} ground return")
    c.where = "; ".join(tops)
    if order and order[0][0] > 0:
        c.xy = order[0][1]["ends"][0]
    # Smallest single scale factor on the worst runs that meets the limit with margin.
    need = c.value - (c.limit - mesh) / (1 + tol)
    took, pick = 0.0, []
    for v, run in order:
        if v <= 0:
            break
        took += v
        pick.append(run)
        if took > 1.25 * need:
            break
    if need > 0 and took > 1.25 * need and len(pick) <= 6:
        k = 1 / (1 - need / took)
        width = {run["width"]: math.ceil(run["width"] * k * 10) / 10 for run in pick}
        c.fix = "Widen " + "; ".join(f"the {_where(run)} to {width[run['width']]:g} mm" for run in pick) + "."
        c.target = {"net": net, "changes": [(run["uuids"], width[run["width"]]) for run in pick]}
    else:
        c.fix = "No small set of tracks explains this. Shorten the path, add a pour or a parallel layer, or move the load closer."
