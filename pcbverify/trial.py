"""Tries a suggested fix on a private copy and re-checks it. The design is never touched."""
import tempfile
from pathlib import Path

from .checks import PASS, load_setup, verify_physics
from .kicad import read_board
from .kicad_cli import copy_project, drc, signature
from .sexpr import splice


def widen(text, tracks, changes):
    edits = {}
    for uuids, width in changes:
        for t in tracks:
            if t.uuid in uuids:
                edits[t.width_span] = f"(width {width:g})"
    return splice(text, [(a, b, new) for (a, b), new in edits.items()])


def try_fix(check, board, setup_path, cli):
    """Adds the measured outcome to check.fix. Returns True only if everything still passes."""
    t = check.target
    changes = t.get("changes") or [(t["uuids"], t["width"])]
    with tempfile.TemporaryDirectory(prefix="pcbverify-") as d:
        if cli:
            pcb = copy_project(board.path, d)
            before = drc(cli, pcb, parity=False)
        else:
            pcb = Path(d, board.path.name)
        pcb.write_text(widen(board.text, board.tracks, changes), encoding="utf-8", newline="")
        new = read_board(pcb)
        got, _ = verify_physics(new, load_setup(setup_path, new))
        same = [c for c in got if c.name == check.name and c.suite == check.suite]
        after = max(same, key=lambda c: (c.verdict != PASS, c.value or 0), default=None)
        clash = set()
        if cli:
            clash = signature(drc(cli, pcb, parity=False)) - signature(before)
    if after is None or after.value is None:
        check.fix += " Tested on a copy: no result."
        return False
    text = f" Tested on a copy: {check.value:.1f} becomes {after.value:.1f} {check.unit}"
    ok = after.verdict == PASS
    text += ", which passes" if ok else ", which is still not enough"
    if clash:
        kinds = ", ".join(sorted({k[0].replace("_", " ") for k in clash}))
        text += (f". But there is no room for it here: KiCad reports {len(clash)} new errors ({kinds}). "
                 "Move nearby copper first, or use a pour or another layer")
    elif not cli:
        text += ". Spacing was not checked because KiCad was not found"
    check.fix += text + "."
    return ok and not clash and bool(cli)
