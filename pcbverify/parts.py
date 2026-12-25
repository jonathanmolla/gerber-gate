"""What each part is, and whether the circuit around it respects its datasheet.

LIBRARY holds only figures read in the maker's own document. references/rules.md names the document and page of each entry.
A part that is not in it is reported as not checked; nothing is assumed about it.
"""
import json
import math
import os
import re
from pathlib import Path

from .checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS, Check
from .gates.common import PART_NUMBER
from .network import value

KNOWN, TYPICAL, ASSUMED, UNKNOWN = "known", "typical", "assumed", "unknown"

# volts: operating range of the supply pins named in 'pins'. ma: peak supply current. most: absolute limit of the current into the supply pins, so the real
# current is below it. needs: what the supply must be able to deliver. decouple: the maker asks for 100 nF at each supply pin.
# cin and cout: farads its maker asks for; example: they are only from a typical circuit; effective: what must be left under voltage; top: farads it must not exceed; ceramic: no other kind will do; esr: the least and the most ohms in series with the capacitor. vm: the small capacitor at a motor driver's supply pin.
# each: (supply pin, mA, how sure) for parts whose supply pins have their own figures. inside: which of those pins the figure for the whole chip covers. typ: a typical figure, where the maker gives no maximum. eff: the lowest
# efficiency on the maker's curves, and the output voltage from which it holds. limit: the pin whose resistor sets the current limit, volts per ohm of that resistor, its
# range in kohm, and how far the real limit may lie above that (share, or at least so many mA).
ESP = {"pins": r"^(3v3|vdd\w*|vcc)$", "needs": 500, "decouple": True, "keepout": True}
STM = {"pins": r"^vdd(_?\d+|a)?$", "decouple": True}
WEAKER = 0.863            # 4.75 V / 5.5 V: a supply below this share of another one's voltage cannot reach it, even if it is 10% high and the other 5% low
OPEN_FEED = 10.0          # ohm: a smaller resistor may join two supplies, so what comes through it is not worked out
H7 = {"inside": r"^vdd(a|33_?usb)$", "each": ((r"^vdd(a|33_?usb|50_?usb)$", 100, TYPICAL), (r"^vref\+$", 4, TYPICAL), (r"^vbat$", 0.087, KNOWN))}      # the STM32H743 and H753 have the same tables
LIBRARY = [
    ("ESP32-S3", r"ESP32-?S3", {**ESP, "volts": (3.0, 3.6), "ma": 355}),
    ("ESP32-C6", r"ESP32-?C6", {**ESP, "volts": (3.0, 3.6), "ma": 354}),
    ("ESP32-C3", r"ESP32-?C3", {**ESP, "volts": (3.0, 3.6), "ma": 335, "needs": None}),
    ("ESP32", r"ESP32(?!-?[SCHP]\d)", {**ESP, "volts": (2.3, 3.6), "ma": 500}),
    ("STM32F405/407", r"STM32F40[57]", {**STM, "volts": (1.8, 3.6), "most": 240, "each": ((r"^vref\+$", 1.98, TYPICAL), (r"^vbat$", 0.011, KNOWN))}),
    ("STM32F103x8/B", r"STM32F103\w[8B]", {**STM, "volts": (2.0, 3.6), "most": 150, "each": ((r"^vref\+$", 0.44, TYPICAL), (r"^vbat$", 0.0022, KNOWN))}),
    ("STM32F103", r"STM32F103", {**STM, "volts": (2.0, 3.6), "most": 150}),
    ("STM32G071", r"STM32G071", {**STM, "volts": (1.7, 3.6), "most": 100, "each": ((r"^vref\+$", 4, TYPICAL), (r"^vbat$", 0.00225, TYPICAL))}),
    ("STM32H743", r"STM32H743", {**STM, **H7, "volts": (1.62, 3.6), "most": 620}),
    ("STM32H753", r"STM32H753", {**STM, **H7, "volts": (1.62, 3.6), "most": 620}),
    ("LAN8742A", r"LAN8742A", {"pins": r"^vdd[12]a$", "volts": (3.0, 3.6), "typ": 139, "inside": r"^vdd", "each": ((r"^vdd([12]a|io)$", 139, TYPICAL),)}),
    ("FT4232H", r"FT4232H(?!A|P)", {"pins": r"^v_?(phy|pll|regin)$", "volts": (3.0, 3.6), "each": ((r"^v_?(phy|pll)$", 60, KNOWN), (r"^v_?regin$", 150, KNOWN), (r"^v_?ccio$", 53, TYPICAL))}),
    ("TXU0304", r"TXU0304", {"pins": r"^vcc[ab]$", "volts": (1.08, 5.5), "each": ((r"^vcc[ab]$", 68, TYPICAL),)}),
    ("TCAN3414", r"TCAN3414", {"pins": r"^vcc$", "volts": (3.0, 3.6), "ma": 60}),
    ("FUSB303B", r"FUSB303B", {"pins": r"^v_?dd$", "volts": (2.85, 5.5), "each": ((r"^v_?dd$", 0.727, KNOWN), (r"^vbus_det$", 0.304, TYPICAL))}),
    ("AP22615", r"AP22615", {"pins": r"^in$", "volts": (3.0, 5.5), "limit": (r"^iset$", 6800, (1.94, 6.8), (0.25, 250))}),
    ("IS25LP01GJ", r"IS25LP01GJ", {"pins": r"^vcc$", "volts": (2.7, 3.6), "ma": 72}),
    ("93LC66B", r"93LC66B", {"pins": r"^vcc$", "volts": (2.5, 5.5), "ma": 2}),
    ("AT24CS01", r"AT24CS01", {"pins": r"^vcc$", "volts": (1.7, 5.5), "ma": 3}),
    ("INA187", r"INA187(?!\d)", {"pins": r"^(v_?s|v\+)$", "volts": (2.7, 12.0), "each": ((r"^(v_?s|v\+)$", 1.2, KNOWN), (r"^(v?in[+-]|[+-])$", 0.028, KNOWN))}),
    ("INA228", r"INA228(?!\d)", {"pins": r"^v_?s$", "volts": (2.7, 5.5), "each": ((r"^v_?s$", 1.1, KNOWN), (r"^(v?in[+-]|v_?bus)$", 0.107, KNOWN))}),
    ("TS3A4751", r"TS3A4751", {"pins": r"^vcc$", "volts": (1.65, 3.6), "ma": 0.00075}),
    ("74LVC06A", r"74LVC06A", {"pins": r"^vcc$", "volts": (1.65, 5.5), "most": 54}),
    ("IIS2MDC", r"IIS2MDC", {"pins": r"^v_?dd(io)?$", "volts": (1.71, 3.6), "typ": 1.13}),
    ("LSM6DSO32", r"LSM6DSO32", {"pins": r"^v_?dd$", "volts": (1.71, 3.6), "typ": 0.55}),
    ("LPS25HB", r"LPS25HB", {"pins": r"^v_?dd$", "volts": (1.7, 3.6), "typ": 0.625}),
    ("VEML7700", r"VEML7700", {"pins": r"^v_?dd$", "volts": (2.5, 3.6), "typ": 0.045}),
    ("TMP108", r"TMP108", {"pins": r"^v\+$", "volts": (1.4, 3.6), "typ": 0.082}),
    ("TPS62A06", r"TPS62A06(?!A)", {"pins": r"^v_?in$", "volts": (2.5, 5.5), "eff": (0.83, 1.8)}),
    ("RP2040", r"RP2040", {"pins": r"^(iovdd|vreg_vin|adc_avdd)\w*$", "volts": (1.62, 3.63), "decouple": True}),
    ("ATmega328P", r"ATMEGA328P", {"pins": r"^a?vcc\w*$", "volts": (None, 5.5), "most": 200}),
    ("MCP73833/4", r"MCP7383[34]", {"pins": r"^vdd\w*$", "volts": (3.75, 6.0), "charge": (1.0, 20.0), "cin": 1e-6, "cout": lambda ma: 1e-6 if ma <= 250 else 4.7e-6, "trickle": 0.64}),
    ("MCP73831/2", r"MCP7383[12]", {"pins": r"^vdd\w*$", "volts": (3.75, 6.0), "charge": (2.0, 67.0), "cin": 4.7e-6, "cout": lambda ma: 4.7e-6, "trickle": 0.64}),
    ("TPS7A20", r"TPS7A20", {"pins": r"^(v?in)$", "volts": (1.6, 6.0), "out_ma": 300, "drop": 0.145, "cin": 1e-6, "cout": lambda ma: 1e-6, "top": 200e-6, "esr": (None, 0.1), "vout": r"TPS7A20(\d)(\d)"}),
    ("LM1117", r"LM1117", {"pins": r"^(v?in|vi)$", "volts": (None, 15.0), "out_ma": 800, "drop": 1.2, "cout": lambda ma: 10e-6, "esr": (0.3, 22)}),
    ("AP2112", r"AP2112", {"pins": r"^(v?in|vi)$", "volts": (2.5, 6.0), "out_ma": 600, "drop": 0.4, "cin": 1e-6, "cout": lambda ma: 1e-6, "example": True}),
    ("XC6206", r"XC6206", {"pins": r"^(v?in|vi)$", "volts": (1.8, 6.0), "cout": lambda ma: 1e-6, "example": True}),
    ("NCP718", r"NCP718", {"pins": r"^(v?in|vi)$", "volts": (2.5, 24.0), "cout": lambda ma: 1e-6}),
    ("TLV1117LV", r"TLV1117LV", {"pins": r"^(v?in|vi)$", "volts": (2.0, 5.5), "cout": lambda ma: 1e-6, "ceramic": True}),
    ("TPS7B69", r"TPS7B69", {"pins": r"^(v?in|vi)$", "volts": (4.0, 40.0), "cout": lambda ma: 2.2e-6, "effective": True, "top": 100e-6, "esr": (None, 2)}),
    ("DRV8874", r"DRV8874", {"pins": r"^vm(_?\d+)?$", "volts": (4.5, 37.0), "vm": 0.1e-6}),
]
BYPASS = 5.0              # mm: how close to a motor driver's supply pin its small capacitor should be
DERATED = 0.5             # the share of its value that a ceramic capacitor may have left under voltage

# Transistors: P- or N-channel, the highest voltage between gate and source, and the pads where the datasheet shows them.
SO8 = {**dict.fromkeys("123", "S"), "4": "G", **dict.fromkeys("5678", "D")}
SOT23 = {"1": "G", "2": "S", "3": "D"}
FETS = [
    ("AO4407A", r"AO4407A", {"type": "P", "vgs": 25, "pads": SO8}),
    ("AO4407C", r"AO4407C", {"type": "P", "vgs": 25, "pads": SO8}),
    ("AO3400A", r"AO3400A", {"type": "N", "vgs": 12, "pads": SOT23}),
    ("AO3401A", r"AO3401A", {"type": "P", "vgs": 12, "pads": SOT23}),
    ("AGM60P85AP", r"AGM60P85AP", {"type": "P", "vgs": 20}),
    ("DMP4015SK3", r"DMP4015SK3", {"type": "P", "vgs": 25}),
]
# Zener diodes: the highest voltage at which they conduct.
ZENERS = [
    ("BZX84C12", r"BZX84C12(?!\d)", {"most": 12.7}),
    ("BZT585B13T", r"BZT585B13T", {"most": 13.26}),
    ("MM1Z12", r"MM1Z12(?![\dA-Z])", {"most": 12.7}),
]

# Connectors: the current one contact is rated for, mA. It carries less in any proper use.
RATED = [("JST SH", r"[SB]M\d\dB-SRSS", 1000)]

NOT_ACTIVE = {"R", "RN", "RV", "C", "L", "FB", "F", "NT", "LD", "RR", "RA", "RP", "BUS", "J", "P", "CN", "CON", "X", "Y", "JP", "SW", "S", "K", "TP", "H", "MH", "FID", "BT", "BAT", "LOGO", "G", "MP", "SJ", "SB", "ANT", "AE", "E", "TB", "USB", "LED", "SP", "LS", "MK", "XTAL", "TH", "RT", "NTC", "TC"}
PLAIN = r"(~|v|ic|u|mcu|chip|device|part|value|unknown|tbd|\?+|led\w*|conn\w*|header\w*|module|sensor|regulator|ldo|buck|opamp|npn|pnp|[np]mos\w*|mosfet|diode|transistor|usb\w*|sot-?\d+\w*|soic\w*|qfn\w*|dfn\w*|q?fp\w*)[\d_]*"


def is_part_number(text):
    """Whether a text can be looked up: letters and digits together, and not a value such as 100n or a word such as LED."""
    t = (text or "").strip()
    if re.fullmatch(r"[12](N|S[A-K])\d{3,}[\w-]*|S[KS]\d{2}\w?", t, re.I):      # 2N7002, 1N4148, 2SC1815, and the short names of Schottky diodes such as SS34
        return True
    return bool(re.search(r"\d{2}|\d[A-Za-z]|[A-Za-z]\d", t) and (len(re.findall(r"[A-Za-z]", t)) >= 2 or len(re.findall(r"\d", t)) >= 6) and len(re.sub(r"\W", "", t)) >= 5) and not re.fullmatch(PLAIN, t, re.I) \
        and not re.fullmatch(r"\d+(\.\d+)?\s?[pnumkMµR]?(F|H|Hz|V|A|ohms?|Ω)?(\W.*)?", t)


def number_of(info, row, label):
    """(part number, where it was found) from a typed label, the BOM, the part's fields or its value."""
    if label and label.get("mpn"):
        return label["mpn"], "your label"
    squash = lambda k: "".join(c for c in str(k).lower() if c.isalnum())
    for src, why in ((row, "the parts list"), (info["props"], "the part's own fields")):
        for k, v in src.items():
            if squash(k) in PART_NUMBER and str(v).strip() not in ("", "~", "-", "?", "n/a", "N/A"):
                return str(v).strip(), why
    for v, why in ((next((v for k, v in row.items() if squash(k) in ("value", "comment")), ""), "the parts list"), (info["props"].get("Value", ""), "its value")):
        if is_part_number(v):
            return v.strip(), why
    return "", ""


# Parts that a value describes fully, with the kind of value. Anything else that is fitted and is not in PLAIN_COPPER needs its part number.
BY_VALUE = {"R": "R", "RN": "R", "RA": "R", "RR": "R", "RP": "R", "RV": "R", "C": "C"}
# Sockets, switches, jumpers, test points, marks and heat sinks: no figure of theirs is used in a check. The current of a socket is asked for separately.
PLAIN_COPPER = r"(JP|TP|H|MH|MP|HS|KK|FID|NT|SW|S|SB|SJ|LOGO|G|REF)(\d|\*|$)"


def readable(ref, text):
    """The value of a resistor or capacitor in ohm or farad, or None. A bare number is ohms on a resistor and says nothing on a capacitor."""
    kind = BY_VALUE.get(re.match(r"[A-Za-z]*", ref)[0].upper())
    k, v = value(text or "")
    return v if kind and v is not None and (k == kind or k is None and kind == "R") else None


def wants(f, ref):
    """What has to be known about a part before anything is checked: "value", "part number", or "" for nothing."""
    from .supplies import connector
    nets = [net for net, _ in f.pins(ref).values()]
    if not f.fitted(ref) or len(nets) < 2 or not any(nets) or re.match(PLAIN_COPPER, ref, re.I):
        return ""
    if connector(f, ref) and not re.match(r"BA?T", ref, re.I):
        return ""
    return "value" if re.match(r"[A-Za-z]*", ref)[0].upper() in BY_VALUE else "part number"


def needed(f):
    """[{ref, wants, why}] for every part that is not known, or on which the board and the parts list disagree."""
    out = []
    for ref in sorted(f.b.info, key=natural):
        want = wants(f, ref)
        if not want:
            continue
        typed, row = f.labels.get(ref, {}), f.bom.get(ref, {})
        listed = next((str(v) for k, v in row.items() if k.strip().lower() in ("value", "comment")), "")
        why = ""
        if want == "value":
            a, b = readable(ref, f.own_value.get(ref, "")), readable(ref, listed)
            if readable(ref, f.b.parts.get(ref, "")) is None:
                why = "It has no value that can be read."
            elif "value" not in typed and a is not None and b is not None and abs(a - b) > 0.001 * max(a, b):
                why = f"The board says {f.own_value[ref]} and the parts list says {listed}."
        elif not f.name[ref]:
            why = "It has no part number."
        elif "mpn" not in typed:
            a, b = number_of(f.b.info[ref], {}, None)[0], number_of({"props": {}}, row, None)[0]
            x, y = (re.sub(r"[^A-Z0-9]", "", t.upper()) for t in (a, b))
            if x and y and is_part_number(a) and is_part_number(b) and x[:5] != y[:5] and x not in y and y not in x:
                why = f"The board says {a} and the parts list says {b}."
        if why:
            out.append({"ref": ref, "wants": want, "why": why})
    return out


def used(load):
    """The current a part uses itself, without what it passes on to other nets. A."""
    return max(0.0, load["amps"] - load.get("passed", 0))


def active(ref, info):
    """Parts whose behaviour depends on which one it is."""
    m = re.match(r"[A-Za-z]+", ref)
    p = m[0].upper() if m else ""
    n = len(info["pins"])
    return bool(p) and n > 1 and p not in NOT_ACTIVE and (p != "D" or n > 2)


def library(text, rows=LIBRARY):
    return next(((name, d) for name, pat, d in rows if re.search(r"(?<![A-Z0-9])" + pat, text, re.I)), (None, None))


# ------------------------------------------------------------ labels typed in the app

def store():
    return Path(os.environ.get("PCBVERIFY_HOME") or Path.home() / ".pcbverify") / "labels.json"


def _all():
    try:
        d = json.loads(store().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def labels(board, name):
    """What was typed for this board before. A label only counts while the part still has the same footprint."""
    rows = _all().get(name, {})
    return {r: {k: x[k] for k in ("mpn", "ma", "value") if k in x} for r, x in rows.items() if r in board.info and board.info[r]["lib"] == x.get("lib")} if isinstance(rows, dict) else {}


def save(board, name, typed):
    """Keeps {ref: {mpn, ma, value}}. An empty row removes its label."""
    all_, mine = _all(), {r: {**x, "lib": board.info[r]["lib"]} for r, x in labels(board, name).items()}
    for r, x in typed.items():
        if r not in board.info:
            raise ValueError(f"{r} is not on this board.")
        mpn, ma = str(x.get("mpn") or "").strip(), x.get("ma")
        if mpn and (len(mpn) > 60 or not re.fullmatch(r"[\w .,/+()#-]+", mpn)):
            raise ValueError(f"{r}: a part number has letters, digits and simple marks only.")
        if mpn and not is_part_number(mpn) and (not re.search(r"\d", mpn) or len(mpn) < 2 or re.fullmatch(PLAIN, mpn, re.I) or value(mpn)[0]):      # typed on purpose, so 28C256-15, 628128 or M7 will do
            raise ValueError(f"{r}: {mpn} is not a part number that can be looked up. Copy it from the part's label or order.")
        row = {"mpn": mpn} if mpn else {}
        if text := str(x.get("value") or "").strip():
            if len(text) > 20 or not re.fullmatch(r"[\w .,µΩ]+", text) or readable(r, text) is None:
                raise ValueError(f"{r}: {text} is not a value that can be read. Write it like {'100n or 4.7uF' if r[:1].upper() == 'C' else '4k7 or 10 ohm'}.")
            row["value"] = text
        if ma not in (None, ""):
            try:
                ma = float(ma)
            except (TypeError, ValueError):
                raise ValueError(f"{r}: the current must be a number in mA.") from None
            if not 0 <= ma <= 100_000:
                raise ValueError(f"{r}: the current must be between 0 and 100000 mA.")
            row["ma"] = ma
        mine.pop(r, None)
        if row:
            mine[r] = {**row, "lib": board.info[r]["lib"]}
    all_[name] = mine
    store().parent.mkdir(parents=True, exist_ok=True)
    store().write_text(json.dumps(all_, indent=1), encoding="utf-8")
    return labels(board, name)


# ------------------------------------------------------------ checks

natural = lambda s: [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", s) if x]


def table(f):
    """Every active part for the page: what it is, where that was found and whether its datasheet is built in. Also every part that is not known yet."""
    out, need = [], {x["ref"]: x for x in needed(f)}
    for r in sorted((r for r in f.b.info if active(r, f.b.info[r]) and f.fitted(r)), key=natural):
        amps = [l for x in f.rails.values() for k, l in x["loads"].items() if k == r and used(l)]
        out.append({"ref": r, "mpn": f.name[r], "from": f.name_from[r], "value": f.b.parts.get(r, ""), "package": f.b.info[r]["lib"].split(":")[-1], "pins": len(f.pins(r)), "built_in": library(f.name[r])[0] or "",
                    "ma": f.labels.get(r, {}).get("ma"), "asks": any(l["grade"] in (UNKNOWN, ASSUMED) for l in amps) and r not in f.regs, "at": [round(v, 2) for v in f.b.info[r]["at"]]})
    for r in sorted({k for x in f.rails.values() for k, l in x["loads"].items() if used(l) and not active(k, f.b.info[k])}, key=natural):      # sockets that feed something off the board
        out.append({"ref": r, "mpn": "", "from": "", "value": f.b.parts.get(r, ""), "package": f.b.info[r]["lib"].split(":")[-1], "pins": len(f.pins(r)), "built_in": "", "socket": True, "ma": f.labels.get(r, {}).get("ma"),
                    "asks": any(x["loads"][r]["grade"] in (UNKNOWN, ASSUMED) for x in f.rails.values() if r in x["loads"]), "at": [round(v, 2) for v in f.b.info[r]["at"]]})
    shown = {r["ref"] for r in out}
    for r in sorted((r for r in need.keys() | f.labels.keys() if r not in shown), key=natural):      # typed ones stay, so that they can be changed
        out.append({"ref": r, "mpn": f.name[r], "from": f.name_from[r], "value": f.b.parts.get(r, ""), "package": f.b.info[r]["lib"].split(":")[-1], "pins": len(f.pins(r)), "built_in": "", "simple": True, "ma": None, "asks": False,
                    "at": [round(v, 2) for v in f.b.info[r]["at"]]})
    for r in out:
        r.update(wants=need.get(r["ref"], {}).get("wants", ""), why=need.get(r["ref"], {}).get("why", ""), kind=wants(f, r["ref"]))
    return out


def missing(f):
    return [r for r in f.b.info if active(r, f.b.info[r]) and f.fitted(r) and not f.name[r]]


def identity(f):
    out, rows = [], [r for r in table(f) if not r.get("socket") and not r.get("simple")]
    un = [r["ref"] for r in rows if not r["mpn"]]
    if un:
        out.append(Check("circuit", f"{len(un)} of {len(rows)} chips are not identified", INCONCLUSIVE, where=", ".join(un[:12]) + (f" and {len(un) - 12} more" if len(un) > 12 else ""), xy=tuple(f.b.info[un[0]]["at"]),
                         note="Without a part number nobody can tell whether the circuit around a chip is right, so nothing that depends on these is marked as passed.", fix="Add a BOM with part numbers, or type them under Circuit and parts."))
    elif rows:
        out.append(Check("circuit", "Every chip is identified", PASS, note=f"{len(rows)} parts have a part number."))
    blank = sorted((r for r in f.b.info if re.match(r"[RCL]\d", r) and f.fitted(r) and value(f.b.parts.get(r, ""))[1] is None and value(next((v for k, v in f.bom.get(r, {}).items() if k in ("value", "comment")), ""))[1] is None and not f.name[r]), key=natural)
    if blank:
        out.append(Check("circuit", f"{len(blank)} resistors, capacitors or inductors have no value", INCONCLUSIVE, where=", ".join(blank[:12]), note="Their effect on the circuit cannot be worked out.", fix="Give each a value such as 100n or 4k7."))
    rest = [r["ref"] for r in rows if r["mpn"] and not r["built_in"]]
    if rest:
        out.append(Check("circuit", f"{len(rest)} identified chips not checked against their datasheets", NOT_CHECKED, where=", ".join(rest[:12]) + (f" and {len(rest) - 12} more" if len(rest) > 12 else ""),
                         note="Their part numbers are known, but their limits are not built in. Compare supply voltage, capacitors and connections with each datasheet."))
    return out


def _caps(f, net):
    from .pdn import caps
    return caps(f, net)


def _to_ground(f, net, skip):
    """Resistors from a net to ground: [(ref, ohms)]."""
    out = []
    for p in f.by_net.get(net, []):
        if re.match(r"R\d", p.ref) and p.ref != skip and f.fitted(p.ref) and any(q.ref == p.ref and q.net in f.ground for q in f.b.pads):
            k, v = value(f.b.parts.get(p.ref, ""))
            if v is not None and k in ("R", None):
                out.append((p.ref, v))
    return out


SIDE_PIN = r"vbat|out|vref|vrtc"      # backup and reference pins, and supplies the part itself makes


def main_pin(d, name):
    """Whether a chip may take its supply through a pin of this name. A pin without a name may be any pin."""
    return not re.search(SIDE_PIN, name, re.I) and bool(not name or re.search(d.get("pins", r"(?!)"), name, re.I) or re.match(r"V|[A-Z]+V(DD|CC|IN)|\+?\d+V", name, re.I))


def figured(d, name):
    """Whether the datasheet has a figure for this pin itself."""
    return any(re.search(pin, name, re.I) for pin, *_ in d.get("each", ()))


def whole(d):
    """The figure in mA for a chip as a whole, or None."""
    return next((d[k] for k in ("ma", "most", "typ") if k in d), None)


def once(loads):
    """(amps, {chip: (its part of them, its figure as a whole)}) of loads added up. Through all of them together a chip takes no more than its figure as a whole."""
    seen, amps = {}, 0
    for l in loads:
        amps += l["amps"]
        for chip, (a, most) in l.get("chips", {}).items():
            had = seen.get(chip, (0, 0))[0]
            seen[chip] = min(had + a, most), most
            amps -= had + a - seen[chip][0]
    return amps, seen


def outlet_only(f, p):
    """Whether a connector on the very net that a regulator makes is taken for an outlet, because nothing names it as an input."""
    from . import supplies
    says = "/".join((p.net, f.pins(p.ref).get(p.number, ("", ""))[1], f.name[p.ref], f.b.parts.get(p.ref, ""), f.b.info[p.ref]["lib"].replace(":", "/")))
    return any(x["out"] == p.net for x in f.regs.values()) and not supplies.is_("BT|BAT", p.ref) and supplies.role(f, p.ref, p.number) != "power_out" and not re.search(supplies.INPUT, says, re.I)


def trail(f, n):
    """A supply and those it comes from, back to a connector, a power output, or a charger, whose battery can feed by itself. Nothing if it does not get there."""
    out = []
    while n in f.rails and n not in out:
        out.append(n)
        r, x = f.rails[n], f.regs.get(f.rails[n]["reg"], {})
        n = r["up"] or (x.get("in") or "?" if x and x["kind"] != "charger" else None)
    return out if n is None and re.match("connector|output", r["source_why"]) else []


def elsewhere(f, net, group, links, ref=None):
    """Whether a net can be fed from somewhere else than the supply whose current reaches group. ref: the chip that asks about a net outside it. In doubt it can."""
    from . import supplies
    if net not in group:                                  # with only the chip's own pins, capacitors and resistors to ground and test points on it, the chip makes it itself
        return any(p.ref != ref and f.fitted(p.ref) and not (supplies.is_("C|R|TP", p.ref) and supplies.nets_of(f, p.ref) <= f.back | {net}) for p in f.by_net[net])

    def gives(p):
        name, kind, typed = f.pins(p.ref).get(p.number, ("", ""))[1], supplies.role(f, p.ref, p.number), f.labels.get(p.ref, {}).get("ma") is not None
        if not f.fitted(p.ref) or p.ref in passed or p.net in (f.regs.get(p.ref, {}).get("in"), f.regs.get(p.ref, {}).get("out")) or re.fullmatch(supplies.SENSE_PIN, name, re.I):
            return False
        if supplies.connector(f, p.ref):
            return not typed and not outlet_only(f, p)
        return active(p.ref, f.b.info[p.ref]) and (kind == "power_out" or bool(re.search("out", name, re.I)) or not (typed or kind == "input" or library(f.name[p.ref])[1]))

    def behind(p):                                        # nets that a part joins to this one in a way that links does not know, such as a relay, an open jumper or 1 ohm
        ohm = readable(p.ref, f.b.parts.get(p.ref, "")) if supplies.is_("R|RN", p.ref) else None
        skip = not f.fitted(p.ref) or p.ref in linked | passed or supplies.is_("C|TP|X|Y", p.ref) or active(p.ref, f.b.info[p.ref]) or supplies.connector(f, p.ref) or supplies.diode(f, p.ref) or ohm is not None and ohm >= OPEN_FEED and p.net in group      # least counts what comes through that
        return set() if skip else supplies.nets_of(f, p.ref) - f.back

    first, way = f.rails[net], trail(f, net)              # its own way in, and what passes the current on in the group
    if not way:
        return True
    passed, linked = {(first["source"] or "").rsplit(".", 1)[0], *(f.rails[m]["through"] for m in group)} - set(f.regs), {r for x in links.values() for r, _, _ in x}
    known = lambda n: f.rails[n]["volts"] if n in f.rails and f.rails[n]["grade"] == KNOWN else None
    seen, todo = {first["up"], *(x["sw"] for x in f.regs.values())} - group, list(group)
    for m in todo:
        if any(x["out"] == m and r != first["reg"] and (m in group or not group & set(trail(f, m))) for r, x in f.regs.items()) or any(gives(p) for p in f.by_net[m]):
            return True
        for a in dict.fromkeys([a for a, x in links.items() for _, b, _ in x if b == m] + [a for p in f.by_net[m] for a in behind(p)]):
            if a not in seen and a not in todo and not (known(a) and known(m) and known(a) < WEAKER * known(m)):
                todo.append(a)
    return False


def least(f, net, links):
    """The amps that must come in through a supply: known loads that have no supply but those behind it. links: supplies.links(f)."""
    from . import supplies
    share, todo, loads = {}, [(net, 1)], []               # share: amps through the supply for each amp that leaves here
    while todo:
        n, k = todo.pop()
        group = [n]
        for m in group:
            group += [x for xs in f.rails[m].get("passes", {}).values() for x in xs if x not in group]
        if n in share or elsewhere(f, n, set(group), links):
            continue                                      # with a second way in, nothing is sure to come through this one
        share.update(dict.fromkeys(group, k))
        for m, x in [(m, f.regs[r]) for m in group for r in f.rails[m].get("feeds", []) if f.regs[r]["kind"] != "charger" and f.regs[r]["out"] in f.rails]:
            i, o = f.rails[m], f.rails[x["out"]]
            if x["kind"] != "switching" or i["volts"] and o["volts"] and i["grade"] == o["grade"] == KNOWN:
                todo.append((x["out"], k * (o["volts"] / i["volts"] if x["kind"] == "switching" else 1)))      # without the loss, which is an estimate
    f.rails[net]["outlets"] = sorted({p.ref for n in share for p in f.by_net[n] if supplies.connector(f, p.ref) and f.labels.get(p.ref, {}).get("ma") is None and outlet_only(f, p)}, key=natural)
    volts = {n: abs(r["volts"]) for n, r in f.rails.items() if r["volts"]}
    f.rails[net]["leak"] = sum(share[n] * max(0, volts.get(x, max(volts.values())) - volts.get(n, 0)) / ohm for n in share for ref in {p.ref for p in f.by_net[n]} if supplies.is_("R|RN", ref) and f.fitted(ref)      # the most that larger resistors may bring in
                               and (ohm := readable(ref, f.b.parts.get(ref, "")) or 0) >= OPEN_FEED for x in supplies.nets_of(f, ref) - f.back - set(share)) if volts else 0
    for n in share:
        for ref, l in f.rails[n]["loads"].items():
            if l.get("own", l["grade"]) == KNOWN and f.regs.get(ref, {}).get("kind", "charger") == "charger":
                k, a = min((share.get(x, 0) for x in l.get("every") or [x for x, r in f.rails.items() if ref in r["loads"]] if x in share or elsewhere(f, x, share, links, ref)), default=0), used(l)
                chips = l.get("chips", {}) if "every" in l else {ref: (a, a)}
                loads.append((k, {"amps": k * a, "chips": {ref: tuple(k * x for x in chips[ref])} if ref in chips else {}}))
    return once(l for _, l in sorted(loads, key=lambda x: -x[0]))[0]


def draws(d, names):
    """(mA, how sure, why, how much of it the figure for the whole chip covers) that a part takes through the pins with these names. None if its datasheet figures are not here."""
    kind, most = next((k for k in ("ma", "most", "typ") if k in d), None), whole(d)
    say = {"ma": "peak in its datasheet", "most": "the most its datasheet allows", "typ": "typical in its datasheet"}
    own = {n: next(((ma, grade, bool(most and re.search(d.get("inside", r"(?!)"), n, re.I))) for pin, ma, grade in d.get("each", ()) if re.search(pin, n, re.I)), None) for n in {n.upper() for n in names}}
    hits = [x for x in own.values() if x]
    if not hits and not most:
        return None
    full = most and (not hits or any(x is None and (not n or re.match(r"V|[A-Z]+V(DD|CC)", n)) for n, x in own.items()))       # a main supply pin among them: the figure for the whole chip covers all pins that it names
    part = most if full else min(most or 0, sum(ma for ma, _, inside in hits if inside))
    grades = [g for _, g, inside in hits if not (full and inside)] + ([KNOWN if kind == "ma" else TYPICAL] if full else [])
    grade = TYPICAL if TYPICAL in grades else KNOWN
    return part + sum(ma for ma, _, inside in hits if not inside), grade, say[kind if full else "typ" if kind == "typ" else "ma" if grade == KNOWN else "most"], part


def current_limit(f, ref):
    """(typical mA, resistor, its ohms, the most in mA) that a switch lets through, set by one resistor to ground. None if it cannot be read."""
    pin, k, _, (share, least) = (library(f.name.get(ref) or "")[1] or {}).get("limit", (None, 0, 0, (0, 0)))
    at = pin and f.pin(ref, pin)
    r = _to_ground(f, at[1], ref) if at else []
    if len(r) != 1 or r[0][1] <= 0:
        return None
    ma = 1000 * k / r[0][1]
    return ma, *r[0], ma + max(share * ma, least)


def added(f, reg, net, port):
    """(mA, resistors) that the other parts on a supply could add to what its switch lets through. None if one of them might feed it."""
    from . import supplies
    out, high = {}, max((abs(r["volts"]) for r in f.rails.values() if r["volts"]), default=None)
    for ref in {p.ref for p in f.by_net[net] if f.fitted(p.ref)} - {reg, port}:
        d, names, other = library(f.name[ref])[1], [name for at, name in f.pins(ref).values() if at == net], supplies.nets_of(f, ref) - f.back - {net}
        if supplies.is_("C", ref) or supplies.is_("R|D", ref) and not other or supplies.is_("TP", ref) and len(f.pins(ref)) == 1:      # a test point carries no current in use
            continue
        if d and names and all(figured(d, n) or re.search(d.get("pins", r"(?!)"), n, re.I) for n in names):      # its datasheet says that these pins take current
            continue
        ohm = readable(ref, f.b.parts.get(ref, "")) if supplies.is_("R", ref) else None
        if ohm is None or ohm < OPEN_FEED or not high or any(n in f.rails and not f.rails[n]["volts"] for n in other):
            return None
        out[ref] = 1000 * high / ohm
    return sum(out.values()), sorted(out)


def outlet(f, ref, reg, net):
    """(mA, how sure, why) that can leave a supply through a connector at most: what the switch before it lets through, or what its contacts are rated for. None if neither is known."""
    got, can = current_limit(f, reg) if reg else None, []
    pins = len({p.number for p in f.by_net.get(net, []) if p.ref == ref}) or 1
    rated = [(ma * pins, TYPICAL, "the most its contacts are rated for") for _, pat, ma in RATED if re.search(pat, f.name.get(ref) or f.b.parts.get(ref, ""), re.I)]
    if got:
        more, say = added(f, reg, net, ref), f"the most that {reg} lets through, set by {got[1]}"
        if more:
            can = [(got[3] + more[0], TYPICAL, say + (f", plus {more[0]:.2g} mA through {', '.join(more[1])}" if more[1] else ""))]
        elif not rated:                                   # something else may feed it too, so this is no limit, but no less can be expected
            can = [(max(500, got[3]), ASSUMED, f"an estimate, because another part may feed it beside {reg}")]
    return min(can + rated, default=None)


def charge_current(f, ref):
    """(mA, resistor) that a charger's PROG resistor sets, 1000 V / R. None if it cannot be read."""
    d = library(f.name[ref])[1]
    pin = f.pin(ref, r"^prog\w*$")
    if not d or "charge" not in d or not pin:
        return None
    r = _to_ground(f, pin[1], ref)
    return (1e6 / r[0][1], r[0]) if len(r) == 1 and r[0][1] > 0 else None


def circuit(f):
    """The circuit against the datasheet figures in LIBRARY, and a few rules that hold for any part."""
    from . import supplies
    out = identity(f)
    add = lambda name, v, **k: out.append(Check("circuit", name, v, **k))
    short = lambda n: n.rsplit("/", 1)[-1]
    for ref in sorted(f.b.info, key=natural):
        if not f.fitted(ref) or not active(ref, f.b.info[ref]):
            continue
        d, at = library(f.name[ref])[1], tuple(f.b.info[ref]["at"])
        if not d:
            continue
        # supply voltage
        lo, hi = d["volts"]
        for net in dict.fromkeys(n for n, name in f.pins(ref).values() if n and re.search(d["pins"], name, re.I)):
            r = f.rails.get(net)
            if net in f.ground or not r or not r["volts"]:
                add(f"{ref}: supply voltage", NOT_CHECKED, xy=at, where=short(net), note="The voltage of this supply is not written in the design.", fix="Name the net after its voltage, such as +3V3.")
                continue
            v = r["volts"]
            bad = v > hi + 1e-6 or lo is not None and v < lo - 1e-6
            say = f"It works from {lo:g} to {hi:g} V." if lo is not None else f"It takes at most {hi:g} V."
            add(f"{ref}: supply voltage", (FAIL if r["grade"] == KNOWN else INCONCLUSIVE) if bad else PASS, value=v, limit=hi, unit="V", xy=at, where=short(net), note=say, fix="" if not bad else "Use a supply inside that range.")
        reg = f.regs.get(ref)
        # charger
        ma = None
        if "charge" in d:
            got = charge_current(f, ref)
            if got:
                ma, (rr, ohm) = got
                a, b = d["charge"]
                ok = a <= ohm / 1000 <= b
                add(f"{ref}: charge current", PASS if ok else FAIL, value=ma, unit="mA", xy=at, where=rr, note=f"Set by {rr}, {ohm / 1000:g} kohm. " + ("Check that the cell may be charged this fast; its datasheet is not part of the design." if ok else f"This charger needs {a:g} to {b:g} kohm."), fix="" if ok else f"Choose {rr} between {a:g} and {b:g} kohm.")
            else:
                add(f"{ref}: charge current", INCONCLUSIVE, xy=at, note="No single resistor from its PROG pin to ground was found, so the charge current is unknown.")
        if got := current_limit(f, ref):
            lim, rr, ohm, _ = got
            a, b = d["limit"][2]
            ok = a <= ohm / 1000 <= b
            add(f"{ref}: current limit", PASS if ok else INCONCLUSIVE, value=lim, unit="mA", xy=at, where=rr, note=f"Set by {rr}, {ohm / 1000:g} kohm. " + ("" if ok else f"The datasheet gives {a:g} to {b:g} kohm, so its accuracy is not stated here."),
                fix="" if ok else "Ask the maker whether this value may be used, or choose one inside the range.")
        # capacitors its datasheet requires
        if reg:
            for key, net, side in (("cin", reg["in"], "input"), ("cout", reg["out"], "output")):
                need = d.get(key)
                need = need(ma or 0) if callable(need) else need
                if not need or not net or key == "cout" and "charge" in d and ma is None:
                    continue
                cs = _caps(f, net)
                have = sum(c[1] for c in cs)
                if key == "cout":
                    out += alone(f"{ref}: output capacitance", output_caps, f, ref, d, net, need, at)
                    continue
                low = INCONCLUSIVE if d.get("example") or supplies.caps(f, net) - {c[0] for c in cs} else FAIL
                add(f"{ref}: {side} capacitance", PASS if have >= 0.99 * need else low, value=have * 1e6, unit="µF", xy=at, where=", ".join(c[0] for c in cs[:6]), note=asks(d, need) + unread(f, [net], cs), fix="" if have >= 0.99 * need else f"Fit at least {need * 1e6:g} µF next to it.")
        if "vm" in d:
            out += alone(f"{ref}: motor supply capacitor", motor_caps, f, ref, d, at)
        # linear regulator: load and headroom
        if reg and "out_ma" in d:
            rail = f.rails.get(reg["out"], {})
            loads = rail.get("loads", {})
            vague = sorted((r for r, l in loads.items() if l["grade"] not in (KNOWN, TYPICAL)), key=natural)
            sure = not vague
            low, most, limit = 1000 * rail.get("least", 0), 1000 * once(loads.values())[0], d["out_ma"] + 1e-6
            if low > limit >= low - 1000 * rail["leak"]:
                low = max(0, low - 1000 * rail["leak"])
            if loads:
                add(f"{ref}: load on its output", FAIL if low > limit else INCONCLUSIVE if most > limit else PASS if sure else NOT_CHECKED, value=low if low > limit else most, limit=d["out_ma"], unit="mA", xy=at,
                    note="Peak currents of the parts it feeds, added up" + (f": at least {low:.0f} mA, " + (f"at most {most:.0f} mA" if sure else f"about {most:.0f} mA with estimates for {', '.join(vague[:6])}" + (f" and {len(vague) - 6} more" if len(vague) > 6 else "")) if most - low > 0.5 else "") + (f", unless {' or '.join(rail['outlets'])} feeds this net" if low > limit and rail["outlets"] else "") + "." + ("" if sure else " Some of them are estimates or unknown, so this is not confirmed." if low <= limit else ""), fix="" if most <= limit else "Use a regulator that can deliver more.")
            src, vo = f.rails.get(reg["in"]), rail.get("volts")
            if src and src["volts"] and vo:
                floor = vo + d["drop"]
                if "lithium" in src["why"]:
                    add(f"{ref}: headroom on battery", INCONCLUSIVE, value=floor, unit="V", xy=at, note=f"At full load it holds {vo:g} V only while the cell is above this. An emptier cell gives less than {vo:g} V.", fix="Make sure the parts it feeds still work then, or stop discharging at this voltage.")
                else:
                    add(f"{ref}: headroom", PASS if src["volts"] >= floor else FAIL if src["volts"] <= vo and src["grade"] == KNOWN else INCONCLUSIVE, value=src["volts"], unit="V", xy=at, note=f"It needs {floor:.3g} V at full load to hold {vo:g} V.", fix="" if src["volts"] >= floor else "Raise its input, or use a part with less dropout.")
        # what the supply must be able to deliver
        if d.get("needs"):
            for net, r in f.rails.items():
                if ref in r["loads"] and r["reg"]:
                    can = library(f.name[r["reg"]])[1]
                    if can and "out_ma" in can:
                        ok = can["out_ma"] >= d["needs"]
                        add(f"{ref}: strength of its supply", PASS if ok else INCONCLUSIVE, value=can["out_ma"], unit="mA", xy=at, where=r["reg"], note=f"Its maker asks for a supply of at least {d['needs']} mA.", fix="" if ok else "Use a stronger regulator.")
                    else:
                        add(f"{ref}: strength of its supply", NOT_CHECKED, xy=at, where=r["reg"], note=f"Its maker asks for a supply of at least {d['needs']} mA. The limit of {r['reg']} is not built in.")
    # capacitors with a written voltage rating
    for net, r in f.rails.items():
        if r["volts"] and r["grade"] == KNOWN:
            for c, *_ in _caps(f, net):
                text = " ".join([f.b.parts.get(c, ""), *(str(v) for k, v in {**f.b.info[c]["props"], **f.bom.get(c, {})}.items() if re.search(r"volt|rating", k, re.I))])
                m = re.search(r"(?<![\d.])(\d+(?:\.\d+)?)\s?V(?![A-Za-z0-9])", text)
                if m and float(m[1]) < r["volts"]:
                    add(f"{c}: voltage rating", FAIL, value=r["volts"], limit=float(m[1]), unit="V", xy=tuple(f.b.info[c]["at"]), where=short(net), note="The supply is above the voltage this capacitor is rated for.", fix="Choose a higher rating.")
    from . import protect
    return out + alone("Drivers and regulators that are not in the library", strangers, f) + alone("Transistors against a reversed supply", protect.review, f) + usb_c(f)


def alone(name, check, *a):
    """The results of one check. If it breaks, that is its only result, and the others go on."""
    from .analyse import _guard
    return _guard("circuit", name, lambda: (check(*a),))[0]


def strangers(f):
    """Motor drivers and regulators whose capacitors cannot be judged, because the library has no figure for them."""
    out = []
    add = lambda name, v, **k: out.append(Check("circuit", name, v, **k))
    short = lambda n: n.rsplit("/", 1)[-1]
    for ref in dict.fromkeys(chip for _, chip, _ in f.drivers.values()):
        if "vm" not in (library(f.name[ref])[1] or {}):
            add(f"{ref}: motor supply capacitor", NOT_CHECKED, xy=tuple(f.b.info[ref]["at"]), where=ref, note=f"{f.name[ref] or f.b.parts.get(ref) or 'This part, which has no part number,'} is not in the library. Needed from its datasheet: the small capacitor at its motor supply pin.", fix="Compare with its datasheet. Most ask for a ceramic capacitor right at that pin, besides the large one.")
    for ref, x in f.regs.items():
        ends = [(f.rails.get(x[k]) or {}).get("volts") for k in ("in", "out")]
        switch = ends[0] and ends[0] == ends[1]            # what comes out is what went in
        if switch or x["kind"] not in ("linear", "switching") or not re.match(r"(U|IC|VR|REG)\d", ref) or "cout" in (library(f.name[ref])[1] or {}):
            continue
        cs = _caps(f, x["out"])
        blank = unread(f, [x["out"]], cs)
        add(f"{ref}: output capacitance", NOT_CHECKED, value=1e6 * sum(c[1] for c in cs) if cs or not blank else None, unit="µF", xy=tuple(f.b.info[ref]["at"]), where=short(x["out"]), note=f"{f.name[ref] or f.b.parts.get(ref) or 'This part, which has no part number,'} has no figure in the library. Needed from its datasheet: the least capacitance at its output{', or the formula for it' if x['kind'] == 'switching' else '. If it is only a switch, this does not apply' if not x['volts'] else ''}." + blank, fix="Compare the sum shown here with its datasheet.")
    return out


def asks(d, need):
    """What a regulator's datasheet says about a capacitor."""
    return f"Its datasheet shows or recommends {need * 1e6:g} µF, but states no minimum." if d.get("example") else f"Its datasheet asks for at least {need * 1e6:g} µF."


def unread(f, nets, cs):
    """A sentence about the capacitors that were not counted, because their value or their way to ground is not certain."""
    from . import supplies
    left = sorted({c for n in nets for c in supplies.caps(f, n)} - {c[0] for c in cs}, key=natural)
    return f" Not counted, because the value cannot be read or the way to ground is not certain: {', '.join(left[:6])}{f' and {len(left) - 6} more' if len(left) > 6 else ''}." if left else ""


def together(f, net):
    """A net and those joined to it by resistors so small that they do not matter."""
    from . import supplies
    group, onward = [net], supplies.links(f)
    for n in group:
        group += [m for m in dict.fromkeys(m for r, m, _ in onward.get(n, []) if supplies.small(f, r)) if m not in group]
    return group


def output_caps(f, ref, d, net, need, at):
    """The capacitors on a regulator's output against what its datasheet asks for: how much, how much at most, and of which kind."""
    from . import pdn, supplies
    group, links, name = together(f, net), supplies.links(f), net.rsplit("/", 1)[-1]
    cs = list({c[0]: c for n in group for c in _caps(f, n)}.values())
    have, blank, kinds = sum(c[1] for c in cs), unread(f, group, cs), {c[0]: pdn.kind(f, c[0]) for c in cs}
    loose = list(dict.fromkeys(r for n in group for r, m, _ in links.get(n, []) if m not in group and supplies.caps(f, m)))
    lo, hi = d.get("esr", (None, None))
    right = sum(c[1] for c in cs if (kinds[c[0]] == "bulk") == bool(lo)) if lo or hi or d.get("ceramic") else have      # of a kind that suits it
    left, note = DERATED if d.get("effective") else 1, asks(d, need)
    if d.get("effective"):
        note += " That is what must be left under voltage, which may be half of the value printed on a ceramic capacitor."
    if have * left < 0.99 * need:
        v = INCONCLUSIVE if have >= 0.99 * need or d.get("example") or loose or blank else FAIL
        fix = f"Fit another {max(need / left - have, 0) * 1e6:.2g} µF or more next to it, from {name} to ground."
        note += " With less its output may ring or swing." + (f" {', '.join(loose)} may lead to more, which is not counted." if loose else "")
    elif right * left < 0.99 * need:
        v = FAIL if d.get("ceramic") and not loose and not blank else INCONCLUSIVE
        note += " It must be ceramic, and its maker says not to use an electrolytic one; with another kind its output may ring or swing." if d.get("ceramic") else f" It needs {f'{lo:g} to {hi:g}' if lo else f'at most {hi:g}'} Ω in series with it, and " + ("ceramic capacitors have less." if lo else "electrolytic and tantalum ones often have more.") + (" The kind of these is not in the design." if None in kinds.values() and lo else "")
        fix = f"Fit {need / left * 1e6:g} µF, ceramic, next to it, from {name} to ground." if not lo else "Compare the series resistance (ESR) in the capacitor's datasheet with that."
    elif have > d.get("top", math.inf):
        v, fix = INCONCLUSIVE, f"Compare what is left of it under voltage with {d['top'] * 1e6:g} µF, and fit less if it is more."
        note += f" It is stable with at most {d['top'] * 1e6:g} µF."
    else:
        v, fix = PASS, ""
        note += " The kind of some of them is not in the design; they are counted as ceramic." if (hi or d.get("ceramic")) and not lo and None in kinds.values() else ""
    return [Check("circuit", f"{ref}: output capacitance", v, value=have * 1e6 if cs or not blank else None, unit="µF", xy=at, where=", ".join(c[0] for c in cs[:6]) or name, note=note + blank, fix=fix)]


def motor_caps(f, ref, d, at):
    """The small ceramic capacitor right at a motor driver's supply pin."""
    from . import pdn, supplies
    out = []
    for p in {p.net: p for p in f.b.pads if p.ref == ref and p.net not in f.ground and re.search(d["pins"], f.pins(ref).get(p.number, ("", ""))[1], re.I)}.values():
        group, name = together(f, p.net), p.net.rsplit("/", 1)[-1]
        cs = list({c[0]: c for n in group for c in _caps(f, n)}.values())
        good = [(math.dist(c[2].at, p.at), c) for c in cs if c[1] >= 0.99 * d["vm"] and not pdn.bulk(f, c[0], c[1])]
        gap, c = min(good, key=lambda x: x[0], default=(None, None))
        near = gap is not None and gap <= BYPASS and bool(set(c[2].layers) & set(p.layers))
        vague = sorted({c for n in group for c in supplies.caps(f, n)} - {c[0] for c in cs}, key=natural)
        need = f"Its datasheet asks for {d['vm'] * 1e6:g} µF, ceramic, from this pin to ground, besides the large one."
        out.append(Check("circuit", f"{ref}: motor supply capacitor", PASS if near else INCONCLUSIVE if good or vague else FAIL, value=gap, limit=BYPASS if good else None, unit="mm" if good else "", xy=p.at, where=f"{p.name} on {name}" + (f", nearest {c[0]}" if c else ""),
                         note=need + (f" The design does not say of which kind {c[0]} is; it is counted as ceramic." if c and not pdn.kind(f, c[0]) else "") + ("" if near else f" The nearest ceramic one is {c[0]}, {gap:.1f} mm away{'' if set(c[2].layers) & set(p.layers) else ' and on the other side'}; TI advises less than {BYPASS:g} mm on the same side." if good else f" The value of {', '.join(vague)} or its way to ground is not certain." if vague else " There is none.") + ("" if near else " Without it every switching edge puts voltage spikes on this pin, which disturb the chip and can go over its limit."),
                         fix="" if near else f"Fit {d['vm'] * 1e6:g} µF, ceramic and rated for the supply, right between {p.name} and ground."))
    if not out:
        out.append(Check("circuit", f"{ref}: motor supply capacitor", NOT_CHECKED, xy=at, where=ref, note="None of its pads is named as its motor supply pin.", fix="Compare with its datasheet, which asks for a small ceramic capacitor right at that pin."))
    return out


def usb_c(f):
    """A USB-C socket that takes power needs 5.1 kohm from each CC pin to ground, or a chip that does it."""
    out = []
    for ref in f.b.info:
        cc = {n: net for net, n in ((net, name.upper()) for net, name in f.pins(ref).values()) if re.fullmatch(r"CC[12]", n)}
        if not re.match(r"(J|P|X|CN|CON|USB)\d", ref) or len(cc) < 2 or not f.fitted(ref):
            continue
        at = tuple(f.b.info[ref]["at"])
        if len(set(cc.values())) == 1 and next(iter(cc.values())):
            out.append(Check("circuit", f"{ref}: USB-C CC pins", INCONCLUSIVE, xy=at, note="Both CC pins share one net. Each needs its own resistor, or some cables get no power.", fix="Give CC1 and CC2 a 5.1 kohm resistor each."))
            continue
        for n, net in sorted(cc.items()):
            others = {p.ref for p in f.by_net.get(net, []) if p.ref != ref} if net else set()
            r = _to_ground(f, net, ref) if net else []
            if any(re.match(r"(U|IC|M|A)\d", o) for o in others):
                continue                                           # a chip handles it
            if r:
                ok = any(5100 * 0.8 <= v <= 5100 * 1.2 for _, v in r)
                out.append(Check("circuit", f"{ref}: resistor on {n}", PASS if ok else INCONCLUSIVE, value=r[0][1] / 1000, unit="kohm", xy=at, where=r[0][0], note="A device that takes power needs 5.1 kohm, within 20%.", fix="" if ok else "Fit 5.1 kohm if this socket is meant to take power."))
            else:
                out.append(Check("circuit", f"{ref}: nothing on {n}", INCONCLUSIVE, xy=at, note="Without 5.1 kohm to ground on each CC pin, a USB-C charger gives this board no power.", fix=f"Add 5.1 kohm from {n} to ground, unless this board is the one that supplies power."))
    return out
