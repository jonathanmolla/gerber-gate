"""Where the tracks of a net run: the shortest way through the copper from one pad to another.

ES-003  the track from a connector to a chip leaves the surge protector on a side branch, or reaches it only after the chip
CL-001  the track of a crystal is long, or runs through several vias
CL-002  the clock track to the flash memory of an RP2040 or RP2350 is long, or runs through several vias
"""
from __future__ import annotations

import heapq
import itertools
import math
import re

from finding_schema import make_finding
from pcb.geometry import _point_segment_distance, arc_points, segment_to_pad_distance

MOST_SEGMENTS = 500         # a net with more is a supply or a bus, no single line
_PROTECTOR = re.compile(r"USBLC6|PRTR5|TPD\d+[ES]|(?<![A-Z])SP05|SRV05|RCLAMP|PESD|ESDA|ESD\d|IP42[0-9]|TPD\dE|ECMF|CDSOT|SMF05|NUP\d|USB6B|D3V3|SP3\d\d\d|LESD|ESDS|H5VL|TVS", re.I)
_CONNECTOR = re.compile(r"(?:J|P|USB|CN|CON|X)\d", re.I)
_CHIP = re.compile(r"(?:U|IC|M|MCU|A)\d", re.I)
_CRYSTAL_REF = re.compile(r"(?:Y|X|XT|XTAL|Q)\d", re.I)
_SUPPLY = re.compile(r"\+?\d+V\d*.*|[+-].*|V(?:BUS|CC|DD|IN|BAT|SYS|OUT|USB)[A-Z0-9_]*|V(?:S|M|PP|MOT)\d*|.*(?<![A-Z])(?:PWR|POWER|GND|VBUS|5V|3V3|12V|24V)")
_GROUND = re.compile(r"(?:.*/)?(?:[ADPS]?GND\w*|VSS\w*|GROUND)", re.I)
_FLASH_CLOCK = r"QSPI_(?:SD_)?(?:S?CLK|SCK)"
BRANCH_MM = 5.0
CRYSTAL_MM, FLASH_MM = 25.0, 30.0


def _foot(s, x, y):
    """The point of the track nearest to (x, y)."""
    dx, dy = s["x2"] - s["x1"], s["y2"] - s["y1"]
    k = max(0.0, min(1.0, ((x - s["x1"]) * dx + (y - s["y1"]) * dy) / (dx * dx + dy * dy or 1)))
    return s["x1"] + k * dx, s["y1"] + k * dy


class Copper:
    """The tracks and vias of one net as a graph; pads join it where a track ends on them."""

    def __init__(self, segments, vias, pads=()):
        """pads: [(name, pad)]"""
        self.edges: dict = {}
        points = {}
        for s in segments:
            for x, y in ((s["x1"], s["y1"]), (s["x2"], s["y2"])):
                points.setdefault(s["layer"], set()).add((round(x, 3), round(y, 3)))
        for v in vias:
            for layer in points:
                points[layer].add((round(v["x"], 3), round(v["y"], 3)))
        joins = []
        for name, pad in pads:
            for s in segments:
                if not any(la in (s["layer"], "*.Cu") for la in pad.get("layers") or []) or segment_to_pad_distance(s, pad) > 0.01:
                    continue
                at = min(((s["x1"], s["y1"]), (s["x2"], s["y2"]), _foot(s, pad["abs_x"], pad["abs_y"])),      # an end in the pad, or where the track crosses it
                         key=lambda q: segment_to_pad_distance(dict(s, x1=q[0], y1=q[1], x2=q[0], y2=q[1]), pad))
                at = (round(at[0], 3), round(at[1], 3))
                points[s["layer"]].add(at)
                joins.append((name, (*at, s["layer"])))
        for s in segments:
            a, b = (s["x1"], s["y1"]), (s["x2"], s["y2"])
            reach = max((s.get("width") or 0.2) / 2, 0.02)
            on = [p for p in points[s["layer"]] if _point_segment_distance(*p, *a, *b) <= reach]
            on.sort(key=lambda p: (p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1]))
            for p, q in zip(on, on[1:]):
                self._join((*p, s["layer"]), (*q, s["layer"]), math.dist(p, q), 0)
        for v in vias:
            at = (round(v["x"], 3), round(v["y"], 3))
            here = [(*at, layer) for layer in points]
            for one, two in itertools.combinations(here, 2):
                self._join(one, two, 0.0, 1)

        for name, node in joins:
            self._join(name, node, 0.0, 0)

    def _join(self, a, b, length, via):
        if a != b:
            self.edges.setdefault(a, []).append((b, length, via))
            self.edges.setdefault(b, []).append((a, length, via))

    def way(self, starts, goals):
        """(length in mm, changes of layer, the nodes on the way) of the shortest way, or None."""
        best, heap = {}, [(0.0, 0, i, n, None) for i, n in enumerate(starts) if n in self.edges]
        count, goals = len(heap), set(goals)
        while heap:
            length, changes, _, node, before = heapq.heappop(heap)
            if node in best:
                continue
            best[node] = before
            if node in goals:
                path = [node]
                while best[path[-1]] is not None:
                    path.append(best[path[-1]])
                return length, changes, path
            for other, more, via in self.edges.get(node, ()):
                if other not in best:
                    count += 1
                    heapq.heappush(heap, (length + more, changes + via, count, other, node))
        return None


def _nets(footprints, tracks, vias, names=None):
    """{net: (segments, vias, [(reference, footprint, pad)])} of the signal nets."""
    out: dict = {}
    def name(x):
        got = x.get("net_name") or x.get("_net_name")
        return got or (names or {}).get(x.get("net", x.get("net_number"))) or ""
    for fp in footprints:
        for i, pad in enumerate(fp.get("pads") or []):
            if name(pad):
                out.setdefault(name(pad), ([], [], []))[2].append((fp.get("reference") or "", fp, {**pad, "_i": i}))
    for s in tracks.get("segments") or []:
        if name(s) in out:
            out[name(s)][0].append(s)
    for a in tracks.get("arcs") or []:
        if name(a) in out and a.get("start") and a.get("end"):
            points = arc_points(a["start"][:2], a.get("mid"), a["end"][:2], tol=0.02, max_chords=24)
            out[name(a)][0].extend({"x1": x1, "y1": y1, "x2": x2, "y2": y2, "width": a.get("width"), "layer": a.get("layer")} for (x1, y1), (x2, y2) in zip(points, points[1:]))
    for v in vias.get("vias") or []:
        if name(v) in out:
            out[name(v)][1].append(v)
    return {n: x for n, x in out.items() if x[0] and len(x[0]) <= MOST_SEGMENTS and not _GROUND.fullmatch(n)}


def _graph(net):
    return Copper(net[0], net[1], [((ref, pad["_i"]), pad) for ref, _, pad in net[2]])


def _finding(rule, severity, summary, description, fix, refs, net, impact):
    return make_finding(detector="analyze_paths", rule_id=rule, category="placement", severity=severity, confidence="heuristic", evidence_source="geometry",
                        summary=summary, description=description, recommendation=fix, components=refs, nets=[net], impact=impact, schema_era="v3.0")


def _short(net):
    return net.rpartition("/")[2] if not net.startswith("Net-(") else net


def analyze_protection_paths(footprints, tracks, vias, names=None) -> list[dict]:
    """TI SLVA680 and ST AN5686: the line runs from the connector over the pad of the protector to the chip, without a branch."""
    by_part: dict = {}
    for net, x in _nets(footprints, tracks, vias, names).items():
        if _SUPPLY.fullmatch(_short(net).upper()) or re.search(r"-(?:VBUS|VCC|VDD|VIN)\)$", net):
            continue
        pads = {"guard": [], "plug": [], "chip": []}
        for ref, fp, pad in x[2]:
            text = f"{fp.get('value')} {fp.get('mpn') or ''}"
            kind = "guard" if _PROTECTOR.search(text) else "plug" if _CONNECTOR.match(ref) else "chip" if re.match(r"(?:U|IC|R|RN|L|FL|MCU|A)\d", ref) else None
            if kind and not fp.get("dnp"):
                pads[kind].append(((ref, pad["_i"]), fp))
        if not all(pads.values()):
            continue
        spot = {(ref, pad["_i"]): (pad["abs_x"], pad["abs_y"]) for ref, _, pad in x[2]}
        guarded = min((n for n, _ in pads["plug"]), key=lambda n: min(math.dist(spot[n], spot[g]) for g, _ in pads["guard"]))[0]
        pads["plug"] = [row for row in pads["plug"] if row[0][0] == guarded]              # with several connectors, it belongs to the nearest one
        copper = _graph(x)
        way = copper.way([n for n, _ in pads["plug"]], [n for n, _ in pads["chip"]])
        if not way or any(n in {g for g, _ in pads["guard"]} for n in way[2]):
            continue
        branch = copper.way([n for n, _ in pads["guard"]], way[2])
        if not branch or branch[0] <= BRANCH_MM:
            continue
        late = branch[2][0] in way[2][:2]                                           # way[2] starts at the chip: the branch leaves from its pad
        guard = branch[2][-1][0]
        by_part.setdefault(guard, []).append((net, branch[0], way[2][-1][0], way[2][0][0], late))
    out = []
    for guard, rows in by_part.items():
        _, far, plug, chip, late = max(rows, key=lambda row: row[1])
        names = ", ".join(_short(row[0]) for row in rows)
        out.append(_finding("ES-003", "warning", f"Possible: {guard} does not protect {names} well: the track from {plug} " +
                            (f"reaches {chip} first and {guard} {far:.0f} mm later" if late else f"to {chip} passes it by, and {guard} sits on a side branch of {far:.0f} mm"),
                            "A discharge at the connector is over in nanoseconds. It takes the direct way to the chip, and every millimetre of track to the protector adds about 40 V of overshoot (TI SLVA680, ST AN5686).",
                            f"Lead the track from {plug} straight over the pad of {guard} and only then on to {chip}.", [guard, plug, chip], rows[0][0], "A discharge can damage the chip"))
    return out


def analyze_clock_paths(footprints, tracks, vias, names=None) -> list[dict]:
    """Crystal: ST AN2867 and Raspberry Pi's hardware design guides ask for short tracks beside the chip; flash: RP2040 hardware design guide, 2.2 'Flash storage'."""
    crystals: dict = {}
    clock = re.compile(rf"(?:.*/)?{_FLASH_CLOCK}(?:_\d+|/.*)?")                # KiCad adds the pad's number when a name occurs twice
    out = []
    for net, x in _nets(footprints, tracks, vias, names).items():
        chips = [(ref, pad) for ref, fp, pad in x[2] if _CHIP.match(ref) and len(fp.get("pads") or []) > 5]
        if not chips or len(x[2]) > 6:
            continue
        crystal = [(ref, pad) for ref, fp, pad in x[2] if _CRYSTAL_REF.match(ref) and re.search(r"crystal|xtal|resonator|(?<![a-z])osc", f"{fp.get('library')} {fp.get('value')} {fp.get('footprint')}", re.I)
                   or _CRYSTAL_REF.match(ref) and re.search(r"\d ?[MK]Hz", str(fp.get("value")), re.I)]
        def on_supply(fp):
            nets = (str(q.get("net_name") or q.get("_net_name") or (names or {}).get(q.get("net_number")) or "") for q in fp["pads"])
            return any(n and not _GROUND.fullmatch(n) and _SUPPLY.fullmatch(_short(n).upper()) and not re.search(r"(?<![A-Z])GND", n.upper()) for n in nets)

        if any(on_supply(fp)
               or re.search(r"oscillator:|(?<![A-Z])(?:OSC|TCXO|VCXO|OCXO)(?![A-Z])", f"{fp.get('library')} {fp.get('value')}", re.I) for ref, fp, _ in x[2] if _CRYSTAL_REF.match(ref)):
            continue                                                    # an oscillator, with a supply pin or by its name, has a strong output of its own
        fast = [(ref, pad) for ref, pad in chips if (clock.fullmatch(str(pad.get("pinfunction") or "").upper()) or re.search(rf"(?:^|[-/]){_FLASH_CLOCK}\)?$", net.upper()))]
        if not crystal and not (fast and len({r for r, _ in chips}) > 1):
            continue
        copper = _graph(x)
        if crystal:
            way = copper.way([(r, p["_i"]) for r, p in crystal], [(r, p["_i"]) for r, p in chips])
            if way and (way[0] > CRYSTAL_MM or way[1] >= 2 and way[0] > 10):
                crystals.setdefault((crystal[0][0], way[2][0][0]), []).append((net, way))
        else:
            main = max({r for r, _ in chips}, key=lambda r: max(len(fp["pads"]) for ref, fp, _ in x[2] if ref == r))
            way = copper.way([(r, p["_i"]) for r, p in chips if r == main], [(r, p["_i"]) for r, p in chips if r != main])
            if way and (way[0] > FLASH_MM or way[1] >= 3):
                out.append(_finding("CL-002", "warning", f"The clock track from {main} to the flash memory {way[2][0][0]} is {way[0]:.0f} mm long and changes layer {way[1]} times",
                                    "This clock runs at up to 133 MHz. Raspberry Pi asks for short, direct tracks between the chip and its flash memory.",
                                    f"Move {way[2][0][0]} next to {main} and route the clock on one layer.", [main, way[2][0][0]], net, "The board may not start, or only at a lower clock speed"))
    for (ref, chip), rows in crystals.items():
        length, changes = max(w[0] for _, w in rows), max(w[1] for _, w in rows)
        out.append(_finding("CL-001", "warning", f"The track from crystal {ref} to {chip} is {length:.0f} mm long" + (f" and changes layer {changes} times" if changes else ""),
                            "The oscillator pins carry a very weak signal. Long tracks and vias add capacitance and pick up noise; chip makers ask for the crystal right beside its pins on one layer (ST AN2867).",
                            f"Move {ref} and its capacitors next to {chip} and route both tracks on one layer without vias.", [ref, chip], rows[0][0], "The clock may start badly or run off frequency"))
    return out
