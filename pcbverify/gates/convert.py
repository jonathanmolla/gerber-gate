"""Converts a board from another design program so that it can be checked. The original is only read.

  import board.PcbDoc -o converted/board.kicad_pcb      (Altium, Eagle, PADS, CADSTAR, P-CAD, Fabmaster, SolidWorks)

It uses KiCad 10's own importer. A converted board is not proof of the original: compare the two before trusting a pass.
"""
import argparse
import json
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

from .. import altium
from ..kicad import read_board
from ..kicad_cli import drc, find_cli, problems
from ..sexpr import parse
from .common import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check, Refused, finish, main
from .gate import plant

FORMATS = ("auto", "altium", "eagle", "pads", "cadstar", "pcad", "fabmaster", "solidworks")


def convert(src, dest, fmt="auto"):
    src, dest, cli = Path(src), Path(dest), find_cli()
    if not src.is_file():
        raise Refused(f"{src.name} was not found")
    if not cli:
        raise Refused("kicad-cli was not found. Install KiCad 10 or later")
    if dest.suffix != ".kicad_pcb":
        raise Refused("the output name must end in .kicad_pcb")
    if dest.exists():
        raise Refused(f"{dest.name} already exists. Choose another name")
    with tempfile.TemporaryDirectory(prefix="pcbverify-") as d:
        tmp = Path(d, "board.kicad_pcb")
        p = subprocess.run([cli, "pcb", "import", "--format", fmt, "-o", str(tmp), str(src)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=300)
        if not tmp.exists():
            why = (p.stderr or p.stdout).strip()[-300:]
            raise Refused(f"KiCad could not convert {src.name}. " + ("This KiCad is older than version 10, which added the importer." if "Unknown argument" in why else why))
        filled, extra = True, []
        if src.suffix.lower() == ".pcbdoc":
            extra = altium_extras(src, tmp, cli)
        before = tmp.read_text(encoding="utf-8")
        try:
            drc(cli, tmp, parity=False, refill=True)          # planes arrive as outlines without copper
            text, kept, poured = original_pours(before, tmp.read_text(encoding="utf-8"))
            tmp.write_text(text, encoding="utf-8", newline="")
            if poured:
                extra.append(Check("import", "Pours", INCONCLUSIVE, note=f"{kept} came across with their copper. KiCad filled the other {poured}, so their edges may differ a little from the original."))
        except Exception as e:
            if "load board" in str(e):
                raise Refused(f"KiCad converted {src.name} but cannot open its own result, so nothing was saved. Open the original in KiCad (File > Import) and save it from there") from None
            filled = False
        board = read_board(tmp)
        dest.parent.mkdir(parents=True, exist_ok=True)
        for f in Path(d).glob("board.kicad_*"):              # the project file holds the imported design rules
            if f.suffix in (".kicad_pcb", ".kicad_pro", ".kicad_dru"):
                shutil.copyfile(f, dest.with_suffix(f.suffix))
    same = [c for c in extra if c.name == "Counts match the original" and c.verdict == PASS]
    nets = {x.net for x in [*board.pads, *board.tracks] if x.net}
    text = f"{len(board.copper)} copper layers, {len(board.parts)} parts, {len(nets)} nets, {len(board.tracks)} track pieces, {len(board.vias)} vias, {len(board.fills)} poured areas"
    out = [Check("import", "Converted", PASS if board.pads and nets else FAIL, note=text + "."),
           Check("import", "Compare with the original", INCONCLUSIVE, note=("Look at" if same else "Check these counts,") + " the outline and the pours against the original program before trusting any result."),
           Check("import", "Schematic", NOT_CHECKED, note="Only the board was converted, so ERC and the board-to-schematic comparison cannot run.")]
    out += extra
    if not board.thickness and not any(c.name == "Stackup" for c in extra):
        out.append(Check("import", "Stackup", INCONCLUSIVE, note="None came across. Enter it in KiCad's Board Setup, or give copper_um in the limits file."))
    if not filled:
        out.append(Check("import", "Pours", INCONCLUSIVE, note="They could not be refilled. Open the board in KiCad, press B and save."))
    return out


def original_pours(before, after):
    """KiCad's refill also replaces copper that came from the original. Puts that back. Returns (text, zones kept, zones KiCad filled)."""
    was = {z.value("uuid"): before[z.start:z.end] for z in parse(before).all("zone") if z.get("filled_polygon") is not None}
    out, at, kept, poured = [], 0, 0, 0
    for z in parse(after).all("zone"):
        if z.value("uuid") in was:
            out += [after[at:z.start], was[z.value("uuid")]]
            at, kept = z.end, kept + 1
        elif z.get("filled_polygon") is not None:
            poured += 1
    return "".join(out) + after[at:], kept, poured


def altium_extras(src, pcb, cli):
    """Adds what KiCad's importer leaves behind: stackup and design rules. Also compares object counts."""
    note = lambda name, v, text: Check("import", name, v, note=text)
    try:
        d = altium.Design(src)
    except (altium.AltiumError, struct.error, IndexError, KeyError, ValueError) as e:
        return [note("Altium stackup and rules", INCONCLUSIVE, f"They could not be read ({e}). Set both in KiCad.")]
    out, board = [], read_board(pcb)
    root = parse(board.text)
    got = {"parts": len(root.all("footprint")), "vias": len(board.vias),
           "nets": len({x.get("net")[-1] for x in walk(root) if x.name in ("pad", "segment", "arc", "via", "zone") and x.get("net") is not None} - {"", "0"})}
    lost = [f"{k}: {n} in Altium, {got[k]} here" for k, n in d.count.items() if n is not None and got[k] < n]
    out.append(note("Counts match the original", INCONCLUSIVE if lost else PASS, "; ".join(lost) + ". Nets without pads and free vias can explain small differences." if lost else
                    f"{got['parts']} parts, {got['nets']} nets and {got['vias']} vias, as in Altium."))
    rows, setup = d.stackup(), root.get("setup")
    names = {l[1]: (l[3] if len(l) > 3 else l[1]) for l in root.get("layers")[1:]}
    fits = [r[0] for r in rows] == [names[c] for c in board.copper] and all(r[1] for r in rows) and all(r[2] and r[2]["epsilon_r"] for r in rows[:-1])
    if fits and setup is not None and setup.get("stackup") is None:
        at = setup.start + len("(setup")
        pcb.write_text(board.text[:at] + "\n" + altium.stackup_text(rows, board.copper) + board.text[at:], encoding="utf-8", newline="")
        plain = [r[0] for r in rows[:-1] if r[2]["default"]]
        no_tan = [r[0] for r in rows[:-1] if not r[2]["loss_tangent"]]
        total = sum(r[1] + (r[2]["thickness"] if r[2] else 0) for r in rows)
        out.append(note("Stackup", INCONCLUSIVE if plain else PASS, f"Carried over: {len(rows)} copper layers, {total:.2f} mm." +
                        (f" Below {', '.join(plain)} it still has Altium's factory values (4.8, 12.6 mil); confirm them with the board maker." if plain else "") +
                        (" Altium gives no loss tangent for some layers." if no_tan else "")))
    else:
        out.append(note("Stackup", INCONCLUSIVE, "The Altium stackup is incomplete or does not line up with the converted layers. Enter it in KiCad's Board Setup."))
    text, took, left = d.kicad_rules()
    zero = {k: 0.0 for k in ("min_clearance", "min_connection", "min_copper_edge_clearance", "min_hole_clearance", "min_hole_to_hole", "min_text_height", "min_text_thickness",
                             "min_through_hole_diameter", "min_track_width", "min_via_annular_width", "min_via_diameter", "min_microvia_diameter", "min_microvia_drill")}
    project = json.dumps({"board": {"design_settings": {"rules": zero}}, "net_settings": {"classes": [{"name": "Default", "clearance": 0.0, "track_width": 0.2, "via_diameter": 0.6, "via_drill": 0.3}]}})
    if took and rules_live(pcb, text, project, cli):
        pcb.with_suffix(".kicad_dru").write_text(text, encoding="utf-8")
        pcb.with_suffix(".kicad_pro").write_text(project, encoding="utf-8")
        out.append(note("Design rules", PASS, f"{len(took)} Altium rules carried over: {', '.join(took[:10])}."))
        if left:
            out.append(note("Design rules left behind", INCONCLUSIVE, f"{', '.join(left[:10])}. Their conditions have no direct match in KiCad, so check them in Altium. Where one of these was an exception to a general rule, the general rule may report too much."))
    else:
        out.append(note("Design rules", INCONCLUSIVE, "None could be carried over. Set them in KiCad."))
    return out


def walk(node):
    for c in node:
        if isinstance(c, list):
            yield c
            yield from walk(c)


def rules_live(pcb, text, project, cli):
    """KiCad ignores a rule file with any mistake in it, silently. A planted fault shows that it was read."""
    with tempfile.TemporaryDirectory(prefix="pcbverify-") as d:
        p = Path(d, "t.kicad_pcb")
        shutil.copyfile(pcb, p)
        plant(read_board(p), p)
        p.with_suffix(".kicad_dru").write_text(text + '(rule "Altium canary" (constraint track_width (min 0.02mm)))\n', encoding="utf-8")
        p.with_suffix(".kicad_pro").write_text(project, encoding="utf-8")
        return any("Altium canary" in v.get("description", "") for _, v in problems(drc(cli, p, parity=False)))


def cli(argv=None):
    ap = argparse.ArgumentParser(prog="import", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("-o", required=True)
    ap.add_argument("--format", choices=FORMATS, default="auto")
    a = ap.parse_args(argv)
    return finish(convert(a.file, a.o, a.format), Path(a.file).name)


if __name__ == "__main__":
    raise SystemExit(main(cli))
