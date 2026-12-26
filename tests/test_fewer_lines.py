"""Gaps 28 to 30: unused pins in one line, the same value written two ways, and supply capacitors that are there."""
import unittest

import circuit  # noqa: F401
from cross_analysis import check_cross_validation
from diff_engine import diff_schematic
from emc_rules import check_missing_decoupling
from repeats import by_place, join_repeats
from schematic.net_analysis import _may_stay_open


def open_pin(ref, name, unused=True, net=None):
    f = {"detector": "analyze_connectivity", "rule_id": "NT-001", "severity": "warning", "category": "connectivity", "confidence": "deterministic",
         "evidence_source": "topology", "summary": f"Single-pin net: {ref}.{name}", "description": "d", "components": [ref], "nets": [net or f"__unnamed_{ref}{name}"],
         "pins": [f"{ref}.{name}"], "pin_name": name, "pin_type": "bidirectional", "net_display_name": f"{ref}.{name}", "recommendation": "r"}
    return {**f, "unused_pin": True} if unused else f


class UnusedPins(unittest.TestCase):
    def test_which_pins_may_stay_open(self):
        for name, kind in (("PA10", "bidirectional"), ("GPIO8/TOUCH8/ADC1_CH7", "bidirectional"), ("Q6", "output"), ("DOUT", "output"), ("NC", "input"), ("NC_3", "bidirectional"),
                           ("Reserved", "input"), ("SBU1", "input"), ("*GPIO46", "bidirectional"), ("PB6/SCL", "bidirectional"), ("GPIO43/U0TXD/CLK_OUT1", "bidirectional"),
                           ("RA4/SEG14", "bidirectional"), ("MTMS/GPIO42", "bidirectional"), ("SPIDQS/GPIO37/FSPIQ", "bidirectional"), ("P0.13", "bidirectional"), ("DRDY", "bidirectional"), ("~{Q}", "output"), ("GPIO29_ADC3", "bidirectional")):
            self.assertTrue(_may_stay_open(name, kind, False), name)
        self.assertTrue(_may_stay_open("FC0", "input", True))

    def test_which_pins_keep_a_line_of_their_own(self):
        for name, kind in (("FB", "input"), ("EN", "input"), ("~{RESET}", "input"), ("NRST", "bidirectional"), ("VDD", "power_in"), ("IN+", "input"), ("SDA", "bidirectional"), ("D+", "bidirectional"),
                           ("MOSI", "output"), ("BOOT0", "bidirectional"), ("~{CS}", "bidirectional"), ("TXD", "output"), ("COMP", "output"), ("", "input"), ("", "bidirectional"),
                           ("PC6/~{RESET}", "bidirectional"), ("PF2-NRST", "bidirectional"), ("MCLR/VPP", "bidirectional"), ("PH3/BOOT0", "bidirectional"), ("GPIO0/BOOT", "bidirectional"),
                           ("EN/UVLO", "bidirectional"), ("IOUT_1", "bidirectional"), ("IOSET_1", "bidirectional"), ("COM1", "bidirectional"), ("GPIO0/nBOOT0", "bidirectional"), ("GPIO9/BOOT_MODE", "bidirectional"), ("PA0/RST_IN", "bidirectional"), ("~{HOLD}/IO3", "bidirectional"), ("SCL/SCLK", "bidirectional"),
                           *((n, k) for n in ("SW", "BST", "OUT", "VOUT", "XTAL1", "XOUT", "OSC_OUT", "VCAP", "VREF", "C1+", "HO", "LO", "UGATE", "RUN", "XRES", "FB_1", "CSP", "TS", "PROG", "SWDIO",
                                              "IN+", "GND", "PGND", "+3V3") for k in ("output", "bidirectional"))):
            self.assertFalse(_may_stay_open(name, kind, False), name)
        self.assertFalse(_may_stay_open("CC1", "bidirectional", True))
        self.assertFalse(_may_stay_open("+5V", "power_in", True))

    def test_one_line_that_names_them_all(self):
        fb = open_pin("U2", "FB", unused=False)
        rows = [open_pin("U1", f"PA{i}") for i in range(12)] + [open_pin("J1", "SBU1"), fb]
        join_repeats(rows)
        self.assertEqual(len(rows), 2)
        self.assertIs(rows[0], fb)
        f = rows[1]
        self.assertEqual((f["count"], f["severity"], f["components"], len(f["pins"]) + len(f["places"])), (13, "warning", ["U1", "J1"], 13))
        self.assertIn("13 unused pins of 2 parts", f["summary"])
        for name in [f"PA{i}" for i in range(12)] + ["SBU1"]:
            self.assertIn(name, f["description"])

    def test_versions_are_compared_pin_by_pin(self):
        def doc(*rows):
            rows = list(rows)
            join_repeats(rows)
            return {"findings": rows, "components": [], "statistics": {}}
        a, b, c = open_pin("U1", "PA1"), open_pin("U1", "PA2"), open_pin("U1", "PA3")
        self.assertEqual(diff_schematic(doc(a, b), doc(a, b), 1), {})
        d = diff_schematic(doc(a, b), doc(a, b, c), 1)["signal_analysis"]["analyze_connectivity"]
        self.assertEqual(([x["components"] for x in d["added"]], d["removed"]), ([["U1"]], []))
        d = diff_schematic(doc(a), doc(a, c), 1)["signal_analysis"]["analyze_connectivity"]         # one alone, then two joined
        self.assertEqual((len(d["added"]), len(d["removed"])), (1, 0))


class SameValueTwoWays(unittest.TestCase):
    def go(self, sch, pcb, ref="C1", kind="capacitor", sfp="Lib:C_0402", bfp="Lib:C_0402"):
        s = {"components": [{"reference": ref, "value": sch, "type": kind, "footprint": sfp, "on_board": True, "lib_id": "x:y"}]}
        p = {"footprints": [{"reference": ref, "value": pcb, "library": bfp}]}
        return [(f["rule_id"], f["severity"]) for f in check_cross_validation(s, p) if f["rule_id"] in ("XV-002", "XV-003")]

    def test_the_same(self):
        for a, b in (("100uF 50V", "100uF/50V"), ("4.7µF 10V", "4.7uF_10V"), ("10k (1%)", "10k 1%"), ("47 Ω", "47 ohm"), ("1kohm", "1kOhm"), ("1/4W 10k", "1/4W 10k ")):
            self.assertEqual(self.go(a, b), [], a)

    def test_one_says_more(self):
        for a, b, kind in (("100k 1%", "100k", "resistor"), ("10uF", "10uF 25V X7R 0805", "capacitor"), ("33uH 2A", "33uH", "inductor"), ("100uF", "100uF 6V3", "capacitor"), ("100nF", "100nF 1kV", "capacitor"), ("10k 1/4W", "10k", "resistor")):
            self.assertEqual(self.go(a, b, "X1", kind), [("XV-002", "info")], a)

    def test_other_words_may_name_another_part(self):
        for a, b, kind in (("AMS1117 3.3V", "AMS1117", "ic"), ("LM2596", "LM2596 ADJ", "ic"), ("100", "100 k", "resistor"), ("1", "1 M", "resistor"), ("10k", "10k x2", "resistor"),
                           ("10k", "10k || 10k", "resistor"), ("10k", "10k NP", "resistor"), ("10k", "10k NOPOP", "resistor"), ("10k", "*DNP* 10k", "resistor"), ("10k", "10k 不贴", "resistor"),
                           ("1M", "1m", "resistor"), ("10mR", "10MR", "resistor"), ("100mΩ", "100MΩ", "resistor"), ("2m2", "2M2", "resistor"), ("- 12V", "12V", "ic"), ("OUT -", "OUT", "ic"),
                           ("1/4", "1 4", "resistor"), ("1/10W", "1 10W", "resistor")):
            self.assertEqual(self.go(a, b, "X1", kind), [("XV-002", "warning")], f"{a} / {b}")

    def test_another_part(self):
        for a, b in (("PDTC114TM", "PDTC114TYM"), ("10k", "100k"), ("10uF 25V", "10uF 50V"), ("100nF", "C_Decoupling"), ("10k", "10k DNP"), ("0,1uF", "01uF"), ("1/2", "2"), ("4.7k", "47k"), ("LM7805", "7805"), ("AOSP21321", "AO4435")):
            self.assertEqual(self.go(a, b), [("XV-002", "warning")], f"{a} / {b}")

    def test_connectors(self):
        self.assertEqual(self.go("1x5 header (radar)", "Radar socket", "J4", "connector"), [("XV-002", "info")])
        for a, b in (("Conn_01x04", "DNP"), ("USB", "Do not populate"), ("USB", "OMIT"), ("USB", "no fit"), ("USB", "(not installed)"), ("12VDC", "230VAC"), ("12v in", "230v in"), ("+12V", "-12V"), ("Screw terminal 12V", "Screw terminal 230V"), ("5V OUT", "12V IN")):
            self.assertEqual(self.go(a, b, "J4", "connector"), [("XV-002", "warning")], a)
        self.assertEqual(self.go("Conn_01x04", "Conn_01x05", "J4", "connector", "Lib:P4", "Lib:P5"), [("XV-002", "warning"), ("XV-003", "warning")])

    def test_numbered_footprints(self):
        self.assertEqual(self.go("1u", "1u", sfp="V2:RESC0402_L", bfp="V2:RESC0402_L_169009"), [("XV-003", "info")])
        self.assertEqual(self.go("1u", "1u", sfp="V2:R0402", bfp="V2:R0402_334"), [("XV-003", "info")])
        self.assertEqual(self.go("1u", "1u", sfp="V2:SOT-23", bfp="V2:SOT-23-5"), [("XV-003", "warning")])


def fp(ref, value, x=0.0, layer="F.Cu", half=2.0, kind="smd", library="L:x", **nets):
    return {"reference": ref, "value": value, "x": x, "y": 0.0, "layer": layer, "type": kind, "library": library, "pad_count": len(nets) or 2,
            "pad_nets": {str(i): {"net": n, "pin": p} for i, (p, n) in enumerate(nets.items(), 1)}, "pads": [{}] * (len(nets) or 2),
            "courtyard": {"min_x": x - half, "max_x": x + half, "min_y": -half, "max_y": half}}


class SupplyCapacitors(unittest.TestCase):
    def go(self, *fps, schematic=None):
        return [(f["rule_id"], f["severity"]) for f in check_missing_decoupling({"footprints": list(fps), "decoupling_placement": []}, schematic)]

    def test_under_a_large_chip(self):
        chip, cap = fp("U3", "MC68230", half=11, VCC="+5V", GND="GND"), fp("C4", "0.1u", 2.9, "B.Cu", 1, a="+5V", b="GND")
        self.assertEqual(self.go(chip, cap), [("DC-001", "warning")])
        self.assertEqual(self.go(chip, {**cap, "x": 30.0}), [("DC-002", "error")])
        self.assertEqual(self.go(chip, fp("C4", "0.1u", 2.9, "B.Cu", 1, a="SIG", b="GND")), [("DC-002", "error")])

    def test_every_supply_needs_one(self):
        chip = fp("U3", "FPGA", half=11, VCC="+5V", VCCIO="+3V3", GND="GND")
        five, three = fp("C4", "0.1u", 2.9, "B.Cu", 1, a="+5V", b="GND"), fp("C5", "0.1u", 4.0, "B.Cu", 1, a="+3V3", b="GND")
        self.assertEqual((self.go(chip, five), self.go(chip, five, three)), ([("DC-002", "error")], [("DC-001", "warning")]))

    def test_drawings_and_tubes(self):
        for value, library in (("EC25", "x:EC25"), ("EC200U-CN", "x:LCC"), ("DRV8871", "Solenoid_Valve_Controller:HTSOP-8"), ("LM358", "x:Valve_Driver")):
            self.assertEqual(self.go(fp("U1", value, library=library, VCC="+5V", GND="GND")), [("DC-002", "error")], value)
        self.assertEqual(self.go({**fp("U3", "~"), "pad_count": 0, "pad_nets": {}}), [])
        self.assertEqual(self.go(fp("U1", "ECC83", kind="through_hole", library="F:Valve_ECC-83-1", A="+250V", G="N")), [])

    def test_whole_modules(self):
        for value, kind in (("TFT_2.8in_ILI9341", "unspecified"), ("OLED0.91_128x32_I2C", "through_hole"), ("SIM4X32", "through_hole"), ("stm32f103c8t6-module-china", "through_hole"), ("XIAO-RP2040", "smd"), ("Arduino_Nano", "through_hole"),
                            ("NUCLEO-F401RE", "through_hole"), ("HC-SR04", "through_hole"), ("ESP32-CAM", "through_hole"), ("TMC2209 StepStick", "through_hole"), ("NodeMCU", "through_hole"), ("ESP32-S3-DevKitC-1", "smd"), ("Waveshare RP2040-Zero", "smd"), ("STM32 BlackPill", "smd"), ("Raspberry_Pi_Pico_W", "smd")):
            self.assertEqual(self.go(fp("U1", value, kind=kind, VCC="+5V", GND="GND")), [("DC-002", "info")], value)

    def test_a_display_by_its_symbol_library(self):
        sch = {"components": [{"reference": "U1", "type": "ic", "lib_id": "Display:WC1602A"}], "findings": []}
        self.assertEqual(self.go(fp("U1", "WC1602A", kind="through_hole", VDD="+5V", VSS="GND"), schematic=sch), [("DC-002", "info")])

    def test_chips_that_only_sound_like_modules(self):
        for value in ("ESP32-PICO-D4", "PICO-D4", "ATmega328P-PICO", "ATtiny85 (Arduino)", "ATSAMD21G18 Feather M0", "MK20DX256 Teensy"):
            self.assertEqual(self.go(fp("U1", value, VCC="+5V", GND="GND")), [("DC-002", "error")], value)
        for value, library in (("74HC4543 LCD", "P:DIP-16_W7.62mm"), ("HD44780", "x:LCD_Controller"), ("CD4066", "x:DIP-14_Module")):
            self.assertEqual(self.go(fp("U1", value, kind="through_hole", library=library, VCC="+5V", GND="GND")), [("DC-002", "error")], value)
        for value in ("ESP32-S3-WROOM-1", "SSD1306_OLED_driver", "PIC16F54", "ECLK100", "TPS2117", "LM358N"):
            self.assertEqual(self.go(fp("U1", value, VCC="+5V", GND="GND")), [("DC-002", "error")], value)


class Filters(unittest.TestCase):
    @staticmethod
    def row(ref, severity="warning"):
        return {"rule_id": "IO-001", "severity": severity, "summary": f"No EMC filtering near {ref}", "description": "d", "components": [ref], "detector": "emc_io_filtering", "nets": []}

    def test_one_line_per_board(self):
        found = [self.row("J1"), self.row("J2"), self.row("J3", "info")]
        join_repeats(found)
        self.assertEqual(sorted((f["severity"], f["components"]) for f in found), [("info", ["J3"]), ("warning", ["J1", "J2"])])
        self.assertEqual(sorted(f["components"][0] for f in by_place(found)), ["J1", "J2", "J3"])

    def test_one_connector_keeps_its_text(self):
        found = [self.row("J1")]
        join_repeats(found)
        self.assertEqual(found, [self.row("J1")])


if __name__ == "__main__":
    unittest.main()
