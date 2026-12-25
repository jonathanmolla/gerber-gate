"""Runs KiCad's own ERC and DRC, always on a private copy of the project."""
import json
import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check
from .kicad import read_board

_KEEP = {".kicad_pro", ".kicad_pcb", ".kicad_sch", ".kicad_dru", ".kicad_mod", ".kicad_sym", ".kicad_wks"}
_TABLES = {"fp-lib-table", "sym-lib-table"}


def find_cli():
    if p := os.environ.get("KICAD_CLI") or shutil.which("kicad-cli"):
        return p
    roots = [Path(os.environ.get(v, "")) / d for v, d in
             (("LOCALAPPDATA", "Programs/KiCad"), ("PROGRAMFILES", "KiCad")) if os.environ.get(v)]
    found = [p for r in roots for p in r.glob("*/bin/kicad-cli.exe")] + \
        [p for p in [Path("/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli")] if p.exists()]
    ver = lambda p: [int(x) if x.isdigit() else 0 for x in p.parts[-3].split(".")]
    return str(max(found, key=ver)) if found else None


def copy_project(pcb, dest):
    """Copies only KiCad's design files, never backups or other boards."""
    pcb, n = Path(pcb), 0
    for root, dirs, files in os.walk(pcb.parent):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not d.endswith("-backups")]
        for f in files:
            src = Path(root, f)
            if src.suffix not in _KEEP and f not in _TABLES or (src.suffix == ".kicad_pcb" and src != pcb):
                continue
            to = Path(dest, src.relative_to(pcb.parent))
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, to)
            n += 1
            if n > 5000:
                raise RuntimeError("the project folder holds too many files to copy; move the board to its own folder")
    return Path(dest, pcb.name)


def run(cli, args, report):
    p = subprocess.run([cli, *args, "-o", str(report)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600,
                       creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))     # KiCad uses every core; the simulations beside it take longest, so they go first
    if not report.exists():
        raise RuntimeError((p.stderr or p.stdout).strip()[-300:] or f"kicad-cli stopped with code {p.returncode}")
    return json.loads(report.read_text(encoding="utf-8"))


def drc(cli, pcb, parity=True, refill=False):
    args = ["pcb", "drc", "--format", "json", "--severity-all", "--units", "mm"]
    args += ["--schematic-parity"] * parity + ["--refill-zones", "--save-board"] * refill
    return run(cli, args + [str(pcb)], pcb.with_suffix(".refill.json" if refill else ".drc.json"))


def problems(report):
    """Every finding as (group, item). Groups: violations, unconnected_items, schematic_parity, sheets."""
    out = [(g, v) for g in ("violations", "unconnected_items", "schematic_parity") for v in report.get(g, [])]
    out += [("violations", v) for s in report.get("sheets", []) for v in s.get("violations", [])]
    # imported boards mark "no net" in two ways, which KiCad then reports as a short between them
    return [(g, v) for g, v in out if not re.search(r"\(nets (<no net>)? ?and (<no net>)?\)", v.get("description", ""))]


def signature(report):
    return {(v["type"], tuple(sorted(i.get("uuid", "") for i in v.get("items", [])))) for _, v in problems(report)
            if v.get("severity") == "error"}


def _checks(kind, suite, report):
    out, excluded, warnings, seen = [], [], [], {}
    for group, v in sorted(problems(report), key=lambda x: "rule 'Altium" not in x[1].get("description", "")):       # the design's own rules first; only three of a kind are shown
        items = v.get("items", [])
        pos = items[0].get("pos") if items else None
        where = "; ".join(i.get("description", "") for i in items[:2])
        if v.get("excluded"):
            excluded.append(v)
        elif v.get("severity") == "error":
            seen[v["type"]] = seen.get(v["type"], 0) + 1
            if seen[v["type"]] > 3:
                continue
            out.append(Check(suite, f"{kind}: {v['type'].replace('_', ' ')}", FAIL, where=where,
                             note=v.get("description", ""), xy=(pos["x"], pos["y"]) if pos and kind == "DRC" else None))
        else:
            warnings.append(v)
    for t, n in seen.items():
        if n > 3:
            out.append(Check(suite, f"{kind}: {n - 3} more {t.replace('_', ' ')}", FAIL,
                             note="Open the board in KiCad and run the check there to see all of them."))
    if not out:
        out.append(Check(suite, f"KiCad {kind}", PASS, note="No errors."))
    if excluded:
        out.append(Check(suite, f"{kind} exclusions", INCONCLUSIVE,
                         note=f"{len(excluded)} errors are hidden by exclusions in the project: "
                              + ", ".join(sorted({v['type'] for v in excluded})) + ". Review each one."))
    if warnings:
        count = {}
        for v in warnings:
            count[v["type"]] = count.get(v["type"], 0) + 1
        out.append(Check(suite, f"{kind} warnings", NOT_CHECKED,
                         note="For review: " + ", ".join(f"{n} {t}" for t, n in sorted(count.items(), key=lambda x: -x[1])) + "."))
    ign = report.get("ignored_checks", [])
    if ign:
        names = [i.get("description", i.get("key", "")) if isinstance(i, dict) else str(i) for i in ign]
        out.append(Check(suite, f"{kind} rules switched off", NOT_CHECKED, note="; ".join(names) + "."))
    return out


def _areas(board):
    out = {}
    for f in board.fills:
        a = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(f.pts, f.pts[1:] + f.pts[:1])) / 2
        out[f.net, f.layer] = out.get((f.net, f.layer), 0) + abs(a)
    return out


def verify_rules(board, cli):
    if not cli:
        return [Check("rules", "KiCad ERC and DRC", NOT_CHECKED,
                      note="kicad-cli was not found. Install KiCad 8 or later, or set KICAD_CLI.")]
    sch = board.path.with_suffix(".kicad_sch")
    with tempfile.TemporaryDirectory(prefix="pcbverify-") as d:
        one, two = (copy_project(board.path, Path(d, x)) for x in ("saved", "refilled"))
        with ThreadPoolExecutor(3) as ex:
            jobs = {"DRC": ex.submit(drc, cli, one, sch.exists()), "fill": ex.submit(drc, cli, two, False, True)}
            if sch.exists():
                s = one.with_suffix(".kicad_sch")
                jobs["ERC"] = ex.submit(run, cli, ["sch", "erc", "--format", "json", "--severity-all", str(s)],
                                        one.with_suffix(".erc.json"))
        out = []
        for kind, suite in (("ERC", "schematic"), ("DRC", "rules")):
            if kind not in jobs:
                out.append(Check(suite, "KiCad ERC", NOT_CHECKED, note="No schematic beside the board."))
                continue
            try:
                out += _checks(kind, suite, jobs[kind].result())
            except Exception as e:
                out.append(Check(suite, f"KiCad {kind}", INCONCLUSIVE, note=f"Could not run: {e}"))
        try:
            jobs["fill"].result()
            was, now = _areas(board), _areas(read_board(two))
            stale = [f"{n} on {l}" for n, l in sorted(set(was) | set(now))
                     if abs(was.get((n, l), 0) - now.get((n, l), 0)) > 0.02 * max(was.get((n, l), 0), now.get((n, l), 0))]
            if stale:
                out.append(Check("rules", "Zone fills up to date", INCONCLUSIVE,
                                 note=f"Refilling changes {', '.join(stale[:5])}. Press B in KiCad, save, and check again."))
            elif was:
                out.append(Check("rules", "Zone fills up to date", PASS, note="Refilling changes no zone by more than 2%."))
        except Exception as e:
            out.append(Check("rules", "Zone fills up to date", INCONCLUSIVE, note=f"Could not refill: {e}"))
    return out
