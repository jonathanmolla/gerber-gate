"""Runs every analyzer on a board once all of its parts are known, and returns one result with a section for each."""
import argparse
import json
import math
import os
import re
import subprocess
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import replace
from pathlib import Path

import numpy as np

from . import highspeed, layers, parts as identity, pdn, radio, supplies
from .auto import ASSUMED, KNOWN, TYPICAL, UNKNOWN, Facts, read_bom
from .checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check, fitting, verify_physics
from .gates import bom as parts, gate, ir
from .gates.common import finish
from .kicad import read_board
from .kicad_cli import find_cli, verify_rules
from .report import write_html

MOST_RAILS = 16           # supplies solved in one run, those with the most current first; more if their current is known
BOARD_LIMIT, COPPER_RISE = 85.0, pdn.RISE     # design choices, so going over them is a warning and never a failure
ERRORS = (MemoryError, ValueError, OSError, RuntimeError, ArithmeticError, LookupError, np.linalg.LinAlgError, subprocess.TimeoutExpired)


def unpowered(f, net):
    """Whether a net is shown to get no power: every way in is a series part that is not fitted, and the rest is the one chip it feeds and capacitors and resistors to ground. A test point, connector or jumper of any kind can still bring power in, open or not."""
    refs, load = {p.ref for p in f.by_net[net]}, set(f.rails[net]["loads"])
    shut = {r for r in refs if supplies.is_("R|L|FB|F|D", r) and not f.fitted(r) and not re.search("jumper", f'{f.b.info[r]["lib"]} {f.b.parts.get(r, "")}', re.I)}
    return len(load) == 1 and any(supplies.nets_of(f, r) - f.back - {net} for r in shut) and all(supplies.is_("C|R", r) and supplies.nets_of(f, r) <= f.back | {net} for r in refs - shut - load)


def power(f, ambient=25.0, workers=None):
    """Voltage drop, current and temperature from estimated loads. (checks, maps, rail rows, assumptions)"""
    workers = workers or min(fitting(3, 1.2 if len(f.b.text) < 3e7 else 2.5), max(1, (os.cpu_count() or 4) // 4))
    b, s = f.b, f.setup(ambient)
    s["board"].update(max_board_c=BOARD_LIMIT, max_copper_rise_c=COPPER_RISE)
    s["cells"] = 150_000                             # the currents are estimates, so a finer grid would add time and no accuracy
    said = []
    if not any(b.thickness.get(l) for l in b.copper):    # a stackup that leaves out some layers is reported, not filled in
        s["board"]["copper_um"] = 35
        said.append(("Copper thickness", "35 µm (1 oz)", "the board file has no stackup", ASSUMED))
    s["rail"].sort(key=lambda r: -sum(l["amps"] for l in r["load"]))
    known = lambda r: all(l["grade"] in (KNOWN, TYPICAL) for l in f.rails[r["net"]]["loads"].values())
    s["left"].update({r["net"]: f"only the {MOST_RAILS} supplies with the most current are solved, and those whose current is known" for r in s["rail"][MOST_RAILS:] if not known(r)})
    s["rail"] = [r for r in s["rail"] if r["net"] not in s["left"]]
    for r in s["rail"]:
        f.rails[r["net"]]["solved"] = sum(l["amps"] for l in r["load"])
    there = {r["net"] for r in s["rail"]}
    s["cold"] = [n for n, r in f.rails.items() if n not in there and "sits on the pad" not in s["left"].get(n, "") and any(l["amps"] >= 0.001 for l in r["loads"].values()) and not unpowered(f, n)]
    out, maps = verify_physics(b, s, workers=workers)
    firm = {}
    for r in s["rail"]:
        row = f.rails[r["net"]]
        for l in r["load"]:
            firm[r["net"], l["name"]] = row["loads"][l["name"]]["grade"]
    checks = []
    for c in out:
        if "Needs theta_jb" in c.note or c.name == "Voltage drop and current" and not s["rail"]:
            continue
        if "No part power listed" in c.note:
            c = replace(c, note="No part that makes heat was recognised.")
        net = next((n for n in f.rails if c.name.startswith(n + " ")), None)
        mine = [v for (n, l), v in firm.items() if n == net and (c.name.endswith(" at " + l) or c.suite != "power")]
        if c.suite == "thermal":
            mine = [x["grade"] for x in f.regs.values() if x.get("watts", 0) > 0.01] + [l["grade"] for r in f.rails.values() for k, l in r["loads"].items() if k not in f.regs and k[:1] not in "JPX" and (r["volts"] or 0) * identity.used(l) > 0.05]
        elif c.verdict == PASS and net is None:              # ground: every current solved here returns through it
            mine = list(firm.values()) or [UNKNOWN]
        if c.verdict == FAIL and c.value is not None:
            c = replace(c, verdict=INCONCLUSIVE, note=c.note + " The limit is a common design goal, not a rating of your parts.")
        elif c.verdict == FAIL and (not mine or UNKNOWN in mine):
            c = replace(c, verdict=INCONCLUSIVE, note=c.note + " The supply path was worked out from names; check that it is right.")
        elif c.verdict == PASS and not all(g in (KNOWN, TYPICAL) for g in mine):
            c = replace(c, verdict=NOT_CHECKED, note=c.note + (" Not confirmed: the current of some parts is not known, so a placeholder was used." if UNKNOWN in mine else " Not confirmed: the current is an estimate."))
        if c.verdict == INCONCLUSIVE and c.value is not None and mine and TYPICAL in mine and not {UNKNOWN, ASSUMED} & set(mine):
            c = replace(c, note=c.note + " This counts the parts at the highest current they allow, all at once, so in use it should be lower.")
        checks.append(c)
    can, rows = pdn.capacity(f, checks, maps.get("res", {}))
    if not s["rail"]:
        checks.append(Check("power", "Voltage drop and current", NOT_CHECKED, note="No supply with both a recognised source and loads was found."))
    left = [Check("power", f"{n} voltage drop", NOT_CHECKED, note=f"{supplies.words(f.rails[n])} Not judged: {why}.") for n, why in s["left"].items()]
    return checks + can + left, maps, rows, said


def flow(f, maps, most=6000):
    """Current in every track, via and pour cell, for drawing. Tracks run from their first point to their second, vias from their first layer to their second."""
    b, tracks, vias, pours = f.b, [], [], []
    for net, r in maps.get("res", {}).items():
        back = net not in f.ground                           # the solver works with voltage drop, which grows along a supply; in ground the current returns
        for run in r["runs"]:
            for p, q, la, lb, amps in run["moves"]:
                if back:
                    p, q, la, lb = q, p, lb, la
                if run["kind"] == "via":
                    vias.append([round(p[0], 2), round(p[1], 2), round(amps, 5), int(la), int(lb), net])
                else:
                    area = run["width"] * (b.thickness.get(run["layer"]) or 0.035)
                    tracks.append([*(round(v, 2) for v in (*p, *q)), run["width"], b.copper.index(run["layer"]), round(amps, 5), round(amps / area, 2), net])
        for layer, cells in r.get("flow", {}).items():
            for x, y, jx, jy in cells:
                if math.hypot(jx, jy) > 0.02:
                    pours.append([x, y, b.copper.index(layer), round(-jx if back else jx, 2), round(-jy if back else jy, 2), net])
    top = lambda rows, k, n: sorted(rows, key=lambda t: -k(t))[:n]
    return {"tracks": top(tracks, lambda t: t[7], most), "vias": top(vias, lambda v: v[2], 1500), "pours": top(pours, lambda p: math.hypot(p[3], p[4]), most),
            "nets": sorted({t[-1] for t in tracks + vias + pours}), "ends": ends(f), "sure": {n: all(l["grade"] in (KNOWN, TYPICAL) for l in r["loads"].values()) for n, r in f.rails.items()}}


def ends(f):
    """Where each supply starts and where its current is used, for the drawing."""
    at, out = {p.name: p.at for p in f.b.pads}, {}
    for n, r in f.rails.items():
        if r["source"] in at:
            out[n] = {"from": [r["source"], *(round(v, 2) for v in at[r["source"]])], "to": [[k, *(round(v, 2) for v in at[l["pads"][0]]), round(1000 * l["amps"], 2), l["grade"]] for k, l in r["loads"].items() if l["pads"] and l["pads"][0] in at]}
    return out


def heatmap(f, maps, setup_parts):
    """Temperature over the board and the parts that cause it."""
    if "plate" not in maps:
        return None
    p, t = maps["plate"]
    n = max(1, math.ceil(max(p.nx, p.ny) / 110))
    grid = lambda t: [[round(float(t[i, j]), 1) if p.mask[i, j] else None for i in range(0, p.nx, n)] for j in range(0, p.ny, n)]
    hot = []
    for x in setup_parts:
        if x["ref"] in maps["hot"]:
            why = f.regs[x["ref"]]["kind"] + " regulator" if x["ref"] in f.regs else next((l["why"] for r in f.rails.values() for k, l in r["loads"].items() if k == x["ref"]), "")
            hot.append({"ref": x["ref"], "what": f.name.get(x["ref"]) or f.b.parts.get(x["ref"], ""), "watts": round(x["watts"], 3), "c": round(maps["hot"][x["ref"]], 1), "why": why, "at": [round(v, 2) for v in f.b.info[x["ref"]]["at"]]})
    return {"x0": p.x0, "y0": p.y0, "h": p.h * n, "top": grid(maps["faces"]["top"]), "bottom": grid(maps["faces"]["bottom"]), "min": round(float(t[p.mask].min()), 1), "max": round(float(t[p.mask].max()), 1), "parts": sorted(hot, key=lambda h: -h["c"])[:25]}


def _high(f, half):
    return highspeed.review(f, half=half)


def _rf(f):
    return radio.review(f)


def _guard(suite, title, fn, *a):
    """One analyzer that breaks must not hide the others, nor count as a pass."""
    try:
        return fn(*a)
    except ERRORS as e:
        return ([Check(suite, title, INCONCLUSIVE, note=f"This analysis could not run: {type(e).__name__}: {e}")],)


def _again(future, fn, *a):
    """The result of a worker process, or the same work done here if it died for lack of memory."""
    try:
        return future.result()
    except (BrokenProcessPool, MemoryError):
        return fn(*a)


def _power_and_layers(f, ambient):
    """The power, heat, layer and power-delivery checks of a board, and what the page draws from them."""
    try:
        checks, maps, rows, said = power(f, ambient)
    except ERRORS as e:
        checks, maps, rows, said = [Check("power", "Power and heat", INCONCLUSIVE, note=f"This analysis could not run: {e}")], {}, [], []
    stack, data = (*_guard("layers", "Layers", layers.review, f), {})[:2]
    delivery, plots = (*_guard("pdn", "Power delivery", pdn.review, f), [])[:2]
    return checks, stack, delivery, maps, rows, said, data, plots


def power_only(board, bom=None, ambient=25.0):
    """The power, heat, power-delivery and layer checks of run(), without the rest."""
    checks, stack, delivery, *_ = _power_and_layers(Facts(board, bom), ambient)
    return checks + stack + delivery


def run(board, bom=None, maker="JLCPCB", ambient=25.0, imported=(), step=lambda t: None, labels=None):
    """{checks, facts, sections}. Nothing is checked until every part is known: from the board, a parts list or typing."""
    step("Working out supplies, chips, clocks and radios")
    f = Facts(board, bom, labels)
    if need := identity.needed(f):
        return stopped(f, need, maker, imported)
    cli = find_cli()
    out, data = list(imported), {}
    jobs = {"KiCad's rules": ("rules", lambda: gate.without_project(board, verify_rules(board, cli))),
            f"{maker} limits": ("jlcpcb", lambda: gate.maker(board, cli, maker) if cli else [Check("jlcpcb", f"{maker} limits", INCONCLUSIVE, note="KiCad was not found.")]),
            "Connections": ("ir", lambda: [c for c in ir.check(ir.build(board.path)) if c.verdict != PASS]), "Parts": ("bom", lambda: parts.check(board.path, None))}
    small = len(board.text) < 3e7                      # a very large board takes about 1 GB in every process
    with ThreadPoolExecutor(3 if small else 1) as ex, ProcessPoolExecutor(fitting(3, 0.5) if small else 1) as px:
        step("Simulating links, antennas, power and heat")
        fast, wave = [px.submit(_high, f, h) for h in (0, 1)], px.submit(_rf, f)
        rest = {k: (s, ex.submit(fn)) for k, (s, fn) in jobs.items()}
        power_checks, layer_checks, delivery, maps, rows, said, data["layers"], plots = _power_and_layers(f, ambient)
        out += power_checks
        out += _guard("circuit", "Circuit", identity.circuit, f)
        data["parts"] = identity.table(f)
        out += layer_checks + delivery
        data["power"] = {"rails": rows, "pdn": plots}
        data["flow"] = flow(f, maps)
        data["heat"] = heatmap(f, maps, f.setup(ambient)["part"])
        step("Finishing the radio analysis")
        c, d = (*_guard("rf", "RF analysis", _again, wave, _rf, f), {})[:2]
        out, data["rf"] = out + c, {**d, "lines": [strip(x) for x in d.get("lines", [])]}
        step("Finishing the high-speed simulation")
        d, left = [], 0
        for k, h in enumerate(fast):
            c, more, left = (*_guard("highspeed", "High-speed analysis", _again, h, _high, f, k), [], 0)[:3]
            out, d = out + c, d + more
        d.sort(key=lambda x: (-(x["need"] or 0), -x["mm"]))
        seen, twice = set(), []
        for x in d:                                        # nets on both sides of a series capacitor or resistor are one link
            k = (x["kind"], frozenset((x.get("from"), x.get("to"))))
            if None not in k[1] and k in seen:
                twice.append(x)
            seen.add(k)
        gone = {id(c) for x in twice for c in x.get("checks", [])}
        out, d = [c for c in out if id(c) not in gone], [x for x in d if not any(x is y for y in twice)]
        if left:
            out.append(Check("highspeed", f"{left} more links", NOT_CHECKED, note="Only the 40 fastest and longest links are simulated."))
        data["highspeed"] = [strip(x) for x in d]
        for k, (s, w) in rest.items():
            step(f"Finishing: {k}")
            out += _guard(s, k, w.result) if w.exception() is None or isinstance(w.exception(), ERRORS) else [Check(s, k, INCONCLUSIVE, note=f"This check could not run: {w.exception()}")]
    out += [c for c in gate.escalate(board, [], None) if "Highest voltage" not in c.name]
    out.append(Check("person", "Final visual and mechanical check", NOT_CHECKED, note="An engineer signs off the files, the fit and the order."))
    seen, tidy = set(), []
    for c in out:                                       # _guard returns a 1-tuple holding the list when it fails
        for q in c if isinstance(c, list) else [c]:
            if (k := (q.suite, q.name, q.where)) not in seen:
                seen.add(k)
                tidy.append(q)
    tidy = gather(tidy)
    return {"checks": tidy, "maps": maps, "facts": describe(f, said, ambient), "data": data, "maker": maker, "blocked": False}


def stopped(f, need, maker, imported=()):
    """The result when a part is not known: what is missing, and no check at all."""
    n, say = len(need), [f"{x['ref']} ({x['wants']})" for x in need]
    odd = [f"{x['ref']}: {x['why']}" for x in need if "parts list says" in x["why"]]
    c = Check("parts", f"{n} part{'s are' if n > 1 else ' is'} not known, so nothing was checked", INCONCLUSIVE, where=", ".join(say[:20]) + (f" and {n - 20} more" if n > 20 else ""), xy=tuple(f.b.info[need[0]["ref"]]["at"]),
              note="Every result depends on what the parts are. " + " ".join(odd[:4]), fix="Add a parts list, or type what is missing.")
    data = {"parts": identity.table(f), "layers": {}, "power": {"rails": [], "pdn": []}, "flow": {k: [] for k in ("tracks", "vias", "pours", "nets")} | {"ends": {}, "sure": {}}, "heat": None, "rf": {}, "highspeed": []}
    return {"checks": [*imported, c], "maps": {}, "facts": [], "data": data, "maker": maker, "blocked": True}


def strip(x):
    """Plot data for the page: without the findings, but with the worst verdict among them."""
    v = {c.verdict for c in x.get("checks", [])}
    return {**{k: v for k, v in x.items() if k != "checks"}, "verdict": next((k for k in (FAIL, INCONCLUSIVE, PASS) if k in v), NOT_CHECKED)}


def gather(checks, most=4):
    """Joins long runs of the same finding, which would bury everything else."""
    kinds = {}
    for c in checks:
        if c.suite in ("ir", "rules", "schematic", "bom") and c.verdict != PASS:
            kinds.setdefault((c.name, c.verdict), []).append(c)
    out = [c for c in checks if len(kinds.get((c.name, c.verdict), [])) < most]
    for (name, v), cs in kinds.items():
        if len(cs) >= most:
            out.append(replace(cs[0], name=f"{name}: {len(cs)} places", where="; ".join(dict.fromkeys(c.where for c in cs[:5] if c.where)) + (f"; and {len(cs) - 5} more" if len(cs) > 5 else ""), note="First: " + cs[0].note if cs[0].note else ""))
    return out


def describe(f, said, ambient):
    """What the app worked out, with the reason for each, so that a person can see and question it."""
    rows = [{"what": a, "value": b, "why": c, "grade": g} for a, b, c, g in said]
    rows.append({"what": "Air around the board", "value": f"{ambient:g} °C", "why": "default", "grade": ASSUMED})
    for n, r in f.rails.items():
        rows.append({"what": n, "value": f"{r['volts']:g} V" if r["volts"] else "voltage unknown", "grade": r["grade"],
                     "why": f"Voltage: {r['why']}. {supplies.words(r)} " + (f"It starts at {r['source']}, {r['source_why']}" if r["source"] else "No source was recognised")})
        for k, l in r["loads"].items():
            rows.append({"what": f"{k} on {n}", "value": f"{1000 * l['amps']:.3g} mA", "why": l["why"], "grade": l["grade"]})
    for k, x in f.regs.items():
        rows.append({"what": k, "value": f"{x['kind']} regulator, {x['in'] or 'input unknown'} to {x['out']}", "why": f"its part number and pins; heat {x.get('watts', 0):.2f} W", "grade": x.get("grade", ASSUMED)})
    for k, hz in f.clocks.items():
        rows.append({"what": k, "value": radio.ghz(hz) + " clock", "why": "its value", "grade": "known"})
    for k, x in f.radios.items():
        rows.append({"what": k, "value": f"radio at {radio.ghz(x['hz'])}", "why": f"{f.name[k]} family", "grade": "typical"})
    return rows


def cli(argv=None):
    ap = argparse.ArgumentParser(prog="analyse", description="Runs every analyzer: high speed, radio, power, current, heat, manufacturing and parts. It stops and lists what is missing if a part is not known.")
    ap.add_argument("board", type=Path)
    ap.add_argument("--bom", type=Path, help="parts list (.csv, .tsv or .xlsx) with real part numbers")
    ap.add_argument("--maker", default="JLCPCB", help="JLCPCB, PCBWay, OSH Park, Eurocircuits or a name you saved")
    ap.add_argument("--ambient", type=float, default=25.0, help="air temperature, default 25")
    ap.add_argument("--report", type=Path, help="write a web page")
    ap.add_argument("--json", type=Path, help="write everything, including the curves")
    a = ap.parse_args(argv)
    board = read_board(a.board)
    r = run(board, read_bom(a.bom.name, a.bom.read_bytes()) if a.bom else None, a.maker, a.ambient)
    if a.report:
        write_html(a.report, board, r["checks"], r["maps"], None)
    code = finish(r["checks"], f"{a.board.name}, full analysis")
    if a.json:
        a.json.write_text(json.dumps({"facts": r["facts"], "data": r["data"]}), encoding="utf-8")
    return code
