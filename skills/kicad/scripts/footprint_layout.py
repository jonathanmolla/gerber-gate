"""Where the pads of a footprint lie, compared with the part that has to fit on them.

XV-007  a processor module (Blue Pill, SuperMini, XIAO ...) whose footprint is mirrored, has a row turned round, or has its rows at the wrong distance
XV-008  a chip or a pin header whose pad numbers run the other way round than on every part of that kind: the footprint is mirrored
"""
from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path

from finding_schema import make_finding

LAYOUTS = Path(__file__).resolve().parents[1] / "module_layouts.json"
_FITS = 1.3         # mm that a pad may be away from its place: half a pin pitch
_CHIP = re.compile(r"SOIC|SO-?\d|SOP|SOT-23-[568]|SON|DFN|QFN|QFP|DIP-\d|LCC", re.I)
# a 2x.. header with odd numbers on one side and even ones on the other
# KiCad's PinSocket_2x counts the other way, so that a header fits in it number by number
_HEADER = re.compile(r"Pin_?Header_?2x|IDC-?Header_?2x", re.I)
_ONE_WAY = re.compile(r"(?:mirror|flip|bottom|back|rückseite|underside|reverse)", re.I)


@lru_cache(maxsize=1)
def layouts():
    return json.loads(LAYOUTS.read_text(encoding="utf-8"))


def _pads(fp):
    """{number: (x, y)} seen from the side of the board that the part sits on, y downwards."""
    side = -1 if str(fp.get("layer", "")).startswith("B.") else 1
    return {str(n): (side * at[0], at[1]) for n, at in (fp.get("pad_at") or {}).items()}


def tokens(name, number=""):
    """The names in a pin's label. KiCad 10 adds the number to it: PB9_37."""
    name = re.sub(r"[~{}+]", "", str(name or "")).upper()
    if number and name.endswith("_" + number):
        name = name[:-len(number) - 1]
    out = set()
    for w in {name.replace("_", ""), *re.split(r"[/_\s,()\-]+", name)}:
        w = re.sub(r"^(?:GPIO|GPI|GPO|GP|IO)(?=\d+$)", "", w)
        w = {"3.3V": "3V3", "3.3": "3V3", "33V": "3V3", "5V0": "5V", "5": "5", "NRST": "RESET", "RST": "RESET", "NRESET": "RESET", "VUSB": "VBUS"}.get(w, w)
        if w:
            out.add(w)
    return out


def _fit(pairs):
    """The largest distance left when the wanted places are turned and moved, without mirroring, onto the real ones."""
    n = len(pairs)
    ax, ay, bx, by = (sum(p[i][j] for p in pairs) / n for i, j in ((0, 0), (0, 1), (1, 0), (1, 1)))
    c = sum((a[0] - ax) * (b[0] - bx) + (a[1] - ay) * (b[1] - by) for a, b in pairs)
    s = sum((a[0] - ax) * (b[1] - by) - (a[1] - ay) * (b[0] - bx) for a, b in pairs)
    r = math.hypot(c, s) or 1
    c, s = c / r, s / r
    return max(math.hypot(c * (a[0] - ax) - s * (a[1] - ay) - b[0] + bx, s * (a[0] - ax) + c * (a[1] - ay) - b[1] + by) for a, b in pairs)


def _best(layout, found, turn):
    """(what is left over, row distance) for the way of drawing it: as it is, mirrored, or one row turned round."""
    n_right = len(layout["right"])
    best = (99.0, 0.0)
    for step in range(80, 331):
        row = step / 10
        pairs = []
        for (side, i), at in found.items():
            y = (layout.get("right_starts", 0) + (n_right - 1 - i if turn == "row" else i) if side else i) * 2.54
            x = row if side else 0.0
            pairs.append(((-x if turn == "mirror" else x, y), at))
        best = min(best, (_fit(pairs), row))
    return best


def match_module(layout, pins, pads):
    """{(side, place in the row): pad position} for the pins whose name occurs once in the module and once on the board."""
    places: dict = {}
    for side, row in enumerate((layout["left"], layout["right"])):
        for i, names in enumerate(row):
            places[(side, i)] = {w for n in names.split("|") if n != "-" for w in tokens(n)}
    hits: dict = {}
    for number, name in pins.items():
        said = tokens(name, number)
        at = [k for k, names in places.items() if names & said]
        if len(at) == 1 and number in pads:
            hits.setdefault(at[0], []).append(number)
    single = [k for k, names in places.items() if names and sum(bool(names & other) for other in places.values()) == 1]
    found = {k: pads[v[0]] for k, v in hits.items() if len(v) == 1 and k in single}
    enough = len(found) >= 8 and len(found) >= 0.7 * len(single) and len({s for s, _ in found}) == 2
    return found if enough else {}


def _said(rule, ref, summary, why, fix, severity, impact, source=None):
    return make_finding(detector="check_footprint_layout", rule_id=rule, category="footprint", summary="Possible: " + summary, description=why, severity=severity, confidence="heuristic",
                        evidence_source="datasheet" if source else "topology", components=[ref], recommendation=fix, impact=impact, source="cross_analysis", schema_era="v3.0")


def check_modules(parts):
    """parts: [(reference, text that names the part, {pad number: pin name}, footprint)]"""
    out = []
    for ref, text, pins, fp in parts:
        pads = _pads(fp)
        if len(pads) < 8:
            continue
        named = next((x for x in layouts() if re.search(x["match"], text, re.I)), None)
        name = str(fp.get("library") or "").rpartition(":")[2]
        if named and len(pads) >= 14 and re.match(r"Pin(?:Header|Socket)_2x\d+_P2\.54", name):
            out.append(_said("XV-007", ref, f"{ref} is a {named['name']} by its name, and its footprint {name} has the two rows 2.54 mm apart",
                             f"The two pin rows of this module are {named['row_mm'] or 25:g} mm apart, so it does not fit on a two-row header. A ribbon cable to a separate module would.",
                             "Use two one-row sockets at the distance of the module's rows, or the module's own footprint.", "warning", "The module cannot be plugged in"))
            continue
        for layout in layouts():
            if not re.search(layout["match"], text, re.I) or not (found := match_module(layout, pins, pads)):
                continue
            left, row = _best(layout, found, "")
            source = f"Source: {layout['source']}."
            holes = fp.get("type") == "through_hole" and not re.search(r"SMD|castell", str(fp.get("library")), re.I)
            if left <= _FITS:
                real = layout["row_mm"]
                if real and holes and abs(row - real) > 0.9:
                    out.append(_said("XV-007", ref, f"the pin rows of {ref} ({layout['name']}) are {row:.1f} mm apart on the board, and {real:g} mm on the module",
                                     f"The order of the pins is right, but the module does not fit in the holes. {source}", "Measure the module, or take its drawing, and correct the footprint.", "error", "The module cannot be fitted", layout))
                break
            if _best(layout, found, "mirror")[0] <= _FITS:
                out.append(_said("XV-007", ref, f"the footprint of {ref} is the mirror image of the {layout['name']}: its two pin rows have changed places",
                                 f"Seen from the side it sits on, the left row of the module is {', '.join(n.partition('|')[0] for n in layout['left'][:4])} ... from the top and the right one is {', '.join(n.partition('|')[0] for n in layout['right'][:4])} ... . "
                                 f"On the board they are the other way round. It would only fit with its parts facing the board. {source}",
                                 "Hold the module, or a printout of the board at full size, against the footprint; then exchange the two rows.", "error", "Every pin of the module is connected to the wrong net", layout))
            elif _best(layout, found, "row")[0] <= _FITS:
                out.append(_said("XV-007", ref, f"one pin row of {ref} runs the other way round than on the {layout['name']}",
                                 f"The module has {', '.join(n.partition('|')[0] for n in layout['left'][:4])} ... in one row beside {', '.join(n.partition('|')[0] for n in layout['right'][:4])} ... in the other. On the board one of the rows starts at the opposite end. {source}",
                                 "Compare both rows with the module and renumber the one that is turned round.", "error", "A whole row of the module is connected to the wrong nets", layout))
            break
    return out


def _numbered(pads):
    points = [pads[str(i)] for i in range(1, len(pads) + 1) if str(i) in pads]
    whole = len(points)
    if whole > 5:                                                       # the pads under a chip are no part of the ring
        (x0, x1), (y0, y1) = ((min(p[i] for p in points), max(p[i] for p in points)) for i in (0, 1))
        while len(points) > 5 and x0 + 0.5 < points[-1][0] < x1 - 0.5 and y0 + 0.5 < points[-1][1] < y1 - 0.5:
            points.pop()
    return points, whole


def _runs_backwards(points):
    """The pads lie on a ring and their numbers go clockwise, seen from the side the part sits on. Every chip counts counter-clockwise."""
    n = len(points)
    cx, cy = (sum(p[i] for p in points) / n for i in (0, 1))
    turns = 0.0
    for i, a in enumerate(points):
        b = points[(i + 1) % n]
        step = math.atan2(b[1] - cy, b[0] - cx) - math.atan2(a[1] - cy, a[0] - cx)
        step = (step + math.pi) % (2 * math.pi) - math.pi
        turns += step
    # y points downwards, so a growing angle is clockwise
    return turns > 6


def check_numbering(parts):
    out = []
    for ref, text, pins, fp in parts:
        name = str(fp.get("library") or "").rpartition(":")[2]
        pads = _pads(fp)
        points, whole = _numbered(pads)
        module = any(re.search(layout["match"], text, re.I) for layout in layouts()) and len(points) > 1 and math.dist(points[0], points[1]) > 1.9
        if _ONE_WAY.search(name) or module:
            continue
        if _HEADER.search(name) and len(points) >= 6 and whole == sum(n.isdigit() for n in pads):
            one, two, three = points[:3]
            across, along = (two[0] - one[0], two[1] - one[1]), (three[0] - one[0], three[1] - one[1])
            size = math.hypot(*across), math.hypot(*along)
            square = 0.9 < size[0] < 5.5 and 0.9 < size[1] < 2.7 and abs(across[0] * along[0] + across[1] * along[1]) < 0.1 * size[0] * size[1]
            if square and across[0] * along[1] - across[1] * along[0] < 0:
                out.append(_said("XV-008", ref, f"the pads of {ref} ({name}) are numbered as the mirror image of a pin header",
                                 "On a header with odd numbers in one row and even ones in the other, pad 2 is to the right of pad 1 when pad 3 is below it, seen from the side the header sits on (KiCad's PinHeader_2x). Here it is to the left.",
                                 "Check against the board or cable that plugs in here. When it plugs in from the other side of the board, this can be right.", "warning", "The two rows are exchanged"))
        elif _CHIP.search(name) and len(points) >= 5 and whole >= len(pads) - 1 and _runs_backwards(points):
            out.append(_said("XV-008", ref, f"the pads of {ref} ({name}) are numbered clockwise: the footprint is mirrored",
                             "Seen from above, the pins of a chip are numbered counter-clockwise from pin 1. On this footprint they go the other way round.",
                             "Compare the footprint with the package drawing in the datasheet, top view, and mirror it.", "error", "Every pin of the chip is connected to the wrong net"))
    return out
