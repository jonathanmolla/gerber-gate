"""Pin sheets: what each pin of a part needs, taken from its datasheet once and then checked on the whole board.

DT-001  the symbol has other pin numbers than the datasheet
DT-002  a pin is open, on ground, on a supply or on a signal, where the datasheet does not allow that
DT-003  a pin gets more or less voltage than it takes
DT-004  a capacitor, resistor or coil that a pin needs is missing, or its value is outside the datasheet's
DT-005  a pin that is read at power-up is held at the wrong level
DT-006  information: chips without a pin sheet, for the reviewer to fill in

A sheet is one JSON file. Common parts are in skills/kicad/parts/; the reviewer writes the others to <project>/datasheets/pins/:

  {"part": "MP1584", "match": ["MP1584*"], "package": "SO(IC|P)-8", "source": "MPS MP1584, rev. 1.0", "url": "https://...",
   "pins": [{"number": "2", "name": "EN", "page": 4, "volts": {"max": 5.5, "absolute": 6}},
            {"number": "9", "name": "EP", "page": 4, "on": ["ground"], "why": "carries the heat away"}]}

  match    part numbers, * for any ending; compared with the value and the part number, without regard to signs such as "-",
           so "TLV1117-*" would also take the TLV1117LV
  package  pattern for the footprint's name; the pin numbers count only when it fits, otherwise pins are found by name
  on       what the pin may be on: "ground", "supply", "signal", "open"
  volts    min and max: what the maker recommends; absolute: the absolute maximum rating; over: {"pin": "VDD", "by": 0.3} for a pin that may
           be at most 0.3 V above another one; page: where absolute or over stands, when that is not the pin's page
  high     {"of": "VDD", "share": 0.7, "page": 6}: an input that counts as high only from this share of the chip's supply. A processor on a
           lower supply that drives it is reported
  needs    [{"part": "capacitor", "to": "ground", "min": "1u", "max": "10u"}]   to: "ground", "supply", "any"
           or the name of another pin
  makes    the chip makes a voltage of its own at this pin: how many volts, or true when the datasheet gives none, or "output" when other
           parts may use it. Such a net can have a supply's name (VREG, +1V8) and is no board supply
  reset    {"ms": 3, "page": 15}: how long the pin has to stay low after the supply is there. A resistor and a capacitor that let it rise sooner are reported
  start    "high" or "low": the level the pin must have at power-up
  why      one short sentence for the finding
  page     page of the datasheet, for every pin. A sheet without source or page is not used: nothing here may come from memory.

Command line:  pin_sheets.py forms <schematic.json> <folder>    an empty form for each chip that has no sheet
               pin_sheets.py check <folder>                     what is wrong with the sheets in a folder
"""

from __future__ import annotations

import json
import math
import re
import sys
from fnmatch import fnmatchcase
from functools import lru_cache
from pathlib import Path

import kicad_symbols
from detector_helpers import is_fitted
from finding_schema import make_finding, make_provenance
from kicad_core.diagnostics import record
from kicad_core.values import parse_value

SHIPPED = Path(__file__).resolve().parents[1] / "parts"
_CLOCK_CHIP = re.compile(r"(?<![A-Z0-9])(?:SiT[1-9]\d{3}|ASE[A-Z]*-|ASDMB|DSC1\d{3}|SG-?\d{3,4}|ECS-\d{4}MV)|Oscillator:|crystal oscillator|MEMS oscillator", re.I)
_STATES = ("ground", "supply", "signal", "open")
_KINDS = ("capacitor", "resistor", "inductor")
_UNIT = {"capacitor": "F", "resistor": "Ω", "inductor": "H"}
_PIN_KEYS = {"number", "name", "page", "on", "volts", "high", "needs", "makes", "reset", "start", "why"}
# Processors and modules whose pins give 3.3 V, whatever their supply is
_THREE_VOLTS = re.compile(r"ESP32|ESP8266|ESP-?12|RP2040|RP2350|(?<![A-Z])PICO|STM32|NRF5\d|XIAO|SAMD\d|TEENSY ?[34]", re.I)
_LINKS = ("ferrite_bead", "fuse", "net_tie", "jumper", "inductor")
_CHIP_PACKAGE = re.compile(r"SOT|SOIC|SO-?\d|SOP|SOJ|SON|DFN|QFN|QFP|LGA|BGA|CSP|WLP|LCC|DIP|PAK|TO-?\d|SC-?\d", re.I)
_ANTENNA, _SENSE = re.compile(r"ANT|^RF", re.I), re.compile(r"SEN|^CS|^IS|^SR[NP]", re.I)
_MAX_BYTES, _MAX_FILES = 200_000, 300


# --- reading the sheets --------------------------------------------------------------------------------------------

def _plain(text):
    return re.sub(r"[^A-Z0-9*]", "", str(text or "").upper())


def _short(text, limit):
    """One line of plain text: a sheet can come with somebody else's project."""
    return re.sub(r"\s+", " ", re.sub(r"[^\x20-\x7eµΩ°±≤≥\s]", "", str(text or ""))).strip()[:limit]


def _number(value, kind=None):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)) or isinstance(value, str) and len(value) > 40:
        return None
    try:
        v = float(value) if not isinstance(value, str) else parse_value(value, kind) if value else None
    except (OverflowError, ValueError):
        return None
    return v if v is not None and math.isfinite(v) else None


def _good_text(value, limit):
    return isinstance(value, str) and bool(_short(value, limit))


def _good_pattern(pattern):
    """A pattern that cannot run for ever: the sheet and the footprint's name can both come with a stranger's project."""
    if not isinstance(pattern, str) or len(pattern) > 300:
        return False
    plain = re.sub(r"\\.", "", pattern)
    try:
        re.compile(pattern)
    except (re.error, OverflowError, RecursionError):
        return False
    return not set("*+{") & set(plain) and plain.count("?") + plain.count("|") <= 10


def _numbers(pin):
    n = pin.get("number")
    return [str(x) for x in n] if isinstance(n, list) else [] if n in (None, "") else [str(n)]


def _good_volts(volts):
    if not isinstance(volts, dict) or not volts or not set(volts) <= {"min", "max", "absolute", "over", "page"} or set(volts) == {"page"}:
        return False
    if "page" in volts and (not isinstance(volts["page"], int) or isinstance(volts["page"], bool) or volts["page"] < 1):
        return False
    over = volts.get("over")
    if over is not None and (not isinstance(over, dict) or set(over) != {"pin", "by"} or not _good_text(over["pin"], 40)):
        return False
    return all(not isinstance(v, str) and _number(v) is not None and abs(v) < 1e5 for v in [volts[k] for k in ("min", "max", "absolute") if k in volts] + ([over["by"]] if over else []))


def problems(sheet):
    """What keeps a sheet from being used, as a list of sentences."""
    if not isinstance(sheet, dict):
        return ["the file is not an object"]
    out = [f"{key} is missing" for key in ("part", "source") if not _good_text(sheet.get(key), 200)]
    match, pins = sheet.get("match"), sheet.get("pins")
    if not isinstance(match, list) or not match or any(not isinstance(m, str) or len(_plain(m).split("*")[0]) < 4 or m.count("*") > 3 for m in match):
        out.append("match needs part numbers with at least four letters or digits before a *")
    elif any(re.search(r"[^A-Za-z0-9*]\*", m) for m in match):
        out.append("match cannot end in a sign and a *, because signs are left out when part numbers are compared")
    if not isinstance(pins, list) or not pins:
        return out + ["pins is missing"]
    if sheet.get("package") and not _good_pattern(sheet["package"]):
        out.append("package is not a valid pattern (letters, digits, \\d, ( | ), [ ] and at most ten ? or |; no * + { })")
    for i, pin in enumerate(pins, 1):
        if not isinstance(pin, dict):
            out.append(f"entry {i} is not an object")
            continue
        at = f"pin {'/'.join(_numbers(pin)) or pin.get('name') or i}"
        if unknown := set(pin) - _PIN_KEYS:
            out.append(f"{at}: unknown field {', '.join(sorted(map(str, unknown)))}")
        if not _good_text(pin.get("name"), 40):
            out.append(f"{at}: name is missing")
        if not isinstance(pin.get("page"), int) or isinstance(pin.get("page"), bool) or pin["page"] < 1:
            out.append(f"{at}: page is missing")
        if _numbers(pin) and not sheet.get("package"):
            out.append(f"{at}: a pin number needs the package it belongs to")
        on, volts, needs = pin.get("on"), pin.get("volts"), pin.get("needs")
        if on is not None and (not isinstance(on, list) or not on or not set(map(str, on)) <= set(_STATES)):
            out.append(f"{at}: on takes {', '.join(_STATES)}")
        if volts is not None and not _good_volts(volts):
            out.append(f"{at}: volts takes min, max and absolute as numbers, over with pin and by, and page")
        makes = pin.get("makes")
        if makes is not None and makes is not True and makes != "output" and (isinstance(makes, (bool, str)) or _number(makes) is None):
            out.append(f"{at}: makes is a number of volts, true or \"output\"")
        if (high := pin.get("high")) is not None and (not isinstance(high, dict) or set(high) != {"of", "share", "page"} or not _good_text(high["of"], 40)
                or isinstance(high["share"], (bool, str)) or not 0 < (_number(high["share"]) or 0) < 1 or type(high["page"]) is not int or high["page"] < 1):
            out.append(f"{at}: high takes of (the supply pin), share (a number between 0 and 1) and page")
        if (reset := pin.get("reset")) is not None and (not isinstance(reset, dict) or set(reset) != {"ms", "page"} or isinstance(reset["ms"], (bool, str))
                or not 0 < (_number(reset["ms"]) or 0) < 1e5 or type(reset["page"]) is not int or reset["page"] < 1):
            out.append(f"{at}: reset takes ms (how long the pin stays low) and page")
        if pin.get("start") not in (None, "high", "low"):
            out.append(f"{at}: start is high or low")
        for need in needs if isinstance(needs, list) else [] if needs is None else [None]:
            if (not isinstance(need, dict) or need.get("part") not in _KINDS or not _good_text(need.get("to"), 40) or not set(need) <= {"part", "to", "min", "max"}
                    or any(_number(need[k], need["part"]) is None for k in ("min", "max") if k in need)):
                out.append(f"{at}: needs takes part ({', '.join(_KINDS)}), to, min and max")
    return out


def read_folder(folder, diagnostics=None):
    """The usable sheets of a folder. Links are not followed, because the folder can come with a downloaded project."""
    out, folder = [], Path(folder)
    if not folder.is_dir() or folder.is_symlink():
        return out
    for path in sorted(folder.glob("*.json"))[:_MAX_FILES]:
        try:
            if path.is_symlink() or path.stat().st_size > _MAX_BYTES:
                raise ValueError("a link, or larger than a pin sheet can be")
            sheet = json.loads(path.read_text(encoding="utf-8"))
            if bad := problems(sheet):
                raise ValueError("; ".join(bad[:4]))
        except (OSError, ValueError, RecursionError, OverflowError) as exc:
            record(diagnostics, "pin_sheets", exc, f"pin sheet {_short(path.name, 60)} is not used")
            continue
        out.append(sheet)
    return out


@lru_cache(maxsize=1)
def _shipped():
    return tuple(read_folder(SHIPPED))


def sheets_for(ctx):
    """Both are used, ours first: a sheet that comes with a project adds findings and cannot take away one of ours."""
    own = Path(ctx.project_dir) / "datasheets" / "pins" if ctx.project_dir else None
    return [*_shipped(), *({**s, "source": f"a sheet in this project, {s['source']}"} for s in (read_folder(own, ctx.diagnostics) if own and not own.parent.is_symlink() else ()))]


def _names(comp):
    """The part number, else the value, else the symbol's name: a symbol is often borrowed from a part that is alike."""
    value = str(comp.get("value") or "").split()
    said = [n for n in (_plain(comp.get("mpn")), _plain(value[0]) if value else "") if len(n) >= 4 and re.search(r"\d", n)]
    return said or [_plain(str(comp.get("lib_id") or "").rpartition(":")[2])]


def matches(sheet, comp):
    return any(fnmatchcase(name.replace("*", ""), _plain(m)) for name in _names(comp) for m in sheet["match"])


# --- the board against a sheet -------------------------------------------------------------------------------------

def _behind(w, net, ref, depth=2):
    """The net and those behind a bead, fuse, net tie, closed jumper or tiny resistor."""
    out = [net]
    for n in out:
        if len(out) > 12 or w.level(n) == "ground":
            continue
        for c, _, _ in w.on(n, ref):
            ohms = w.ctx.parsed_values.get(c["reference"])
            if c["type"] in _LINKS and c["type"] != "inductor" or c["type"] == "resistor" and ohms is not None and ohms < 0.5:
                other = w.far(c["reference"], n)
                if other and other not in out and len(w.pins(c["reference"])) == 2:
                    out.append(other)
    return out


def _inverts(w, net, ref):
    """A buck chip used to make a negative supply: its ground pin sits on that supply and its coil goes to the real ground (TI LM2596, SNVS124, inverting regulator)."""
    pins = w.pins(ref).values()
    return any(n == net and re.fullmatch(r"P?A?GND|VSS|G", _plain(name)) for name, n in pins) and any(
        c["type"] == "inductor" and w.level(w.far(c["reference"], n)) == "ground" for _, n in pins if n and n != net for c, _, _ in w.on(n, ref))


def _states(w, net, ref):
    if not net:
        return {"open"}
    nets = _behind(w, net, ref)
    levels = {w.level(n) for n in nets}
    if "ground" in levels:
        # a reference pin whose net is called AGND and holds nothing but its own capacitors to the real ground
        own = [c for c, _, _ in w.on(net, ref)]
        if own and all(c["type"] == "capacitor" and (far := w.far(c["reference"], net)) and w.level(far) == "ground" for c in own) and not any(w.level(n) == "ground" for n in nets if n != net) \
                and sum(n == net for _, n in w.pins(ref).values()) == 1:
            return {"signal"}
        if any(n and w.level(n) == "negative" and _inverts(w, n, ref) for _, n in w.pins(ref).values()):
            return {"signal", "supply"}                                 # seen from such a chip, ground is its positive output
        return {"ground"}
    if "negative" in levels and _inverts(w, net, ref):
        return {"ground"}
    if levels & {"positive", "negative"}:
        return {"supply"}
    if not any(c["type"] != "test_point" for n in nets for c, _, _ in w.on(n, ref)):
        return {"open"} if sum(1 for _, n in w.pins(ref).values() if n == net) < 2 else {"signal"}
    lead, _ = w.lead(net, ref)
    return {"signal", *({"ground"} if lead == "ground" else {"supply"} if lead else ())}


def _amount(value, kind):
    v = _number(value, kind)
    for scale, prefix in ((1e6, "M"), (1e3, "k"), (1, ""), (1e-3, "m"), (1e-6, "µ"), (1e-9, "n"), (1e-12, "p")):
        if v and v >= scale * 0.9999:
            return f"{v / scale:.3g} {prefix}{_UNIT[kind]}"
    return f"{v:g} {_UNIT[kind]}"


def _span(need):
    lo, hi = (_amount(need[k], need["part"]) if k in need else None for k in ("min", "max"))
    return f"{lo} to {hi}" if lo and hi and lo != hi else lo if lo and hi else f"at least {lo}" if lo else f"at most {hi}" if hi else ""


def _far_side(w, comp, need, net):
    """The nets where the needed part has to end."""
    to = str(need["to"])
    if to == "any":
        return lambda n: True
    if to in ("ground", "supply"):
        return lambda n: w.level(n) == {"ground": "ground", "supply": "positive"}[to]
    wanted = kicad_symbols._words(to)
    nets = {n for name, n in w.pins(comp["reference"]).values() if n and n != net and wanted & kicad_symbols._words(name)}
    return lambda n: n in nets


def _written(name):
    """The names of a pin as they are written, without the synonyms that kicad_symbols knows."""
    return {w for w in (_plain(x) for x in re.split(r"[/\s,]+", str(name or ""))) if w}


def _measures(w, net, ref):
    """Only a sense resistor, such as 0.1 Ω, joins the net to ground: a pin that measures there is not on ground."""
    ends = [(c, w.ctx.parsed_values.get(c["reference"])) for c, _, _ in w.on(net, ref) if w.level(w.far(c["reference"], net)) == "ground"] if w.level(net) != "ground" else []
    return any(c["type"] == "resistor" and ohms and ohms < 0.5 for c, ohms in ends) and not any(c["type"] in _LINKS or c["type"] == "resistor" and ohms == 0 for c, ohms in ends)


class _Board:
    def __init__(self, ctx, w, comp, sheet):
        from gate_checks import _label, _name
        self.ctx, self.w, self.comp, self.sheet, self.ref = ctx, w, comp, sheet, comp["reference"]
        self.label, self.net_name = _label(comp), _name
        self.pins = w.pins(self.ref)
        footprint = str(comp.get("footprint") or "").rpartition(":")[2]
        self.numbered = bool(sheet.get("package") and footprint and re.search(sheet["package"], footprint, re.I))
        self.module = bool(sheet.get("package") and footprint and not self.numbered and not _CHIP_PACKAGE.search(footprint) and not self.same_numbers())

    def said(self, rule, severity, sure, summary, why, fix, impact, nets, page=None, others=()):
        source = f"{_short(self.sheet['source'], 120)}{f', page {page}' if page else ''}"
        return make_finding(
            detector="check_pin_sheets", rule_id=rule, category="wiring", summary=("" if sure else "Possible: ") + summary, description=f"{why} Source: {source}.", severity=severity,
            confidence="datasheet-backed", evidence_source="datasheet", components=[self.ref, *others], nets=[n for n in dict.fromkeys(nets) if n], recommendation=fix,
            report_section="Pin sheets", impact=impact, provenance=make_provenance("pin_sheet", "datasheet-backed", [self.ref]), schema_era="v1.4", source=self.ctx.source,
            datasheet_source=source, datasheet_url=_short(self.sheet.get("url"), 200))

    def same_numbers(self):
        """Most pins have the datasheet's numbers. On a small board that carries the chip they do not, and that board has its own parts."""
        pairs = [(pin["name"], self.pins[n][0]) for pin in self.sheet["pins"] for n in _numbers(pin) if n in self.pins]
        return sum(bool(kicad_symbols._words(a) & kicad_symbols._words(b)) for a, b in pairs) * 2 > len(pairs)

    def places(self, pin):
        """[(number, name on the symbol, net)] of the pins an entry speaks of."""
        if self.numbered and _numbers(pin):
            return [(n, *self.pins[n]) for n in _numbers(pin) if n in self.pins]
        wanted, exact = kicad_symbols._words(pin["name"]), _written(pin["name"])
        others = set().union(*(_written(p["name"]) for p in self.sheet["pins"])) - exact       # Vss is the logic supply of an L298, and has its own entry
        return [(n, name, net) for n, (name, net) in self.pins.items() if wanted & kicad_symbols._words(name) and not _written(name) <= others]

    def made_here(self, pin, net, numbers):
        """A net that has a supply's name because the chip makes that voltage itself: VREG with its capacitor, or a DAC's VOUT.
        Its name states no other voltage, nobody else has a supply pin on it, and only an output may have other parts."""
        makes, volts = pin.get("makes"), self.w.volts(net)
        if makes is None or volts and (makes is True or makes == "output" or abs(volts - makes) > 0.1 * abs(makes)) or _behind(self.w, net, self.ref) != [net]:
            return False
        others = []
        for p in (self.ctx.nets.get(net) or {}).get("pins", []):
            kind = (self.ctx.comp_lookup.get(p.get("component")) or {}).get("type")
            if p.get("component") == self.ref:
                if str(p.get("pin_number")) not in numbers and str(p.get("pin_type") or "").startswith("power"):
                    return False
            elif kind == "inductor" and self.w.far(p["component"], net) in {n for _, n in self.pins.values()}:       # a radio's output coils end at the same chip
                continue
            elif kind not in ("capacitor", "resistor", "test_point"):
                others.append(p)
        if any(str(p.get("pin_type") or "").startswith("power") for p in others):
            return False
        return not others or makes == "output" and bool(_written(net.rpartition("/")[2]) & _written(pin["name"]))

    def pin_table(self):
        if not self.numbered:
            return None
        theirs = {n: pin["name"] for pin in self.sheet["pins"] for n in _numbers(pin)}
        moved = kicad_symbols.moved_pins({n: name for n, (name, _) in self.pins.items()}, theirs)
        if len(moved) < 2:
            return None
        listed = "; ".join(f"pin {n} is {mine} here and {_short(there, 24)} in the datasheet" for n, mine, there, _ in moved[:4]) + (f"; and {len(moved) - 4} more" if len(moved) > 4 else "")
        page = next(pin["page"] for pin in self.sheet["pins"] if moved[0][0] in _numbers(pin))
        return self.said("DT-001", "error", False, f"{self.label} has other pin numbers than its datasheet: {listed}",
                         f"The symbol {self.comp.get('lib_id') or ''} was compared with the pin table for this package.",
                         f"Compare the pin table of {self.ref} once more, for exactly this package, and correct the symbol.", "The part is wired to the wrong pins",
                         [self.pins[n][1] for n, *_ in moved], page)

    def check(self):
        table = self.pin_table()
        if table:                                                       # with the wrong numbers, every other line would follow from it
            return [table]
        out = []
        for pin in self.sheet["pins"]:
            places = self.places(pin)
            open_ones, wrong, supplied, grounded = [], {}, set(), False
            for number, name, net in places:
                at = f"pin {number} ({re.sub(r'[~{}]', '', name) or _short(pin['name'], 24)})"
                states = _states(self.w, net, self.ref)
                on = set(pin.get("on") or _STATES)
                if states == {"supply"} and "signal" in on and "supply" not in on and self.made_here(pin, net, {n for n, *_ in places}):
                    states = {"signal"}
                if states == {"ground"} and "signal" in on and _SENSE.search(pin["name"]) and _measures(self.w, net, self.ref):
                    states = {"ground", "signal"}
                if states == {"open"} and _ANTENNA.search(name) and any(c["type"] == "test_point" for c, _, _ in self.w.on(net, self.ref)):
                    states = {"signal"}                                 # a pad for the wire that is the antenna
                grounded = grounded or on == states == {"ground"}
                if not states & on and not ("supply" in on and "signal" in states):      # a supply can have a name that says nothing
                    if states == {"open"}:
                        open_ones.append((at, net))
                    else:
                        wrong.setdefault(net, []).append(at)
                    continue
                if states != {"open"}:
                    out += self.voltage(pin, at, net) + self.start(pin, at, net) + self.level_high(pin, at, net) + self.reset_time(pin, at, net)
                if (states != {"open"} or "on" not in pin) and net not in supplied:
                    supplied.add(net)                                   # two pins on one net share the capacitor
                    out += self.needs(pin, at, net, states)
            out += self.not_allowed(pin, open_ones, wrong, grounded)
        return out

    def not_allowed(self, pin, open_ones, wrong, grounded=False):
        out, why, page = [], _short(pin.get("why"), 200), pin["page"]
        may = " or ".join({"ground": "on ground", "supply": "on a supply", "signal": "connected", "open": "left open"}[s] for s in _STATES if s in pin.get("on", ()))
        if open_ones:
            pins = ", ".join(a for a, _ in open_ones[:6]) + (f" and {len(open_ones) - 6} more" if len(open_ones) > 6 else "")
            out.append(self.said("DT-002", "warning", True, f"{self.label}: {pins} is not connected, and must be {may}" if len(open_ones) == 1 else f"{self.label}: {pins} are not connected, and must be {may}",
                                 why and f"{why[0].upper()}{why[1:].rstrip('.')}." or "The datasheet does not allow this pin to float.", "Connect it as the datasheet says.",
                                 "The chip can behave unpredictably or not at all", [n for _, n in open_ones], page))
        for net, pins in wrong.items():
            shared = grounded and not self.w.level(net)                  # the shield of an antenna socket on one of a module's ground pins: the others are on ground
            out.append(self.said("DT-002", "warning" if shared else "error", False, f"{self.label}: {', '.join(pins[:6])} is on {self.net_name(net)}, and must be {may.replace('connected', 'on a signal')}",
                                 why and f"{why[0].upper()}{why[1:].rstrip('.')}." or "The datasheet does not allow this connection.", "Connect it as the datasheet says.",
                                 "The chip can be damaged or not work", [net], page))
        return out

    def supply(self, net):
        """The voltage in a net's name is its voltage. Not on a signal such as PWM_12V, or on 12V_ADC behind a divider."""
        if any(str(p.get("pin_type") or "").startswith("power") for p in (self.ctx.nets.get(net) or {}).get("pins", [])):
            return True
        if self.w.level(net) != "positive":
            return False
        # the middle of a divider: one resistor to ground and one up to a supply. A pull-up or a light on a rail ends at a signal.
        ends = {self.w.level(self.w.far(c["reference"], net)) for c, _, _ in self.w.on(net) if c["type"] == "resistor"}
        return not {"ground", "positive"} <= ends

    def voltage(self, pin, at, net):
        limits = pin.get("volts")
        if not limits:
            return []
        from gate_checks import _named_volts
        lo, most, of = limits.get("min"), [], ""
        page = {"error": limits.get("page", pin["page"]), "warning": pin["page"]}
        def named(n):
            v = _named_volts(self.w, n)
            if not v and self.w.level(n) == "positive" and (own := self.w.volts(n)):       # 12V_IN, DC12V: no output's name, but a supply's
                v = (n, own)
            return v if v and self.supply(v[0]) else None
        if (hard := limits.get("absolute")) is not None:
            most.append((hard, "error", "This is the absolute maximum rating: more can destroy the part.", "The chip can be damaged"))
        if over := limits.get("over"):
            base = next((v for name, n in self.pins.values() if n and kicad_symbols._words(over["pin"]) & kicad_symbols._words(name) and (v := named(n))), None)
            if base:
                than = f"at most {over['by']:g} V above" if over["by"] else "at most as high as"
                of = f", {than.removeprefix('at most ')} {_short(over['pin'], 24)}"
                most.append((base[1] + over["by"], "error", f"The pin may be {than} {_short(over['pin'], 24)}, which is on {self.net_name(base[0])}.", "The chip can be damaged"))
        if limits.get("max") is not None:
            most.append((limits["max"], "warning", "This is above what the maker recommends.", "The chip works outside its limits"))
        known = named(net)
        if known:
            rail, v = known
            for hi, severity, why, impact in most:
                if v > hi * 1.001:
                    return [self.said("DT-003", severity, True, f"{self.label}: {at} is on {self.net_name(rail)}, {v:g} V, and takes at most {hi:g} V" + (of if why.startswith("The pin may be") else ""), why,
                                      "Feed the pin from a lower supply, or divide the voltage.", impact, [net, rail], page[severity])]
            if lo is not None and 0 < v < lo * 0.999:
                return [self.said("DT-003", "warning", True, f"{self.label}: {at} is on {self.net_name(rail)}, {v:g} V, and needs at least {lo:g} V",
                                  f"Below {lo:g} V the maker does not say that the part works.", "Feed the pin from a higher supply, or choose a part for this voltage.", "The chip may not start", [net, rail], pin["page"])]
            return []
        if not most or self.w.level(net):
            return []
        ends = [(c, self.w.far(c["reference"], net)) for c, _, _ in self.w.on(net, self.ref) if c["type"] in ("resistor", "diode")]
        for hi, severity, why, impact in most:
            clock = severity == "error" and not why.startswith("The pin may be") and self.clock(net)
            if clock and clock[1] > hi * 1.001:
                return [self.said("DT-003", severity, False, f"{self.label}: {at} gets the clock of {clock[0]}, which swings up to its supply of {clock[1]:g} V, and takes at most {hi:g} V", why,
                                  f"Run {clock[0]} from a supply of at most {hi:g} V, or choose a clock with a lower output.", impact, [net], page[severity], [clock[0]])]
        if any(self.w.level(n) == "ground" for _, n in ends):               # a divider or a zener keeps it lower
            return []
        for c, far in ends:
            up = c["type"] == "resistor" and self.w.level(far) == "positive" and named(far)
            for hi, severity, why, impact in most if up else ():
                if up[1] > hi * 1.001:
                    return [self.said("DT-003", "warning", False, f"{self.label}: {at} is pulled up to {self.net_name(up[0])}, {up[1]:g} V, by {c['reference']}, and takes at most {hi:g} V",
                                      f"{why} Nothing on the net keeps the voltage lower.", f"Move {c['reference']} to a supply of at most {hi:g} V, or add a resistor to ground.",
                                      impact, [net, far], page[severity], [c["reference"]])]
        return []

    def level_high(self, pin, at, net):
        """An input that counts as high from a share of the chip's supply, driven by a part with a lower supply."""
        from gate_checks import _named_volts
        high = pin.get("high")
        if not high or not net or self.w.level(net):
            return []
        from part_limits import _USB_PD, _from_usb
        rail = next((v for name, n in self.pins.values() if n and kicad_symbols._words(high["of"]) & kicad_symbols._words(name)
                     and (v := _named_volts(self.w, n) or (_from_usb(self.w, n) and not any(c["type"] == "ic" and _USB_PD.search(f"{c.get('value')} {c.get('mpn')}") for c in self.ctx.components) and (n, 5.0)))), None)
        if not rail:
            return []
        nets = [net] + [far for c, _, _ in self.w.on(net, self.ref) if c["type"] == "resistor" and (far := self.w.far(c["reference"], net)) and far != net]
        if any(self.w.level(n) == "positive" for n in nets[1:]) or any(c["type"] in ("transistor", "diode") for n in nets for c, _, _ in self.w.on(n, self.ref)):
            return []                                                   # a pull-up, a level shifter of single parts or a diode in the chip's supply
        drivers = {}
        for n in nets:
            for c, _, kind in self.w.on(n, self.ref) if not self.w.level(n) else ():
                if c["type"] == "ic" and kind not in ("input", "power_in"):
                    volts = [v[1] for name, m in self.w.pins(c["reference"]).values() if m and self.w.level(m) == "positive" and (v := _named_volts(self.w, m))]
                    most = max(volts, default=None)
                    drivers[c["reference"]] = min(most or 3.3, 3.3) if _THREE_VOLTS.search(f"{c.get('value')} {c.get('lib_id')}") else most
        if not drivers or None in drivers.values() or max(drivers.values()) >= high["share"] * rail[1] * 0.999:
            return []
        ref, volts = max(drivers.items(), key=lambda d: d[1])
        return [self.said("DT-003", "warning", False, f"{self.label}: {at} gets {volts:g} V from {ref}, and counts as high from {high['share'] * rail[1]:g} V",
                          f"The maker gives {high['share']:g} times {_short(high['of'], 24)} as the lowest high level, and {self.net_name(rail[0])} is {rail[1]:g} V. It often works on the bench and fails with another part or temperature.",
                          "Put a level shifter such as 74AHCT125 in the line, or lower the supply of this part.", "Data can be read wrongly", [net, rail[0]], high["page"], [ref])]

    def clock(self, net):
        """(oscillator, its supply in volts) when a clock chip drives the net and nothing on the way makes the swing smaller. A "clipped sine" part gives less than its supply."""
        from gate_checks import _named_volts
        nets = [net] + [far for c, _, _ in self.w.on(net, self.ref) if c["type"] == "resistor" and (self.ctx.parsed_values.get(c["reference"]) or 1e9) <= 100
                        and (far := self.w.far(c["reference"], net)) and not self.w.level(far)]
        if any(c["type"] == "resistor" and self.w.level(self.w.far(c["reference"], n)) == "ground" for n in nets for c, _, _ in self.w.on(n, self.ref)):
            return None
        for n in nets:
            for c, name, _ in self.w.on(n, self.ref):
                if not (c["type"] in ("oscillator", "crystal") or c["type"] == "ic" and _CLOCK_CHIP.search(f"{c.get('value')} {c.get('lib_id')} {c.get('description')}")) or not re.fullmatch(r"OUT(?:PUT)?|CLK(?:_?OUT)?|FOUT|Q", _plain(name)) or re.search(r"TCXO|clipped", f"{c.get('value')} {c.get('description')} {c.get('lib_id')}", re.I):
                    continue
                volts = []
                for pin, m in self.w.pins(c["reference"]).values():
                    if m and not self.w.level(m) and re.fullmatch(r"V(?:CC|DD|S|IN)?\+?|VDDO?|VCCO?", _plain(pin)):        # behind a bead or a small resistor
                        m = next((far for b, _, _ in self.w.on(m, c["reference"]) if (b["type"] in ("ferrite_bead", "inductor") or b["type"] == "resistor" and (self.ctx.parsed_values.get(b["reference"]) or 1e9) <= 100)
                                  and (far := self.w.far(b["reference"], m)) and self.w.level(far) == "positive"), m)
                    if m and self.w.level(m) == "positive" and (v := _named_volts(self.w, m)):
                        volts.append(v[1])
                if volts:
                    return c["reference"], max(volts)
        return None

    def reset_time(self, pin, at, net):
        """A resistor to the supply and a capacitor to ground hold a reset pin low after power-up. A logic input counts as high from about 60 % of the supply, after one R times C."""
        wanted = pin.get("reset")
        if not wanted or self.w.level(net):
            return []
        parts = self.w.on(net, self.ref)
        if len(parts) == 1 and parts[0][0]["type"] == "resistor" and (self.ctx.parsed_values.get(parts[0][0]["reference"]) or 1e9) <= 10e3 and (far := self.w.far(parts[0][0]["reference"], net)) and not self.w.level(far):
            net, parts = far, [p for p in self.w.on(far) if p[0]["reference"] != parts[0][0]["reference"]]        # a resistor before the pin
        # with nothing plugged in, a header leaves the time to the resistor and the capacitor
        if any(c["type"] not in ("resistor", "capacitor", "switch", "test_point", "diode", "connector") for c, _, _ in parts):
            return []                                                   # another chip or a transistor holds it
        def value(kind, level):
            return [(c["reference"], self.ctx.parsed_values.get(c["reference"])) for c, _, _ in parts if c["type"] == kind and self.w.level(self.w.far(c["reference"], net)) == level]
        up, down = value("resistor", "positive"), value("capacitor", "ground")
        if not up or not down or not all(v for _, v in up + down) or sum(v for _, v in down) < 1e-9 and any(c["type"] == "connector" for c, _, _ in parts):
            return []                                                   # below 1 nF at a plug it is there against static, and the other board resets
        ms = 1000 * sum(v for _, v in down) / sum(1 / v for _, v in up)
        if ms * 1.5 >= wanted["ms"]:
            return []
        refs = [r for r, _ in up + down]
        ohms = 1 / sum(1 / v for _, v in up)
        return [self.said("DT-005", "warning", False, f"{self.label}: {at} is low for only about {ms:.2g} ms after power-up, and needs {wanted['ms']:g} ms",
                          f"{', '.join(refs)} give {_amount(ohms, 'resistor')} times {_amount(sum(v for _, v in down), 'capacitor')}. The supply has to be steady before this time counts, so a slow supply makes it shorter still.",
                          f"Use a capacitor of at least {_amount(2 * wanted['ms'] / 1000 / ohms, 'capacitor')} or a reset chip.", "The chip may start in an undefined state", [net], wanted["page"], refs)]

    def start(self, pin, at, net):
        want = pin.get("start")
        if not want:
            return []
        wrong, right = ("ground", "positive") if want == "high" else ("positive", "ground")
        level = self.w.level(net)
        pulls = [(c["reference"], self.w.level(self.w.far(c["reference"], net))) for c, _, _ in self.w.on(net, self.ref) if c["type"] == "resistor"]
        by = next((r for r, lv in pulls if lv == wrong), None)
        if level != wrong and (not by or level or any(lv == right for _, lv in pulls)):
            return []
        word = "low" if want == "high" else "high"
        must = f"has to be {want} for loading a program" if "download mode" in str(pin.get("why")) else f"must be {want}"
        return [self.said("DT-005", "error" if level == wrong else "warning", level == wrong, f"{self.label}: {at} is held {word} at power-up" + (f" by {by}" if by else "") + f", and {must}",
                          _short(pin.get("why"), 200) or f"The chip reads this pin when it starts and needs it {want}.", f"Pull the pin {want}, or use another pin for this signal.",
                          "The chip can start in the wrong mode", [net], pin["page"], [by] if by else ())]

    def needs(self, pin, at, net, states):
        out = []
        for need in pin.get("needs") or ():
            kind, span = need["part"], _span(need)
            ends = _far_side(self.w, self.comp, need, net)
            found, elsewhere = {}, False
            for n in _behind(self.w, net, self.ref) if net else ():
                for c, _, _ in self.w.on(n, self.ref):
                    if c["type"] == kind == "capacitor" and len(self.w.pins(c["reference"])) > 2:      # an array: which pins belong together is not known
                        if any(m != n and ends(m) for _, m in self.w.pins(c["reference"]).values() if m):
                            found[c["reference"]] = None
                    elif c["type"] == kind and (far := self.w.far(c["reference"], n)):
                        if ends(far):
                            found[c["reference"]] = self.ctx.parsed_values.get(c["reference"])
                        else:                                           # a second resistor or a switch can follow
                            elsewhere |= kind != "capacitor" and not self.w.level(far)
            to = {"ground": " to ground", "supply": " to a supply", "any": ""}.get(need["to"], f" to pin {_short(need['to'], 24)}")
            word = "coil" if kind == "inductor" else kind
            if not found and elsewhere:
                continue
            if not found:
                if kind == "resistor" and need["to"] in ("ground", "supply") and need["to"] in states and "signal" not in states:
                    continue                                            # straight on it: what the pin may be on is said by "on"
                out.append(self.said("DT-004", "warning" if kind == "capacitor" else "error", False, f"{self.label}: {at} has no {word}{to}" + (f"; the datasheet asks for {span}" if span else ""),
                                     _short(pin.get("why"), 200) or f"The datasheet shows a {word} from this pin{to}.", f"Add the {word}" + (f" of {span}" if span else "") + ", close to the pin.",
                                     "The chip may not work reliably", [net], pin["page"]))
                continue
            values = [v for v in found.values() if v]
            if not values or len(values) < len(found):
                continue
            total = sum(values) if kind == "capacitor" else 1 / sum(1 / v for v in values)
            lo, hi = (_number(need.get(k), kind) for k in ("min", "max"))
            if lo and total < lo * 0.8 or hi and total > hi * 1.25:
                out.append(self.said("DT-004", "warning", True, f"{self.label}: {', '.join(sorted(found)[:4])} at {at} {'give' if len(found) > 1 else 'gives'} {_amount(total, kind)}, the datasheet asks for {span}",
                                     _short(pin.get("why"), 200) or f"The value of the {word} at this pin is outside the datasheet's.", f"Choose {span}.",
                                     "The chip may not work as its maker says", [net], pin["page"], sorted(found)))
        return out


def check_pin_sheets(ctx, w):
    sheets, out, seen, without = sheets_for(ctx), [], set(), {}
    for comp in ctx.components:
        ref = comp["reference"]
        if ref in seen or not is_fitted(comp) or comp["type"] in ("resistor", "capacitor", "inductor", "connector", "test_point", "mounting_hole") or len(w.pins(ref)) < 3:
            continue
        seen.add(ref)
        fits = [s for s in sheets if matches(s, comp)]
        said = set()
        for sheet in fits:
            board = _Board(ctx, w, comp, sheet)
            for f in () if board.module else board.check():
                key = (f["rule_id"], f["severity"], tuple(f["nets"]), f["summary"].partition(" and must")[0].partition(", and takes")[0])
                if " has no capacitor to ground" in f["summary"]:                       # one capacitor serves every pin on the net
                    key = (f["rule_id"], f["severity"], tuple(f["nets"]), "no capacitor")
                if key not in said:
                    said.add(key)
                    out.append(f)
        if not fits and comp["type"] == "ic":
            without.setdefault(_names(comp)[0] or "?", []).append(comp)
    if without:
        first = next(iter(without.values()))[0]
        names = [f"{(c[0].get('mpn') or c[0].get('value') or c[0]['reference'])} ({', '.join(x['reference'] for x in c[:4])})" for c in without.values()]
        out.append(make_finding(
            detector="check_pin_sheets", rule_id="DT-006", category="wiring", severity="info", confidence="deterministic", evidence_source="topology",
            summary=f"{len(without)} chip{'s have' if len(without) > 1 else ' has'} no pin sheet yet: {', '.join(names[:12])}" + (f" and {len(names) - 12} more" if len(names) > 12 else ""),
            description="Without a pin sheet the scripts cannot compare these chips with their datasheets: " + ", ".join(names) + ".", components=[first["reference"], *[c[0]["reference"] for c in list(without.values())[1:]]], nets=[],
            recommendation="Fill in a pin sheet for each from its datasheet (pin_sheets.py forms), and run the check again.", report_section="Pin sheets", impact="",
            provenance=make_provenance("pin_sheet", "deterministic", [first["reference"]]), schema_era="v1.4", source=ctx.source))
    return out


# --- command line --------------------------------------------------------------------------------------------------

def forms(schematic, folder):
    """One empty form for each kind of chip without a sheet, with its pins and what they are on now."""
    result = json.loads(Path(schematic).read_text(encoding="utf-8"))
    folder = Path(folder)
    sheets, pins, written = [*read_folder(folder), *_shipped()], {}, []
    for net, data in result["nets"].items():
        for p in data["pins"]:
            pins.setdefault(p["component"], {})[str(p["pin_number"])] = p.get("pin_name") or ""
    for comp in result["components"]:
        if comp["type"] != "ic" or not is_fitted(comp) or len(comp.get("pins") or pins.get(comp["reference"], {})) < 3 or any(matches(s, comp) for s in sheets):
            continue
        own = {str(p["number"]): p.get("name") or "" for p in comp.get("pins") or []} | pins.get(comp["reference"], {})
        name = _names(comp)[0]
        name = name.replace("*", "")
        path = folder / f"{name[:60]}.json"
        if len(name) < 4 or path.exists():
            continue
        package = re.escape(str(comp.get("footprint") or "").rpartition(":")[2])
        sheet = {"part": str(comp.get("mpn") or comp.get("value") or name), "match": [name + "*"], "package": package, "source": "", "url": "",
                 "pins": [{"number": n, "name": re.sub(r"[~{}]", "", own[n]), "page": 0} for n in sorted(own, key=lambda x: (len(x), x))]}
        folder.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(sheet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        written.append(path.name)
        sheets.append({**sheet, "match": sheet["match"]})
    return written


def main(argv):
    if len(argv) == 3 and argv[0] == "forms":
        try:
            written = forms(argv[1], argv[2])
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
            print(f"{argv[1]} cannot be read as the result of analyze_schematic.py: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2
        print(f"{len(written)} forms in {argv[2]}: {', '.join(written)}" if written else "Every chip has a sheet or a form.")
        return 0
    if len(argv) == 2 and argv[0] == "check":
        bad = 0
        if not any(Path(argv[1]).glob("*.json")):
            print(f"{argv[1]} is not a folder with pin sheets.", file=sys.stderr)
            return 2
        for path in sorted(Path(argv[1]).glob("*.json")):
            try:
                found = problems(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError, RecursionError, OverflowError) as exc:
                found = [str(exc)[:200]]
            bad += bool(found)
            print(f"{path.name}: " + ("; ".join(found[:8]) if found else "ok"))
        return 1 if bad else 0
    print(__doc__)
    return 0 if argv in (["-h"], ["--help"]) else 2


if __name__ == "__main__":
    from kicad_core.cli import utf8_stdio
    utf8_stdio()
    sys.exit(main(sys.argv[1:]))
