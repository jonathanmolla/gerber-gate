"""Pins of the symbol against the pads of the footprint, and one connector whose pin order everybody shares.

PN-004  pads that a symbol does not have, so they connect to nothing; pins that have no pad; the pad of a TP4056 on another net than ground
PN-005  pins called D, G and S on a footprint whose pads are numbered
PN-006  a diode symbol with two pins on a footprint with three pads
XP-007  Qwiic or STEMMA QT connector with its pins in another order

The order of the small JST SH connector of Qwiic and STEMMA QT is 1 ground, 2 supply, 3 SDA, 4 SCL (Adafruit, "Introducing Adafruit STEMMA QT",
technical specs). The pad under a TP4056 goes to ground or stays open (Top Power TP4056 data sheet: "need connect GND or impending"). In SOT-23 the single diodes use pads 1 and 3 (BAT54, BAS16, BAS70, BZX84: 1 anode, 3 cathode; Nexperia BAT54 series data sheet).
"""

from __future__ import annotations

import re

from detector_helpers import is_fitted
from finding_schema import make_finding, make_provenance

_EMPTY = re.compile(r"N\.?C\.?\d*|DNC|NU|RESERVED|RSVD|", re.I)
_EXPOSED = re.compile(r"-1EP|_EP\d|\bEP\b|EXPOSED|THERMAL", re.I)


def _clean(name):
    return re.sub(r"[{}~\s]", "", name or "").upper()


def _finding(ctx, comp, severity, summary, why, fix, impact, rule="PN-004", others=()):
    return make_finding(
        detector="check_missing_pads", rule_id=rule, category="wiring", summary=summary, description=why, severity=severity,
        confidence="heuristic" if severity == "warning" else "deterministic", evidence_source="topology",
        components=[comp["reference"], *others], nets=[], recommendation=fix, report_section="Missing pads", impact=impact,
        provenance=make_provenance("missing_pads", "heuristic", [comp["reference"]]), schema_era="v1.4", source=ctx.source)


# KiCad's own libraries for parts: their pads have numbers. In a library of the maker the pads may well be called D, G and S.
_KICAD_LIBRARY = re.compile(r"(?:Package_[A-Za-z_]+|TO_SOT_Packages_(?:SMD|THT)|Housings_\w+|Diode_(?:SMD|THT)|LED_(?:SMD|THT))")
_THREE_PADS = re.compile(r"(?:SOT-(?:23|323|523|723|416|346)|SC-(?:59|70|75))(?:_Handsoldering|-3)?", re.I)
_DOUBLE_DIODE = re.compile(r"BAV\d\d|BAW\d\d|BA[ST]\d\d[-_ ]?0?[456ACSWT]", re.I)


def _letters(ctx, w):
    """One finding for all parts with the same trouble."""
    from gate_checks import _label
    found = {}
    for comp in ctx.components:
        library, _, footprint = (comp.get("footprint") or "").partition(":")
        pins = w.pins(comp["reference"])
        if comp["type"] in ("transistor", "ic", "diode", "led") and is_fitted(comp) and len(pins) > 1 and _KICAD_LIBRARY.fullmatch(library) and all(re.fullmatch(r"[A-Za-z]{1,6}[+-]?\d?", n) for n in pins) \
                and not re.search(r"BGA|CSP", footprint, re.I) and not any(re.fullmatch(r"A\d+", n) for n in pins):          # A1, B2: a grid, also on some LGA and QFN
            found.setdefault(comp["reference"], comp)
    if not found:
        return []
    first, *rest = found.values()
    refs = list(found)
    few = ", ".join(refs[:10]) + (f" and {len(refs) - 10} more" if len(refs) > 10 else "")
    names = "/".join(sorted(w.pins(first["reference"])))
    return [_finding(ctx, first, "error", f"The pins of {few} have letters as numbers ({names[:40]}), and the pads of the footprint have numbers: nothing gets connected",
                     f"KiCad joins a pin and a pad when their numbers are the same. The symbol of {_label(first)} has pins {names[:60]}, and the footprint {first['footprint']} has pads 1, 2, 3 and so on.",
                     "Use the symbol made for the exact part, or set the pin numbers from the datasheet. The order of the pins differs between parts in the same package.", "These parts stay unconnected on the board", "PN-005",
                     refs[1:])]


def _two_of_three(comp, pins, label):
    package = (comp.get("footprint") or "").rpartition(":")[2]
    if comp["type"] not in ("diode", "led") or not _THREE_PADS.fullmatch(package) or set(pins) != {"1", "2"}:
        return None
    double = bool(_DOUBLE_DIODE.search(str(comp.get("value") or "")))
    return ("warning" if double else "error", ("Possible: " if double else "") + f"The symbol of {label} has two pins, and its footprint {package} has three pads: pad 3 stays open",
            ("This part holds two diodes, and pad 3 is where they meet." if double else "A single diode in this package uses pads 1 and 3 (BAT54: 1 anode, 3 cathode), and pad 2 is empty.") + " The symbol only has pins 1 and 2.",
            "Use the symbol made for the exact part (KiCad has BAT54, BAV99 and others), or a package with two pads.", "The diode does nothing, or works the wrong way round", "PN-006")


def _qwiic(ctx, w, comp, pins, label):
    text = " ".join(str(comp.get(k) or "") for k in ("value", "lib_id", "description")).upper()
    if not re.search(r"QWIIC|STEMMA[-_ ]?QT", text) or not re.search(r"JST_SH|SM04B|BM04B", (comp.get("footprint") or "").upper()) or not {"1", "2", "3", "4"} <= set(pins):
        return None

    def role(num):
        name, net = pins[num]
        if (level := w.level(net)) in ("ground", "positive"):
            return level
        return next((k for k in ("SDA", "SCL") for t in (name, net) if re.search(rf"(?<![A-Z]){k}(?![A-Z])", (t or "").upper().replace("_", " "))), None)
    got = [role(n) for n in "1234"]
    right = ["ground", "positive", "SDA", "SCL"]
    if "ground" not in got or sum(g is not None for g in got) < 3 or sum(g is not None and g != r for g, r in zip(got, right)) < 2:
        return None
    say = {"ground": "ground", "positive": "supply", None: "?"}
    return ("error", f"{label or comp['reference']} has the pins of its Qwiic / STEMMA QT connector in another order: {', '.join(say.get(g, g) for g in got)} instead of ground, supply, SDA, SCL",
            "All modules and cables of this system use pin 1 for ground, 2 for the supply, 3 for SDA and 4 for SCL.", "Swap the pins in the symbol and update the board.",
            "The supply reaches the wrong pins, and a module that is plugged in can be destroyed", "XP-007")


def check_missing_pads(ctx, w):
    from gate_checks import _label
    out, seen = _letters(ctx, w), set()
    for comp in ctx.components:
        ref = comp["reference"]
        if ref in seen or not is_fitted(comp) or comp["type"] not in ("ic", "connector", "diode", "led"):
            continue
        seen.add(ref)
        pins = w.pins(ref)
        out += [_finding(ctx, comp, *hit) for hit in (_two_of_three(comp, pins, _label(comp)), _qwiic(ctx, w, comp, pins, ref)) if hit]
        if comp["type"] in ("diode", "led"):
            continue
        if comp["type"] == "connector":
            if found := _half_usb_c(comp, pins):
                out.append(_finding(ctx, comp, *found(_label(comp))))
            continue
        if found := _pin_without_pad(comp, pins) or _charger_pad(w, comp, pins):
            out.append(_finding(ctx, comp, *found(_label(comp))))
            continue
        known = w.any_package(comp)
        if not known and (pad := _pad_underneath(comp, pins)):
            out.append(_finding(ctx, comp, *pad(_label(comp))))
        if not known or len(pins) < 5:
            continue
        numbers = set(known["pins"])
        same = [n for n in numbers & set(pins) if _clean(pins[n][0]) == _clean(known["pins"][n])]
        missing = sorted((n for n in numbers - set(pins) if not _EMPTY.fullmatch(_clean(known["pins"][n]))), key=lambda n: (len(n), n))
        if not missing or set(pins) - numbers or len(same) * 10 < len(pins) * 6 or len(missing) > max(2, len(pins) // 6):
            continue                                                    # another package or another variant
        listed = ", ".join(f"{n} ({known['pins'][n]})" for n in missing[:5])
        plural = len(missing) > 1
        out.append(_finding(ctx, comp, "warning", f"Possible: the symbol of {_label(comp)} lacks pin{'s' * plural} {listed}, which KiCad's symbol for this part has",
                            f"KiCad's {known['library']}:{known['name']} has {len(numbers)} pins and the symbol here {len(pins)}. A pad that the symbol does not have gets no net on the board: the pad under the chip is then not on ground and not cooled.",
                            "Look at the pin table of the datasheet, add the missing pins to the symbol and choose the footprint that has these pads.", "The chip may overheat or not work"))
    return out


# Parts that hobby boards use a lot and that only come with a pad underneath: KiCad's library has them as TP4056-42-ESOP8
_ALWAYS_A_PAD = re.compile(r"^TP4056(?![0-9])(?!.*(?:MODULE|BOARD|BREAKOUT))", re.I)


def _pin_without_pad(comp, pins):
    """KiCad's footprint names say how many pads there are: SOIC-8 without 1EP has no pad 9."""
    library, _, package = (comp.get("footprint") or "").partition(":")
    m = re.match(r"(?:[A-Z]*SO|SOIC|[A-Z]*SOP|[A-Z]*Q?FN|[A-Z]*SON|[A-Z]*QFP)-(\d+)(?=_|$)", package)
    if not library.startswith("Package_") or not m or len(pins) <= int(m[1]) or re.search(r"\dEP|EP\d|ThermalVias|Pad|WSON-16_3\.3x1\.35", package):      # the last one has a pad 17
        return None
    more = sorted((n for n in pins if n.isdigit() and int(n) > int(m[1])), key=int)
    if not more or len(more) > 4 or len(pins) > int(m[1]) + 4:
        return None
    elsewhere = {net for n, (_, net) in pins.items() if n not in more}
    alone = [n for n in more if pins[n][1] and pins[n][1] not in elsewhere]
    if not alone and not _ALWAYS_A_PAD.match(str(comp.get("value") or "")):
        return None                                                     # another pin makes the same connection, and many chips come without the pad as well
    listed = ", ".join(f"{n} ({pins[n][0]})" if pins[n][0] not in ("", "~", n) else n for n in more)
    return lambda label: ("error" if alone else "warning", f"The footprint of {label} has no pad for pin{'s' * (len(more) > 1)} {listed}",
                          f"The footprint {package} has {m[1]} pads and the symbol has {len(pins)} pins. The highest number is usually the pad under the chip, which carries the heat away and is often its ground.",
                          "Choose the footprint with that pad (its name has 1EP in it), or the package that the symbol was drawn for.", "The chip is not connected to this net at all" if alone else "The chip overheats")


def _charger_pad(w, comp, pins):
    if not _ALWAYS_A_PAD.match(str(comp.get("value") or "")) or "9" not in pins or w.level(pins["9"][1]) != "positive":
        return None
    net = pins["9"][1].rpartition("/")[2]
    return lambda label: ("error", f"The pad under {label} is on {net}, and it may only go to ground or stay open", "The data sheet asks for ground or no connection. The pad is joined to the ground side of the chip inside.",
                          "Connect pin 9 to ground, with a copper area and vias for the heat.", "The supply is shorted through the chip")


def _pad_underneath(comp, pins):
    """The footprint has a pad under the chip that the symbol does not have, or the footprint lacks one that the part has."""
    package = (comp.get("footprint") or "").rpartition(":")[2]
    m = re.search(r"-(\d+)-1EP(?![A-Z0-9])", package)
    names = {_clean(n) for n, _ in pins.values()}
    if m and set(pins) == {str(i) for i in range(1, int(m[1]) + 1)} and not names & {"EP", "PAD", "EPAD", "THPAD", "THERMAL"}:
        pad = str(int(m[1]) + 1)
        return lambda label: ("warning", f"Possible: the pad under {label} (pad {pad}) is not in the symbol, so it connects to nothing",
                              f"The footprint {package} has {pad} pads and the symbol {m[1]} pins. On most chips this pad carries the heat away and must be on ground; on some it is the ground pin itself, and on a few it must stay open.",
                              f"Look up the exposed pad in the datasheet, add pin {pad} to the symbol and connect it as the datasheet says.", "The chip may overheat or have a poor ground")
    if _ALWAYS_A_PAD.match(str(comp.get("value") or "")) and package and not re.search(r"EP|E-?S?SOP|[HP]SOP|PAD|PP|DDA|MODULE|BOARD|HEADER|SOCKET", package.upper()) and len(pins) <= 8 and not any(re.match(r"(?:IN|OUT|B)[+-]$", n or "") for n, _ in pins.values()):
        return lambda label: ("warning", f"The footprint of {label} has no pad for the heat under the chip", f"{label} comes in a package with a pad underneath (KiCad's symbol TP4056-42-ESOP8). "
                              f"The footprint {package} has none, so the chip loses its cooling and lowers the charging current when it gets hot.",
                              "Use the footprint Package_SO:SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.29x3mm or the one of the maker, with the pad on ground.", "The charger overheats")
    return None


def _half_usb_c(comp, pins):
    """A USB-C socket whose symbol has the data contacts of one side only."""
    text = " ".join(str(comp.get(k) or "") for k in ("value", "lib_id", "footprint", "description")).upper()
    if not re.search(r"USB[-_ ]?C|TYPE[-_ ]?C", text):
        return None
    contacts = {x for num, (name, _) in pins.items() for t in (num, name) for x in re.findall(r"(?<![A-Z0-9])([AB](?:1[0-2]|[1-9]))(?![0-9])", (t or "").upper().replace("_", " "))}
    side = "A" if {"A6", "A7"} <= contacts else "B" if {"B6", "B7"} <= contacts else None
    other = {"A": "B", "B": "A"}.get(side)
    if not side or {f"{other}6", f"{other}7"} & contacts or sum(_clean(n) in ("D+", "D-", "DP", "DM", "DP1", "DP2", "DN1", "DN2") for n, _ in pins.values()) > 2:
        return None
    return lambda label: ("warning", f"The symbol of {label} has the USB data contacts of one side only ({side}6 and {side}7)",
                          f"A USB-C plug fits both ways round, so the socket has the data pair twice: {side}6 and {side}7, and {other}6 and {other}7. The symbol lacks the second pair, so nothing connects those pads.",
                          f"Use KiCad's symbol Connector:USB_C_Receptacle_USB2.0_16P, and join A6 with B6 and A7 with B7.", "USB works with the plug one way round and not the other")
