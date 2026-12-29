"""KiCad's own symbol library, when KiCad is installed, as a reference for pin numbers.

Many wrong boards come from a home-made or downloaded symbol whose pin numbers belong to another package.
KiCad's library has over 20,000 parts with checked pin numbers and the footprints they fit.
GERBER_GATE_SYMBOLS names another folder; empty turns the comparison off.
"""
from __future__ import annotations

import copy
import fnmatch
import functools
import glob
import os
import re

from kicad_core.sexp import find_all, find_first, parse

_HEAD = re.compile(rb'\n(?:\t|  )\(symbol "([^"\n]+)"')
_LONGEST_SUFFIX = 5         # letters of packing and temperature that a part number may have after KiCad's name


def folder() -> "str | None":
    named = os.environ.get("GERBER_GATE_SYMBOLS")
    if named is not None:
        return named if named and os.path.isdir(named) else None
    places = [os.environ.get(f"KICAD{v}_SYMBOL_DIR") for v in (11, 10, 9, 8, 7, 6)]
    from kicad_drc import find_cli
    if cli := find_cli():
        top = os.path.dirname(os.path.dirname(os.path.realpath(cli)))
        places += [os.path.join(top, "share", "kicad", "symbols"), os.path.join(top, "SharedSupport", "symbols")]
    places += ["/usr/share/kicad/symbols", "/usr/local/share/kicad/symbols"]
    return next((p for p in places if p and os.path.isdir(p)), None)


def library_names() -> "set[str] | None":
    where = folder()
    return {os.path.basename(p)[:-10] for p in glob.glob(os.path.join(glob.escape(where), "**", "*.kicad_sym"), recursive=True)} if where else None


def _fits(name: str, wanted: str) -> "int | None":
    """How many letters *wanted* has after KiCad's *name*, whose small x stands for any letter; None when it does not fit."""
    if len(name) < 5 or len(wanted) < len(name) or len(wanted) - len(name) > _LONGEST_SUFFIX:
        return None
    if any(a != "x" and a.upper() != b for a, b in zip(name, wanted)):
        return None
    rest = wanted[len(name):]
    # TPS63070 is no TPS630701: a digit that goes on is another part
    return None if rest and (rest[0].isdigit() and name[-1].isdigit() or not re.fullmatch(r"[A-Z0-9/#+.,-]+", rest)) else len(rest)


def find(wanted: "set[str]", where: "str | None" = None) -> "dict[str, list[dict]]":
    """{part number: [KiCad symbols that fit it, the closest name first]}, each with name, pins {number: name},
    alternates {number: [names]} and footprints (patterns)."""
    return copy.deepcopy(_find(frozenset(wanted), where or folder()))


@functools.lru_cache(maxsize=64)
def _find(wanted, where):
    wanted = {w for w in wanted if w and len(w) >= 5}
    if not where or not wanted:
        return {}
    firsts = {w[:2] for w in wanted}
    hits: "dict[str, list]" = {}
    for path, begins in _first_letters(where):
        if begins is not None and not firsts & begins:
            continue
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            continue
        heads = list(_HEAD.finditer(data))
        at = {}
        for i, m in enumerate(heads):
            at[m[1].decode("utf-8", "replace")] = (m.start() + 1, heads[i + 1].start() if i + 1 < len(heads) else len(data))
        for name in at:
            if len(name) < 5 or "x" not in name[:2] and name[:2].upper() not in firsts:
                continue
            for w in wanted:
                if (rest := _fits(name, w)) is not None and (sym := _symbol(data, at, name)):
                    hits.setdefault(w, []).append((rest, name.count("x"), {"name": name, "library": os.path.basename(path)[:-10], **sym}))
    return {w: [s for *_, s in sorted(rows, key=lambda r: r[:2])] for w, rows in hits.items()}


@functools.lru_cache(maxsize=4)
def _first_letters(where):
    """[(library file, the first two letters of its symbols)], None when a name begins with a placeholder, which fits any search."""
    out = []
    for path in sorted(glob.glob(os.path.join(glob.escape(where), "**", "*.kicad_sym"), recursive=True)):
        try:
            with open(path, "rb") as f:
                names = [m[1].decode("utf-8", "replace")[:2] for m in _HEAD.finditer(f.read())]
        except OSError:
            continue
        out.append((path, None if any("x" in n for n in names) else {n.upper() for n in names}))
    return out


def _symbol(data: bytes, at: dict, name: str) -> "dict | None":
    pins, alternates, patterns = {}, {}, None
    for _ in range(4):                                  # a symbol may extend another one of the same file
        a, b = at[name]
        text = data[a:b].decode("utf-8", "replace").rstrip()
        while text.count("(") < text.count(")") and text.endswith(")"):         # the library's own closing bracket
            text = text[:-1].rstrip()
        try:
            node = parse(text)
        except Exception:
            return None
        if patterns is None:
            patterns = next((str(p[2]).split() for p in find_all(node, "property") if len(p) > 2 and p[1] == "ki_fp_filters"), None)
        for unit in find_all(node, "symbol"):
            for pin in find_all(unit, "pin"):
                num, nm = find_first(pin, "number"), find_first(pin, "name")
                if num and nm:
                    pins[str(num[1])] = str(nm[1])
                    alternates[str(num[1])] = [str(x[1]) for x in find_all(pin, "alternate")]
        base = find_first(node, "extends")
        if pins or not base or str(base[1]) not in at:
            break
        name = str(base[1])
    return {"pins": pins, "alternates": alternates, "footprints": patterns or []} if pins else None


def for_footprint(symbols: "list[dict]", footprint: str) -> "dict | None":
    """The closest symbol made for this footprint. Another package can have other pin numbers, so without one there is no reference."""
    full, name = (footprint or ""), (footprint or "").rpartition(":")[2]
    return next((s for s in symbols if name and any(fnmatch.fnmatch((full if ":" in p else name).upper(), p.upper()) for p in s["footprints"])), None)


_ALIAS = {"GATE": "G", "DRAIN": "D", "SOURCE": "S", "BASE": "B", "COLLECTOR": "C", "EMITTER": "E", "VSS": "GND", "NRST": "RESET", "RST": "RESET", "NRESET": "RESET",
          "VO": "VOUT", "OUT": "VOUT", "OUTPUT": "VOUT", "VI": "VIN", "IN": "VIN", "INPUT": "VIN"}


def _words(name: str) -> "set[str]":
    out = set()
    for w in re.split(r"[/\s,]+", re.sub(r"[~{}]", "", name or "").upper()):
        w = re.sub(r"^(?:GPIO|IO)_?(?=\d)", "GPIO", w).replace("_", "")
        if w and w not in ("NC", "DNC", "-", "+"):
            out.add(_ALIAS.get(w, w))
    return out


def moved_pins(own: "dict[str, str]", reference: "dict[str, str]") -> "list[tuple[str, str, str, str]]":
    """(number, own name, KiCad's name there, KiCad's number for the own name) for each pin whose name KiCad has
    at another number. Names that KiCad does not use say nothing."""
    ref = {num: _words(n) for num, n in reference.items()}
    out = []
    for num, name in own.items():
        mine = _words(name)
        if not mine or num not in ref or not ref[num] or mine & ref[num]:
            continue
        there = [n for n, ws in ref.items() if mine & ws]
        if there:
            out.append((num, re.sub(r"[~{}]", "", name), re.sub(r"[~{}]", "", reference[num]), there[0]))
    return out
