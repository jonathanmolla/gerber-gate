"""Builds small circuits for the tests.  part("D1", "diode", {"1": ("K", "+5V"), "2": ("A", "GND")}, value="SS14")"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in ("kicad", "emc"):
    sys.path.insert(0, str(ROOT / "skills" / p / "scripts"))
from kicad_core.values import parse_value  # noqa: E402
from kicad_types import build_analysis_context  # noqa: E402

RAILS = {"GND", "+3V3", "+5V", "+12V", "-12V", "VCC", "VBUS", "VIN", "VBAT"}


def part(ref, kind, pins, value="", lib="", footprint="", **more):
    """pins: {number: (name, net) or (name, net, type)}"""
    return {"reference": ref, "type": kind, "value": value, "lib_id": lib, "footprint": footprint, "mpn": "", "description": "", "keywords": "",
            "in_bom": True, "on_board": True, "dnp": False,
            "pins": [{"number": n, "name": p[0], "type": p[2] if len(p) > 2 else "passive"} for n, p in pins.items()], "_nets": pins, **more}


def R(ref, value, a, b):
    return part(ref, "resistor", {"1": ("~", a), "2": ("~", b)}, value)


def C(ref, value, a, b="GND", **more):
    return part(ref, "capacitor", {"1": ("~", a), "2": ("~", b)}, value, **more)


def L(ref, a, b, value="10uH"):
    return part(ref, "inductor", {"1": ("~", a), "2": ("~", b)}, value)


def J(ref, *nets, value="Conn"):
    return part(ref, "connector", {str(i + 1): (f"Pin_{i + 1}", n) for i, n in enumerate(nets)}, value)


def D(ref, a, k, value="1N4148", kind="diode", **more):
    return part(ref, kind, {"1": ("K", k), "2": ("A", a)}, value, **more)


def LED(ref, a, k, **more):
    return D(ref, a, k, "LED", "led", **more)


def chip(ref, value, **pins):
    """chip("U1", "X", VIN="+5V:power_in", OUT="+3V3:power_out", SDA="SDA")   a pin name that is no Python word goes in more={...}"""
    more = pins.pop("more", {})
    out = {}
    for i, (name, net) in enumerate({**pins, **more}.items(), 1):
        net, _, kind = net.partition(":")
        out[str(i)] = (name, net or None, kind or "bidirectional")
    return part(ref, "ic", out, value)


def circuit(*parts, rails=RAILS):
    nets = {}
    for p in parts:
        for num, pin in p["_nets"].items():
            if pin[1]:
                n = nets.setdefault(pin[1], {"name": pin[1], "pins": [], "labels": [], "point_count": 1, "no_connect": False})
                n["pins"].append({"component": p["reference"], "pin_number": num, "pin_name": pin[0], "pin_type": pin[2] if len(pin) > 2 else "passive"})
    return build_analysis_context(list(parts), nets, {}, known_power_rails={r for r in rails if r in nets}, source="test")


__all__ = ["part", "R", "C", "L", "J", "D", "LED", "chip", "circuit", "parse_value", "ROOT"]
