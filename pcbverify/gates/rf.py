"""Plans and checks 3-D field simulations. It does not run openEMS itself.

  rf plan structure.toml -o plan.json     mesh, boundaries and ports that meet the rules below
  rf check plan.json                      judges any plan, including one edited by hand
  rf touchstone result.s2p --fmin 1e9 --fmax 6e9 [--reference finer.s2p]

structure.toml: f_min, f_max (Hz); er, tand; h, w, t (mm); gap (mm, coplanar only); length (mm); ports; z0 (ohm)
"""
import argparse
import json
import math
import re
from pathlib import Path

import numpy as np

from .common import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check, Refused, finish, main, read_toml

RULES = {"cells_per_wavelength": 20, "cells_in_substrate": 4, "cells_across_trace": 4, "growth": 1.5, "pml_cells": 8,
         "air_wavelengths": 0.125, "max_cells": 30e6}


def wave(f, er):
    return 299_792_458e3 / f / math.sqrt(er)


def fill(a, b, da, db, big):
    """Cell edges from a to b, near da wide at one end and db at the other, growing by at most 30% a cell."""
    size = lambda n, g: [min(da * g ** i, db * g ** (n - 1 - i), big) for i in range(n)]
    n = 1
    while sum(size(n, 1.3)) < (b - a) * (1 - 1e-6):
        n += 1
    lo, hi = 1.0, 1.3
    for _ in range(40):
        g = (lo + hi) / 2
        lo, hi = (g, hi) if sum(size(n, g)) < b - a else (lo, g)
    cells = np.array(size(n, hi)) * (b - a) / sum(size(n, hi))
    return [a] + [float(v) for v in a + np.cumsum(cells)[:-1]] + [b]


def plan(s):
    need = {"f_min", "f_max", "er", "tand", "h", "w", "t", "length", "ports", "z0"}
    if need - set(s):
        raise Refused(f"structure needs {', '.join(sorted(need - set(s)))}")
    if not 0 < s["f_min"] < s["f_max"]:
        raise Refused("f_min must be above zero and below f_max")
    big_air, big = wave(s["f_max"], 1) / RULES["cells_per_wavelength"], wave(s["f_max"], s["er"]) / RULES["cells_per_wavelength"]
    pad = max(RULES["air_wavelengths"] * wave(s["f_min"], 1), 6 * s["h"])
    pad = min(pad, 5 * wave(s["f_max"], 1) + 10 * s["h"]) if s["f_max"] / s["f_min"] > 20 else pad
    w, h, g = s["w"], s["h"], s.get("gap")
    edge = min(w / 5, h / 3, (g or w) / 3)
    third = lambda x, out: [x - out * edge / 3, x + out * 2 * edge / 3]      # edge sits 1/3 into metal
    y = sorted(set(third(w / 2, 1) + third(-w / 2, -1) + (third(w / 2 + g, -1) + third(-w / 2 - g, 1) if g else [])))
    lines = []
    for a, b in zip(y, y[1:]):
        lines += fill(a, b, edge, edge, big)[:-1]
    ymax = y[-1] + pad
    right = fill(y[-1], ymax, edge, big_air, big)
    ys = [-v for v in right[::-1]][:-1] + lines + right
    n = RULES["cells_in_substrate"]
    zs = [h * k / n for k in range(n)] + fill(h, h + pad, h / n, big_air, big_air)
    xs = list(np.linspace(0, s["length"], max(8, math.ceil(s["length"] / big)) + 1))
    return {"structure": s, "units": "mm", "mesh": {"x": [round(float(v), 6) for v in xs], "y": [round(v, 6) for v in ys], "z": [round(v, 6) for v in zs]},
            "boundary": {"x-": "PML_8", "x+": "PML_8", "y-": "PML_8", "y+": "PML_8", "z-": "PEC", "z+": "PML_8"},
            "ports": [{"number": k + 1, "type": "MSL" if not g else "CPW", "z0": s["z0"], "x": 0.0 if k == 0 else s["length"], "from_z": 0.0, "to_z": h,
                       "direction": "x" if k == 0 else "-x", "measure_shift": s["length"] / 3} for k in range(s["ports"])],
            "excitation": {"f0": (s["f_min"] + s["f_max"]) / 2, "fc": (s["f_max"] - s["f_min"]) / 2, "end_criteria_db": -50}}


def check_plan(p):
    s, m, out = p["structure"], p["mesh"], []

    def rule(name, ok, value, limit, note="", unit=""):
        out.append(Check("rf", name, PASS if ok else FAIL, value=value, limit=limit, unit=unit, note=note))
    d = {k: np.diff(np.array(m[k], float)) for k in "xyz"}
    if any((v <= 0).any() for v in d.values()):
        return [Check("rf", "Mesh lines in order", FAIL, note="Mesh lines must increase and not repeat.")]
    lam = wave(s["f_max"], s["er"])
    air = wave(s["f_max"], 1)
    z = np.array(m["z"], float)
    low = np.array(m["z"][:-1]) < s["h"] - 1e-9
    big = max(d["x"].max(), d["z"][low].max() if low.any() else 0)
    rule("Cells per wavelength in the board", lam / big >= 15, lam / big, 15, "At the highest frequency. More is better.")
    rule("Cells per wavelength in air", air / max(d["y"].max(), d["z"].max()) >= 15, air / max(d["y"].max(), d["z"].max()), 15)
    rule("Cells through the substrate", low.sum() >= RULES["cells_in_substrate"], int(low.sum()), RULES["cells_in_substrate"])
    ym = np.array(m["y"], float)
    across = int(((ym > -s["w"] / 2) & (ym < s["w"] / 2)).sum())
    rule("Mesh lines across the trace", across >= RULES["cells_across_trace"], across, RULES["cells_across_trace"])
    rule("Mesh line on the top of the substrate", np.abs(z - s["h"]).min() < 1e-6, float(np.abs(z - s["h"]).min()), 0, unit="mm")
    g = max(float(np.maximum(v[1:] / v[:-1], v[:-1] / v[1:]).max()) for v in d.values() if len(v) > 1)
    rule("Largest jump in cell size", g <= RULES["growth"], g, RULES["growth"], "Neighbouring cells should be similar.")
    need = min(RULES["air_wavelengths"] * wave(s["f_min"], 1), 5 * air)
    room = min(ym[-1] - s["w"] / 2, -s["w"] / 2 - ym[0], z[-1] - s["h"])
    rule("Air around the structure", room >= need * 0.999, room, need, unit="mm")
    for side, b in p["boundary"].items():
        k = re.fullmatch(r"PML_(\d+)", b)
        if k:
            rule(f"Absorbing boundary {side}", int(k[1]) >= RULES["pml_cells"], int(k[1]), RULES["pml_cells"], "PML cells")
        elif not (side == "z-" and b == "PEC"):
            out.append(Check("rf", f"Boundary {side} is {b}", FAIL if b in ("PEC", "PMC") else INCONCLUSIVE, note="It reflects. Use PML_8 unless it is a real wall or symmetry plane."))
    nums = [q["number"] for q in p["ports"]]
    rule("Ports numbered 1, 2, ...", nums == list(range(1, len(nums) + 1)) and bool(nums), len(nums), None)
    for q in p["ports"]:
        ok = abs(q["from_z"]) < 1e-6 and abs(q["to_z"] - s["h"]) < 1e-6
        rule(f"Port {q['number']} spans ground to trace", ok, q["to_z"] - q["from_z"], None, unit="mm")
        rule(f"Port {q['number']} impedance matches the design", abs(q["z0"] - s["z0"]) < 1e-6, q["z0"], None, unit="ohm")
        rule(f"Port {q['number']} measuring plane away from the feed", q["measure_shift"] >= 3 * s["h"], q["measure_shift"], 3 * s["h"], "Use a longer line if this fails.", "mm")
    n = float(np.prod([len(m[k]) for k in "xyz"]))
    dt = 1 / (299_792_458e3 * math.sqrt(sum(1 / v.min() ** 2 for v in d.values())))
    out.append(Check("rf", "Size of the run", PASS if n < RULES["max_cells"] else INCONCLUSIVE, value=n / 1e6, unit="million cells", note=f"Time step {dt * 1e15:.1f} fs."))
    out.append(Check("rf", "Field simulation", NOT_CHECKED, note="This only checks the plan. Run it in openEMS, then check the Touchstone file at two mesh sizes."))
    return out


def touchstone(path):
    """Returns (hz, s[n, ports, ports], z0). Version 1 S-parameter files."""
    k = re.fullmatch(r"\.s(\d+)p", Path(path).suffix.lower())
    if not k:
        raise Refused("the name must end in .s1p, .s2p, ...")
    n, unit, fmt, z0, nums = int(k[1]), 1e9, "MA", 50.0, []
    for l in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        l = l.split("!")[0].strip()
        if l.startswith("["):
            raise Refused("Touchstone 2 files are not supported; export version 1")
        if l.startswith("#"):
            w = l[1:].upper().split()
            unit = next(({"HZ": 1, "KHZ": 1e3, "MHZ": 1e6, "GHZ": 1e9}[x] for x in w if x in ("HZ", "KHZ", "MHZ", "GHZ")), unit)
            fmt = next((x for x in w if x in ("MA", "DB", "RI")), fmt)
            if any(x in w for x in "YZGH"):
                raise Refused("the file does not hold S-parameters")
            z0 = float(w[w.index("R") + 1]) if "R" in w else z0
        elif l:
            nums += map(float, l.split())
    per = 1 + 2 * n * n
    if not nums or len(nums) % per:
        raise Refused("the number of values does not fit the number of ports")
    a = np.array(nums).reshape(-1, per)
    x, y = a[:, 1::2], a[:, 2::2]
    s = x + 1j * y if fmt == "RI" else (10 ** (x / 20) if fmt == "DB" else x) * np.exp(1j * np.radians(y))
    s = s.reshape(-1, n, n)
    return a[:, 0] * unit, s.transpose(0, 2, 1) if n == 2 else s, z0


def check_touchstone(path, fmin, fmax, z0=None, ref=None, tol=0.02, passive=True):
    f, s, z = touchstone(path)
    out = []
    add = lambda name, ok, value=None, limit=None, note="", unit="": out.append(Check("rf", name, PASS if ok else FAIL, value=value, limit=limit, unit=unit, note=note))
    add("Frequencies increase", bool((np.diff(f) > 0).all()) if len(f) > 1 else False)
    add("Covers the band", f[0] <= fmin * 1.0001 and f[-1] >= fmax * 0.9999, note=f"File {f[0] / 1e9:g} to {f[-1] / 1e9:g} GHz, needed {fmin / 1e9:g} to {fmax / 1e9:g} GHz.")
    if not np.isfinite(s).all():
        return out + [Check("rf", "Values are finite", FAIL)]
    band = (f >= fmin) & (f <= fmax)
    if band.sum() > 1:
        step = np.abs(np.diff(np.unwrap(np.angle(s[band]), axis=0), axis=0))
        strong = np.minimum(np.abs(s[band][1:]), np.abs(s[band][:-1])) > 0.1
        st = float(np.degrees((step * strong).max()))
        add("Largest phase step between points", st <= 60, st, 60, "More frequency points are needed if this fails.", "deg")
    if passive:
        g = float(np.linalg.svd(s, compute_uv=False).max())
        add("Passive: never gives out more than it takes in", g <= 1.005, g, 1.005, "Above 1 means a port, mesh or run-time error.")
        r = float(np.abs(s - s.transpose(0, 2, 1)).max())
        if s.shape[1] > 1:
            add("Reciprocal: same in both directions", r <= 0.02, r, 0.02)
    if z0:
        add("Reference impedance", abs(z - z0) < 1e-6, z, None, f"Expected {z0:g}.", "ohm")
    if ref:
        f2, s2, z2 = touchstone(ref)
        if s2.shape[1:] != s.shape[1:] or z2 != z:
            raise Refused("the two files have different ports or reference impedance")
        m = band & (f >= f2[0]) & (f <= f2[-1])
        it = np.array([[np.interp(f[m], f2, s2[:, i, j].real) + 1j * np.interp(f[m], f2, s2[:, i, j].imag) for j in range(s.shape[2])] for i in range(s.shape[1])]).transpose(2, 0, 1)
        d = float(np.abs(s[m] - it).max()) if m.any() else math.inf
        add("Change between the two meshes", d <= tol, d, tol, "Refine again until this passes.")
    else:
        out.append(Check("rf", "Mesh convergence", NOT_CHECKED, note="Give a second result from a finer mesh with --reference."))
    return out


def cli(argv=None):
    ap = argparse.ArgumentParser(prog="rf", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan"); p.add_argument("structure"); p.add_argument("-o", required=True)
    p = sub.add_parser("check"); p.add_argument("plan"); p.add_argument("--json")
    p = sub.add_parser("touchstone"); p.add_argument("file"); p.add_argument("--fmin", type=float, required=True); p.add_argument("--fmax", type=float, required=True)
    p.add_argument("--z0", type=float); p.add_argument("--reference"); p.add_argument("--active", action="store_true", help="the part has gain"); p.add_argument("--json")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        r = plan(read_toml(a.structure))
        Path(a.o).write_text(json.dumps(r, indent=1), encoding="utf-8")
        return finish(check_plan(r), "Simulation plan")
    if a.cmd == "check":
        return finish(check_plan(json.loads(Path(a.plan).read_text(encoding="utf-8"))), "Simulation plan", a.json)
    return finish(check_touchstone(a.file, a.fmin, a.fmax, a.z0, a.reference, passive=not a.active), Path(a.file).name, a.json)


if __name__ == "__main__":
    raise SystemExit(main(cli))
