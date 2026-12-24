"""Plants one power fault in a copy of a real board, and proves on the saved file that it is real.

The evidence is KiCad's own: its connectivity check and its copper shapes (copper.py, in a process of its own),
and the formulas of truth.py. Nothing of the app's power or heat checks is used.
"""
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from pcbverify import kicad_cli
from pcbverify.kicad import read_board
from pcbverify.sexpr import parse, splice

from . import boards, truth

MIN_WIDTH = 0.10        # mm
MIN_LENGTH = 3.0        # mm of free copper
HARMFUL_AIM = 126.0     # °C of rise
BORDER_AIM = 95.0
BORDER_FLOOR = 12.0
HARMLESS_AIM = 8.0
DROP_AIM = 0.008        # of the supply's voltage
DROP_CLEAR = 0.012
NARROWER = 0.9          # the new width, of the old one
SPREAD = 1.25           # the two lengths, longer over shorter
NECK_TOL = 0.03         # mm
STRENGTHS = ("harmful", "borderline", "harmless")
PLATING = 0.018         # mm
GRID = 0.2              # mm
GRID_MARGIN = 1.05
TIME_LIMIT = 60.0       # s for one measurement
CLEAR = 0.2             # mm: room around an added strip
EDGE = 0.3              # mm: from the edge of the board
# the ring (its width, and how far inside it the pads lie), in the order they are tried
RINGS = ((3, 0.3), (3, 1), (2, 0.3), (2, 1), (3, 2), (4, 1), (2, 2), (4, 2), (3, 3.5), (2, 3.5), (1.5, 0.3),
         (1.5, 1), (1, 0.3), (1, 0.8), (1.5, 2), (1, 1.5))
LENGTHS = (10, 8, 12, 6)    # mm of free strip wanted, unless it goes straight across
CHAINS_APART = 10.0     # mm between the middles of two chains that are both narrowed
STRIPS_APART = 5.0      # mm between the strips of the two ends of a supply

COPPER = Path(__file__).with_name("copper.py")


@dataclass(frozen=True)
class Fault:
    board: str
    kind: str
    strength: str
    net: str
    refs: tuple
    xy: tuple
    detail: dict


class Skip(Exception):
    """Why a fault was not planted; `code` names the reason."""

    def __init__(self, code, reason):
        super().__init__(reason)
        self.code = code


@dataclass(frozen=True)
class Ready:
    """A base board refilled and saved by this KiCad, so that only the fault differs afterwards."""
    base: boards.Base
    pcb: Path
    text: str
    thick: dict
    errors: set
    unconnected: set
    cli: str
    original: Path = None       # the board before KiCad saved it
    cache: dict = field(default_factory=dict, compare=False)    # what the faults of this board share


@dataclass(frozen=True)
class _Case:
    pcb: Path
    text: str
    errors: set
    unconnected: set


# ---- KiCad -----------------------------------------------------------------------------------------

def _drc(cli, pcb):
    """Refills and saves the board, and returns KiCad's report."""
    try:
        return kicad_cli.drc(cli, pcb, parity=False, refill=True)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
        raise Skip("kicad_failed", f"KiCad's rule check failed: {e}") from e


def _ask(cli, job, args, on_error="kicad_failed"):
    """One question for copper.py, in its own process."""
    beside = Path(cli).with_name("python.exe")      # KiCad's own Python has pcbnew
    python = str(beside) if beside.exists() else sys.executable
    with tempfile.TemporaryDirectory(prefix="pcbverify-ask-") as d:
        question, answer = Path(d, "job.json"), Path(d, "answer.json")
        question.write_text(json.dumps({**args, "job": job, "pcb": str(args["pcb"])}), encoding="utf-8")
        try:
            p = subprocess.run([python, "-B", str(COPPER), str(question), str(answer)], stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=TIME_LIMIT, env={**os.environ, "OPENBLAS_NUM_THREADS": "2"})
        except (OSError, subprocess.SubprocessError) as e:
            raise Skip("kicad_failed", f"measuring the copper ({job}) failed: {e}") from e
        if p.returncode or not answer.exists():
            said = p.stderr.decode("utf-8", "replace").strip()[-300:]
            raise Skip("kicad_failed", f"measuring the copper ({job}) stopped with code {p.returncode}: {said}")
        out = json.loads(answer.read_text(encoding="utf-8"))
    if "error" in out:
        raise Skip(out.get("code", on_error), out["error"])
    return out


def _errors(report):
    found = [v for group, v in kicad_cli.problems(report) if group == "violations"]
    return kicad_cli.signature({"violations": found})


def _unconnected(report):
    """One entry for each item, numbered because two can name the same things."""
    out, seen = set(), {}
    for group, v in kicad_cli.problems(report):
        if group == "unconnected_items":
            key = tuple(sorted(i.get("uuid", "") for i in v.get("items", [])))
            seen[key] = seen.get(key, 0) + 1
            out.add((key, seen[key]))
    return out


def _ids(text):
    return re.findall(r'\(uuid "([^"]+)"\)', text)


def _stable_ids(text, before, key):
    """KiCad gives new items random ids. Each one not in `before` gets an id made from `key` and its place."""
    new = [i for i in dict.fromkeys(_ids(text)) if i not in before]
    names = {old: str(uuid.uuid5(uuid.NAMESPACE_URL, f"{key}/{n}")) for n, old in enumerate(new)}
    if names:
        text = re.sub(r'"([^"\n]*)"', lambda m: f'"{names[m[1]]}"' if m[1] in names else m[0], text)
    return text, names


def _text(pcb):
    return Path(pcb).read_bytes().decode("utf-8")


def ready(base, work, cli):
    source = boards.fetch(base)
    try:
        original = read_board(source)       # before KiCad saves it, which may add a stackup nobody chose
    except ValueError as e:
        raise Skip("unreadable", str(e)) from e
    thick = {layer: original.thickness.get(layer) or base.copper_mm for layer in original.copper}
    for layer, t in thick.items():
        if t is None or not truth.MIN_THICK <= t <= truth.MAX_THICK:
            raise Skip("no_thickness", f"the copper thickness of {layer} is not known")
    untouched = kicad_cli.copy_project(source, Path(work, "original"))
    pcb = kicad_cli.copy_project(source, Path(work, "ready"))
    report = _drc(cli, pcb)
    text, names = _stable_ids(_text(pcb), set(_ids(original.text)), f"{base.id}/ready")
    pcb.write_bytes(text.encode("utf-8"))
    for _, finding in kicad_cli.problems(report):       # the report must name the items as the file now does
        for item in finding.get("items", []):
            if item.get("uuid") in names:
                item["uuid"] = names[item["uuid"]]
    return Ready(base, pcb, text, thick, _errors(report), _unconnected(report), cli, untouched)


# ---- widths and labels -----------------------------------------------------------------------------

def choose_width(strength, amps, length, thick, outer, volts):
    """The width in mm that gives a strip of this free length the strength asked for, or None."""
    widths = [i / 100 for i in range(round(MIN_WIDTH * 100), round(truth.MAX_WIDTH * 100) + 1)]
    rise = lambda w, l=None: truth.track_rise(amps, w, thick, outer, l)
    drop = lambda w: amps * truth.track_ohms(length, w, thick) / volts
    if strength == "harmful":
        return next((w for w in reversed(widths) if rise(w, length) >= HARMFUL_AIM), None)
    if strength == "borderline":
        return next((w for w in widths if rise(w) <= BORDER_AIM
                     and (rise(w, length) >= BORDER_FLOOR or drop(w) > DROP_CLEAR)), None)
    if strength == "harmless":
        return next((w for w in widths if rise(w) <= HARMLESS_AIM and drop(w) <= DROP_AIM), None)
    raise ValueError(f"no such strength: {strength!r}")


def _labels(asked, rail, width, thick, outer, low, r_high):
    """Both labels, on a long track and on the short one, must be the one asked for. Returns the two rises."""
    amps, volts = rail["amps"], rail["volts"]
    try:
        rises = truth.track_rise(amps, width, thick, outer), truth.track_rise(amps, width, thick, outer, low)
        said = [truth.strength(rise=rise, volts_left=volts - amps * ohms, volts_nominal=volts,
                               volts_min=rail.get("volts_min"))
                for rise, ohms in zip(rises, (r_high, truth.track_ohms(low, width, thick)))]
    except ValueError as e:
        raise Skip("wrong_strength", str(e)) from e
    if said != [asked, asked]:
        raise Skip("wrong_strength", f"the strip as filled is {said[0]} if long and {said[1]} as measured, not {asked}")
    return rises


# ---- one fault -------------------------------------------------------------------------------------

def _rail(ready, number):
    if not 1 <= number <= len(ready.base.rails):
        raise ValueError(f"there is no rail {number}")
    return ready.base.rails[number - 1]


def _question(rail, pcb, **more):
    return {"pcb": pcb, "net": rail["net"], "source": rail["source"], "load": rail["load"], **more}


def _whole_way(ready, rail, pcb):
    """Resistance from source to load, on the high side."""
    got = _ask(ready.cli, "path", _question(rail, pcb, thick=ready.thick, grid=GRID), on_error="no_resistance")
    ohms = got["ohms"] * GRID_MARGIN
    if got["needs_vias"]:
        ohms += truth.via_ohms(got["drill"], got["depth"], PLATING)
    return ohms


def _items(text):
    """The tracks and vias of the board, by id."""
    root = parse(text)
    return {n.value("uuid"): n for n in root.all("segment") + root.all("arc") + root.all("via")}


def _build(ready, text, folder):
    """The changed board as KiCad refills and saves it, in a folder with the project's files."""
    pcb = kicad_cli.copy_project(ready.pcb, folder)
    pcb.write_bytes(text.encode("utf-8"))
    report = _drc(ready.cli, pcb)
    return _Case(pcb, _text(pcb), _errors(report), _unconnected(report))


def _whole_current(free):
    """There is a stretch of the strip that all the current must pass, with no part across it."""
    if not free["length"]:
        raise Skip("not_one_strip", "no stretch of the strip carries all the current by itself")
    if free["bridged"]:
        raise Skip("parallel_path", f"{', '.join(free['bridged'])} may be a parallel way, joining its pads inside")


def _only_way(ready, case, rail, ids):
    """Checks 1 and 2: nothing is left unconnected, and without the items `ids` there is no way at all."""
    if len(case.unconnected) > len(ready.unconnected):
        raise Skip("strands_copper", "KiCad finds copper that the change left unconnected")
    nodes = _items(case.text)
    without = splice(case.text, [(nodes[i].start, nodes[i].end, "") for i in ids])
    stripped = _build(ready, without, case.pcb.parent / "without")
    if (len(stripped.unconnected) <= len(ready.unconnected)
            or _ask(ready.cli, "joined", _question(rail, stripped.pcb), on_error="parallel_path")["joined"]):
        raise Skip("parallel_path", "there is a parallel way for the current without the strip")


def _new_errors(ready, case, ids):
    """Check 8. The kinds of the new errors, which may only be `track_width` naming the strip."""
    new = case.errors - ready.errors
    bad = sorted({kind for kind, items in new if kind != "track_width" or not set(items) & set(ids)})
    if bad:
        raise Skip("side_effect", f"KiCad has new errors: {', '.join(bad)}")
    return sorted({kind for kind, _ in new})


def _unfilled(text):
    """The ids of the pours that have a net and no copper. The app refuses to measure a net with one."""
    return {z.value("uuid") for z in parse(text).all("zone")
            if z.get("keepout") is None and z.value("net") and not z.all("filled_polygon")}


def _filled(ready, case):
    """No pour is left without copper that had some before."""
    if _unfilled(case.text) - _unfilled(ready.text):
        raise Skip("unfilled_pour", "a pour of the board has no copper left")


def _readable(case):
    try:
        read_board(case.pcb)
    except ValueError as e:
        raise Skip("unreadable", str(e)) from e


def _prove(ready, case, ids, number, strength, width, neck_before, one_piece=True, span=None, rail=None, whole=None):
    """Section 7 of the design, on a saved board whose strip is the tracks `ids`. Returns what was measured.

    A chain of existing tracks may have pads or vias along it (`one_piece` false). The length is that of the
    stretch all the current must pass; `span` is where that stretch was when the width was chosen.
    """
    rail = rail or _rail(ready, number)
    _only_way(ready, case, rail, ids)
    got = _ask(ready.cli, "measure", _question(rail, case.pcb, ids=ids), on_error="not_one_strip")
    if not got["joined"]:
        raise Skip("cut_off", "the load is no longer connected to the source")
    free, neck = got["free"], got["neck"]
    if one_piece and free["pieces"] > 1 or free["loops"]:
        raise Skip("not_one_strip", f"the free copper is in {free['pieces']} pieces and the strip closes {free['loops']} loops")
    _whole_current(free)
    now = free["span"]
    if span and not (span[0] <= sum(now) / 2 <= span[1] and now[0] <= sum(span) / 2 <= now[1]):
        raise Skip("not_one_strip", "on the saved board another stretch of the strip carries all the current")

    lengths = sorted((free["area"] / width, free["length"]))
    if not 0 < lengths[1] <= SPREAD * lengths[0]:
        raise Skip("length_unclear", f"the free length is {lengths[0]:.2f} or {lengths[1]:.2f} mm")
    if neck < min(width, neck_before) - NECK_TOL:
        raise Skip("new_neck", f"the narrowest place is now {neck:.2f} mm, elsewhere than the strip")
    if strength == "harmful" and neck > width + NECK_TOL:
        raise Skip("not_narrowest", f"the way is {neck:.2f} mm wide at its narrowest, so the strip does not limit it")

    new = _new_errors(ready, case, ids)
    low, high = lengths
    thick = ready.thick[free["layer"]]
    r_high = truth.track_ohms(high, width, thick)
    if strength == "harmless":
        r_high = whole(case.pcb) if whole else _whole_way(ready, rail, case.pcb)
    rise_long, rise_short = _labels(strength, rail, width, thick, free["outer"], low, r_high)
    _filled(ready, case)
    _readable(case)
    return {"layer": free["layer"], "outer": free["outer"], "thick": thick, "amps": rail["amps"], "volts": rail["volts"],
            "width": width, "length_low": low, "length_high": high, "rise_long": rise_long, "rise_short": rise_short,
            "drop_strip": rail["amps"] * truth.track_ohms(low, width, thick),
            "drop_total": rail["amps"] * r_high if strength == "harmless" else None,
            "neck_before": neck_before, "neck_after": neck, "base_neck": neck_before, "line": free["line"],
            "kicad_new": new, "mid": free["mid"]}


def narrow(ready, rail, strength, site=0):
    """Narrows one chain of tracks that all the supply's current must pass. `rail` is counted from 1."""
    number, rail = rail, _rail(ready, rail)
    # a drawing without a net can only be told apart before KiCad saves the board and names it
    _ask(ready.cli, "drawn", _question(rail, ready.original))
    got = _ask(ready.cli, "chains", _question(rail, ready.pcb), on_error="no_only_path")
    if not got["joined"]:
        raise Skip("no_only_path", "the copper of the net does not join the source to the load")
    chains = got["chains"]
    if not chains and got["tracks"]:
        raise Skip("parallel_path", "no track is the only way: there is a parallel way past each one")
    if site >= len(chains):
        raise Skip("no_only_path", f"there is no chain number {site} that all the current passes"
                   if chains else "the supply has no tracks that all the current passes")
    ids = chains[site]
    if strength == "harmless":
        drop = rail["amps"] * _whole_way(ready, rail, ready.pcb)
        if drop > truth.SMALL_DROP * rail["volts"]:
            raise Skip("base_drops_too_much", f"the unchanged supply already loses {100 * drop / rail['volts']:.2f}%")

    before = _ask(ready.cli, "measure", _question(rail, ready.pcb, ids=ids), on_error="not_one_strip")
    free = before["free"]
    _whole_current(free)
    old = free["widths"][0]
    length = min(free["area"] / old, free["length"])
    if length < MIN_LENGTH:
        raise Skip("too_short", f"only {length:.2f} mm of the chain carries all the current")
    thick, outer = ready.thick[free["layer"]], free["outer"]
    try:
        width = choose_width(strength, rail["amps"], length, thick, outer, rail["volts"])
        weak = width is None and strength == "harmful" and truth.track_rise(rail["amps"], MIN_WIDTH, thick, outer) < HARMFUL_AIM
    except ValueError as e:
        raise Skip("no_width", str(e)) from e
    if weak:
        raise Skip("current_too_low", f"{rail['amps']} A cannot overheat even {MIN_WIDTH} mm")
    if width is None:
        raise Skip("no_width", f"no width is {strength} for {length:.2f} mm of free copper")
    if width > NARROWER * old + 1e-9:
        raise Skip("not_narrower", f"{width} mm would not be visibly narrower than {old} mm")

    nodes = _items(ready.text)
    changed = splice(ready.text, [(w.start, w.end, f"(width {width:g})") for w in (nodes[i].get("width") for i in ids)])
    folder = Path(tempfile.mkdtemp(prefix=f"{number}-narrow-{site}-{strength}-", dir=ready.pcb.parent.parent))
    case = _build(ready, changed, folder)
    measured = _prove(ready, case, ids, number, strength, width, before["neck"], one_piece=False,
                      span=free["span"])

    text, _ = _stable_ids(case.text, set(_ids(ready.text)), f"{ready.base.id}/{number}/narrow/{site}/{strength}")
    xy = tuple(measured.pop("mid"))
    detail = {"rail": number, "site": site, **measured, "added": [], "removed": [],
              "before_sha256": hashlib.sha256(ready.text.encode("utf-8")).hexdigest()}
    refs = _refs(rail["source"] + rail["load"])
    return text, Fault(ready.base.id, "narrow", strength, rail["net"], refs, xy, detail)


# ---- a strip across a ring ---------------------------------------------------------------------------

def _refs(pads):
    return tuple(dict.fromkeys(p.split(".")[0] for p in pads))


def _quoted(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _new_id(*parts):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "/".join(map(str, parts))))


def _cut(text, got, key):
    """The board with the ring cut: the pours of the net get new outlines, and tracks and vias are left out."""
    root = parse(text)
    edits = [(n.start, n.end, "") for n in root.all("segment") + root.all("arc") + root.all("via")
             if n.value("uuid") in set(got["remove"])]
    for zone in root.all("zone"):
        pieces = got["zones"].get(zone.value("uuid"))
        if pieces is None:
            continue
        old = zone.all("polygon") + zone.all("filled_polygon")
        rest = splice(text[zone.start:zone.end], [(n.start - zone.start, n.end - zone.start, "") for n in old])
        out = []
        for k, rings in enumerate(pieces):     # the first outline of each piece is its edge, the others are holes
            polygons = "".join(f"(polygon (pts {' '.join(f'(xy {x:.6f} {y:.6f})' for x, y in r)}))\n" for r in rings)
            one = rest[:-1] + polygons + ")"
            if k:
                one = one.replace(zone.value("uuid"), _new_id(key, "zone", zone.value("uuid"), k))
            out.append(one)
        edits.append((zone.start, zone.end, "\n".join(out)))
    return splice(text, edits)


def _add(text, net, strip, key):
    """The board with the strip as tracks, and their ids."""
    ids, tracks = [], ""
    for n, (a, b) in enumerate(zip(strip["points"], strip["points"][1:])):
        ids.append(_new_id(key, "strip", n))
        tracks += (f'(segment (start {a[0]:.6f} {a[1]:.6f}) (end {b[0]:.6f} {b[1]:.6f}) (width {strip["width"]:g})'
                   f' (layer "{strip["layer"]}") (net {_quoted(net)}) (uuid "{ids[-1]}"))\n')
    end = text.rindex(")")
    return text[:end] + tracks + text[end:], ids


def _once(ready, key, make):
    """What all strengths share is made once. A skip is kept too."""
    if key not in ready.cache:
        try:
            ready.cache[key] = make(), None
        except Skip as e:
            if e.code == "kicad_failed":
                raise
            ready.cache[key] = None, e
    value, skip = ready.cache[key]
    if skip:
        raise Skip(skip.code, str(skip))
    return value


def _ring(ready, rail, inner, other, band, r, on_ground, folder_name):
    """The board with one ring cut, checked by KiCad: exactly the two sides of the ring are no longer joined."""
    got = _ask(ready.cli, "ring", _question(rail, ready.pcb, inner=inner, other=other, band=band, r=r, on_ground=on_ground))
    folder = Path(tempfile.mkdtemp(prefix=f"{folder_name}-ring-", dir=ready.pcb.parent.parent))
    case = _build(ready, _cut(ready.text, got, folder_name), folder)
    empty = _unfilled(case.text) - _unfilled(ready.text)
    if empty:       # a part of a cut pour that reaches nothing gets no copper, and would give the cut away
        gone = [(z.start, z.end, "") for z in parse(case.text).all("zone") if z.value("uuid") in empty]
        case = _build(ready, splice(case.text, gone), folder / "filled")
    more = len(case.unconnected) - len(ready.unconnected)
    if more == 0:
        raise Skip("parallel_path", "KiCad finds a parallel way past the ring")
    if more != 1:
        raise Skip("ring_strands_pads", "cutting the ring leaves other copper of the net unconnected")
    # a strip takes no error away, so there is no need to try one on such a ring
    new = sorted({kind for kind, _ in case.errors - ready.errors})
    if new:
        raise Skip("side_effect", f"cutting the ring gives new errors in KiCad: {', '.join(new)}")
    return case, got


def _strengthless(amps, thick):
    """Why no width at all can be harmful."""
    if truth.track_rise(amps, MIN_WIDTH, thick, True) < HARMFUL_AIM:
        return Skip("current_too_low", f"{amps} A cannot overheat even {MIN_WIDTH} mm")
    return None


def _tries(ready, rail, strength, band):
    """(layer, free length, width) to route, in order: the outer layers, the front first."""
    out = []
    for layer in ("F.Cu", "B.Cu"):
        thick = ready.thick.get(layer)
        if thick is None:
            continue
        # a harmless strip goes straight across: a longer one would only drop more voltage
        for length in (band,) if strength == "harmless" else LENGTHS:
            try:
                width = choose_width(strength, rail["amps"], length, thick, True, rail["volts"])
            except ValueError as e:
                raise Skip("no_width", str(e)) from e
            if width is not None:
                out.append((layer, length, width))
    return out


def _across(ready, kind, number, rail, strength, site, inner, other, whole, on_ground=False):
    """Cuts a ring around the pads `inner` and lets one strip cross it, trying rings and strips in a fixed order.

    `rail` names the net and both ends; `whole` gives the resistance of the whole way on a board.
    """
    neck = _once(ready, (kind, number, "neck"),
                 lambda: _ask(ready.cli, "measure", _question(rail, ready.pcb), on_error="no_only_path"))
    if not neck["joined"]:
        raise Skip("no_only_path", "the copper of the net does not join the source to the load")
    if strength == "harmless":
        drop = rail["amps"] * _once(ready, (kind, number, "drop"), lambda: whole(ready.pcb))
        if drop > truth.SMALL_DROP * rail["volts"]:
            raise Skip("base_drops_too_much", f"the unchanged supply already loses {100 * drop / rail['volts']:.2f}%")
    elif not any(_tries(ready, rail, strength, band) for band, _ in RINGS):
        thick = min(ready.thick.values())
        weak = strength == "harmful" and _strengthless(rail["amps"], thick)
        raise weak or Skip("no_width", f"no width is {strength} for any length tried")

    reasons = []
    for n, (band, r) in enumerate(RINGS):
        name = f"{number}-{kind}-{site}-{n}"
        try:
            tries = _tries(ready, rail, strength, band)
            if not tries:
                raise Skip("no_width", f"no width is {strength} straight across {band} mm")
            case, got = _once(ready, (kind, number, site, n),
                              lambda: _ring(ready, rail, inner, other, band, r, on_ground, name))
            strips = _ask(ready.cli, "route", _question(
                rail, case.pcb, inner=inner, other=other, taken=got["taken"], band=band, r=r, tries=tries,
                clear=CLEAR, edge=EDGE))["strips"]
        except Skip as e:
            if e.code == "kicad_failed":       # never another choice because the machine was slow
                raise
            reasons.append((e.code, str(e)))
            continue
        failed = []
        for k, strip in enumerate(strips):
            changed, ids = _add(case.text, rail["net"], strip, f"{name}-{strength}-{k}")
            folder = Path(tempfile.mkdtemp(prefix=f"{name}-{strength}-{k}-", dir=ready.pcb.parent.parent))
            try:
                built = _build(ready, changed, folder)
                measured = _prove(ready, built, ids, number, strength, strip["width"], neck["neck"], rail=rail, whole=whole)
            except Skip as e:
                if e.code == "kicad_failed":
                    raise
                failed.append((e.code, str(e)))
                continue
            text, names = _stable_ids(built.text, set(_ids(ready.text)),
                                      f"{ready.base.id}/{number}/{kind}/{site}/{strength}")
            xy = tuple(measured.pop("mid"))
            detail = {"rail": number, "site": site, **measured, "added": [names.get(i, i) for i in ids],
                      "removed": got["remove"],
                      "before_sha256": hashlib.sha256(ready.text.encode("utf-8")).hexdigest()}
            return text, xy, detail
        reasons.append(_commonest(failed))
    code, reason = _commonest(reasons)
    raise Skip(code, f"{reason} (the most common reason of {len(reasons)} rings tried)")


def _commonest(reasons):
    """The most common code, with the first reason given for it."""
    code = Counter(code for code, _ in reasons).most_common(1)[0][0]
    return code, next(reason for c, reason in reasons if c == code)


def thin_path(ready, rail, strength, end="load"):
    """Cuts a ring around one end of the supply and crosses it with one thin strip. `rail` is counted from 1."""
    number, rail = rail, _rail(ready, rail)
    if end not in ("load", "source"):
        raise ValueError(f"end must be 'load' or 'source', not {end!r}")
    _ask(ready.cli, "drawn", _question(rail, ready.original))
    other = "source" if end == "load" else "load"
    site = 0 if end == "load" else 1
    text, xy, detail = _across(ready, "thin_path", number, rail, strength, site, rail[end], rail[other],
                               lambda pcb: _whole_way(ready, rail, pcb))
    refs = _refs(rail["source"] + rail["load"])
    return text, Fault(ready.base.id, "thin_path", strength, rail["net"], refs, xy, detail)


# ---- fewer vias ----------------------------------------------------------------------------------------

def _prove_vias(ready, case, kept, number, drill, depth, neck_before):
    """Section 7 for a group that is down to the via `kept`. Only the voltage is judged."""
    rail = _rail(ready, number)
    _only_way(ready, case, rail, [kept])
    got = _ask(ready.cli, "measure", _question(rail, case.pcb), on_error="cut_off")
    if not got["joined"]:
        raise Skip("cut_off", "the load is no longer connected to the source")
    if got["neck"] < neck_before - NECK_TOL:
        raise Skip("new_neck", f"the narrowest place is now {got['neck']:.2f} mm")
    new = _new_errors(ready, case, [kept])
    drops = []
    try:
        for ohms in (truth.via_ohms(drill, depth, PLATING), _whole_way(ready, rail, case.pcb)):
            drops.append(rail["amps"] * ohms)
            said = truth.strength(volts_left=rail["volts"] - drops[-1], volts_nominal=rail["volts"],
                                  volts_min=rail.get("volts_min"))
            if said != "harmless":
                raise Skip("wrong_strength", f"the drop of {1000 * drops[-1]:.1f} mV makes it {said}, not harmless")
    except ValueError as e:
        raise Skip("wrong_strength", str(e)) from e
    _filled(ready, case)
    _readable(case)
    return {"drop_strip": drops[0], "drop_total": drops[1], "neck_before": neck_before, "neck_after": got["neck"],
            "base_neck": neck_before, "kicad_new": new}


def drop_vias(ready, rail, strength, site=0):
    """Removes all but one via of a group the supply needs. `rail` is counted from 1."""
    number, rail = rail, _rail(ready, rail)
    _ask(ready.cli, "drawn", _question(rail, ready.original))
    got = _once(ready, (number, "vias"),
                lambda: _ask(ready.cli, "vias", _question(rail, ready.pcb), on_error="no_vias"))
    if not got["needs"]:
        raise Skip("no_vias", "the supply does not need vias")
    if site >= len(got["groups"]):
        raise Skip("no_vias", f"there is no group number {site} of two or more vias that the current needs")
    group = got["groups"][site]
    if strength != "harmless":
        raise Skip("via_too_good", f"one via of {group['drill']} mm still loses too little to matter")
    if group["bridged"]:
        raise Skip("parallel_path", f"{', '.join(group['bridged'])} may be a parallel way past the vias")
    drop = rail["amps"] * _once(ready, (number, "drop"), lambda: _whole_way(ready, rail, ready.pcb))
    if drop > truth.SMALL_DROP * rail["volts"]:
        raise Skip("base_drops_too_much", f"the unchanged supply already loses {100 * drop / rail['volts']:.2f}%")
    neck = _once(ready, (number, "neck"),
                 lambda: _ask(ready.cli, "measure", _question(rail, ready.pcb), on_error="no_only_path"))

    removed = [i for i in group["ids"] if i != group["keep"]]
    nodes = _items(ready.text)
    changed = splice(ready.text, [(nodes[i].start, nodes[i].end, "") for i in removed])
    folder = Path(tempfile.mkdtemp(prefix=f"{number}-drop_vias-{site}-", dir=ready.pcb.parent.parent))
    case = _build(ready, changed, folder)
    measured = _prove_vias(ready, case, group["keep"], number, group["drill"], got["depth"], neck["neck"])

    text, _ = _stable_ids(case.text, set(_ids(ready.text)), f"{ready.base.id}/{number}/drop_vias/{site}/{strength}")
    none = dict.fromkeys(("layer", "outer", "width", "length_low", "length_high", "rise_long", "rise_short"))
    detail = {"rail": number, "site": site, **none, "thick": PLATING, "amps": rail["amps"], "volts": rail["volts"],
              **measured, "line": [group["at"]], "added": [], "removed": removed,
              "before_sha256": hashlib.sha256(ready.text.encode("utf-8")).hexdigest()}
    refs = _refs(rail["source"] + rail["load"])
    return text, Fault(ready.base.id, "drop_vias", strength, rail["net"], refs, tuple(group["xy"]), detail)


# ---- the way back --------------------------------------------------------------------------------------

def _return_way(ready, rail):
    """The ground the load returns on: its net and the pads on it."""
    nets = _once(ready, (rail["net"], "grounds", tuple(rail["load"])),
                 lambda: _ask(ready.cli, "grounds", _question(rail, ready.pcb)))["nets"]
    if not nets:
        raise Skip("no_ground_pad", "the load's part has no pad on a ground")
    if len(nets) > 1:
        raise Skip("parallel_path", f"the load's part is on {', '.join(nets)}, so the current has a parallel way back")
    (net, pads), = nets.items()
    if not pads["other"]:
        raise Skip("no_ground_pad", f"no part that could take the current back has a pad on {net}")
    return net, pads


def neck_ground(ready, rail, strength):
    """Cuts a ring around the load's ground pads and crosses it with one thin strip. `rail` is counted from 1."""
    number, rail = rail, _rail(ready, rail)
    net, pads = _return_way(ready, rail)
    back = {**rail, "net": net, "source": pads["other"], "load": pads["inner"]}
    _ask(ready.cli, "drawn", _question(back, ready.original))
    _ask(ready.cli, "drawn", _question(rail, ready.original))     # a harmless drop counts the supply's way too

    def whole(pcb):
        if not pads["source"]:
            raise Skip("no_resistance", "the source's part has no ground pad, so the way back has no known end")
        return _whole_way(ready, rail, pcb) + _whole_way(ready, {**back, "source": pads["source"]}, pcb)

    text, xy, detail = _across(ready, "neck_ground", number, back, strength, 0, back["load"], back["source"], whole,
                               on_ground=True)
    detail["assumes"] = "the load's current returns through the connector that feeds it"
    return text, Fault(ready.base.id, "neck_ground", strength, net, _refs(rail["load"]), xy, detail)


# ---- every fault of one board --------------------------------------------------------------------------

def _narrow_sites(ready, rail):
    """At most two chains: the longest, and the next one whose middle is far enough from it."""
    try:
        got = _ask(ready.cli, "chains", _question(rail, ready.pcb), on_error="no_only_path")
    except Skip as e:
        if e.code == "kicad_failed":
            raise
        return [0]      # `narrow` will say why
    middles = got.get("middles", [])
    return [0] + [i for i, m in enumerate(middles) if i and math.dist(m, middles[0]) >= CHAINS_APART][:1]


def _apart(a, b):
    """The smallest distance between two lines of points that do not cross."""
    def off(p, q, r):
        dx, dy = r[0] - q[0], r[1] - q[1]
        n = dx * dx + dy * dy
        f = max(0.0, min(1.0, ((p[0] - q[0]) * dx + (p[1] - q[1]) * dy) / n)) if n else 0.0
        return math.dist(p, (q[0] + dx * f, q[1] + dy * f))

    return min(off(p, q, r) for one, other in ((a, b), (b, a)) for p in one for q, r in zip(other, other[1:]))


def plant_all(ready):
    """Every fault the board takes, and why each of the others was not planted.

    The order never changes: the rails as listed; for each, `narrow`, `thin_path` at the load and then the
    source, `neck_ground` and `drop_vias`; for each of these, harmful, borderline and harmless.
    """
    cases, skips = [], []

    def skip(number, kind, site, strength, e):
        skips.append({"board": ready.base.id, "rail": number, "kind": kind, "site": site, "strength": strength,
                      "code": e.code, "reason": str(e)})

    def one(number, kind, site, strength, plant_it, other=None):
        """`other` is the case this one must not sit beside."""
        try:
            text, fault = plant_it()
            if other and _apart(other.detail["line"], fault.detail["line"]) < STRIPS_APART:
                raise Skip("duplicate", f"the strip is within {STRIPS_APART:g} mm of the one at the other end")
        except Skip as e:
            skip(number, kind, site, strength, e)
            return None
        cases.append((text, fault))
        return fault

    for number, rail in enumerate(ready.base.rails, 1):
        try:
            sites = _narrow_sites(ready, rail)
        except Skip as e:
            sites = []
            for strength in STRENGTHS:
                skip(number, "narrow", 0, strength, e)
        for site in sites:
            for strength in STRENGTHS:
                one(number, "narrow", site, strength, lambda: narrow(ready, number, strength, site))
        at_load = {}
        for site, end in enumerate(("load", "source")):
            for strength in STRENGTHS:
                made = one(number, "thin_path", site, strength, lambda: thin_path(ready, number, strength, end),
                           at_load.get(strength) if end == "source" else None)
                if end == "load":
                    at_load[strength] = made
        for strength in STRENGTHS:
            one(number, "neck_ground", 0, strength, lambda: neck_ground(ready, number, strength))
        for strength in STRENGTHS:
            one(number, "drop_vias", 0, strength, lambda: drop_vias(ready, number, strength))
    return cases, skips
