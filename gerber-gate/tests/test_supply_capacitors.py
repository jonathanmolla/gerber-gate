"""Which capacitors count as a chip's supply capacitor."""
import unittest

import circuit  # noqa: F401  (sets the import path)
from emc_rules import check_missing_decoupling
from pcb.assembly import analyze_decoupling_placement, find_bare_supplies


def fp(ref, x, pads, value="", library=""):
    """pads: (net, dx, type, name)"""
    return {"reference": ref, "value": value, "library": library, "layer": "F.Cu", "x": x, "y": 0.0,
            "pads": [{"number": str(i), "net_name": n, "abs_x": x + dx, "abs_y": 0.0, "pintype": t, "pinfunction": f} for i, (n, dx, t, f) in enumerate(pads, 1)],
            "pad_nets": {str(i): {"net": n, "pin": f} for i, (n, dx, t, f) in enumerate(pads, 1)}}


def cap(ref, x, a, b="GND", **more):
    return fp(ref, x, [(a, 0, "passive", ""), (b, 1, "passive", "")], "100nF", **more)


def driver(ref="U1"):
    return fp(ref, 0, [("VCC", 0, "power_in", "VM"), ("Net-(U1-VCP)", 1, "power_in", "VCP"), ("GND", 2, "power_in", "GND")], "DRV8874")


def counted(*parts):
    return {e["ic"]: [c["cap"] for c in e["nearby_caps"]] for e in analyze_decoupling_placement(list(parts), {"VCC", "+3V3", "GND"})}


class SupplyCapacitors(unittest.TestCase):
    def test_capacitor_to_ground_counts(self):
        self.assertEqual(counted(driver(), cap("C1", 3, "VCC")), {"U1": ["C1"]})

    def test_charge_pump_capacitor_does_not(self):
        parts = driver(), cap("C1", 3, "VCC", "Net-(U1-VCP)"), cap("C2", 25, "VCC")
        self.assertEqual(counted(*parts), {})
        got = check_missing_decoupling({"footprints": list(parts), "decoupling_placement": []}, {"nets": {
            "VCC": {"pins": [{"component": "U1", "pin_type": "power_in"}]}}})
        self.assertEqual(len(got), 1)
        self.assertIn("C1 is close, but goes to Net-(U1-VCP)", got[0]["description"])
        self.assertIn("nearest one to ground on the same supply is C2, about 25mm", got[0]["description"])

    def test_unusual_references(self):
        self.assertEqual(counted(driver("IC_A_1"), cap("C_A_5", 3, "VCC")), {"IC_A_1": ["C_A_5"]})
        self.assertEqual(counted(driver(), cap("BYP1", 3, "VCC", library="Capacitor_SMD:C_0402_1005Metric")), {"U1": ["BYP1"]})
        self.assertEqual(counted(driver(), cap("CN1", 3, "VCC"), cap("CR1", 3, "VCC", library="Diode_SMD:D_SOD-123")), {})

    def test_between_two_supplies(self):
        u = fp("U1", 0, [("+12V", 0, "power_in", "V+"), ("-12V", 1, "power_in", "V-")], "TL072")
        self.assertEqual(counted(u, cap("C1", 3, "+12V", "-12V")), {"U1": ["C1"]})

    def test_floating_ground_named_by_its_pin(self):
        u = fp("U1", 0, [("VDD_ISO", 0, "power_in", "VDD2"), ("ISO_RET", 1, "power_in", "GND2")], "ISO7721")
        self.assertEqual(counted(u, cap("C1", 3, "VDD_ISO", "ISO_RET")), {"U1": ["C1"]})

    def test_distance_is_from_the_supply_pin(self):
        u = fp("U1", 0, [("VCC", 0, "power_in", "VDD"), ("GND", 20, "power_in", "GND")], "BIG")
        c = fp("C1", 21, [("GND", 0, "passive", ""), ("VCC", 1, "passive", "")], "100nF")
        self.assertEqual(counted(u, c), {})

    def test_one_supply_of_two_is_bare(self):
        u = fp("U1", 0, [("+3V3", 0, "power_in", "VDD"), ("+1V8", 1, "power_in", "VDDIO"), ("Net-(U1-VCP)", 1, "power_in", "VCP"), ("GND", 2, "power_in", "GND")])
        parts = [u, cap("C1", 3, "+3V3")]
        got = find_bare_supplies(parts, analyze_decoupling_placement(parts, {"+3V3", "+1V8"}), {"+3V3", "+1V8"})
        self.assertEqual([(f["rule_id"], f["nets"]) for f in got], [("DC-010", ["+1V8"])])
        parts.append(cap("C2", 4, "+1V8"))
        self.assertEqual(find_bare_supplies(parts, analyze_decoupling_placement(parts, {"+3V3", "+1V8"}), {"+3V3", "+1V8"}), [])

    def test_chip_without_supply_pins(self):
        u = fp("U1", 0, [("A", 0, "input", "A"), ("B", 1, "output", "Y")], "X")
        nets = {"A": {"pins": [{"component": "U1", "pin_type": "input"}]}, "B": {"pins": [{"component": "U1", "pin_type": "output"}]}}
        self.assertEqual(check_missing_decoupling({"footprints": [u], "decoupling_placement": []}, {"nets": nets}), [])


if __name__ == "__main__":
    unittest.main()
