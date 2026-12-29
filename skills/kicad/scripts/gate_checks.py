"""Gerber Gate's own schematic checks, added to the open source engine's.

PO-001  polarised capacitor backwards          PO-004  transistor drain/source or collector/emitter reversed
PO-002  diode, zener or TVS backwards          PO-005  symbol and footprint disagree about pin 1
PO-003  LED backwards                          XP-001  two signals swapped at a chip
PO-006  chip supplied backwards                XP-002  USB-C contacts on the wrong nets
XP-005  surge part that protects nothing
XP-003  antenna connector without a ground     XP-004  data and clock swapped at a processor's pins
PW-001  enable fed by the output it switches   PW-002  chip whose supply inputs reach nothing
XP-006  send and receive exchanged (serial_lines.py)   PN-004 to PN-006, XP-007  pins against pads, Qwiic pin order (missing_pads.py)   PN-007  part number made in another package (packages.py)
PW-007 to PW-011  well-known parts outside their limits (part_limits.py)
PW-003 to PW-006  supply chips wired so that they cannot work (supply_wiring.py)
HP-004  bootstrap capacitor far too small      HP-005  gate resistor far too large
PN-001  pin numbers differ from KiCad's symbol
NT-004, NT-005  wires joined by mistake (joined_nets.py)   NT-006  parts that most checks skip
PN-003, PO-007  transistors with two pins exchanged (transistor_pins.py)
HP-007  gate that a divider keeps too low
EP-001 to EP-004  pins of an ESP32 that are not free (esp_pins.py)   EP-005 to EP-007  pins that cannot pull up or measure (processor_pins.py)
HP-008  a supply without any capacitor
HP-009, SP-002, PW-012 to PW-014, XP-008, PO-008, NT-007  mistakes that makers often describe (common_mistakes.py)
HP-006  transistor gate nothing holds off      RV-001  a regulator set to another voltage than its output net is named after

Each check needs evidence on both sides of the part. Where the schematic does not show which way current
flows, nothing is reported. A finding says "possible" when a correct design could look the same.
"""

from __future__ import annotations

import re

import kicad_symbols
from esp_pins import check_esp_pins
from processor_pins import check_pin_abilities
from joined_nets import check_joined_nets
from missing_pads import check_missing_pads
from packages import check_packages
from common_mistakes import COMMON_MISTAKES
from part_limits import check_part_limits
from pin_sheets import check_pin_sheets
from serial_lines import check_serial_lines
from supply_wiring import check_supply_wiring
from transistor_pins import check_transistor_pins
from detector_helpers import is_esd_array_ic, is_fitted, is_tvs_diode, symbol_name
from finding_schema import make_finding, make_provenance
from kicad_core.netnames import net_leaf, negative_split_rails, parse_voltage_from_net_name
from kicad_core.passives import crystal_load_legs
from kicad_core.parts import _REGULATOR_VREF, _longest_vref_key
from kicad_types import AnalysisContext
from signal_detectors import _bootstrap_capacitor, _is_bootstrap_pin_name, _names_pchannel

GND, POS, NEG = "ground", "positive", "negative"
_RETURN_NET = re.compile(r"(?:\+?\d+V\d*|V[A-Z]+|PWR|POWER|SUPPLY)[_-]?(?:RTN|RET|RETURN)")       # 5V_RTN is the way back, not a supply
_CELL_MINUS = re.compile(r"(?:V?BATT?|CELLS?|PACK)_?(?:N|NEG|MINUS)")         # the minus of a battery, on which its gauge and protection sit
_THROUGH = ("fuse", "ferrite_bead", "switch", "inductor", "jumper", "net_tie")


# PWR_BTN_TRIGGER, PWR_LATCH_G: signals of a power button circuit, though their names start like a supply's
_POWER_BUTTON_NET = re.compile(r"(?:\w+_)?(?:PWR|POWER)_?(?:BTN|BUTTON|KEY|LATCH|GATE|HOLD|TRIG|TRIGGER|KILL|WAKE|REQ)(?:_\w+)?")


_PLUS_NET = re.compile(r"(?:HV|HT|DC|PV|SOLAR|CELLS?|PWR|SUPPLY|BATT?(?:ERY)?|V?BATT?|VIN|V)[_ ]?\+")


class _Wiring:
    """What sits on each net, and whether the net is ground or a supply."""

    def __init__(self, ctx: AnalysisContext):
        self.ctx = ctx
        self._library = self._other_package = None
        self.negative = negative_split_rails(ctx.nets)
        leaves = {net_leaf(n).upper() for n in ctx.nets}
        self.vn = {n for n in leaves if re.fullmatch(r"(?:.*_)?A?VN(?:_\w+|\d*)", n) and n.replace("VN", "VP") in leaves}      # VN_L beside VP_L
        self.has_negative = any(self.level(n) == NEG for n in ctx.nets)

    def reference(self, comp):
        """KiCad's own symbol for this part in this package, or None."""
        self._look_up()
        return self._library.get(comp["reference"])

    def any_package(self, comp):
        """KiCad's own symbol for this part in any package: good for what a pin of this name can do, not for its number."""
        self._look_up()
        return self._library.get(comp["reference"]) or self._other_package.get(comp["reference"])

    def _look_up(self):
        if self._library is None:
            names = {c["reference"]: self._part_names(c) for c in self.ctx.components if c["type"] in ("ic", "transistor", "led") and is_fitted(c) and len(self.pins(c["reference"])) > 2}
            found = kicad_symbols.find({n for ns in names.values() for n in ns})
            self._library = {ref: next((s for n in ns if (s := kicad_symbols.for_footprint(found.get(n, []), self.ctx.comp_lookup[ref].get("footprint") or ""))), None)
                             for ref, ns in names.items()}
            self._other_package = {ref: next((found[n][0] for n in ns if found.get(n)), None) for ref, ns in names.items()}

    @staticmethod
    def _part_names(comp):
        value = str(comp.get("value") or "").split()
        return list(dict.fromkeys(n.upper() for n in (str(comp.get("mpn") or ""), value[0] if value else "", symbol_name(comp.get("lib_id") or "")) if n))

    def level(self, net):
        """GND, POS, NEG, or None for a signal."""
        if not net:
            return None
        if self.ctx.is_ground(net) or _RETURN_NET.fullmatch(net_leaf(net).upper()):
            return GND
        leaf = net_leaf(net).upper()
        if _PLUS_NET.fullmatch(leaf):
            return POS
        if not self.ctx.is_power_net(net):
            return NEG if self._minus_supply(net, leaf) else None
        if _POWER_BUTTON_NET.fullmatch(leaf):
            return None
        v = self.volts(net)
        if (v is not None and v < 0 or net in self.negative or leaf in self.vn or leaf.startswith(("-", "VEE", "VNEG", "NEG"))
                or leaf.endswith(("-", "NEG")) or leaf in ("V-", "VN", "VSS", "VSSA") or _CELL_MINUS.fullmatch(leaf)
                or v is None and self._minus_supply(net, leaf)):
            return NEG
        return POS

    def _minus_supply(self, net, leaf):
        """A supply whose name nobody knows (N15A_L): called VEE, or on the V- supply pin of a chip and on no V+ pin."""
        names = {(p.get("pin_name") or "").strip().upper() for p in (self.ctx.nets.get(net) or {}).get("pins", []) if str(p.get("pin_type") or "").startswith("power_in")}
        return bool(re.fullmatch(r"VEE\d*(?:_\w+)?", leaf)) or bool(names & {"V-", "VS-", "-VS", "VEE"}) and not names & {"V+", "VS+", "+VS", "VCC"}

    def volts(self, net):
        """The voltage the net's own name or the user's configuration states. Estimates are left out."""
        v = self.ctx.config_rail_voltage(net)
        return parse_voltage_from_net_name(net) if v is None else v

    def on(self, net, *without):
        """(component, pin name, pin type) for each fitted part's pin on the net."""
        out = []
        for p in (self.ctx.nets.get(net) or {}).get("pins", []):
            comp = self.ctx.comp_lookup.get(p["component"])
            if comp and p["component"] not in without and not p["component"].startswith("#") and is_fitted(comp):
                out.append((comp, p.get("pin_name") or "", str(p.get("pin_type") or "").split("+")[0]))
        return out

    def pins(self, ref):
        """{pin number: (pin name, net)}, read from the nets so that every unit of a part counts."""
        out = {}
        for num, (net, _) in (self.ctx.ref_pins.get(ref) or {}).items():
            name = next((p.get("pin_name") or "" for p in (self.ctx.nets.get(net) or {}).get("pins", [])
                         if p["component"] == ref and p["pin_number"] == num), "")
            out[num] = (name, net)
        return out

    def far(self, ref, net):
        a, b = self.ctx.get_two_pin_nets(ref)
        return b if a == net else a

    def lead(self, net, *without):
        """(level, net it was found on): the net's own, or the one behind a single series resistor
        when nothing but that resistor (and capacitors) shares the net."""
        lv = self.level(net)
        if lv:
            return lv, net
        rest = [c for c, _, _ in self.on(net, *without) if c["type"] not in ("capacitor", "test_point")]
        if len(rest) == 1 and rest[0]["type"] == "resistor":
            other = self.far(rest[0]["reference"], net)
            return self.level(other), other
        return None, net

    def fed_from_outside(self, net, without=(), depth=2):
        """A connector or battery reaches the net directly or through a fuse, bead, switch or jumper."""
        for c, _, _ in self.on(net, *without):
            if c["type"] in ("connector", "battery"):
                return True
            if depth and c["type"] in _THROUGH:
                other = self.far(c["reference"], net)
                if other and self.level(other) != GND and self.fed_from_outside(other, (*without, c["reference"]), depth - 1):
                    return True
        return False


def _text(comp):
    return " ".join(str(comp.get(k) or "") for k in ("value", "mpn", "description", "keywords")) + " " + symbol_name(comp.get("lib_id") or "")


def _label(comp):
    return f'{comp["reference"]} ({comp.get("value") or symbol_name(comp.get("lib_id") or "")})'


def _leaf(net):
    return net if net and net.startswith("__unnamed") else net_leaf(net or "")


def _name(net):
    leaf = _leaf(net)
    return "an unnamed net" if leaf.startswith("__unnamed") else leaf


def _finding(ctx, rule, comp, what, why, fix, nets, sure, impact, others=(), severity=None):
    return make_finding(
        detector="gate_checks", rule_id=rule, category={"PO": "polarity", "RV": "power", "PW": "power", "HP": "missing_part"}.get(rule[:2], "wiring"),
        summary=("" if sure else "Possible: ") + what, description=why, severity=severity or ("error" if sure else "warning"),
        confidence="deterministic" if sure else "heuristic", evidence_source="topology",
        components=[comp["reference"], *others], nets=[n for n in nets if n], recommendation=fix,
        report_section={"PO": "Parts fitted the wrong way round", "PN": "Pin numbers", "RV": "Supply voltages", "PW": "Supply connections", "HP": "Missing helper parts"}.get(rule[:2], "Swapped signals"), impact=impact,
        provenance=make_provenance("gate_" + rule.lower().replace("-", "_"), "deterministic" if sure else "heuristic", [comp["reference"]]),
        schema_era="v1.4", source=ctx.source)


# --- PO-001: polarised capacitors ---------------------------------------------------------------------------

def _plus_minus(w, comp):
    """(net on the plus pin, net on the minus pin) of a polarised capacitor, or None.
    KiCad's polarised symbols and CP_ footprints both have pin 1 as plus."""
    pins = w.pins(comp["reference"])
    if len(pins) != 2:
        return None
    named = {name.strip().upper(): net for name, net in pins.values()}
    for plus, minus in (("+", "-"), ("POS", "NEG"), ("P", "N"), ("A", "K"), ("A", "C")):
        if set(named) == {plus, minus}:
            return named[plus], named[minus]
    sym, fp = symbol_name(comp.get("lib_id") or "").lower(), (comp.get("footprint") or "").split(":")[-1].lower()
    # KiCad's plain C symbol calls itself unpolarized: that is its default text, and a CP_ footprint knows better
    own = " ".join(str(comp.get(k) or "") for k in ("value", "mpn")) if fp.startswith("cp_") and sym in ("c", "c_small") else _text(comp)
    if re.search(r"unpol|non[-_ ]?pol|bi-?pol|(?:(?<![a-z.])|(?<=[unµμ]f))(?:n\.?p\.?l?|b\.?p\.?)(?![a-z0-9])", sym + " " + own.lower()) or "nonpol" in fp:
        return None
    polarised = "polar" in sym or re.match(r"cp\d*(_|$)", sym) or fp.startswith("cp_")
    return (pins["1"][1], pins["2"][1]) if polarised and set(pins) == {"1", "2"} else None


def check_capacitor_polarity(ctx, w):
    out = []
    for comp in ctx.components:
        if comp["type"] != "capacitor" or not is_fitted(comp):
            continue
        pm = _plus_minus(w, comp)
        if not pm or pm[0] == pm[1]:
            continue
        p, m = (w.level(n) for n in pm)
        vp, vm = (0 if lv == GND else w.volts(n) for lv, n in zip((p, m), pm))
        if (p, m) in ((GND, POS), (NEG, GND), (NEG, POS)) or (p == m == POS and None not in (vp, vm) and vp < vm):
            out.append(_finding(
                ctx, "PO-001", comp, f"{_label(comp)} is backwards: its plus side is on {_name(pm[0])} and its minus side on {_name(pm[1])}",
                f"{comp['reference']} is a polarised capacitor. Its plus pin is on {_name(pm[0])} ({p}) and its minus pin on {_name(pm[1])} ({m}), "
                "so it is reverse biased whenever the board is powered.", f"Turn {comp['reference']} round.", pm, True,
                "A reversed tantalum or electrolytic capacitor can fail short, burn or burst"))
    return out


# --- PO-002, PO-003 and PO-005: diodes and LEDs --------------------------------------------------------------

_CATHODE, _ANODE = {"K", "C", "KATHODE", "CATHODE", "CAT"}, {"A", "ANODE", "AN"}
_TWO_WAY = re.compile(r"BIDIR|BI-DIR|\d(?:\.\d+)?CA(?:[-_\s]|$)|PESD\w+B[AL](?:[-_,\s]|$)|ESD\d+B", re.I)
_ZENER = re.compile(r"ZENER|(?:^|[\s:_])(?:BZ[XTVGWQ]|MM[1-5]Z|MMSZ|1N47\d\d|1N52\d\d|1N53\d\d|UDZ|TZM|SZMM|PDZ|DDZ)", re.I)
_SWITCH_PIN = re.compile(r"^(?:SW|LX|PH|VSW|VLX|SWE|SWC|SWITCH|OUT|VOUT|OUTPUT)(?:_?\d+)?$")   # LM2596 calls its switch pin OUT, MC34063 SwE


# Parts that conduct one way only. An ESD part without pin names may work both ways, so the footprint proves nothing there
_ONE_WAY = re.compile(r"SCHOTTKY|RECTIF|ZENER|FLYBACK|(?:^|[\s:_])(?:1N\d{3,4}|S[SKRB]\d{2,3}|S?M[14]00\d|[SMU]F?4007|UF400\d|M7(?![A-Z0-9])|(?:FR|MUR|CDBA|DSK|SL)\d\d|1SS\d{3}|RB\d{3}|B[1-5]\d\d[AB]?(?![A-Z0-9])|"
                      r"(?:SM[ABC]J|SMF|P[46]KE|P[46]SM[AB]|1\.5KE)\d+(?:\.\d+)?A(?![A-Z0-9])|SS1[0-9]|B5[128]\d|MBR|PMEG|STPS|"
                      r"BAT[45]\d|BAS[13]\d|LL4148|[UER]S[123][A-M]|S[123][A-M](?![A-Z0-9])|BZ[XTV]|MM[1-5]Z|MMSZ)", re.I)
_ONE_WAY_SURGE = re.compile(r"(?:SM[ABC]J|SMF|P[46]KE|P[46]SM[AB]|1\.5KE)\d+(?:\.\d+)?A(?![A-Z0-9])|SM6T\d+(?:V\d+)?A(?![A-Z0-9])|unidirectional", re.I)
_PAD_1_CATHODE = ("Diode_SMD", "Diode_THT", "LED_SMD", "LED_THT")        # KiCad's own footprints


def _anode_cathode(w, comp):
    """(anode net, cathode net) by the pin names, or by the footprint when the pins have no names."""
    pins = w.pins(comp["reference"])
    if len(pins) != 2:
        return None
    plain = all(name.strip() in ("", "~", num) for num, (name, _) in pins.items())
    # KiCad's symbols for one-way surge diodes (Diode:SMAJ20A) name their pins A1 and A2, as if they worked both ways
    two_a = {name.strip().upper() for name, _ in pins.values()} == {"A1", "A2"} and _ONE_WAY_SURGE.search(_text(comp)) and not _TWO_WAY.search(_text(comp))
    if (set(pins) == {"1", "2"} and (two_a or plain and (comp["type"] == "led" or _ONE_WAY.search(_text(comp))))
            and (comp.get("footprint") or "").partition(":")[0] in _PAD_1_CATHODE and pins["1"][1] != pins["2"][1]):
        return pins["2"][1], pins["1"][1]
    a = [n for name, n in pins.values() if name.strip().upper() in _ANODE]
    k = [n for name, n in pins.values() if name.strip().upper() in _CATHODE]
    return (a[0], k[0]) if len(a) == len(k) == 1 and a[0] != k[0] else None


def _diode_pins(w, net, ref, names):
    return [c for c, pin, _ in w.on(net, ref) if c["type"] in ("diode", "led") and pin.strip().upper() in names]


def _low_side_switch(w, net, ref):
    """A part on the net that pulls it to ground when it turns on."""
    for c, pin, kind in w.on(net, ref):
        if c["type"] == "transistor" and pin.strip().upper() in ("D", "C", "DRAIN", "COLLECTOR"):
            if any(name.strip().upper() in ("S", "E", "SOURCE", "EMITTER") and w.level(n) == GND
                   for name, n in w.pins(c["reference"]).values()):
                return c
        if c["type"] == "ic" and kind in ("open_collector", "open_drain"):
            return c
    return None


def _switching_node(w, net, ref):
    """(coils, switches) on the net."""
    parts = w.on(net, ref)
    return ([c for c, _, _ in parts if c["type"] in ("inductor", "relay", "motor", "transformer")],
            [c for c, pin, _ in parts if c["type"] == "transistor" or c["type"] == "ic" and _SWITCH_PIN.match(pin.strip().upper())])


def _has_ground_cap(w, net):
    return any(c["type"] == "capacitor" and w.level(w.far(c["reference"], net)) == GND for c, _, _ in w.on(net))


def _pin_kinds(w, ref):
    return [(pin, kind) for _, net in w.pins(ref).values() for c, pin, kind in w.on(net) if c["reference"] == ref]


def _only_takes(w, net, ref):
    """Chips supplied from the net when nothing on it could supply it, else []."""
    users = []
    for c, pin, kind in w.on(net, ref):
        if c["type"] in ("capacitor", "test_point", "led"):
            continue
        if c["type"] == "resistor":
            ohms, other = w.ctx.parsed_values.get(c["reference"]), w.far(c["reference"], net)
            if w.level(other) == POS and (ohms is None or ohms < 1000):
                return []
        elif c["type"] == "ic" and (kind == "power_in" or kind == "input" and re.match(r"^(EN|~?\{?SHDN|RUN|ON|CE|VIN|IN\b)", pin.upper())):
            users += [c] if kind == "power_in" and c not in users else []
        elif c["type"] == "ic" and kind in ("passive", "unspecified", "") and re.fullmatch(r"P?V?IN|VI|EN|V(?:CC|DD)", pin.strip().upper()):
            users += [c] if pin.strip().upper() != "EN" and c not in users else []              # a home-made symbol without pin types
        else:
            return []
    return users


def check_diode_polarity(ctx, w):
    out = []
    for comp in ctx.components:
        if comp["type"] not in ("diode", "led") or not is_fitted(comp):
            continue
        ak = _anode_cathode(w, comp)
        if not ak:
            continue
        ref, (a, k), text = comp["reference"], ak, _text(comp)
        la, lk = w.level(a), w.level(k)
        out += _check_led(ctx, w, comp, a, k) if comp["type"] == "led" else []
        if comp["type"] == "led" or _TWO_WAY.search(text):
            continue
        tvs = is_tvs_diode(comp) and not re.search(r"SCHOTTKY|RECTIFIER", str(comp.get("value") or ""), re.I)       # the value beats a borrowed symbol
        clamp = tvs or bool(_ZENER.search(text))
        kind = "TVS" if tvs else "zener" if clamp else "diode"
        hit = None                                                              # (what happens, is it certain, consequence)
        if la == POS and lk == GND or la == GND and lk == NEG:
            hit = f"it conducts from {_name(a)} straight to {_name(k)}", True, "Shorts the supply as soon as the board is powered"
        elif clamp:
            if lk == GND and la is None and not w.has_negative and not _diode_pins(w, a, ref, _ANODE):
                hit = f"it holds {_name(a)} at about 0.7 V instead of clamping it only when the voltage is too high", False, "The signal cannot rise and the clamp does not protect it"
            elif la == POS and lk is None and not _diode_pins(w, k, ref, _CATHODE):
                hit = f"it always conducts from {_name(a)} instead of clamping", False, f"{_name(k).capitalize()} is held near {_name(a)}, and the clamp does not protect it"
        elif la == POS and lk is None and (second := next((c for c in _diode_pins(w, k, ref, _ANODE) if not is_tvs_diode(c) and not _ZENER.search(_text(c)) and c["type"] == "diode"
                                                          and w.level((_anode_cathode(w, c) or (None, None))[1]) == GND), None)):
            hit = f"together with {second['reference']} it conducts from {_name(a)} straight to {_name((_anode_cathode(w, second))[1])}, as in a bridge that is turned round", True, "Shorts the supply, or gives it the wrong sign"
        elif lk == GND and la is None:
            coil, driver = _switching_node(w, a, ref)
            if coil and driver:
                hit = f"it shorts the switching node between {driver[0]['reference']} and {coil[0]['reference']} to ground", True, "Shorts the switch each time it turns on"
        elif la == POS and lk is None and (sw := _low_side_switch(w, k, ref)):
            hit = f"it connects {_name(a)} straight to {sw['reference']}, which pulls the other side to ground when it turns on", True, "Shorts the supply through the switch"
        elif lk is None and (la == POS or la is None and _has_ground_cap(w, a)) and all(_switching_node(w, k, ref)):
            coil, driver = _switching_node(w, k, ref)
            if not any(w.far(c["reference"], k) == a for c in coil):
                hit = f"it cannot carry current from {coil[0]['reference']} and {driver[0]['reference']} to {_name(a)}", True, f"{_name(a)} is not supplied, and the switch can be destroyed"
        elif la == POS and lk is None and (chips := [c for c, pin, kd in w.on(k, ref) if c["type"] == "ic" and kd == "output" and re.match(r"^OUT", pin.upper())]):
            hit = f"it connects {_name(a)} straight to an output of {chips[0]['reference']}", False, "Shorts the supply when the output goes low"
        if not hit and not clamp and la in (POS, None) and lk != GND and (users := _only_takes(w, a, ref)):
            inside = any(kd == "power_out" or c["type"] == "inductor" for c, _, kd in w.on(k, ref))
            if inside or w.fed_from_outside(k, (ref,)):
                # a module can also feed its own supply pin, and the connector then be an output: only a regulator settles it
                regulator = any(kd == "power_out" or _SWITCH_PIN.match(name.upper()) for u in users for name, kd in _pin_kinds(w, u["reference"]))
                hit = (f"{users[0]['reference']} is supplied from {_name(a)}, but nothing feeds that net and the diode blocks current from {_name(k)}",
                       inside or regulator, f"{users[0]['reference']} gets no supply")
        if hit:
            out.append(_finding(ctx, "PO-002", comp, f"{_label(comp)} is backwards: {hit[0]}",
                                f"The {kind} {ref} has its anode on {_name(a)} and its cathode on {_name(k)}. That way round, {hit[0]}.",
                                f"Turn {ref} round, or explain why it is meant to be this way.", ak, hit[1], hit[2]))
    return out


def _check_led(ctx, w, comp, a, k):
    ref = comp["reference"]
    (la, na), (lk, nk) = w.lead(a, ref), w.lead(k, ref)
    # two LEDs the opposite way round across the same pair of nets show polarity on purpose
    for other in _diode_pins(w, a, ref, _CATHODE):
        if other["type"] == "led" and (_anode_cathode(w, other) or (None, None))[0] == k:
            return []
    sure = (la, lk) in ((GND, POS), (NEG, GND), (NEG, POS))
    if not sure and la == lk == POS:
        va, vk = w.volts(na), w.volts(nk)
        sure = va is not None and vk is not None and va < vk
    if not sure:
        def driven(net):
            seen = w.on(net, ref) + [x for c, _, _ in w.on(net, ref) if c["type"] == "resistor" and (f := w.far(c["reference"], net))
                                     and not w.level(f) for x in w.on(f, c["reference"])]
            return any(c["type"] in ("ic", "transistor") for c, _, _ in seen) and not any(c["type"] in ("inductor", "connector", "led") for c, _, _ in seen)
        if not (lk == POS and la is None and driven(a) or la == GND and lk is None and driven(k) and not w.has_negative):
            return []
    return [_finding(ctx, "PO-003", comp, f"{_label(comp)} is backwards: its cathode is on the {_name(nk)} side and its anode on the {_name(na)} side",
                     f"An LED lights only when its anode is the more positive side. The anode of {ref} leads to {_name(na)} and its cathode to {_name(nk)}.",
                     f"Turn {ref} round.", (a, k), sure, "The LED never lights")]


def check_diode_footprints(ctx, w):
    """KiCad's two-pad diode and LED footprints have pad 1 as cathode. A symbol with pin 1 as anode puts the part on backwards."""
    out = []
    for comp in ctx.components:
        lib, _, fp = (comp.get("footprint") or "").partition(":")
        if comp["type"] not in ("diode", "led") or lib not in _PAD_1_CATHODE or not is_fitted(comp):
            continue
        pins = w.pins(comp["reference"])
        if set(pins) != {"1", "2"} or pins["1"][0].strip().upper() not in _ANODE or pins["2"][0].strip().upper() not in _CATHODE:
            continue
        if _TWO_WAY.search(_text(comp)):
            continue
        out.append(_finding(ctx, "PO-005", comp, f"{_label(comp)} will be fitted backwards: pin 1 is the anode in the symbol and the cathode in the footprint",
                            f"The symbol {comp.get('lib_id')} calls pin 1 the anode. In KiCad's footprint {fp}, pad 1 carries the cathode mark.",
                            "Use a symbol whose pin 1 is the cathode, or a footprint made for this symbol.", [n for _, n in pins.values()], False,
                            "The part works only if it is turned round by hand", severity="error"))
    return out


# --- PO-004: transistors -------------------------------------------------------------------------------------

_N_TYPE = re.compile(r"NMOS|N-?CH|N-CHANNEL|N CHANNEL|(?<![A-Z])NPN(?![A-Z])", re.I)
_P_TYPE = re.compile(r"PMOS|P-?CH|P-CHANNEL|P CHANNEL|(?<![A-Z])PNP(?![A-Z])", re.I)


def _channel(comp):
    text = _text(comp)
    n, p = bool(_N_TYPE.search(text)), bool(_P_TYPE.search(text)) or _names_pchannel(comp)
    return "N" if n and not p else "P" if p and not n else None


def _terminals(w, comp, igbt=False):
    """{'D': net, 'S': net, 'G': net} (or C, E, B; with igbt also C, E, G) when each terminal is on one net, else {}."""
    out = {}
    for name, net in w.pins(comp["reference"]).values():
        t = name.strip().upper().rstrip("0123456789")[:1] if re.match(r"^(D|S|G|C|E|B|DRAIN|SOURCE|GATE|COLLECTOR|EMITTER|BASE)\d*$", name.strip().upper()) else None
        if t is None or out.setdefault(t, net) != net:
            return {}
    return out if set(out) in ({"D", "S", "G"}, {"C", "E", "B"}) or igbt and set(out) == {"C", "E", "G"} else {}


def _past_fuse(w, net, *without):
    """The net itself when it is a supply, else the supply right behind a fuse, bead or coil on it."""
    if w.level(net):
        return net
    for c, _, _ in w.on(net, *without):
        if c["type"] in ("fuse", "ferrite_bead", "inductor") and w.level(w.far(c["reference"], net)) == POS:
            return w.far(c["reference"], net)
    return net


def _always_on_gate(w, gate, ref, rails, further=True):
    if further and w.level(gate) in (GND, POS):
        return gate
    return _tied_gate(w, gate, ref, rails, further)


def _slowed_gate(w, gate, ref, rails):
    """A capacitor from the gate to the source or drain makes the transistor turn on slowly: an inrush limiter,
    whose source belongs on the input."""
    if w.level(gate):
        return False
    near = [gate] + [w.far(c["reference"], gate) for c, _, _ in w.on(gate, ref) if c["type"] == "resistor"]
    return any(c["type"] == "capacitor" and w.far(c["reference"], n) in rails for n in near if n and not w.level(n) for c, _, _ in w.on(n, ref))


def _tied_gate(w, gate, ref, rails, further):
    """The net the gate is tied to through a resistor, or through two with a clamp between them, when
    nothing on the board switches the gate, else None."""
    tied = None
    for c, _, _ in w.on(gate, ref):
        other = w.far(c["reference"], gate) if c["type"] in ("resistor", "capacitor", "diode") else None
        if c["type"] == "resistor":
            if other not in rails:
                if further and other and not w.level(other):
                    other = _tied_gate(w, other, c["reference"], rails, False)
                if tied not in (None, other) or not w.level(other):
                    return None
                tied = other
        elif c["type"] not in ("capacitor", "test_point") and not (c["type"] == "diode" and other in rails):
            return None
    return tied


def check_transistor_polarity(ctx, w):
    out = []
    for comp in ctx.components:
        if comp["type"] != "transistor" or not is_fitted(comp):
            continue
        t, ref = _terminals(w, comp), comp["reference"]
        if not t:
            continue
        channel = _channel(comp)
        if "D" in t:
            d, s, g = t["D"], t["S"], t["G"]
            ld, ls = w.level(d), w.level(s)
            tied = _always_on_gate(w, g, ref, (d, s)) if d != s else None
            # reverse-polarity protection: current must enter at the drain, so that the body diode blocks a reversed supply
            load = _past_fuse(w, d, ref)
            if tied and w.level(tied) == GND and channel != "N" and GND not in (ld, ls) and NEG not in (ld, ls) and POS in (w.level(load), ls):
                # the input side feeds no chip itself, and nothing on the load side could be the source
                if (not _slowed_gate(w, g, ref, (d, s)) and w.fed_from_outside(s, (ref,)) and not w.fed_from_outside(d, (ref,)) and _takes_power(w, load) and not _takes_power(w, s)
                        and not any(c["type"] == "test_point" or kd == "power_out" for c, _, kd in w.on(d, ref))):
                    out.append(_protection(ctx, comp, "source", s, d))
                continue
            if tied and w.level(tied) == POS and channel == "N" and GND in (ld, ls):
                if ld == GND and w.fed_from_outside(s, (ref,), 0) and not w.fed_from_outside(d, (ref,), 0):
                    out.append(_protection(ctx, comp, "source", s, d))
                continue
        else:
            d, s, g = t["C"], t["E"], t["B"]
            ld, ls = w.level(d), w.level(s)
        if channel != "N" or ld != GND or ls is not None or w.level(g):
            continue
        # low-side switch with drain/collector on ground: the load hangs on the source/emitter
        load = [c for c, _, _ in w.on(s, ref)]
        if any(c["type"] in ("transistor", "ic", "battery") for c in load) or not load:
            continue
        def to_supply(c):
            return c["type"] in ("resistor", "led", "diode", "inductor", "relay", "motor", "other") and w.lead(w.far(c["reference"], s) or "", c["reference"])[0] == POS
        if any(to_supply(c) for c in load):
            low, high = ("drain", "source") if "D" in t else ("collector", "emitter")
            out.append(_finding(ctx, "PO-004", comp, f"{_label(comp)} is reversed: its {low} is on ground and its {high} drives the load",
                                f"{ref} is an N-type switch to ground. Its {high} belongs on {_name(d)} and its {low} on {_name(s)}, but they are the other way round."
                                + (" The body diode then conducts all the time." if "D" in t else ""),
                                f"Swap {low} and {high} of {ref}, and check its pinout in the datasheet.", (d, s, g), False,
                                "The load stays on, or never turns on properly", severity="error"))
    return out


def _takes_power(w, net):
    return any(c["type"] == "ic" and kind == "power_in" for c, _, kind in w.on(net))


def _protection(ctx, comp, side, supply, load):
    ref = comp["reference"]
    return _finding(ctx, "PO-004", comp, f"{_label(comp)} does not protect against a reversed supply: its {side} faces the input {_name(supply)}",
                    f"The gate of {ref} is tied to one supply and nothing on the board switches it, which is how reverse-polarity protection is wired. "
                    f"That needs the drain on the input side ({_name(supply)}) and the source on the load side ({_name(load)}). Here it is the other way round, "
                    "so the body diode conducts when the supply is connected backwards.",
                    f"Swap drain and source of {ref}.", (supply, load), False, "A reversed supply reaches the board")


# --- PO-006: chips supplied backwards -------------------------------------------------------------------------

_GROUND_PIN = re.compile(r"(?:(?:[ADPS]|DIG|ANA)?_?GND(?:_?[ADPS]|PWR|IO|REF)?|[ADP]?V_?SS(?:[ADP]|IO)?)(?:[_@]?\d+)?(?:/EP)?")
_SUPPLY_PIN = re.compile(r"(?:[ADP]?V_?(?:CC|DD)(?:[AD]|IO)?|IOV(?:DD|CC)|VBAT|P?VIN|\+?VS|VM)(?:[_@]?\d+)?")


def check_chip_supply(ctx, w):
    """A ground pin on a positive supply. Sure when the chip's supply pin is on ground as well. A chip that
    floats on another supply (a battery's upper cell, an isolated side) has both pins on supplies: nothing is said."""
    out = []
    for comp in ctx.components:
        if comp["type"] != "ic" or not is_fitted(comp):
            continue
        ground_up, supply_down, supplies, right = [], [], set(), False
        power = {name for name, kind in _pin_kinds(w, comp["reference"]) if kind == "power_in"}
        for num, (name, net) in w.pins(comp["reference"]).items():
            pin, lv = re.sub(r"[{}~]", "", name).strip().upper(), w.level(net)
            if _GROUND_PIN.fullmatch(pin) or pin == "V-" and name in power:
                ground_up += [(name, net)] if lv == POS else []
                right |= lv == GND
            elif _SUPPLY_PIN.fullmatch(pin) or pin == "V+" and name in power:
                supplies |= {net} if lv == POS else set()
                supply_down += [(name, net)] if lv == GND else []
        if not ground_up or not supply_down and (right or supplies - {n for _, n in ground_up}):
            continue
        sure = bool(supply_down) and not right
        (g, gnet), ref = ground_up[0], comp["reference"]
        also = f" and its supply pin {supply_down[0][0]} is on {_name(supply_down[0][1])}" if supply_down else ""
        out.append(_finding(ctx, "PO-006", comp, f"{_label(comp)} is supplied backwards: its ground pin {g} is on {_name(gnet)}{also}",
                            f"The ground pin {g} of {ref} is on {_name(gnet)}, a positive supply{also}.",
                            f"Swap the supply connections of {ref}, and check the pin numbers in its datasheet.",
                            [gnet] + [n for _, n in supply_down[:1]], sure, "A reversed supply usually destroys the chip at power-up"))
    return out


# --- XP-002: USB-C contacts -----------------------------------------------------------------------------------

_USB_C_CONTACT = {"1": "GND", "12": "GND", "4": "VBUS", "9": "VBUS", "5": "CC", "6": "D+", "7": "D-"}        # USB Type-C specification, table 3-1


def check_usb_c_contacts(ctx, w):
    """The contact numbers of a USB-C plug or socket are fixed, whatever the symbol calls them."""
    out = []
    for comp in ctx.components:
        if comp["type"] != "connector" or not is_fitted(comp):
            continue
        pins, wrong, seen = w.pins(comp["reference"]), [], 0
        words = f"{comp.get('lib_id')} {comp.get('value')} {comp.get('footprint')}"
        names = {re.sub(r"[{}~\s_]", "", name).upper() for name, _ in pins.values()}
        if not (re.search(r"USB[-_ ]?C(?![A-Z])|TYPE[-_ ]?C(?![A-Z])", words, re.I) or re.search("USB", words, re.I) and names & {"CC", "CC1", "CC2"}):
            continue
        plug = bool(re.search(r"plug|male(?<!female)", words, re.I)) or "VCONN" in names       # a plug has VCONN on one CC contact, or both on ground
        for num, (name, net) in pins.items():
            for contact in re.findall(r"[AB](\d{1,2})(?!\d)", num) if re.fullmatch(r"(?:[AB]\d{1,2}[-_/]?)+", num) else ():
                want = _USB_C_CONTACT.get(contact)
                seen += contact in ("1", "4", "9", "12")
                pin = re.sub(r"[{}~\s_]", "", name).upper()
                has = "GND" if w.level(net) == GND else "VBUS" if w.level(net) == POS else None
                says = "D+" if pin in ("D+", "DP", "DP1", "DP2") else "D-" if pin in ("D-", "DN", "DM", "DN1", "DN2") else "CC" if pin in ("CC", "CC1", "CC2") else None
                if want in ("GND", "VBUS") and (has and has != want or says) or want in ("CC", "D+", "D-") and not (plug and want == "CC") and (has or says and says != want):
                    wrong.append((num, want, has or says, net))
        if seen < 3 or not wrong:
            continue
        ref = comp["reference"]
        what = "; ".join(f"{num} is {want} but carries {got}" for num, want, got, _ in wrong[:4]) + (f"; and {len(wrong) - 4} more" if len(wrong) > 4 else "")
        out.append(_finding(ctx, "XP-002", comp, f"{_label(comp)} has USB-C contacts on the wrong nets: {what}",
                            f"On every USB-C connector contacts A1, A12, B1 and B12 are ground, A4, A9, B4 and B9 are VBUS, A5 and B5 are CC, A6 and B6 are D+, A7 and B7 are D-. On {ref}, {what}.",
                            f"Correct the pin numbers of the symbol {comp.get('lib_id')}, and check them against the footprint.",
                            list(dict.fromkeys(n for *_, n in wrong))[:6], True, "The supply is shorted, or the port does not work"))
    return out


# --- XP-001: swapped signals ---------------------------------------------------------------------------------

_ROLES = (
    (re.compile(r"^(?:I2C\d*_?|SMB_?|TWI_?)?SDA\d*$"), "I2C", "SDA"),
    (re.compile(r"^(?:I2C\d*_?|SMB_?|TWI_?)?SCL\d*$"), "I2C", "SCL"),
    (re.compile(r"^(?:SPI\d*_?)?(?:MOSI|COPI)\d*$"), "SPI", "MOSI"),
    (re.compile(r"^(?:SPI\d*_?)?(?:MISO|CIPO)\d*$"), "SPI", "MISO"),
    (re.compile(r"^(?:USB\d*_?)?U?(?:D\+|DP|D_P)\d*$"), "USB", "D+"),
    (re.compile(r"^(?:USB\d*_?)?U?(?:D-|DM|D_M|D_N)\d*$"), "USB", "D-"),
    (re.compile(r"^(?:CAN\d*_?H|CAN_?HI|CAN_?HIGH)$"), "CAN", "H"),
    (re.compile(r"^(?:CAN\d*_?L|CAN_?LO|CAN_?LOW)$"), "CAN", "L"),
    (re.compile(r"^SWDIO$"), "SWD", "SWDIO"),
    (re.compile(r"^SWD?CLK$"), "SWD", "SWCLK"),
)
_NET_FAMILY = {"I2C", "SPI", "USB", "CAN", "SWD"}
_FLASH_PIN = re.compile(r"(?:^|[^A-Z0-9])S?(?:IO|DQ|SD|DAT|D)_?([0-3])(?=$|[^A-Z0-9])")
_FLASH_NET = re.compile(r"(?:^|[^A-Z0-9])(?:QSPI|OSPI|SPI|FLASH|QUADSPI|XIP|SF|MEM)[A-Z0-9]*_.*?(?:IO|DQ|SD|D|DATA)_?([0-3])$")


def _role(text):
    t = re.sub(r"[~{}]", "", text or "").strip().upper()
    for pattern, family, role in _ROLES:
        if pattern.match(t):
            return family, role
    # a pin with several functions (IO19/USB_D-) counts for USB only: a microcontroller can move the others
    usb = {r for part in t.split("/") if "/" in t and "USB" in part and (r := _role(part)) and r[0] == "USB"}
    return usb.pop() if len(usb) == 1 else None


def _net_role(net):
    """The role a net's own name states: the whole name, or its last word(s) (IMU_SDA, /SENSOR/SPI1_MOSI)."""
    if not net or net.startswith("__unnamed"):
        return None
    leaf = re.split(r"[/.]", net)[-1].upper()
    words = re.split(r"[_\s]", leaf)
    return _role(leaf) or _role(words[-1]) or (_role("_".join(words[-2:])) if len(words) > 1 else None)


def _joined(w, net):
    """The net and those behind a small series resistor."""
    nets = [net]
    for c, _, _ in w.on(net):
        ohms = w.ctx.parsed_values.get(c["reference"])
        if c["type"] == "resistor" and ohms is not None and ohms <= 100:
            other = w.far(c["reference"], net)
            if other and other not in nets and not w.level(other):
                nets.append(other)
    return nets


def check_swapped_signals(ctx, w):
    out, seen = [], set()
    for comp in ctx.components:
        ref = comp["reference"]
        if comp["type"] not in ("ic", "connector") or not is_fitted(comp) or ref in seen:
            continue
        seen.add(ref)
        pins = w.pins(ref)
        own = {num: r for num, (name, _) in pins.items() if (r := _role(name))}
        flash = _flash_pins(pins) if comp["type"] == "ic" else {}
        wrong = []                                          # (pin name, net, what the pin is, what the other side is, evidence)
        for num, (name, net) in pins.items():
            if not net or w.level(net):
                continue
            if num in flash:
                for n in _joined(w, net):
                    m = _FLASH_NET.search(re.split(r"[/.]", n)[-1].upper()) if not n.startswith("__unnamed") else None
                    peers = [(int(q[1]), f"net {_name(n)}") for q in (m,) if q]
                    peers += [(int(q[1]), f"{c['reference']} pin {pin}") for c, pin, _ in w.on(n, ref)
                              if c["type"] == "ic" and (q := _FLASH_NET.search(pin.upper()))]
                    bad = [p for p in peers if p[0] != flash[num]]
                    if bad and len(bad) == len(peers):
                        wrong.append((name, net, f"data {flash[num]}", f"data {bad[0][0]}", bad[0][1]))
                        break
            elif num in own:
                family, role = own[num]
                peers = []
                for n in _joined(w, net):
                    if (r := _net_role(n)) and r[0] == family:
                        peers.append((r[1], f"net {_name(n)}"))
                    peers += [(r[1], f"{c['reference']} pin {pin}") for c, pin, _ in w.on(n, ref)
                              if c["type"] in ("ic", "connector") and (r := _role(pin)) and r[0] == family]
                bad = [p for p in peers if p[0] != role]
                # evidence that agrees with this pin means the odd one out is another part, reported there
                if bad and len(bad) == len(peers):
                    wrong.append((name, net, f"{family} {role}", f"{family} {bad[0][0]}", bad[0][1]))
            elif comp["type"] == "ic" and (r := _net_role(net)) and r[0] == "SPI" and _is_spi_slave(pins):
                bare = re.sub(r"[~{}]", "", name).strip().upper()
                role = "MOSI" if bare in ("DI", "SI", "SDI", "DIN") else "MISO" if bare in ("DO", "SO", "SDO", "DOUT") else None
                if role and role != r[1]:
                    wrong.append((name, net, f"SPI {role}", f"SPI {r[1]}", f"net {_name(net)}"))
        # DI and DO read the other way round on a master; only a chip select typed as an input shows a slave
        sure = len(wrong) >= 2 and not flash and (any(pins[num][1] in [x[1] for x in wrong] for num in own) or _select_is_input(w, ref))
        if len(wrong) >= 2 or wrong and not flash:
            pairs = "; ".join(f"pin {n} ({a}) goes to {b}, {e}" for n, _, a, b, e in wrong)
            out.append(_finding(ctx, "XP-001", comp, f"Signals look swapped at {_label(comp)}: {pairs}",
                                f"The pin names of {ref} do not match what they are connected to: {pairs}.",
                                f"Check these pins of {ref} against its datasheet, then swap them. Ignore this if the chip or its firmware swaps them on purpose.",
                                [x[1] for x in wrong], sure, "The chip cannot communicate", severity="error" if sure or flash else "warning"))
    return out


def _is_spi_slave(pins):
    names = {re.sub(r"[~{}\s]", "", n).upper() for n, _ in pins.values()}
    return len(pins) <= 32 and bool(names & {"CS", "NCS", "SS", "NSS", "CSB", "CSN", "CS#", "/CS", "CE#", "CE"}) and bool(names & {"CLK", "SCK", "SCLK", "SPC"})


def _select_is_input(w, ref):
    return any(kind == "input" and re.match(r"^[~{/]*N?(CS|SS)", pin.upper()) for pin, kind in _pin_kinds(w, ref))


def _flash_pins(pins):
    """{pin number: data line 0-3} for a serial flash or PSRAM: four numbered data lines (DI and DO may stand for 0 and 1),
    a clock and a chip select."""
    names = {num: re.sub(r"[~{}]", "", n).strip().upper() for num, (n, _) in pins.items()}
    if len(pins) > 24 or not any(re.match(r"^(S?CLK|SCK|C)$", n) for n in names.values()) or not any("CS" in n or n in ("S", "CE", "CE#", "SS") for n in names.values()):
        return {}
    out = {num: int(m[1]) for num, n in names.items() if (m := _FLASH_PIN.search(n))}
    for num, n in names.items():
        if num not in out and re.match(r"^(DI|SI)\b", n):
            out[num] = 0
        elif num not in out and re.match(r"^(DO|SO)\b", n):
            out[num] = 1
    return out if sorted(out.values()) == [0, 1, 2, 3] else {}


# --- RV-001: wrong supply voltage ----------------------------------------------------------------------------

# Feedback references found in common regulators' datasheets (the values in kicad_core.parts, and 0.4, 0.7, 1.1 and 2.5 V)
_USUAL_VREFS = sorted({*(v for v in _REGULATOR_VREF.values() if v <= 1.3), 0.4, 0.7, 1.1, 2.5})


_VOLTS = re.compile(r"\d+V\d+|\d+(?:[.,]\d+)?V|\d+P\d+V?", re.I)
# The voltage in these names is an input, a limit, a battery's nominal figure or something that is switched or sensed.
_NOT_AN_OUTPUT = re.compile(r"(?:^|[^A-Z])(?:EN|ENABLE|PG|PGOOD|TOL|TOLERANT|SENSE|SNS|FB|DET|OK|VIN|IN|V?BAT\w*|BATT\w*|CHG|SEL|MON)\d*(?=$|[^A-Z])", re.I)


def _output_volts(net):
    """The voltage that a net's name promises, or None when the name says something else or names two."""
    leaf = net.rsplit("/", 1)[-1]
    if _NOT_AN_OUTPUT.search(leaf):
        return None
    if len({v.upper() for v in _VOLTS.findall(leaf)}) > 1:
        after = re.split(r"(?<![A-Z])TO(?![A-Z])|(?<=V)2(?=\d)|>", leaf, flags=re.I)        # 12V_TO_5V makes 5 V
        return parse_voltage_from_net_name(after[-1]) if len(after) > 1 and len(_VOLTS.findall(after[-1])) == 1 else None
    return parse_voltage_from_net_name(net)


# Fixed regulators whose number holds the voltage in tenths: MCP1700-3302E, XC6206P332, ME6206A33, HT7333.
_CODED_VOLTS = re.compile(r"(?:MCP1[78]\d\d[A-Z]?-|XC62\d\d[PA]|ME62\d\d[AC]|HT7[358](?=\d\d))(\d\d)", re.I)
_SPACED_VOLTS = re.compile(r"1117\w*\s+(\d\.\d)V?\b", re.I)


# Fixed versions of parts that also come adjustable. TI: TPS630701 SLVSC58B, device comparison table; TPS63021 SLVS916I;
# TPS63061 SLVSA92C; TPS63001 product page
_FIXED_VERSION = {"TPS630701": 5.0, "TPS63021": 3.3, "TPS63061": 5.0, "TPS63001": 3.3}
_FIXED_NAME = re.compile(r"(?<![A-Z0-9])(" + "|".join(_FIXED_VERSION) + r")(?!\d)", re.I)


def _coded_volts(comp):
    text = f"{comp.get('value') or ''} {comp.get('mpn') or ''}"
    if m := _FIXED_NAME.search(text):
        return _FIXED_VERSION[m[1].upper()]
    if m := _CODED_VOLTS.search(text):
        return int(m[1]) / 10
    return float(m[1]) if (m := _SPACED_VOLTS.search(text)) else None


def _pot_range(w, reg, vout):
    """(lowest, highest) output when a trimmer sits in the divider, else None. A pot counts from 0 to its full value."""
    div = reg.get("feedback_divider") or {}
    top, bottom = ({r for r in str(arm.get("ref") or "").replace("+", " ").split()} | set(arm.get("parallel_refs") or []) for arm in (div.get("r_top") or {}, div.get("r_bottom") or {}))
    pots = {c["reference"] for c in w.ctx.components if _is_pot(c)}
    near = {c["reference"] for c, _, _ in w.on(reg.get("fb_net"), reg.get("ref"))} if reg.get("fb_net") else set()
    if not pots & (top | bottom | near):
        return None
    if pots & near - top - bottom:
        return 0, float("inf")                                                       # wired in a way that is not worked out here
    return (0 if pots & top else abs(vout)), (float("inf") if pots & bottom else abs(vout))


def _is_pot(comp):
    return bool(re.search(r"potentiometer|r_pot|trim|variable|rheostat", " ".join(str(comp.get(k) or "") for k in ("lib_id", "footprint", "value", "description")), re.I))


def _named_volts(w, net, depth=2, seen=()):
    """(net, voltage in its name), also for the net behind a bead, shunt, fuse or net tie."""
    v = _output_volts(net) if net and not net.startswith("__unnamed") else None
    if v or not net or not depth or w.level(net) == GND:
        return (net, abs(v)) if v else None
    for c, _, _ in w.on(net, *seen):
        ohms = w.ctx.parsed_values.get(c["reference"])
        if c["type"] in ("ferrite_bead", "fuse", "net_tie") or c["type"] == "resistor" and ohms is not None and ohms < 0.5:
            if hit := _named_volts(w, w.far(c["reference"], net), depth - 1, (*seen, c["reference"])):
                return hit
    return None


def check_output_voltage(ctx, w, regulators):
    out = []
    for reg in regulators:
        comp, vout = ctx.comp_lookup.get(reg.get("ref")), reg.get("estimated_vout")
        fixed = bool(comp) and bool(_FIXED_NAME.search(f"{comp.get('value') or ''} {comp.get('mpn') or ''}"))
        coded = _coded_volts(comp) if comp and (fixed or not vout) else None
        vout = coded if fixed else vout or coded
        if not comp or not vout or not is_fitted(comp):
            continue
        rail = reg.get("output_rail")
        named = _named_volts(w, rail)
        if not named and rail:                     # a switcher whose switch pin is called OUT (LM2596): the output is behind the coil
            coils = [c["reference"] for c, _, _ in w.on(rail, comp["reference"]) if c["type"] == "inductor"]
            named = _named_volts(w, w.far(coils[0], rail)) if len(coils) == 1 else None
        if not named or abs(abs(vout) - named[1]) <= 0.1 * named[1]:
            continue
        net, volts = named
        reach = None if fixed else _pot_range(w, reg, vout)
        if reach and reach[0] <= volts <= reach[1] * 1.1:
            continue
        ref, div, vref = comp["reference"], reg.get("feedback_divider"), reg.get("assumed_vref")
        if coded or reg.get("vref_source") == "fixed_suffix" or not div:
            out.append(_finding(ctx, "RV-001", comp, f"{_name(net)} is made by {_label(comp)}, which is a {abs(vout):g} V part",
                                f"The part number of {ref} names a fixed {abs(vout):g} V output, but its output net is called {_name(net)}."
                                + (f" It does not use the divider {div['r_top']['ref']} and {div['r_bottom']['ref']}: that needs the adjustable version." if fixed and div and div.get("r_top") and div.get("r_bottom") else ""),
                                f"Fit the {volts:g} V version of {ref}, or rename the net.", [reg.get("output_rail"), net], True,
                                f"Everything on {_name(net)} gets {abs(vout):g} V"))
            continue
        top, bottom, ratio = div["r_top"], div["r_bottom"], div["ratio"]
        three_terminal = div.get("reference") == "out_adj"
        needed = volts * (1 - ratio if three_terminal else ratio)               # the reference that would give the named voltage
        table_key = _longest_vref_key((comp.get("mpn") or comp.get("value") or "").upper()) or ""
        known = three_terminal or reg.get("vref_source") == "datasheet" or reg.get("vref_source") == "lookup" and len(table_key) != 3
        if not known and any(abs(needed - v) <= 0.04 * v for v in _USUAL_VREFS):
            continue
        used = {r for arm in (top, bottom) for r in arm.get("parallel_refs") or [arm["ref"]]}
        extra = [c for c, _, _ in w.on(reg.get("fb_net"), ref) if c["type"] == "resistor" and c["reference"] not in used]
        sure = known and not extra
        r1, r2 = f"{top['ref']} ({top['value']})", f"{bottom['ref']} ({bottom['value']})"
        what = f"{_name(net)} is set to about {abs(vout):.3g} V, not {volts:g} V, by {r1} and {r2} at {_label(comp)}"
        if not known:
            what = f"{_name(net)} may not be {volts:g} V: {r1} and {r2} at {_label(comp)} give that only with an unusual {needed:.2f} V reference"
        out.append(_finding(
            ctx, "RV-001", comp, what,
            f"{ref} sets its output with {r1} and {r2}. "
            + (f"With its {vref:g} V reference that gives {abs(vout):.3g} V, while the net is named {_name(net)}." if known else
               f"Its reference voltage is not known here. For {volts:g} V it would have to be {needed:.2f} V.")
            + (f" {', '.join(c['reference'] for c in extra)} also acts on the feedback pin and was not counted." if extra else ""),
            f"Check the two resistors against the output voltage formula in the datasheet of {ref}.", [net, reg.get("fb_net")], sure,
            f"Everything on {_name(net)} gets the wrong voltage", (top["ref"], bottom["ref"])))
    return out


_NODE_PIN = re.compile(r"(?:SW|LX|PH|PHASE|SWITCH|SWN|VSW|SW_?OUT)_?([A-D1-4]?)", re.I)
_BRIDGE_PIN = re.compile(r"(?:VS|HS|SH)_?([A-D1-4]?)", re.I)                # a gate driver's: IR2104 VS, UCC27211 HS, DRV8301 SH_A
_OTHER_BOOT_NAMES = re.compile(r"(?:BS|CB|BOOST|HB|VB)_?[A-D1-4]?", re.I)   # MP2307 BS, LMR51430 CB, MCP16301 BOOST; counted only beside a switch pin in use
_NO_MODE_PINS = re.compile(r"STM32|GD32|AT32|CH32|ESP|MCU|IMX|RT10|LPC|KINETIS|MK\d", re.I)       # their BOOT pin selects the start-up mode


# A bootstrap capacitor hands its charge to the gate of the upper transistor each cycle. A separate power transistor takes
# at least about 5 nC, which already pulls 1 nF down by 5 V. A chip with its own small transistors can need much less:
# TI's LM5164 asks for 1.5 to 2.5 nF, and a larger one damages it (SNVSAU4C and SNVSB51C, recommended operating conditions)
_LEAST_BOOTSTRAP, _LEAST_BOOTSTRAP_INSIDE = 4.7e-9, 1.5e-9


def _small_bootstrap(ctx, w, comp, pin, net):
    ref, own = comp["reference"], {n for _, n in w.pins(comp["reference"]).values()}
    caps = [(c, ctx.parsed_values.get(c["reference"])) for c, _, _ in w.on(net, ref) if c["type"] == "capacitor" and (f := w.far(c["reference"], net)) in own and w.level(f) != GND]
    # "104" is a marking code (100 nF) and "0402" a package, not picofarads
    total = 0 if not caps or any(not v or v <= 0 or re.fullmatch(r"\d+(?:[\s/,_-]+\d+(?:\.\d+)?\s?V\w*)?", str(c.get("value") or "").strip(), re.I) for c, v in caps) else sum(v for _, v in caps)
    outside = any(_GATE_DRIVE_PIN.fullmatch(re.sub(r"[{}~]", "", name).upper()) for name, _ in w.pins(ref).values())
    if not 0 < total < (_LEAST_BOOTSTRAP if outside else _LEAST_BOOTSTRAP_INSIDE):
        return []
    c = caps[0][0]
    return [_finding(ctx, "HP-004", c, f"{_label(c)} is far too small for the bootstrap pin {pin} of {_label(comp)}",
                     f"This capacitor turns on the upper transistor. Every gate takes some nanocoulombs, and {_farads(total)} cannot give them without losing volts, "
                     "so the transistor turns on badly or not at all.", f"Fit the value that the datasheet of {ref} asks for, not simply a large one: some chips have an upper limit too.", [net], False,
                     "The supply or driver does not work", [ref])]


def check_bootstrap(ctx, w, _regulators, _crystals):
    """HP-001: a switching regulator's bootstrap pin without its capacitor to the switch pin."""
    out = []
    for comp in ctx.components:
        if comp["type"] != "ic" or not is_fitted(comp) or _NO_MODE_PINS.search(f"{comp.get('value') or ''} {symbol_name(comp.get('lib_id') or '')}"):
            continue
        ref = comp["reference"]
        pins = w.pins(ref)
        switches = [(m[1].upper(), net) for name, net in pins.values() if net and (m := _NODE_PIN.fullmatch(re.sub(r"[~{}]", "", name)))]
        for name, net in pins.values():
            allegro = re.fullmatch(r"C[ABC]", name.upper()) and any(nm.upper() == "GH" + name[-1].upper() for nm, _ in pins.values())        # A4957: CA, SA, GHA
            if not net or w.level(net) or not (_is_bootstrap_pin_name(name) or _OTHER_BOOT_NAMES.fullmatch(name) or allegro):
                continue
            channel = m[1] if (m := re.search(r"_?([A-D1-4])$", name.upper())) else ""
            mine = [n for c, n in switches if not channel or not c or c == channel]
            # only a channel in use: something other than capacitors, usually the coil, hangs on its switch pin
            mine = [n for n in mine if any(c["type"] in ("inductor", "transformer") for c, _, _ in w.on(n, ref))]
            if not mine:
                mine = [n for nm, n in pins.values() if n and (m := _BRIDGE_PIN.fullmatch(nm)) and (not channel or not m[1] or m[1].upper() == channel)
                        and not w.level(n) and any(c["type"] == "transistor" for c, _, _ in w.on(n, ref))]
            if not mine and allegro:
                mine = [n for nm, n in pins.values() if n and nm.upper() == "S" + name[-1].upper() and not w.level(n)]
            if not mine:
                continue
            if _bootstrap_capacitor(ctx, ref, net):
                out += _small_bootstrap(ctx, w, comp, name, net)
                continue
            rest = [c for c, _, _ in w.on(net, ref) if c["type"] != "test_point"]
            to_ground = [c for c in rest if c["type"] == "capacitor" and w.level(w.far(c["reference"], net)) == GND]
            if any(c["type"] != "diode" for c in rest) and not to_ground:
                continue                                                                      # some other arrangement
            wrong = f"{to_ground[0]['reference']} goes to ground instead of the switch pin" if to_ground else "only a diode is connected to it" if rest else "nothing is connected to it"
            out.append(_finding(
                ctx, "HP-001", comp, f"{_label(comp)} has no bootstrap capacitor at pin {name}: {wrong}",
                f"The capacitor from {name} to the switch pin ({_name(mine[0])}) drives the upper transistor. Without it the circuit does not start, "
                "or works badly.", f"Fit the capacitor that the datasheet of {ref} asks for between {name} and the switch pin, usually 100 nF.",
                [net, mine[0]], not to_ground, "The supply or driver does not work", [c["reference"] for c in to_ground]))
    return out


# The largest load a crystal is made for is about 30 pF; most ask for 6 to 20 pF.
_MOST_CRYSTAL_LOAD = 33.0


def _farads(value):
    return next(f"{value * k:g} {u}" for k, u in ((1e12, "pF"), (1e9, "nF"), (1e6, "uF")) if value * k < 1000 or u == "uF")


def check_crystal_capacitors(ctx, w, _regulators, crystals):
    """HP-002: crystal capacitors that no crystal asks for. A load that the value states is checked by XT-001."""
    out = []
    for x in crystals:
        legs = crystal_load_legs(x.get("load_caps") or [])
        comp = ctx.comp_lookup.get(x.get("reference"))
        if len(legs) != 2 or not comp or x.get("load_cap_status") in ("out_of_spec", "marginal"):
            continue
        a, b = sorted(legs, key=lambda leg: leg["farads"])
        pf = lambda leg: f"{' + '.join(leg['refs'])} ({_farads(leg['farads'])})"
        load = x.get("effective_load_pF") or 0
        if a["farads"] > 0 and b["farads"] >= 3 * a["farads"]:
            what = f"The two capacitors of crystal {comp['reference']} differ a lot: {pf(b)} and {pf(a)}"
        elif load > _MOST_CRYSTAL_LOAD:
            what = f"The capacitors of crystal {comp['reference']} look too large: {pf(a)} and {pf(b)} load it with about {load:.0f} pF"
        else:
            continue
        out.append(_finding(ctx, "HP-002", comp, what,
                            "The two capacitors are normally equal, and together they give the load that the crystal's datasheet names, mostly 6 to 20 pF. "
                            "Other values shift the frequency or stop the crystal from starting.",
                            f"Compare both values with the load capacitance in the datasheet of {comp['reference']}.",
                            [leg["net"] for leg in legs], False, "The clock may not start", [r for leg in legs for r in leg["refs"]], severity="warning"))
    return out


# Parts whose C1+ and C1- are a charge pump; on others these names are comparator inputs
_RS232 = re.compile(r"(?:MAX|ST|SP|ICL|ADM|LT|TRS|SN65C|HIN|ISL)\d*(?:232|202|2[0-4]\d|32[2-4]\d)", re.I)
_PUMP_PARTS = re.compile(r"DRV8[1-8]\d\d|TMC[25]\d{3}|A49\d\d", re.I)

_FLYING = [(re.compile(p, re.I), q) for p, q in ((r"CPH(\d?)", "CPL{}"), (r"CP1", "CP2"), (r"C(\d)\+", "C{}-"), (r"CAP(\d?)\+", "CAP{}-"), (r"C(\d)P", "C{}N"), (r"CP(\d?)P", "CP{}N"), (r"CPO", "CPI"), (r"CFLY(\d?)\+", "CFLY{}-"), (r"C\+", "C-"))]


def check_charge_pump(ctx, w, _regulators, _crystals):
    """HP-003: a charge pump without its capacitor. Reported only when nothing else is on the pins: C1+ also names a comparator input."""
    out = []
    for comp in ctx.components:
        if comp["type"] != "ic" or not is_fitted(comp):
            continue
        ref = comp["reference"]
        nets = {re.sub(r"[_ ]", "", name).upper(): net for name, net in w.pins(ref).values() if name}
        known = bool(_PUMP_PARTS.search(str(comp.get("value") or "")))
        rs232 = bool(_RS232.search(str(comp.get("value") or "")))
        bare = lambda net: net and not w.level(net) and not (ctx.nets.get(net) or {}).get("no_connect") and not [c for c, _, _ in w.on(net, ref) if c["type"] != "test_point"]
        pairs = [(name, other) for name in nets for rx, q in _FLYING if (m := rx.fullmatch(name)) and (other := q.format(*m.groups())) in nets]
        if not rs232:
            pairs = [p for p in pairs if not re.fullmatch(r"C\d[+P]", p[0])]
        for a, b in pairs:
            if bare(nets[a]) and bare(nets[b]) and (rs232 or known or a.startswith(("CPH", "CAP", "CFLY"))):
                out.append(_finding(ctx, "HP-003", comp, f"{_label(comp)} has no capacitor between its charge-pump pins {a} and {b}",
                                    f"{ref} makes an extra voltage by charging a capacitor between these pins. Without it, the outputs that need that voltage do not work.",
                                    f"Fit the capacitor that the datasheet of {ref} asks for between {a} and {b}.", [nets[a], nets[b]], True, "The chip does not work as intended"))
        if "VCP" in nets and (pairs or known) and bare(nets["VCP"]):
            out.append(_finding(ctx, "HP-003", comp, f"{_label(comp)} has no capacitor at its charge-pump output VCP",
                                "The charge pump stores its voltage in a capacitor from VCP to the supply pin.",
                                f"Fit the capacitor that the datasheet of {ref} asks for at VCP.", [nets["VCP"]], True, "The chip does not work as intended"))
    return out


# --- PW-001 and PW-002: enables and supply inputs ------------------------------------------------------------

_ENABLE_PIN = re.compile(r"(?:EN|ENABLE|RUN|CE|SHDN|ON|ON/OFF|ON/~OFF|EN/UVLO)\d?")


def check_enable_source(ctx, w, regulators, _crystals):
    """PW-001: an enable held high only by the output it switches on. The regulator never starts."""
    out = []
    makers = [reg.get("output_rail") for reg in regulators]
    for reg in regulators:
        comp, rail = ctx.comp_lookup.get(reg.get("ref")), reg.get("output_rail")
        if not comp or not rail or not is_fitted(comp) or makers.count(rail) != 1 or rail == reg.get("input_rail"):
            continue
        ref = comp["reference"]
        if sum(bool(_ENABLE_PIN.fullmatch(re.sub(r"[{}~/]", "", name or "").strip().upper())) for name, _ in w.pins(ref).values()) > 1:
            continue                                            # EN1 and EN2 of a charger choose a current limit (TI BQ24074)
        for name, net in w.pins(ref).values():
            pin = re.sub(r"[{}]", "", name or "").strip().upper()
            low = pin.startswith(("~", "/")) and "SHDN" not in pin
            if not net or low or not _ENABLE_PIN.fullmatch(pin.strip("~/")):
                continue
            pulls = [c for c, _, _ in w.on(net, ref) if c["type"] not in ("capacitor", "test_point")] if net != rail else []
            if net != rail and (not pulls or any(c["type"] != "resistor" for c in pulls)):
                continue
            ends = {w.far(c["reference"], net) for c in pulls} or {rail}
            if {n for n in ends if w.level(n) != GND} != {rail}:
                continue
            # another chip that makes this supply too, or a boost converter, whose coil and diode pass the input on to the output
            if any(c["type"] == "ic" and kind == "power_out" for c, _, kind in w.on(rail, ref)) or str(reg.get("topology") or "").lower() == "boost" or any(
                    c["type"] == "diode" and (ak := _anode_cathode(w, c)) and ak[1] == rail and any(x["type"] == "inductor" for x, _, _ in w.on(ak[0])) for c, _, _ in w.on(rail, ref)):
                continue
            # a switch or connector on the output can start it from elsewhere
            other = [c for c, _, _ in w.on(rail, ref) if c["type"] in ("connector", "diode", "switch", "transistor", "battery")]
            via = f" through {pulls[0]['reference']}" if pulls else ""
            out.append(_finding(ctx, "PW-001", comp, f"{_label(comp)} cannot start: its enable pin {name} is fed{via} by {_name(rail)}, the output it makes itself",
                                f"{ref} makes {_name(rail)} only once {name} is high, and {name} gets its voltage from {_name(rail)}.",
                                f"Connect {name} to the input side of {ref} instead.", [net, rail], not other, f"{_name(rail)} never comes up", [c["reference"] for c in pulls]))
    return out


_OTHER_SUPPLY_PIN = re.compile(r"\+.*|\d+(?:V\d*|P\d)\w*|V?SYS|PWR|POWER|V(?!REF|OUT|FB|SENSE|SNS|O\d?$|MON)\w*")


def check_unsupplied_chip(ctx, w, _regulators, _crystals):
    """PW-002: all supply inputs of a chip are on nets that reach nothing else. Pins typed as supplies are reported by
    NT-001 and PP-001; many home-made symbols leave the type open, and then nothing said so."""
    out = []
    for comp in ctx.components:
        if comp["type"] != "ic" or not is_fitted(comp):
            continue
        ref, pins = comp["reference"], w.pins(comp["reference"])
        names = {num: re.sub(r"[{}~\s]", "", n or "").upper() for num, (n, _) in pins.items()}
        inputs = [num for num, n in names.items() if _SUPPLY_PIN.fullmatch(n)]
        if not inputs and any(re.fullmatch(r"/?EN\w?\d?", n) for n in names.values()) and any(re.fullmatch(r"V?OUT\d?", n) for n in names.values()):
            inputs = [num for num, n in names.items() if re.fullmatch(r"IN\d?", n)]                        # a power switch: IN1, EN1, OUT1
        kinds = {kind for num in inputs for c, pin, kind in w.on(pins[num][1]) if c["reference"] == ref and pin == pins[num][0]}
        if not inputs or len(pins) < 3 or "power_in" in kinds:
            continue
        # supplied through a pin with another name: 3V3, VSYS, 5V
        if any(net and w.level(net) == POS and num not in inputs and _OTHER_SUPPLY_PIN.fullmatch(names[num]) for num, (_, net) in pins.items()):
            continue
        alone = [num for num in inputs if pins[num][1] and not w.level(pins[num][1]) and not (ctx.nets.get(pins[num][1]) or {}).get("no_connect")
                 and not any(q["component"] != ref for q in ctx.nets[pins[num][1]]["pins"])]
        if len(alone) == len(inputs):
            listed = ", ".join(f"{num} ({pins[num][0]})" for num in alone[:4])
            out.append(_finding(ctx, "PW-002", comp, f"{_label(comp)} has no supply: its input pin{'s' * (len(alone) > 1)} {listed} connect{'s' * (len(alone) == 1)} to nothing",
                                f"No other part is on the net of {listed}, and {ref} has no other supply pin.", f"Connect the supply input of {ref}.",
                                [pins[num][1] for num in alone], True, "The chip does not work"))
    return out


# --- HP-008: a supply without any capacitor --------------------------------------------------------------------

_MODULE = re.compile(r"DEV-?KIT|XIAO|FEATHER|NODEMCU|SUPER ?MINI|\bPICO\b|NANO|TEENSY|ARDUINO|BLUE ?PILL|WEMOS|\bD1 ?MINI|MODULE|BREAKOUT|BOARD|GY-\d+|\bCM[45]\b|SOCKET"
                     r"|\bHC-?SR\d+|\bHC-?(?:0[56]|12)\b|\bHM-?1\d\b|DF-?PLAYER|POLOLU|STEPSTICK|PRO ?MICRO|\bDHT\d\d|\bAM23\d\d", re.I)


def _on_its_own_board(comp, pins):
    """A ready module: it brings its own capacitors, and its symbol shows only the pins of its header."""
    return bool(_MODULE.search(_text(comp)) or re.search(r"PinHeader|PinSocket|(?<!RF_)Module|Breakout", comp.get("footprint") or "") or len(pins) <= 8 and re.search(r"OLED|LCD|TFT", f'{comp.get("value")} {comp.get("mpn")} {symbol_name(comp.get("lib_id") or "")}', re.I))


# names of a supply pin that say its voltage, used where nothing else could be meant
_NAMED_SUPPLY = re.compile(r"\+?[35]V3?|\+?3\.3V|V(?:DD|CC)_?(?:3P3|3V3|33|5V|IO)(?:_\w+)?|VCC\+|VDD\+")


def check_bare_supply_nets(ctx, w, _regulators, _crystals):
    """A supply that feeds chips and has no capacitor anywhere, not even behind a bead, coil, fuse, switch or jumper."""
    out = []
    for net, info in ctx.nets.items():
        if info.get("no_connect") or w.level(net) in (GND, NEG) or w.level(net) is None and net.startswith("__unnamed") or _SWITCHED_NODE.search(net_leaf(net).upper()):
            continue
        fed = {}
        for c, pin, kind in w.on(net):
            name = re.sub(r"[{}~\s]", "", pin or "").upper()
            if (c["type"] == "ic" and (_SUPPLY_PIN.fullmatch(name) or kind == "power_in" and _NAMED_SUPPLY.fullmatch(name)) and kind in ("power_in", "passive", "unspecified", "bidirectional", "", "input")
                    and not (name == "VS" and any(_HIGH_SIDE.fullmatch((n or "").strip().upper()) for n, _ in w.pins(c["reference"]).values()))
                    and not is_esd_array_ic(c) and not _on_its_own_board(c, w.pins(c["reference"])) and len({n for _, n in w.pins(c["reference"]).values()}) > 2):
                fed.setdefault(c["reference"], []).append(pin)
        if any(c["type"] == "battery" for c, _, _ in w.on(net)):        # a backup cell at a clock chip is steady by itself; a charger needs its capacitor
            fed = {r: p for r, p in fed.items() if any(re.search(r"VBUS|VSYS|CHG|ISET|PROG", n or "", re.I) for n, _ in w.pins(r).values())}
        if not fed or w.level(net) is None and len({c["reference"] for c, _, _ in w.on(net)}) < 2 or _has_capacitor(w, net):
            continue
        chips = sorted(fed)
        listed = ", ".join(f"{r} ({fed[r][0]})" for r in chips[:5]) + (f" and {len(chips) - 5} more" if len(chips) > 5 else "")
        out.append(_finding(ctx, "HP-008", ctx.comp_lookup[chips[0]], f"No capacitor anywhere on {_name(net)}, which supplies {listed}",
                            f"No capacitor is on this net or behind a bead, coil, fuse, switch or jumper on it. Nearly every chip needs one at each supply pin, usually 100 nF, and a regulator or charger more.",
                            f"Look up in the datasheet of {chips[0]} which capacitors {fed[chips[0]][0]} needs, and place them next to the pin.", [net], True,
                            "The chip resets or misbehaves when its current changes, and a regulator may oscillate", chips[1:], severity="warning"))
    return out


_HIGH_SIDE = re.compile(r"VB\d?|HB\d?|V?BST|V?BOOT")                 # a chip with such a pin drives an upper transistor, and its VS is that one's source
_SWITCHED_NODE = re.compile(r"(?:^|_)(?:SW|LX|PH|PHASE)(?:_|\d|$)|_EN(?:_|$)|DETECT|SENSE")


def _has_capacitor(w, net, seen=(), depth=2):
    for c, _, _ in w.on(net):
        if c["type"] == "capacitor" or c["type"] == "other" and re.fullmatch(r"[a-z]?C\d+\w?", c["reference"]):
            return True
        ohms = w.ctx.parsed_values.get(c["reference"])
        if depth and (c["type"] in _THROUGH or c["type"] == "resistor" and ohms is not None and ohms <= 10):
            other = w.far(c["reference"], net)
            if other and other not in seen and w.level(other) != GND and _has_capacitor(w, other, (*seen, net), depth - 1):
                return True
    return False


# --- HP-005 and HP-006: transistor gates ---------------------------------------------------------------------

_GATE_DRIVE_PIN = re.compile(r"(?:G[HL]|[HL]G|HO|LO|GATE_?[HL]|DRV[HL]|[HL]DRV|UGATE|LGATE|HGATE|HSG|LSG)_?[A-D1-4U-W]?")
_LARGEST_GATE_OHMS = 470


def _has_gpio(w, comp):
    """A processor: many of its pins are free inputs and outputs until the program sets them."""
    return sum(any(re.match(r"(?:[PR][A-K]|GPIO|GP|IO|P|D|A)_?\d", part) for part in re.split(r"[/\s(]", (name or "").upper())) for name, _ in w.pins(comp["reference"]).values()) >= 4


_LEAST_GATE_VOLTS = 0.8                 # below this no common small MOSFET turns on (2N7002: 1 to 2.5 V, onsemi 2N7002K datasheet, VGS(th))


def _weak_gate(ctx, w, comp, t):
    """HP-007: the pull-down of a gate and the resistor that should lift it form a divider that leaves too little."""
    ref, gate, ohms = comp["reference"], t["G"], ctx.parsed_values.get
    if w.level(t["S"]) != GND or _channel(comp) == "P":
        return None
    near = [c for c, _, _ in w.on(gate, ref)]
    down = [r for r in near if r["type"] == "resistor" and w.level(w.far(r["reference"], gate)) == GND and ohms(r["reference"])]
    if len(down) != 1:
        return None
    # each way that can lift the gate: a resistor straight from a supply, or a diode behind one
    ways = []
    for c in near:
        far = w.far(c["reference"], gate)
        if not far or w.level(far) == GND:
            continue
        if c["type"] == "resistor" and w.level(far) == POS:
            ways.append((c, far, 0.0))
        elif c["type"] == "diode" and (ak := _anode_cathode(w, c)) and ak == (far, gate) and not w.level(far):
            ways += [(r, w.far(r["reference"], far), 0.5) for r, _, _ in w.on(far, c["reference"])
                     if r["type"] == "resistor" and w.level(w.far(r["reference"], far)) == POS and not any(x["type"] in ("ic", "connector", "switch") for x, _, _ in w.on(far, c["reference"]))]
    for r, rail, drop in ways:
        up, down_ohms, volts = ohms(r["reference"]), ohms(down[0]["reference"]), w.volts(rail)
        if volts is None and re.fullmatch(r"V?SYS|VCC|VDD|VUSB|VBUS|USB_?5V", rail.rpartition("/")[2].upper()):
            volts = 5.0                                         # a supply without a figure in its name: such a one is rarely higher
        if not up or not volts or volts <= 0:
            continue
        gets = max(0.0, volts - drop) * down_ohms / (up + down_ohms)
        if gets < _LEAST_GATE_VOLTS:
            return _finding(ctx, "HP-007", down[0], f"{_label(down[0])} keeps the gate of {ref} at about {gets:.1f} V, so {r['reference']} ({r.get('value')}) cannot turn it on",
                            f"{r['reference']} from {_name(rail)} and {down[0]['reference']} to ground form a divider: {volts:g} V{' less 0.5 V in the diode' if drop else ''} x {down_ohms:g} / ({up:g} + {down_ohms:g}) = {gets:.2f} V. "
                            f"A small MOSFET needs 1 to 2.5 V.", f"Make {down[0]['reference']} at least ten times {r['reference']}.", [gate, rail], False, f"{ref} never turns on this way", [ref, r["reference"]])
    return None


def check_gate_resistors(ctx, w, _regulators, _crystals):
    """HP-005: a gate driver behind a large resistor. HP-006, one line for the board: gates that float while the processor starts."""
    out, floating = [], []
    for comp in ctx.components:
        if comp["type"] != "transistor" or not is_fitted(comp) or "G" not in (t := _terminals(w, comp)):
            continue
        ref, gate = comp["reference"], t["G"]
        if w.level(gate):
            continue
        near = w.on(gate, ref)
        series = [c for c, _, _ in near if c["type"] == "resistor" and (f := w.far(c["reference"], gate)) and not w.level(f) and f != t["S"]]
        for r in series:
            ohms, far = ctx.parsed_values.get(r["reference"]), w.far(r["reference"], gate)
            driver = next((c for c, pin, _ in w.on(far, r["reference"]) if c["type"] == "ic" and _GATE_DRIVE_PIN.fullmatch(re.sub(r"[{}~]", "", pin).upper())), None)
            if driver and ohms is not None and ohms >= _LARGEST_GATE_OHMS and not any(c["type"] == "diode" for c, _, _ in near):
                out.append(_finding(ctx, "HP-005", r, f"{_label(r)} looks far too large between {driver['reference']} and the gate of {ref}",
                                    f"The gate of a power transistor holds a lot of charge. Through {r.get('value')} it fills slowly, so {ref} stays half on, gets hot, and in a bridge both transistors can conduct at once.",
                                    "Gate resistors are usually 2 to 100 ohm. Check the datasheet of the driver.", [gate, far], False, "The transistor overheats or never switches fully", [ref, driver["reference"]]))
        if low := _weak_gate(ctx, w, comp, t):
            out.append(low)
        # N-channel on ground, driven only by processor pins
        if w.level(t["S"]) != GND or _channel(comp) == "P":
            continue
        serial = {r["reference"] for r in series}
        parts = [(c, kind) for n in [gate] + [w.far(r, gate) for r in serial] for c, _, kind in w.on(n, ref) if c["reference"] not in serial]
        chips = [(c, kind) for c, kind in parts if c["type"] == "ic"]
        if not chips or any(c["type"] not in ("ic", "test_point") for c, _ in parts) or any(kind not in ("bidirectional", "tri_state") or not _has_gpio(w, c) for c, kind in chips):
            continue
        # a reset line or a level shifter does no harm: what matters is a load, or a second transistor that switches one
        if any(c["type"] in ("connector", "inductor", "diode", "transistor", "relay", "motor", "buzzer", "speaker", "fuse") for c, _, _ in w.on(t["D"], ref)):
            floating.append((comp, gate, chips[0][0]["reference"]))
    if floating:
        refs = [c["reference"] for c, _, _ in floating]
        by = ", ".join(dict.fromkeys(chip for _, _, chip in floating))
        few = ", ".join(refs[:8]) + (f" and {len(refs) - 8} more" if len(refs) > 8 else "")
        out.append(_finding(ctx, "HP-006", floating[0][0], f"nothing holds the gate of {few} off while {by} starts",
                            f"Until its program runs, the pins of {by} are inputs. The gate of {few} then floats, and what it switches can turn on by itself for a moment.",
                            "Fit a resistor of 10k to 100k from each gate to ground, unless a short pulse at power-up does no harm.", [g for _, g, _ in floating], False,
                            "A motor, relay or heater can switch on during start-up", refs[1:]))
    return out


# --- XP-003: antenna connectors ------------------------------------------------------------------------------

_COAXIAL = re.compile(r"(?<![A-Z])U\.?FL(?![A-Z])|I-?PEX|MMCX|(?<![A-Z])MCX|(?<![A-Z])(?:RP-?)?SMA(?![A-Z]|_DO)|(?<![A-Z])BNC|Coaxial", re.I)


def check_antenna_ground(ctx, w, _regulators, _crystals):
    out = []
    for comp in ctx.components:
        if comp["type"] != "connector" or not is_fitted(comp) or not _COAXIAL.search(f"{comp.get('value') or ''} {symbol_name(comp.get('lib_id') or '')} {(comp.get('footprint') or '').split(':')[-1]}"):
            continue
        ref, pins = comp["reference"], w.pins(comp["reference"])
        nets = {n for _, n in pins.values() if n}
        if len(pins) < 2 or not nets or any(w.level(n) == GND or "GND" in n.upper() for n in nets):
            continue
        # a net with a part behind it may be the return of an isolated or balanced input
        free = [num for num, (_, n) in pins.items() if not n or not any(q["component"] != ref for q in ctx.nets[n]["pins"])]
        if not free or len(free) == len(pins):
            continue
        out.append(_finding(ctx, "XP-003", comp, f"the shield of antenna connector {_label(comp)} is not on ground: pin {', '.join(free[:4])} connects to nothing",
                            f"The signal of a coaxial connector returns through its shield. No pin of {ref} is on ground.", f"Connect the shield pin of {ref} to ground.",
                            [pins[num][1] for num in free], False, "The antenna or signal hardly works"))
    return out


# --- PN-001: pin numbers -------------------------------------------------------------------------------------

def check_symbol_pins(ctx, w, _regulators, _crystals):
    """PN-001 against KiCad's library; PN-002 lists the parts it cannot judge, for a comparison with their datasheets."""
    out, seen, unknown = [], set(), {}
    own_libraries = kicad_symbols.library_names()
    for comp in ctx.components:
        ref = comp["reference"]
        if comp["type"] not in ("ic", "transistor", "led") or not is_fitted(comp) or ref in seen:
            continue
        seen.add(ref)
        if not (lib := w.reference(comp)):
            if len(w.pins(ref)) > 2 and own_libraries is not None and (nick := (comp.get("lib_id") or "").rpartition(":")[0]) and nick not in own_libraries:
                name = _label(comp).partition(" ")[2].strip("()") or ref
                unknown.setdefault((name, comp.get("lib_id"), tuple(sorted((num, n) for num, (n, _) in w.pins(ref).items()))), (comp, []))[1].append(ref)
            continue
        own = {num: name for num, (name, _) in w.pins(ref).items()}
        if len(set(own) ^ set(lib["pins"])) > max(2, len(own) // 8):
            continue                                            # another package, or another part
        moved = kicad_symbols.moved_pins(own, lib["pins"])
        if len(moved) < 2:
            continue
        listed = "; ".join(f"pin {num} is {mine} here and {theirs} in KiCad's symbol" for num, mine, theirs, _ in moved[:4]) + (f"; and {len(moved) - 4} more" if len(moved) > 4 else "")
        pins = w.pins(ref)
        out.append(_finding(ctx, "PN-001", comp, f"{_label(comp)} has other pin numbers than KiCad's own symbol for this part and package: {listed}",
                            f"The symbol {comp.get('lib_id')} was compared with {lib['library']}:{lib['name']}, which is made for the footprint {(comp.get('footprint') or '').rpartition(':')[2]}. {listed[0].upper() + listed[1:]}.",
                            f"Compare the pin table in the datasheet of {ref} with both symbols, for exactly this package.", [pins[num][1] for num, *_ in moved], False,
                            "The part is wired to the wrong pins", severity="error"))
    if unknown:
        rows = [f"{', '.join(refs)} {name}: " + ", ".join(f"{num} {n or '?'}" for num, (n, _) in sorted(w.pins(c["reference"]).items(), key=lambda x: (len(x[0]), x[0]))[:64])
                for (name, *_), (c, refs) in unknown.items()]
        finding = _finding(ctx, "PN-002", next(iter(unknown.values()))[0], f"{len(unknown)} part{'s use' if len(unknown) > 1 else ' uses'} a symbol that KiCad's library cannot confirm: "
                           + ", ".join([name for name, *_ in unknown][:12]) + (f" and {len(unknown) - 12} more" if len(unknown) > 12 else ""),
                           "Pin numbers of a symbol as they are in the schematic. " + "; ".join(rows) + ".",
                           "Compare each of these pin tables with the datasheet, for the package that is fitted. Wrong pin numbers are the most common fault that no other check can see.",
                           [], True, "", [r for _, refs in list(unknown.values()) for r in refs][1:], severity="info")
        out.append(finding)
    return out


# --- XP-005: surge parts on nets that reach nothing -----------------------------------------------------------

def check_idle_protection(ctx, w, _regulators, _crystals):
    out = []
    for comp in ctx.components:
        ref = comp["reference"]
        if comp["type"] not in ("ic", "diode") or not is_fitted(comp) or not (is_esd_array_ic(comp) or is_tvs_diode(comp)):
            continue
        lines = {n for _, n in w.pins(ref).values() if n and w.level(n) != GND and not (ctx.nets.get(n) or {}).get("no_connect")}
        # only nets that were given a name: somebody meant them to go somewhere
        alone = sorted(n for n in lines if not n.startswith("__unnamed") and not any(q["component"] != ref for q in ctx.nets[n]["pins"]))
        if len(alone) >= 2 and len(alone) * 2 >= len(lines):
            out.append(_finding(ctx, "XP-005", comp, f"{_label(comp)} protects nothing: {', '.join(map(_name, alone[:6]))} connect{'s' * (len(alone) == 1)} to no other part",
                                f"The nets of this surge part have names, but no other part is on them. A misspelt label does this.",
                                f"Compare these net names with those of the connector that {ref} should protect.", alone, True, "The connector has no protection", severity="warning"))
    return out


# --- XP-004: data and clock swapped at a processor ------------------------------------------------------------

_PARTNER = {("I2C", "SDA"): "SCL", ("I2C", "SCL"): "SDA", ("SPI", "MOSI"): "MISO", ("SPI", "MISO"): "MOSI"}


def _bare(name):
    return re.split(r"[-/ ]", re.sub(r"[~{}]", "", name or "").upper())[0]


def _pin_functions(ctx, comp, num, name, reference=None):
    """The I2C and SPI roles the hardware can give this pin, or None when that is not known. STM32 and similar symbols
    list them. RP2040 and RP2350: I2C data on even and clock on odd GPIOs; SPI receives on 4n and sends on 4n + 3
    (table "GPIO functions" in both datasheets)."""
    if re.search(r"RP2040|RP2350", _text(comp), re.I) and (m := re.match(r"GP(?:IO)?_?(\d+)(?!\d)", (name or "").upper())):
        n = int(m[1])
        return {("I2C", "SCL" if n % 2 else "SDA")} | ({("SPI", "MISO")} if n % 4 == 0 else {("SPI", "MOSI")} if n % 4 == 3 else set())
    alts = ((ctx.lib_symbols.get(comp.get("lib_name") or comp.get("lib_id")) or ctx.lib_symbols.get(comp.get("lib_id")) or {}).get("alternates") or {}).get(num)
    if not alts and reference and name:                         # a symbol without them, but KiCad's has a pin of this name
        alts = next((reference["alternates"].get(n) for n, own in reference["pins"].items() if _bare(own) == _bare(name)), None)
    if not alts:
        return None
    names = [a["name"] if isinstance(a, dict) else str(a) for a in alts]
    return {r for a in names if (r := _net_role(a)) and r[0] in ("I2C", "SPI")}


def check_processor_pins(ctx, w, _regulators, _crystals):
    out, seen = [], set()
    for comp in ctx.components:
        ref = comp["reference"]
        if comp["type"] != "ic" or not is_fitted(comp) or ref in seen:
            continue
        seen.add(ref)
        wrong = []
        for num, (name, net) in w.pins(ref).items():
            role = _net_role(net)
            if role not in _PARTNER or w.level(net) or not (can := _pin_functions(ctx, comp, num, name, w.any_package(comp))):
                continue
            if role not in can and (role[0], _PARTNER[role]) in can:
                # RP2040 pins send or receive, whichever side it is on: as the slave of another processor, or of
                # whatever plugs into a plain header, they are the other way round
                if role[0] == "SPI" and re.search(r"RP2040|RP2350|Pico", _text(comp), re.I) and not any(
                        c["type"] == "ic" and not _has_gpio(w, c) or c["type"] == "connector" and not re.fullmatch(r"(?:PIN|P)?_?\w?\d*|~", pin.upper()) for c, pin, _ in w.on(net, ref)):
                    continue
                wrong.append((num, name, net, role))
        if wrong:
            listed = "; ".join(f"{_name(net)} is on pin {num} ({name}), which can only be {_PARTNER[role]}" for num, name, net, role in wrong)
            out.append(_finding(ctx, "XP-004", comp, f"data and clock, or send and receive, look swapped at {_label(comp)}: {listed}",
                                f"The hardware of {ref} gives each pin a fixed role on I2C and SPI: {listed}.",
                                "Swap these two nets at the processor. Ignore this if the program drives the pins itself, or the chip can swap them.",
                                [net for _, _, net, _ in wrong], False, "The bus does not work with the chip's own hardware"))
    return out


def note_parts_left_out(ctx, w):
    """NT-006: most checks skip a part marked "Exclude from board"; said once, so that nobody takes its circuit for checked."""
    parts = {c["reference"]: c for c in ctx.components if c.get("on_board") is False and not c.get("dnp") and len(w.pins(c["reference"])) > 1}
    if not any(c["type"] in ("ic", "transistor", "diode", "led") for c in parts.values()):
        return []
    refs = list(parts)
    few = ", ".join(refs[:10]) + (f" and {len(refs) - 10} more" if len(refs) > 10 else "")
    return [_finding(ctx, "NT-006", parts[refs[0]], f"{len(refs)} part{'s' * (len(refs) > 1)} marked \"Exclude from board\", so most checks skip {'them' if len(refs) > 1 else 'it'}: {few}",
                     f"The marked parts are {', '.join(refs)}. If they belong to a second board, their circuit has not been checked here.",
                     "Nothing to do if they are meant to be left out. To check them, take the mark off in a copy of the schematic and run the check on that.", [], True,
                     "A fault in the circuit of these parts is not found", refs[1:], "info")]


def run_gate_checks(ctx: AnalysisContext, regulators: list[dict] = (), crystals: list[dict] = ()) -> list[dict]:
    w = _Wiring(ctx)
    out = check_output_voltage(ctx, w, regulators)
    for check in (check_bootstrap, check_crystal_capacitors, check_charge_pump, check_enable_source, check_unsupplied_chip, check_gate_resistors, check_antenna_ground, check_symbol_pins,
                  check_idle_protection, check_processor_pins, check_bare_supply_nets):
        out += check(ctx, w, regulators, crystals)
    for check in (check_capacitor_polarity, check_diode_polarity, check_diode_footprints, check_transistor_polarity, check_chip_supply, check_usb_c_contacts, check_swapped_signals, check_esp_pins, check_pin_abilities,
                  note_parts_left_out, check_transistor_pins, check_joined_nets, check_supply_wiring, check_serial_lines, check_missing_pads, check_packages, check_part_limits, *COMMON_MISTAKES, check_pin_sheets):
        out += check(ctx, w)
    return _once(out)


# What a pin sheet (DT) finds and another rule has already said about the same pin: the other rule knows more about the circuit.
_ALREADY_SAID = (("DT-002", "", "PO-006"), ("DT-003", "", "PO-006"), ("DT-003", r"\(V_?CC_?A\) is on", "PW-007"), ("DT-003", r"\((?:EN|ENABLE)\) is on", "PW-011"),
                 ("DT-004", " has no capacitor ", "HP-"), ("DT-004", " has no coil", "PW-004"))


def _once(found):
    renumbered = {f["components"][0] for f in found if f["rule_id"] == "PN-001"}      # a pin table that is wrong as a whole is said once
    said = [(f["rule_id"], f["components"][0], set(f["nets"])) for f in found if f["components"]]

    def again(f):
        if f["rule_id"] in ("PN-004", "DT-001"):
            return f["components"][0] in renumbered
        return any(f["rule_id"] == rule and other.startswith(others) and re.search(words, f["summary"]) and ref == f["components"][0] and nets & set(f["nets"])
                   for rule, words, others in _ALREADY_SAID for other, ref, nets in said)
    return [f for f in found if not again(f)]
