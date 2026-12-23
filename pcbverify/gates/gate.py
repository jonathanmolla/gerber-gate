"""Last check before ordering: KiCad's rules, JLCPCB's limits, exported files and a list for a person.

  gate board.kicad_pcb --out release/ --max-volts 12 [--limits power.toml] [--flag "mains input on J1"]

It runs on a private copy. Files are exported only when nothing failed. It never approves a release:
exit code 0 means no finding, 2 means a person must look first, 1 means it failed.
"""
import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from .. import makers
from ..checks import load_setup, verify_physics
from ..kicad import read_board
from ..kicad_cli import copy_project, drc, find_cli, problems, verify_rules
from ..sexpr import parse
from .common import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check, Refused, finish, lock_limits, main

FLAGS = [
    ("Mains or high voltage", r"(^|[/_\-+])(mains|ac_?l|ac_?n|line|neutral|live|\d*(110|120|230|240|400)v(ac)?|hv\w*)($|[_\-+])", "Creepage and clearance distances and insulation need a qualified person."),
    ("Multi-gigahertz links", r"(pcie|usb3|ss[tr]x|superspeed|sata|hdmi|tmds|sgmii|mipi|(^|[/_])[cd]si\d*[_\-]|displayport|(^|[/_])e?dp\d*[_\-]|xaui|serdes|gtx|(^|[/_])l?p?ddr\d?)", "Eye diagrams and connector transitions are not simulated here."),
    ("Radio or antenna", r"(^|[/_\-])(ant|antenna|rf|rf_?in|rf_?out|lna|gnss|gps)\d*($|[_\-])", "Matching and radiation need a field simulation and a measurement."),
    ("Lithium battery", r"(^|[/_\-+])(v?bat\w*|li-?ion|lipo|b[+-])($|[_\-+])", "A person must check charge voltage and current, cell protection and temperature cut-off."),
]
CHARGERS = r"(\w+[ _-])?(MCP73[128]\w+|TP40\d\d\w*|BQ2[145]\d{3}\w*|LTC40\d\d\w*|IP53\d\d\w*|18650|21700|LiPo|Li-Ion)\b"


CANARY = "00000000-0000-4000-8000-00000000cafe"


def plant(board, pcb):
    """Adds one track that is far too thin, well off the board. If KiCad does not report it, it ignored the rules."""
    x = max([p[0] for loop in board.outline for p in loop] + [t.a[0] for t in board.tracks] + [p.at[0] for p in board.pads] + [0]) + 60
    text = pcb.read_text(encoding="utf-8")
    i = text.rstrip().rindex(")")
    pcb.write_text(text[:i] + f'(segment (start {x:.3f} 0) (end {x + 5:.3f} 0) (width 0.01) (layer "F.Cu") (net {_no_net(board)}) (uuid "{CANARY}"))\n)\n', encoding="utf-8")


def _no_net(board):
    return '""' if int(board.version) >= 20250900 else "0"


def maker(board, cli, name="JLCPCB"):
    """A manufacturer's limits as KiCad rules. They run alone, because a custom rule replaces the project's own limit."""
    outer = [board.thickness.get(c, 0.035) for c in (board.copper[0], board.copper[-1])]
    heavy, layers, out = max(outer) > 0.05, len(board.copper), []
    lim, source = makers.limits(name, layers, heavy)
    rows = parse(board.text).get("layers")[1:]
    names = [r[3] if len(r) > 3 else r[1] for r in rows if r[1] in ("F.SilkS", "B.SilkS")]       # designers may rename layers
    with tempfile.TemporaryDirectory(prefix="pcbverify-") as d:
        pcb = copy_project(board.path, d)
        pcb.with_suffix(".kicad_dru").write_text(makers.rules(name, lim, names), encoding="utf-8")
        plant(board, pcb)
        pro = pcb.with_suffix(".kicad_pro")
        p = json.loads(pro.read_text(encoding="utf-8")) if pro.exists() else {}
        ds = p.setdefault("board", {}).setdefault("design_settings", {})
        kinds = ["annular_width", "clearance", "copper_edge_clearance", "drill_out_of_range", "hole_clearance", "hole_to_hole", "text_height",
                 "text_thickness", "track_width", "via_diameter", "hole_near_hole", "holes_co_located", "shorting_items", "tracks_crossing"]
        ds.setdefault("rule_severities", {}).update({k: "error" for k in kinds})
        ds["drc_exclusions"] = []
        pro.write_text(json.dumps(p), encoding="utf-8")
        rep = drc(cli, pcb, parity=False)
    group, moved, space = {}, from_altium(board), lim.get("space", 0)
    live = False
    for _, v in problems(rep):
        live |= name + " " in v.get("description", "")
        if any(i.get("uuid") == CANARY for i in v.get("items", [])):
            continue
        m = re.search(re.escape(name) + r" ([^']+)'", v.get("description", ""))
        gap = re.search(r"actual ([\d.]+) mm", v.get("description", ""))
        if not m and v["type"] == "clearance" and gap and float(gap[1]) >= space:
            continue                       # a pad's own, stricter clearance, not JLCPCB's limit
        if m or v["type"] in ("clearance", "shorting_items", "tracks_crossing"):      # never drop a finding that was not recognised
            sure = not moved or certain("; ".join(i.get("description", "") for i in v.get("items", [])[:2]))
            group.setdefault((m[1] if m else v["type"].replace("_", " "), sure), []).append(v)
    if not live:
        return [Check("jlcpcb", f"{name} limits", INCONCLUSIVE, note=f"KiCad did not apply the {name} rules to this board: a planted fault was not reported.")]
    for (what, sure), vs in group.items():
        i = vs[0].get("items", [{}])
        pos = i[0].get("pos", {})
        soft = what.startswith("legend")
        out.append(Check("jlcpcb", f"{name} {what}: {len(vs)} place{'s' * (len(vs) > 1)}", INCONCLUSIVE if soft or not sure else FAIL,
                         where=f"{i[0].get('description', '')} at ({pos.get('x', 0):.2f}, {pos.get('y', 0):.2f})", note=vs[0]["description"] + ("" if sure else " This involves a pour, a text or copper without a net, which the conversion can change. Confirm it in Altium.")))
    if not group:
        out.append(Check("jlcpcb", f"{name} track, spacing, hole, ring and legend limits", PASS, note=f"{layers} layers, {'2' if heavy else '1'} oz. {source}."))
    row = {l[1]: float(l.value("thickness", 0) or 0) for l in _stack(board)}
    t = sum(v for k, v in row.items() if "Paste" not in k and "Silk" not in k)
    thick, stock = lim.get("thick"), f"Board thickness {name} stocks"
    if row and thick and min(abs(t - x) for x in thick) > 0.1:
        out.append(Check("jlcpcb", stock, FAIL, value=t, unit="mm", note=f"Offered: {', '.join(map(str, thick))} mm."))
    if not row:
        out.append(Check("jlcpcb", stock, INCONCLUSIVE, note="The board has no stackup, so 1 oz outer copper was assumed. Set it in KiCad: Board Setup > Physical Stackup."))
    inner = [c for c in board.copper[1:-1] if lim.get("inner_um") and board.thickness.get(c, 0) > 0.02]
    if inner:
        out.append(Check("jlcpcb", "Inner copper weight", INCONCLUSIVE, where=", ".join(inner),
                         note="The board assumes more than 0.5 oz, which is this manufacturer's standard inner copper. Order 1 oz inner copper, or set 0.0152 mm and check voltage drop again."))
    if any(v.layers and set(v.layers) != {board.copper[0], board.copper[-1]} for v in board.vias):
        out.append(Check("jlcpcb", "Blind or buried vias", INCONCLUSIVE, note="These are not in the standard limits. Ask the manufacturer before ordering."))
    xs, ys = zip(*[p for loop in board.outline for p in loop]) if board.outline else ((0,), (0,))
    if min(max(xs) - min(xs), max(ys) - min(ys)) < lim.get("size", 0):
        out.append(Check("jlcpcb", "Smallest board size", FAIL, note=f"{name} needs at least {lim['size']:g} mm on each side, with a closed outline."))
    if lim.get("layers") and layers > lim["layers"]:
        out.append(Check("jlcpcb", "Number of layers", FAIL, value=layers, limit=lim["layers"], note=f"{name} makes up to {lim['layers']:g} layers."))
    gone = [v.lower() for k, v in makers.FIELDS.items() if k not in lim]
    if gone:
        out.append(Check("jlcpcb", f"Limits {name} does not state", NOT_CHECKED, note=", ".join(gone).capitalize() + "."))
    out.append(Check("jlcpcb", "Solder mask bridges, slots and V-cuts", NOT_CHECKED, note="Look at these in the manufacturer's viewer after upload."))
    return out


def from_altium(board):
    p = board.path.with_suffix(".kicad_dru")
    return p.exists() and 'rule "Altium ' in p.read_text(encoding="utf-8", errors="replace")


def certain(where):
    """False for a finding between two items when one is a pour, a text or copper without a net: a conversion can change those."""
    return "; " not in where or not re.search(r"\bZone\b|PCB text|<no net>", where)


def converted_board(checks):
    """On a converted board only the design's own rules can fail it. Courtyards, texts and pours may differ because of the conversion."""
    out = []
    for c in checks:
        if c.name == "Zone fills up to date":
            continue                                    # KiCad's own fill always differs from Altium's
        if c.verdict == FAIL and c.name.startswith("DRC"):
            if "rule 'Altium " not in c.note or not certain(c.where):
                c = replace(c, verdict=INCONCLUSIVE, note=c.note + " This may come from the conversion. Confirm it in Altium.")
            elif "exceptions left behind)" in c.note:
                c = replace(c, verdict=INCONCLUSIVE, note=c.note + " An exception to this rule could not be carried over and may allow it. Confirm it in Altium.")
        out.append(c)
    return out


def without_project(board, checks):
    """With no project file KiCad falls back on its own default limits, which say nothing about this design."""
    if from_altium(board):
        return converted_board(checks)
    if board.path.with_suffix(".kicad_pro").exists():
        return checks
    limits = r"(clearance|track width|drill out of range|annular width|hole|via diameter|text|solder mask bridge)"
    out = [c for c in checks if not (c.verdict == FAIL and c.name.startswith("DRC") and re.search(limits, c.name))]
    if len(out) < len(checks):
        out.append(Check("rules", "The design's own rules", INCONCLUSIVE, note="There is no .kicad_pro file, so KiCad's default limits were used and their findings left out. "
                         "Set the design's rules in KiCad. The manufacturer's limits were still checked."))
    return out


def _stack(board):
    s = parse(board.text).get("setup")
    s = s.get("stackup") if s is not None else None
    return s.all("layer") if s is not None else []


def escalate(board, extra, volts=None):
    nets = {x.net for x in [*board.tracks, *board.pads, *board.fills] if x.net}
    out = [Check("person", f"NEEDS A PERSON: {f}", INCONCLUSIVE, note="Named on the command line.") for f in extra]
    words = {p[2] for f in parse(board.text).all("footprint") for p in f.all("property") if len(p) > 2 and isinstance(p[2], str)}
    if volts is None:
        out.append(Check("person", "Highest voltage on the board not stated", INCONCLUSIVE, note="Net names cannot show it. Give --max-volts, including any peaks."))
    elif volts > 50:
        out.append(Check("person", f"NEEDS A PERSON: {volts:g} V on the board", INCONCLUSIVE, note="Above 50 V, spacing for shock and arcing depends on the standard that applies."))
    for name, pat, why in FLAGS:
        hit = sorted(n for n in nets if re.search(pat, n, re.I))
        if name.startswith("Lithium"):
            hit += sorted({w for w in words if re.match(CHARGERS, w, re.I)})
        if hit:
            out.append(Check("person", f"NEEDS A PERSON: {name}", INCONCLUSIVE, where=", ".join(hit[:6]), note=why))
    return out


def export(board, cli, dest):
    """Exports to a new folder and checks that every file is there."""
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        raise Refused(f"{dest.name} is not empty. Choose a new folder so old and new files cannot mix")
    (dest / "gerbers").mkdir(parents=True, exist_ok=True)
    name = board.path.stem
    with tempfile.TemporaryDirectory(prefix="pcbverify-") as d:
        jobs = {"gerbers": ["gerbers", "-o", f"{dest / 'gerbers'}/"], "drill": ["drill", "--excellon-separate-th", "--generate-map", "--map-format", "gerberx2", "-o", f"{dest / 'gerbers'}/"],
                "ipc2581": ["ipc2581", "-o", str(dest / f"{name}.ipc2581.xml")], "odb": ["odb", "-o", str(dest / f"{name}.odb.zip")],
                "positions": ["pos", "--format", "csv", "--units", "mm", "-o", str(dest / f"{name}-positions.csv")]}
        # one copy each: parallel exports would otherwise overwrite each other's project file
        copies = {a[0]: str(copy_project(board.path, Path(d, a[0]))) for a in jobs.values()}
        go = lambda a: subprocess.run([cli, "pcb", "export", *a, copies[a[0]]], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        with ThreadPoolExecutor(3) as ex:
            res = dict(zip(jobs, ex.map(go, jobs.values())))
    out = [Check("files", f"Export {k}", FAIL, note=(p.stderr or p.stdout)[-200:].strip()) for k, p in res.items() if p.returncode]
    have = [p for p in dest.rglob("*") if p.is_file() and p.stat().st_size]
    want = [c.replace(".", "_") for c in board.copper] + ["F_Mask", "B_Mask", "Edge_Cuts"]
    gone = [w for w in want if not any(w in p.name for p in have)] + [w for w in (".drl", ".ipc2581.xml", ".odb.zip") if not any(p.name.endswith(w) for p in have)]
    out.append(Check("files", "Manufacturing files", FAIL if gone else PASS, note=f"Missing: {', '.join(gone)}." if gone else f"{len(have)} files: Gerbers, drills, IPC-2581, ODB++ and part positions."))
    (dest / "manifest.json").write_text(json.dumps({"board": board.path.name, "board_sha256": board.sha256, "approved_by_a_person": False,
        "files": {p.relative_to(dest).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(have)}}, indent=1), encoding="utf-8")
    return out


def cli(argv=None):
    ap = argparse.ArgumentParser(prog="gate", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--limits", type=Path, help="pcbverify setup file with currents and limits")
    ap.add_argument("--accept-limits", metavar="REASON")
    ap.add_argument("--max-volts", type=float, help="highest voltage anywhere on the board")
    ap.add_argument("--maker", default="JLCPCB", help="whose limits to check: JLCPCB, PCBWay, OSH Park, Eurocircuits or one you saved")
    ap.add_argument("--flag", action="append", default=[], help="a risk a person must review")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    if a.out and a.out.exists() and (not a.out.is_dir() or any(a.out.iterdir())):
        raise Refused(f"{a.out.name} is not empty. Choose a new folder so old and new files cannot mix")
    board, tool = read_board(a.board), find_cli()
    if a.limits:
        lock_limits(a.limits, a.accept_limits)
    with ThreadPoolExecutor(2) as ex:
        rules = ex.submit(verify_rules, board, tool)
        made = ex.submit(maker, board, tool, a.maker) if tool else None
        out = escalate(board, a.flag, a.max_volts) + without_project(board, rules.result())
        out += made.result() if made else [Check("jlcpcb", "JLCPCB limits", INCONCLUSIVE, note="kicad-cli was not found.")]
    if a.limits:
        out += verify_physics(board, load_setup(a.limits, board))[0]
    else:
        out.append(Check("physics", "Voltage drop, current and temperature", NOT_CHECKED, note="No --limits file was given."))
    if any(c.verdict == FAIL for c in out):
        out.append(Check("files", "Manufacturing files", NOT_CHECKED, note="Not exported, because a check failed."))
    elif from_altium(board):
        out.append(Check("files", "Manufacturing files", NOT_CHECKED, note="Export them from Altium. A converted copy is for checking only."))
    elif a.out and tool:
        out += export(board, tool, a.out)
    out.append(Check("person", "Final visual and mechanical check", NOT_CHECKED, note="An engineer signs off the Gerbers, the fit and the order."))
    return finish(out, f"{a.board.name}, release gate", a.json)


if __name__ == "__main__":
    raise SystemExit(main(cli))
