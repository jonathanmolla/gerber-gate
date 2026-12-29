"""Clock level, reset time, display polarity, TL431 input current, a gate behind a silicon diode, and a module's USB supply: gaps 91 to 93 and 95 to 98."""
import unittest

from circuit import C, L, R, chip, circuit, part
from gate_checks import run_gate_checks
from pcb.presentation import _routing_from_graph
from pin_sheets import _shipped, problems


def said(rule, *parts, rails=("+12V", "+5V", "+3V3", "+1V8", "VBUS", "GND")):
    return [(f["severity"], f["summary"]) for f in run_gate_checks(circuit(*parts, rails=set(rails))) if f["rule_id"] == rule]


def diode(ref, anode, cathode, value):
    return part(ref, "diode", {"1": ("K", cathode), "2": ("A", anode)}, value)


def osc(net, supply="+3V3", value="24MHz", kind="crystal"):
    return part("Y2", kind, {"1": ("TRI-STATE", None), "2": ("GND", "GND"), "3": ("OUT", net), "4": ("VDD", supply)}, value)


class HubClockAndReset(unittest.TestCase):                                             # ampminer
    def hub(self, xi="XI", reset="RST"):
        return part("U11", "ic", {"18": ("GRSTz", reset), "30": ("XI", xi)} | {"65": ("VSS", "GND")}, "TUSB4041I", footprint="Package_QFP:TQFP-64")

    def test_a_clock_above_the_limit(self):
        found = [x for x in said("DT-003", self.hub(), osc("XI")) if "clock" in x[1]]
        self.assertEqual([x[0] for x in found], ["error"])
        self.assertIn("2.45 V", found[0][1])
        self.assertEqual(said("DT-003", self.hub(), osc("XI", "+1V8")), [])
        self.assertEqual(said("DT-003", self.hub(), osc("XI", value="24MHz TCXO clipped sine")), [])
        self.assertEqual(said("DT-003", self.hub(), osc("CK"), R("R1", "1k", "CK", "XI"), R("R2", "1k", "XI", "GND")), [])
        self.assertEqual(len(said("DT-003", self.hub(), osc("CK"), R("R1", "33", "CK", "XI"))), 1)
        crystal = part("Y1", "crystal", {"1": ("1", "XI"), "2": ("2", "XO"), "3": ("3", "GND")}, "24MHz")
        self.assertEqual(said("DT-003", self.hub(), crystal), [])

    def test_a_reset_that_is_too_short(self):
        rc = lambda c, r="10k": (R("R34", r, "+3V3", "RST"), C("C49", c, "RST"))
        self.assertIn("about 1 ms", said("DT-005", self.hub(), *rc("100nF"))[0][1])
        self.assertEqual(said("DT-005", self.hub(), *rc("1uF")), [])
        self.assertEqual(said("DT-005", self.hub(), *rc("100nF"), chip("U3", "STM32G0", PA0="RST")), [])   # the processor holds it
        self.assertEqual(said("DT-005", self.hub(), rc("100nF")[1]), [])                                     # the resistor inside is not known

    def test_the_new_sheets(self):
        ours = {s["part"]: s for s in _shipped()}
        for name in ("TS5A3159A", "STUSB4500", "TUSB4041I", "EM4095", "ET6226", "TPS63030"):
            self.assertEqual(problems(ours[name]), [], name)
        bad = {"part": "ABCD1", "match": ["ABCD1"], "source": "x", "pins": [{"name": "RST", "page": 1, "reset": {"ms": 0, "page": 1}}]}
        self.assertTrue(problems(bad))

    def test_tp4056_with_moved_pins(self):                                              # autofeeder 1
        pins = {"1": ("CHRG", "A"), "2": ("PROG", "B"), "3": ("GND", "GND"), "4": ("VCC", "+5V"), "5": ("BAT", "C"), "6": ("TEMP", "D"), "7": ("CE", "+5V"), "8": ("STDBY", "E")}
        u = part("U2", "ic", pins, "TP4056", footprint="Package_SO:SOIC-8_3.9x4.9mm_P1.27mm")
        self.assertEqual(len(said("DT-001", u)), 1)


    def test_what_the_tester_found(self):                                              # independent test, 2026-12-28
        rc = (R("R34", "10k", "+3V3", "RST"), C("C49", "100nF", "RST"))
        self.assertEqual(len(said("DT-005", self.hub(), *rc, part("J3", "connector", {"1": ("1", "RST"), "2": ("2", "GND")}, "Conn"))), 1)
        self.assertEqual(len(said("DT-005", self.hub(reset="PIN"), *rc, R("R2", "1k", "RST", "PIN"))), 1)
        clock = lambda *p: [x for x in said("DT-003", self.hub(), *p) if "clock" in x[1]]
        self.assertEqual(len(clock(osc("XI", kind="ic", value="SiT8008BI"))), 1)
        self.assertEqual(len(clock(osc("XI", "Net-(Y2-VDD)"), part("FB1", "ferrite_bead", {"1": ("1", "+3V3"), "2": ("2", "Net-(Y2-VDD)")}, "600R"))), 1)

    def test_a_reference_pin_on_a_net_called_agnd(self):
        reader = lambda net: part("U2", "ic", {"11": ("AGND", net), "1": ("VSS", "GND"), "5": ("DVSS", "GND")}, "EM4095", footprint="Package_SO:SOIC-16")
        on_ground = lambda *p: [x for x in said("DT-002", *p) if "AGND" in x[1]]
        self.assertEqual(on_ground(reader("AGND"), C("C3", "220n", "AGND")), [])
        self.assertEqual(len(on_ground(reader("GND"), C("C3", "220n", "+5V"))), 1)
        self.assertEqual(len(on_ground(reader("AGND"), C("C3", "220n", "AGND"), chip("U9", "LM358", **{"V-": "AGND"}))), 1)


    def test_a_buck_that_makes_a_negative_supply(self):                                 # zudopd
        buck = part("U4", "ic", {"1": ("VIN", "+12V"), "2": ("OUT", "SW"), "3": ("GND", "-12V"), "4": ("FB", "FB"), "5": ("~{ON}/OFF", "-12V")}, "LM2596S-ADJ", footprint="Package_TO_SOT_SMD:TO-263-5")
        rails = ("+12V", "-12V", "GND")
        self.assertEqual(said("DT-002", buck, L("L1", "SW", "GND"), R("R1", "1k", "FB", "-12V"), R("R2", "10k", "FB", "GND"), rails=rails), [])
        fixed = part("U4", "ic", {"1": ("VIN", "+12V"), "2": ("OUT", "SW"), "3": ("GND", "-12V"), "4": ("FB", "GND"), "5": ("~{ON}/OFF", "-12V")}, "LM2596S-12", footprint="Package_TO_SOT_SMD:TO-263-5")
        self.assertEqual(said("DT-002", fixed, L("L1", "SW", "GND"), rails=rails), [])
        self.assertTrue(said("DT-002", buck, L("L1", "SW", "+5V"), rails=rails))


class Displays(unittest.TestCase):                                                     # microwave
    SEG = [f"SEG{i}" for i in range(8)]

    def pair(self, display, driver):
        return (part("U2", "ic", {str(i): (n, n) for i, n in enumerate(self.SEG, 1)}, display, lib="Display:x"), part("U5", "ic", {str(i): (n, n) for i, n in enumerate(self.SEG, 1)}, driver))

    def test_common_anode_and_cathode(self):
        self.assertEqual([x[0] for x in said("XP-011", *self.pair("CA56-12EWA", "ET6226M"))], ["error"])
        self.assertEqual(said("XP-011", *self.pair("CC56-12EWA", "ET6226M")), [])
        self.assertEqual(said("XP-011", *self.pair("CA56-12EWA", "TM1637")), [])
        self.assertEqual(len(said("XP-011", *self.pair("CC56-12EWA", "TM1637"))), 1)
        self.assertEqual(said("XP-011", *self.pair("4 digit display", "ET6226M")), [])
        self.assertEqual(len(said("XP-011", *self.pair("5641BS", "MAX7219"))), 1)
        self.assertEqual(said("XP-011", *self.pair("5641AS", "MAX7219")), [])
        self.assertEqual(len(said("XP-011", *self.pair("DA56-11SRWA", "TM1638"))), 1)

    def test_segments_on_the_digit_pins(self):                                          # works, with turned data
        display = part("U2", "ic", {str(i): (f"seg{i}", f"N{i}") for i in range(8)}, "CA56-12EWA", lib="Display:x")
        self.assertEqual(said("XP-011", display, part("U5", "ic", {str(i): (f"DIG{i}", f"N{i}") for i in range(8)}, "MAX7219")), [])


class SuppliesAndReferences(unittest.TestCase):
    def test_input_current_of_a_tl431(self):                                            # hyperosci 1
        ref = lambda value="TL431": part("U1", "ic", {"1": ("REF", "SENSE"), "2": ("A", "GND"), "3": ("K", "KNET")}, value)
        got = said("RV-012", ref(), R("R7", "82k", "VSW", "SENSE"), R("R8", "100k", "SENSE", "GND"))
        self.assertIn("4.70 V and not at 4.54 V", got[0][1])
        self.assertEqual(said("RV-012", ref(), R("R7", "8.2k", "VSW", "SENSE"), R("R8", "10k", "SENSE", "GND")), [])
        self.assertEqual(said("RV-012", ref("TLV431"), R("R7", "82k", "VSW", "SENSE"), R("R8", "100k", "SENSE", "GND")), [])

    def test_resistors_in_series_and_parallel(self):
        ref = part("U1", "ic", {"1": ("REF", "S"), "2": ("A", "GND"), "3": ("K", "KNET")}, "CJ431")
        got = said("RV-012", ref, R("R1", "100k", "VSW", "MID"), R("R2", "100k", "MID", "S"), R("R3", "100k", "S", "GND"))
        self.assertIn("7.89 V and not at 7.49 V", got[0][1])
        self.assertEqual(len(said("RV-012", ref, R("R1", "82k", "VSW", "S"), R("R2", "200k", "S", "GND"), R("R3", "200k", "S", "GND"))), 1)

    def test_capacitors_around_a_tl431(self):                                           # recheck, 2026-12-28
        ref = part("U1", "ic", {"1": ("REF", "S"), "2": ("A", "GND"), "3": ("K", "KNET")}, "TL431")
        load = R("R9", "1k", "VSW", "KNET")
        self.assertEqual(len(said("RV-012", ref, load, R("R1", "82k", "VSW", "S"), R("R2", "100k", "S", "GND"), R("R3", "10k", "S", "CC"), C("C1", "10n", "CC", "KNET"))), 1)
        self.assertIn("7.89 V", said("RV-012", ref, load, R("R8", "1k", "VSW", "X"), R("R1", "100k", "VSW", "MID"), R("R2", "100k", "MID", "S"), C("C1", "10n", "MID"), R("R3", "100k", "S", "GND"))[0][1])

    def test_a_gate_behind_a_silicon_diode(self):                                       # hyperosci 2
        q = part("Q1", "transistor", {"1": ("G", "GATE"), "2": ("S", "VSW"), "3": ("D", "CELL")}, "DMG3415U")
        circuit_ = lambda d: (q, diode("D1", "VCHG", "GATE", d), diode("D2", "VCHG", "VSW", "SS34"), R("R6", "100k", "GATE", "GND"))
        self.assertEqual([x[0] for x in said("RV-013", *circuit_("1N4148"))], ["warning"])
        self.assertEqual(said("RV-013", *circuit_("BAT85")), [])
        self.assertEqual(said("RV-013", {**q, "value": "IRF9540N"}, *circuit_("1N4148")[1:]), [])
        self.assertEqual(len(said("RV-013", q, diode("D1", "VCHG", "N", "1N4148"), R("R9", "1k", "N", "GATE"), diode("D2", "VCHG", "VSW", "SS34"))), 1)
        self.assertEqual(said("RV-013", q, diode("D1", "OTHER", "GATE", "1N4148"), diode("D2", "VCHG", "VSW", "SS34")), [])

    def nano(self, **pins):
        return chip("A1", "Arduino_Nano_v3.x", more={"+5V": "+5V_USB"}, **{f"D{i}": f"IO{i}" for i in range(2, 16)}, GND="GND")

    def test_usb_behind_a_converter(self):                                              # microwave 1
        buck = chip("U4", "TPS563200", VIN="+12V:power_in", SW="SW:power_out", GND="GND")
        self.assertEqual(len(said("PW-016", self.nano(), buck, L("L1", "SW", "+5V"), diode("D17", "+5V_USB", "+5V", "SS14"))), 1)
        self.assertEqual(said("PW-016", self.nano(), buck, L("L1", "SW", "+5V"), diode("D17", "+5V", "+5V_USB", "SS14")), [])
        self.assertEqual(said("PW-016", self.nano(), diode("D17", "+5V_USB", "+5V", "SS14"), J5), [])
        self.assertEqual(said("PW-016", self.nano(), chip("U9", "TPS2116DRL", VIN1="V1", VOUT="+5V", GND="GND"), diode("D1", "+5V_USB", "+5V", "SS14")), [])
        op = part("U3", "ic", {"1": ("OUT", "ANA"), "2": ("IN-", "ANA"), "3": ("IN+", "X")}, "LM358")
        self.assertEqual(said("PW-016", self.nano(), op, diode("D9", "+5V_USB", "ANA", "BAT54")), [])

    def test_logic_without_supply(self):                                                # ioboard 1
        logic = lambda value, supply: part("U7", "ic", {"20": ("VCC", supply)} | {str(i): (f"A{i}", f"IO{i}") for i in range(2, 8)}, value)
        ldo = chip("PS1", "R-78E5.0", IN="+12V:power_in", OUT="+5V:power_out", GND="GND")
        self.assertEqual(len(said("PW-017", self.nano(), logic("74HCT541", "+5V"), ldo)), 1)
        self.assertEqual(said("PW-017", self.nano(), logic("74LVC541", "+5V"), ldo), [])
        self.assertEqual(said("PW-017", self.nano(), logic("74HCT541", "+5V_USB"), ldo), [])
        self.assertEqual(said("PW-017", self.nano(), logic("74HCT541", "+5V"), ldo, diode("D1", "+5V_USB", "+5V", "SS14")), [])
        self.assertEqual(len(said("PW-017", self.nano(), logic("74HCT541", "+5V"), ldo, diode("D1", "+5V", "+5V_USB", "SS14"))), 1)
        buck = chip("U4", "TPS563200", VIN="+12V:power_in", SW="SW:power_out", GND="GND")
        self.assertEqual(len(said("PW-017", self.nano(), logic("74HCT541", "+5V"), buck, L("L1", "SW", "+5V"))), 1)
        self.assertEqual(len(said("PW-017", self.nano(), logic("74HCT541", "+5V"), J5)), 1)
        one = part("U7", "ic", {"14": ("VCC", "+5V"), "2": ("1A", "X2")}, "74HCT125")
        self.assertEqual(len(said("PW-017", self.nano(), one, ldo, R("R1", "220", "IO2", "X2"))), 1)
        ways = {"a regulator": [chip("U3", "AP2112K", VIN="+5V_USB:power_in", VOUT="+5V:power_out", GND="GND")],
                "a load switch": [chip("U3", "TPS22918", VIN="+5V_USB:power_in", VOUT="+5V:power_out", GND="GND")],
                "a switch and a fuse": [part("SW1", "switch", {"1": ("A", "+5V_USB"), "2": ("B", "M")}, "SW"), part("F1", "fuse", {"1": ("1", "M"), "2": ("2", "+5V")}, "1A"), J5],
                "a link": [R("R9", "0", "+5V_USB", "+5V"), J5]}
        for name, parts in ways.items():                                                # recheck, 2026-12-28: all of these are right
            self.assertEqual(said("PW-017", self.nano(), logic("74HCT541", "+5V"), *parts), [], name)
        self.assertEqual(len(said("PW-017", self.nano(), logic("74HCT541", "+5V"), ldo, part("D5", "led", {"1": ("K", "IO9"), "2": ("A", "+5V")}, "LED"))), 1)
        plain = part("U7", "ic", {"14": ("VCC", "+5V"), "2": ("~", "IO2", "output")}, "74HC14")
        self.assertEqual(said("PW-017", self.nano(), plain, ldo), [])
        out = part("U7", "ic", {"14": ("VCC", "+5V"), "2": ("1Y", "IO2"), "4": ("2Y", "IO3")}, "74HC14")
        self.assertEqual(said("PW-017", self.nano(), out, ldo), [])


J5 = part("J5", "connector", {"1": ("1", "+5V"), "2": ("2", "GND")}, "Conn")


class GroundPinsLeftAlone(unittest.TestCase):                                          # soundboard 1
    def test_the_pads_are_named(self):
        comps = {"U1:1": 0, "C1:2": 0, "J1:2": 0, "U2:3": 1, "U2:11": 2, "via_1": 0}
        got = _routing_from_graph({"unrouted": []}, {"GND": {"components": comps}})["unrouted"][0]
        self.assertIn("U2.11, U2.3 not joined to the rest", got["summary"])

    def test_two_single_pads(self):
        got = _routing_from_graph({"unrouted": []}, {"SDA": {"components": {"U1:1": 0, "U2:3": 1}}})["unrouted"][0]
        self.assertNotIn("not joined", got["summary"])


if __name__ == "__main__":
    unittest.main()
