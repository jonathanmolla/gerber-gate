"""Gaps 31, 32 and 12: supplies made inside a chip, and surge protection measured to the connector it protects."""
import unittest

from circuit import C, L, chip, circuit
from emc_rules import check_connector_filtering, check_esd_protection_path
from finding_schema import Det
from signal_detectors import audit_power_pin_dc_paths, audit_rail_sources, join_capacitor_only_supplies


def supplies(*parts, rails=("GND", "+5V", "VDD")):
    ctx = circuit(*parts, rails=set(rails))
    a, b = audit_rail_sources(ctx, power_regulators=[], solder_jumpers=[]), audit_power_pin_dc_paths(ctx)
    join_capacitor_only_supplies(ctx, a, b)
    return [f for f in a + b if f["severity"] != "info"]


class InsideTheChip(unittest.TestCase):
    ASIC = dict(VDD="+5V:power_in", GND="GND:power_in")

    def test_one_line_per_chip(self):
        parts = [chip("U14", "BM1366", **self.ASIC, VDD1_0="VDD1_0:power_in", VDD2_0="VDD2_0:power_in", VDDIO_18_1="__unnamed_2:power_in"),
                 C("C1", "1uF", "VDD1_0"), C("C2", "1uF", "VDD2_0", "VDD1_0"), C("C3", "1uF", "__unnamed_2")]
        got = supplies(*parts, rails=("GND", "+5V", "VDD1_0", "VDD2_0"))
        mine = [f for f in got if "U14" in (f.get("components") or [])]
        self.assertEqual([(f["rule_id"], f["severity"], sorted(f["nets"])) for f in mine], [("RS-001", "warning", ["VDD1_0", "VDD2_0", "__unnamed_2"])])
        self.assertIn("VDD1_0, VDD2_0, VDDIO_18_1", mine[0]["summary"])
        self.assertFalse([f for f in got if f not in mine and set(f["nets"]) & {"VDD1_0", "VDD2_0", "__unnamed_2"}])

    def test_a_plain_supply_pin_stays_an_error(self):
        for pin in ("VDD", "AVDD", "VDDIO", "VDD_1", "VBAT", "VDD_3V3", "VDD33", "VCC3V3", "VDDA_3V3", "VCC_5V0", "VCC12", "VIN_12", "PVDD12", "VCC3_3", "VDD5_0", "VDD33_1", "VCC50_1"):
            got = supplies(chip("U1", "MCU", VCC="+5V:power_in", GND="GND:power_in", more={pin: "__unnamed_1:power_in"}), C("C1", "100nF", "__unnamed_1"))
            self.assertEqual([(f["rule_id"], f["severity"]) for f in got if f["components"] == ["U1"]], [("PP-001", "error")], pin)

    def test_a_chip_without_any_supply_stays_an_error(self):
        got = supplies(chip("U1", "FPGA", GND="GND:power_in", VDD_1V8="__unnamed_1:power_in"), C("C1", "100nF", "__unnamed_1"))
        self.assertEqual([(f["rule_id"], f["severity"]) for f in got if f["components"] == ["U1"]], [("PP-001", "error")])


def at(ref, x, value="", library="", **nets):
    return {"reference": ref, "value": value, "library": library, "x": x, "y": 0, "pad_nets": {str(i): {"net": n} for i, n in enumerate(nets.values(), 1)}}


class SurgeProtection(unittest.TestCase):
    def go(self, *fps):
        pcb = {"footprints": list(fps), "nets": {"1": {"name": "GND"}}, "vias": {"vias": []}}
        sch = {"findings": [{"detector": Det.PROTECTION_DEVICES, "reference": "D1", "type": "tvs"}]}
        return [(f["rule_id"], f["components"]) for f in check_esd_protection_path(pcb, sch)]

    def test_measured_to_its_own_connector(self):
        d1, j3 = at("D1", 10, a="VIN", b="GND"), at("J3", 28, a="+3V3", b="GND")
        self.assertEqual(self.go(d1, at("J1", 0, a="VIN", b="GND"), j3), [])
        self.assertEqual(self.go(d1, at("J1", 40, a="VIN", b="GND"), at("J3", 11, a="+3V3", b="GND")), [("ES-001", ["D1", "J1"])])
        self.assertEqual(self.go(d1, at("J1", 90, a="VIN", b="GND"), j3), [("ES-001", ["D1", "J1"])])

    def test_behind_a_fuse(self):
        d1, f1 = at("D1", 30, a="FUSED", b="GND"), at("F1", 5, a="VIN", b="FUSED")
        self.assertEqual(self.go(d1, f1, at("J1", 0, a="VIN", b="GND"), at("J3", 29, a="SDA", b="GND")), [("ES-001", ["D1", "J1"])])

    def test_the_signal_decides_not_a_shared_supply(self):
        usb = at("J1", 40, a="DP", b="DM", c="VBUS", d="GND")
        self.assertEqual(self.go(at("D1", 0, a="DP", b="DM", c="VBUS", d="GND"), usb, at("J2", 3, a="VBUS", b="TX")), [("ES-001", ["D1", "J1"])])
        pull = at("R2", 1, a="+3V3", b="DP")
        self.assertEqual(self.go(at("D1", 0, a="DP", b="GND"), at("R1", 2, a="DP", b="USB_DP"), pull, at("J1", 40, a="USB_DP", b="GND"), at("J3", 5, a="+3V3", b="GND")), [("ES-001", ["D1", "J1"])])
        self.assertEqual(self.go(at("D1", 0, a="BTN", b="GND"), at("R2", 1, a="+3V3", b="BTN"), at("J3", 30, a="+3V3", b="GND")), [])
        self.assertEqual(self.go(at("D1", 0, a="S", b="PE_CHASSIS"), at("J1", 40, a="S", b="GND"), at("J2", 2, a="PE_CHASSIS", b="X")), [("ES-001", ["D1", "J1"])])

    def test_other_parts_in_series(self):
        for parts in ([at("L1", 1, a="A", b="B", c="A2", d="B2")], [at("F1", 1, a="A", b="M"), at("FB1", 1, a="M", b="A2")], [at("JP1", 1, a="A", b="A2")]):
            self.assertEqual(self.go(at("D1", 0, a="A", b="GND"), *parts, at("J1", 40, a="A2", b="GND")), [("ES-001", ["D1", "J1"])], parts)
        for part in (at("D2", 1, a="VIN", b="VBAT"), at("Q1", 1, a="VIN", b="VBAT", c="GATE")):
            self.assertEqual(self.go(at("D1", 0, a="VBAT", b="GND"), part, at("J1", 40, a="VIN", b="GND")), [("ES-001", ["D1", "J1"])], part)

    def test_reverse_protection_and_supply_resistors(self):
        for own, part in (("+12V", at("Q1", 1, a="GND", b="+12V", c="VIN")), ("PROT", at("D2", 1, a="PROT", b="VIN")), ("+12V", at("R1", 1, a="VIN", b="+12V"))):
            self.assertEqual(self.go(at("D1", 0, a=own, b="GND"), part, at("J1", 40, a="VIN", b="GND")), [("ES-001", ["D1", "J1"])], part)
        clamp = at("D2", 1, a="SIG", b="+3V3")
        self.assertEqual(self.go(at("D1", 0, a="SIG", b="GND"), clamp, at("J3", 40, a="+3V3", b="GND")), [])

    def test_a_resistor_array(self):
        array = at("RN1", 1, a="A1", b="A2", c="A3", d="A4", e="B4", f="B3", g="B2", h="B1")
        self.assertEqual(self.go(at("D1", 0, a="B2", b="GND"), array, at("J1", 40, a="A2", b="GND"), at("J2", 5, a="A3", b="GND")), [("ES-001", ["D1", "J1"])])

    def test_a_potentiometer_is_no_connector(self):
        self.assertEqual(self.go(at("D1", 0, a="S", b="GND"), at("POT1", 30, a="S", b="GND")), [])

    def test_a_surge_part_on_another_supply(self):
        usb = at("J1", 0, "USB_B", a="DP", b="DM", c="GND")
        self.assertEqual(len(check_connector_filtering({"footprints": [usb, at("D1", 10, "SMAJ24A", a="VIN", b="GND")]})), 1)

    def test_a_button_is_no_connector(self):
        self.assertEqual(self.go(at("D1", 20, a="BTN", b="GND"), at("SW1", 21, a="BTN", b="GND"), at("J1", 0, a="VIN", b="GND")), [])

    def test_boards_without_net_data(self):
        bare = [{"reference": "J1", "value": "USB", "x": 0, "y": 0}, {"reference": "D1", "value": "SMAJ5.0A", "x": 20, "y": 0}]
        self.assertEqual(self.go(*bare), [("ES-001", ["D1", "J1"])])

    def test_surge_parts_count_as_filters(self):
        for value, n in (("SMAJ5.0A", 0), ("SMBJ24CA", 0), ("P6KE6.8A", 0), ("1N4148", 1), ("SS34", 1)):
            pcb = {"footprints": [at("J1", 0, "Screw_Terminal", a="SIG", b="GND"), at("D1", 5, value, a="SIG", b="GND")]}
            self.assertEqual(len(check_connector_filtering(pcb)), n, value)


if __name__ == "__main__":
    unittest.main()
