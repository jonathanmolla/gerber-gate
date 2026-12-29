"""HP-009, SP-002, PW-012, PW-013, XP-008, PO-008, and three program errors that the fourth list of makers' faults showed."""
import unittest

from circuit import C, J, L, R, chip, circuit, part
from gate_checks import run_gate_checks
from kicad_core.classify import classify_component
from kicad_core.parts import lookup_regulator_vref
from kicad_core.sexp import parse
from pcb.copper import analyze_thermal_pad_vias
from pcb.reader import extract_footprints, extract_vias, extract_zones

RAILS = ["+12V", "+5V", "+3V3", "VBUS", "VSYS", "-12V", "GND"]


def said(rule, *parts):
    return [(f["severity"], f["summary"]) for f in run_gate_checks(circuit(*parts, rails=RAILS)) if f["rule_id"] == rule]


def nmos(ref, gate, source, drain, value="AO3400A"):
    return part(ref, "transistor", {"1": ("G", gate), "2": ("S", source), "3": ("D", drain)}, value)


def diode(ref, anode, cathode, value="1N4148"):
    return part(ref, "diode", {"1": ("K", cathode), "2": ("A", anode)}, value)


class CoilsWithoutDiode(unittest.TestCase):
    RELAY = part("K1", "relay", {"A1": ("A1", "+5V"), "A2": ("A2", "COIL"), "11": ("COM", "X"), "14": ("NO", "Y")}, "SRD-05VDC")

    def test_a_relay(self):
        got = said("HP-009", self.RELAY, nmos("Q1", "GATE", "GND", "COIL"))
        self.assertEqual([x[0] for x in got], ["warning"])
        self.assertIn("K1", got[0][1])
        self.assertNotIn("Possible", got[0][1])
        self.assertEqual(said("HP-009", self.RELAY, nmos("Q1", "GATE", "GND", "COIL"), diode("D1", "COIL", "+5V")), [])

    def test_a_motor_at_a_connector(self):                                            # traktor: horn and motor at CN1
        plug = lambda net: part("CN1", "connector", {"1": ("1", "+12V"), "2": ("2", net)}, "WJ128V")
        self.assertIn("Possible", said("HP-009", plug("MOTOR-"), nmos("Q1", "GATE", "GND", "MOTOR-"))[0][1])
        self.assertEqual(said("HP-009", plug("LED-"), nmos("Q1", "GATE", "GND", "LED-")), [])
        self.assertEqual(said("HP-009", plug("IGN1_COIL"), nmos("Q1", "GATE", "GND", "IGN1_COIL")), [])      # ecu: an ignition coil needs its high voltage

    def test_a_half_bridge_needs_none(self):
        high = part("Q2", "transistor", {"1": ("G", "G2"), "2": ("S", "MOTOR_A"), "3": ("D", "+12V")}, "AO3400A")
        self.assertEqual(said("HP-009", J("J1", "MOTOR_A", "MOTOR_B"), nmos("Q1", "G1", "GND", "MOTOR_A"), high), [])

    def test_the_wire_that_tells_a_motor_what_to_do(self):                            # independent test, 2026-12-28
        plug = lambda net: J("J2", "+12V", net)
        for net in ("FAN_PWM", "RELAY_IN", "MOTOR_EN", "FAN1_TACH"):
            self.assertEqual(said("HP-009", plug(net), nmos("Q1", "GATE", "GND", net)), [], net)
        self.assertEqual(said("HP-009", plug("PUMP"), nmos("Q1", "GATE", "GND", "PUMP"), R("R1", "10k", "PUMP", "+5V")), [])       # a pull-up: a signal
        self.assertEqual(len(said("HP-009", plug("PUMP"), nmos("Q1", "GATE", "GND", "PUMP"))), 1)

    def test_other_parts_that_take_the_peak(self):
        relay, q = self.RELAY, nmos("Q1", "GATE", "GND", "COIL")
        self.assertEqual(said("HP-009", relay, q, part("RV1", "varistor", {"1": ("1", "COIL"), "2": ("2", "+5V")}, "S05K25")), [])
        self.assertEqual(said("HP-009", relay, nmos("Q1", "GATE", "GND", "COIL", "BSP75N")), [])
        self.assertEqual(said("HP-009", {**relay, "value": "SIL05-1A72-71D"}, q), [])
        self.assertEqual(said("HP-009", relay, q, diode("D1", "GND", "COIL", "SMAJ24A")), [])
        self.assertEqual(len(said("HP-009", relay, q, diode("D1", "GND", "COIL", "1N4007"))), 1)           # this one never conducts when the transistor opens

    def test_other_ways_to_switch(self):
        self.assertEqual(len(said("HP-009", self.RELAY, nmos("Q1", "GATE", "SHUNT", "COIL"), R("R9", "0.1", "SHUNT", "GND"))), 1)
        high, coil = nmos("Q1", "GATE", "+12V", "SOL+", "AO3401A"), L("L1", "SOL+", "GND", "Solenoid 12V")
        got = said("HP-009", high, coil)
        self.assertEqual([x[0] for x in got], ["warning"])
        self.assertEqual(said("HP-009", high, coil, diode("D1", "GND", "SOL+")), [])
        own = part("K1", "relay", {"A1": ("A1", "RELAY_PWR"), "A2": ("A2", "COIL"), "11": ("COM", "X")}, "SRD-12VDC")
        self.assertEqual(len(said("HP-009", own, J("J2", "RELAY_PWR", "GND"), nmos("Q1", "GATE", "GND", "COIL"))), 1)
        self.assertEqual(len(said("HP-009", part("BZ1", "buzzer", {"1": ("+", "+5V"), "2": ("-", "BUZ")}, "MLT-8530"), nmos("Q1", "GATE", "GND", "BUZ"))), 1)
        self.assertEqual(said("HP-009", part("BZ1", "buzzer", {"1": ("+", "+5V"), "2": ("-", "BUZ")}, "TMB12A05"), nmos("Q1", "GATE", "GND", "BUZ")), [])

    def test_the_common_pin_of_a_driver(self):
        driver = lambda com: chip("U2", "ULN2003A", I1="IN1:input", O1="COIL:open_collector", GND="GND:power_in", COM=com)
        self.assertIn("COM pin of U2", said("HP-009", self.RELAY, driver("__unnamed_9"))[0][1])
        self.assertEqual(said("HP-009", self.RELAY, driver("+5V")), [])
        stepper = part("J2", "connector", {"1": ("1", "+5V"), "2": ("2", "COIL")}, "28BYJ-48 STEPPER")
        self.assertEqual(len(said("HP-009", stepper, driver("__unnamed_9"))), 1)
        self.assertEqual(said("HP-009", R("R1", "1k", "+5V", "COIL"), driver("__unnamed_9")), [])          # LEDs need no diode


class BridgedParts(unittest.TestCase):
    def test_a_choke(self):                                                          # mccan: both windings bridged, and fitted
        choke = part("L2", "inductor", {"1": ("1", "+12V"), "2": ("2", "VF"), "3": ("3", "GND_IN"), "4": ("4", "GND")}, "CM choke")
        got = said("SP-002", choke, R("R2", "0", "+12V", "VF"), R("R3", "0R", "GND_IN", "GND"))
        self.assertEqual(len(got), 1)
        self.assertIn("R2 and R3 (0 Ω) bridge L2", got[0][1])
        self.assertEqual(said("SP-002", choke, {**R("R2", "0", "+12V", "VF"), "dnp": True}), [])
        link, either = R("R12", "0", "+12V", "VF"), diode("D3", "+12V", "VF", "B140")
        self.assertEqual(len(said("SP-002", link, either)), 1)
        self.assertEqual(said("SP-002", link, {**either, "in_bom": False}), [])         # solarpump: the link is fitted in place of the diode
        self.assertEqual(said("SP-002", choke, R("R2", "10", "+12V", "VF"), R("R3", "0", "+12V", "GND_IN")), [])

    def test_led_and_net_tie(self):
        self.assertEqual(len(said("SP-002", R("R1", "0", "A", "GND"), part("D1", "led", {"1": ("K", "GND"), "2": ("A", "A")}, "RED"))), 1)
        bead, tie = part("FB1", "ferrite_bead", {"1": ("1", "AGND"), "2": ("2", "GND")}, "600R"), part("NT1", "net_tie", {"1": ("1", "AGND"), "2": ("2", "GND")})
        self.assertIn("NT1 (net tie) bridges FB1", said("SP-002", bead, tie)[0][1])
        self.assertEqual(said("SP-002", bead), [])


class UsbAndConverter(unittest.TestCase):
    USB = part("J4", "connector", {"A4": ("VBUS", "+5V"), "A5": ("CC1", "CC1"), "B5": ("CC2", "CC2"), "A1": ("GND", "GND"), "A6": ("D+", "DP")}, "USB_C_Receptacle")
    SINK = (R("R14", "5.1k", "CC1", "GND"), R("R15", "5.1k", "CC2", "GND"))

    def test_a_converter_on_vbus(self):                                              # ebike
        buck = chip("U4", "LM65625", VIN1="+12V:power_in", GND="GND:power_in", SW1="SW", FB="FB")
        got = said("PW-012", self.USB, *self.SINK, buck, L("L2", "SW", "+5V"), J("J1", "+12V", "GND"))
        self.assertEqual([x[0] for x in got], ["warning"])
        self.assertIn("U4", got[0][1])
        self.assertEqual(said("PW-012", self.USB, buck, L("L2", "SW", "+5V"), J("J1", "+12V", "GND")), [])       # no Rd: the socket may give power

    def test_a_boost_that_runs_from_usb(self):
        boost = chip("U4", "TPS61023", VIN="+5V:power_in", GND="GND:power_in", SW="SW", VOUT="+12V:power_out", FB="FB")
        self.assertEqual(said("PW-012", self.USB, *self.SINK, boost, L("L2", "+5V", "SW")), [])

    def test_a_regulator_output(self):
        ldo = chip("U4", "L7805", VI="+12V:power_in", GND="GND:power_in", VO="+5V:power_out")
        self.assertEqual(len(said("PW-012", self.USB, *self.SINK, ldo, J("J1", "+12V", "GND"))), 1)

    def test_other_converters(self):                                                 # independent test, 2026-12-28
        power, usb = J("J1", "+12V", "GND"), (self.USB, *self.SINK)
        old = chip("U4", "LM2596S-5", VIN="+12V:power_in", GND="GND:power_in", OUT="SW:output", FB="+5V:input")
        self.assertEqual(len(said("PW-012", *usb, power, old, L("L1", "SW", "+5V"))), 1)
        boost = chip("U4", "MT3608", IN="VSYS:power_in", GND="GND:power_in", SW="SW", FB="FB")
        self.assertEqual(len(said("PW-012", *usb, J("J1", "VSYS", "GND"), boost, L("L1", "VSYS", "SW"), diode("D1", "SW", "+5V", "SS34"))), 1)
        self.assertEqual(said("PW-012", *usb, power, old, L("L1", "SW", "V5"), diode("D1", "V5", "+5V", "SS34")), [])      # the diode blocks it

    def test_a_fuse_does_not_block_it(self):
        ldo = chip("U4", "AMS1117-5.0", VI="+12V:power_in", GND="GND:power_in", VO="VSYS:power_out")
        for between in (part("F1", "fuse", {"1": ("1", "+5V"), "2": ("2", "VSYS")}, "500mA"), R("R1", "0", "+5V", "VSYS")):
            self.assertIn("nothing that blocks", said("PW-012", self.USB, *self.SINK, J("J1", "+12V", "GND"), ldo, between)[0][1])
        self.assertEqual(said("PW-012", self.USB, *self.SINK, J("J1", "+12V", "GND"), ldo, diode("D1", "+5V", "VSYS", "SS34")), [])


class ModuleWithoutSupply(unittest.TestCase):
    def test_a_battery_that_does_not_reach_it(self):                                 # smk
        module = lambda **more: chip("U1", "Seeed XIAO ESP32-C6", GND="GND:power_in", D0="ROW0", D1="ROW1", D2="ROW2", D3="COL0", **more)
        rest = (J("J1", "VSYS", "GND"), J("J2", "ROW0", "ROW1", "ROW2", "COL0"), C("C1", "10u", "VSYS"))
        got = said("PW-013", module(**{"+3V3": "N1:power_out", "5V": "N2:power_in"}), *rest)
        self.assertEqual([x[0] for x in got], ["warning"])
        self.assertIn("+3V3, 5V connect to nothing", got[0][1])
        self.assertEqual(said("PW-013", module(**{"+3V3": "N1:power_out", "5V": "VSYS:power_in"}), *rest), [])
        self.assertEqual(said("PW-013", module(**{"+3V3": "N1:power_out", "5V": "N2:power_in"}), rest[1]), [])     # nothing else on the board has a supply
        for name in ("5V/VIN", "V5", "VUSB", "USB"):                                  # independent test: other names of the pin that is fed
            self.assertEqual(said("PW-013", module(**{"+3V3": "N1:power_out", name: "VSYS:power_in"}), *rest), [], name)


class AutoReset(unittest.TestCase):
    ESP = chip("U1", "ESP32-WROOM-32E", VDD="+3V3:power_in", GND="GND:power_in", EN="EN", IO0="BOOT")
    BRIDGE = chip("U2", "CP2102N", VDD="+3V3:power_in", GND="GND:power_in", DTR="DTR", RTS="RTS")

    def pair(self, e1, e2, b1="B1", b2="B2"):
        return part("Q1", "transistor", {"1": ("E1", e1), "2": ("B1", b1), "6": ("C1", "EN"), "4": ("E2", e2), "5": ("B2", b2), "3": ("C2", "BOOT")}, "UMH3N")

    def test_emitters_on_ground(self):                                               # xebook
        base = (self.ESP, self.BRIDGE, R("R1", "10k", "RTS", "B1"), R("R2", "10k", "DTR", "B2"))
        got = said("XP-008", *base, self.pair("GND", "GND"))
        self.assertEqual([x[0] for x in got], ["error"])
        self.assertIn("RTS holds EN low and DTR holds IO0 low", got[0][1])
        self.assertEqual(said("XP-008", *base, self.pair("DTR", "RTS")), [])           # Espressif's circuit
        self.assertEqual(len(said("XP-008", self.ESP, self.BRIDGE, self.pair("GND", "GND", "RTS", "DTR"))), 1)

    def test_bridge_on_another_board_and_the_c3(self):
        base = (R("R1", "10k", "RTS", "B1"), R("R2", "10k", "DTR", "B2"))
        self.assertEqual(len(said("XP-008", self.ESP, *base, J("J1", "DTR", "RTS", "GND"), self.pair("GND", "GND"))), 1)
        c3 = chip("U1", "ESP32-C3-WROOM-02", more={"3V3": "+3V3:power_in", "GND": "GND:power_in", "EN": "RUN", "IO9": "BOOT", "IO0": "X"})
        self.assertEqual(len(said("XP-008", c3, self.BRIDGE, *base, self.pair("DTR", "GND"))), 1)


class DoubleDiodes(unittest.TestCase):
    def clamp(self, one, two, three, value="BAV99"):
        return said("PO-008", part("D1", "diode", {"1": ("K", one), "2": ("A", two), "3": ("K", three)}, value), R("R1", "1k", "SIG", "IN"), J("J1", "IN", "GND"))

    def test_the_signal_belongs_in_the_middle(self):                                 # odsp: sixteen of them
        self.assertEqual([x[0] for x in self.clamp("-12V", "SIG", "+12V")], ["error"])
        for value in ("BAT54S", "BAV199", "MMBD7000"):
            self.assertEqual([x[0] for x in self.clamp("SIG", "+3V3", "GND", value)], ["error"], value)
        self.assertEqual(self.clamp("GND", "+3V3", "SIG"), [])
        self.assertEqual(self.clamp("-12V", "SIG", "+12V", "BAV70"), [])                # another part, with a common cathode


class Grounds(unittest.TestCase):
    CPU = chip("U1", "STM32F405RGT6", VDD="+3V3:power_in", VSS="GND:power_in", VSSA="GNDA:power_in")

    def test_two_that_never_meet(self):                                              # ebike 2
        plug, cap = J("J1", "+3V3", "GND"), C("C1", "100n", "+3V3", "GNDA")
        got = said("NT-007", self.CPU, plug, cap)
        self.assertEqual([x[0] for x in got], ["error"])
        self.assertIn("never joined, and U1", got[0][1])
        for link in (R("R1", "0", "GND", "GNDA"), part("NT1", "net_tie", {"1": ("1", "GND"), "2": ("2", "GNDA")}), L("L1", "GND", "GNDA")):
            self.assertEqual(said("NT-007", self.CPU, plug, cap, link), [], link["reference"])

    def test_more_grounds(self):                                                     # independent test, 2026-12-28
        buck = chip("U1", "TPS5430", VIN="+12V:power_in", GND="GND:power_in", AGND="AGND:power_in", PGND="PGND:power_in")
        self.assertIn("never joined", said("NT-007", buck)[0][1])
        self.assertEqual(len(said("NT-007", chip("U1", "TPA3116D2", GND="GND:power_in", PGND1="PGND:power_in", PVCC="+12V:power_in"))), 1)
        self.assertEqual(said("NT-007", self.CPU, J("J1", "+3V3", "GND", "GNDA")), [])                    # the board at the other end can join them
        self.assertEqual(len(said("NT-007", chip("U1", "TB6612FNG", PGND1="PGND:power_in", AGND="GND:power_in", VCC="+3V3:power_in"))), 1)
        cell = chip("U1", "BQ76920", VSS="BAT_GND:power_in", PGND="GND:power_in")
        self.assertEqual(said("NT-007", cell, nmos("Q1", "G1", "BAT_GND", "M"), nmos("Q2", "G2", "GND", "M")), [])        # the transistors of a battery protection
        self.assertEqual(said("NT-007", cell, R("R1", "0.005", "BAT_GND", "N"), nmos("Q2", "G2", "GND", "N")), [])

    def test_isolation_and_negative_supplies(self):
        self.assertEqual(said("NT-007", chip("U4", "ADM2483", GND1="GND:power_in", GND="GNDA:power_in", VDD1="+3V3:power_in")), [])
        self.assertEqual(said("NT-007", chip("U4", "ADS122U04", DGND="GND:power_in", AVSS="VSS:power_in", VDD="+3V3:power_in")), [])


class DividerOverSupply(unittest.TestCase):
    CPU = chip("U1", "nRF52832", VDD="+1V8:power_in", VSS="GND:power_in", P0_02="SENSE", P0_03="A", P0_04="B", P0_05="C", P0_06="D", P0_07="E", P0_08="F", P0_09="G")

    def test_a_charger_input(self):                                                  # glasses: 5 V divided to more than 1.8 V
        rails = ["+5V", "+1V8", "GND"]
        got = lambda up, down: [f["summary"] for f in run_gate_checks(circuit(self.CPU, J("J1", "+5V", "+1V8", "GND"), R("R1", up, "+5V", "SENSE"), R("R2", down, "SENSE", "GND"), rails=rails)) if f["rule_id"] == "PW-014"]
        self.assertIn("give 2.8 V at pin", got("44k", "56k")[0])
        self.assertEqual(got("100k", "47k"), [])

    def test_other_processors(self):                                                 # independent test, 2026-12-28
        def got(value, supplies, *more, high="+12V", sense="SENSE"):
            cpu = chip("U1", value, more={**supplies, "GND": "GND:power_in", "GPIO26": sense, "GPIO1": "A", "GPIO2": "B", "GPIO3": "C", "GPIO4": "D"})
            parts = (cpu, J("J1", high, "GND"), R("R1", "10k", high, "SENSE"), R("R2", "10k", "SENSE", "GND"), *more)
            return [f["summary"].split(" at pin")[0] for f in run_gate_checks(circuit(*parts, rails=[*RAILS, "VCC", "+1V1"])) if f["rule_id"] == "PW-014"]
        said_so = ["Possible: R1 and R2 give 6.0 V"]
        self.assertEqual(got("ATmega328P-AU", {"VCC": "+5V:power_in"}), said_so)
        self.assertEqual(got("Arduino_Nano_v3.x", {"+5V": "+5V:power_out", "VIN": "+12V:power_in"}), said_so)
        self.assertEqual(got("Raspberry Pi Pico", {"3V3": "+3V3:power_out", "VSYS": "+5V:power_in"}), said_so)
        self.assertEqual(got("STM32F103C8T6", {"VDD": "+3V3:power_in"}, R("R3", "1k", "SENSE", "ADC"), C("C1", "100n", "ADC"), sense="ADC"), said_so)
        self.assertEqual(got("RP2040", {"IOVDD": "VCC:power_in", "DVDD": "+1V1:power_in"}, high="+5V"), [])                # 2.5 V; 1.1 V is only the core


def module(vias):
    """A land grid module with six ground pads of 9 mm² and small signal pads, as the modem of the board "tracker"."""
    lay = '"F.Cu" "F.Paste" "F.Mask"'
    pads = "".join(f'(pad "{n}" smd rect (at {n} -4) (size 0.4 0.8) (layers {lay}) (net 2 "SIG"))' for n in range(1, 21))
    pads += "".join(f'(pad "{21 + i}" smd rect (at {5 * i} 0) (size 3 3) (layers {lay}) (net 1 "GND"))' for i in range(6))
    text = "".join(f'(via (at {10 + 5 * i + dx} 10) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1))' for i in range(6) for dx in (-0.5, 0.5)[:vias])
    root = parse('(kicad_pcb (version 20221018) (generator pcbnew) (general (thickness 1.6)) (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))'
                 ' (setup (pad_to_mask_clearance 0)) (net 0 "") (net 1 "GND") (net 2 "SIG")'
                 f'(footprint "Test:LGA" (layer "F.Cu") (at 10 10) (property "Reference" "U1" (at 0 4 0) (layer "F.SilkS")){pads}){text})')
    zones, fills = extract_zones(root)
    return analyze_thermal_pad_vias(extract_footprints(root), extract_vias(root), zones, fills)


class ProgramErrors(unittest.TestCase):
    def test_a_module_with_many_ground_pads_is_one_line(self):                       # tracker: the same line twenty times
        (none,), (two,) = module(0), module(2)
        self.assertEqual((none["adequacy"], none["via_count"], none["severity"]), ("none", 0, "warning"))
        self.assertIn("0 under 6 pads", none["summary"])
        self.assertEqual((two["adequacy"], two["via_count"], two["severity"]), ("adequate", 12, "info"))

    def test_cn_is_a_connector(self):
        self.assertEqual(classify_component("CN1", "JLCImport:WJ128V", "WJ128V-4P-5_0-14-00A", False, "WJ128V-4P-5_0-14-00A"), "connector")
        self.assertEqual(classify_component("C1", "Device:C", "100n", False, "C_0402"), "capacitor")

    def test_the_makers_name_before_the_part_number(self):                            # emup: 5 V at 2 A was read as 2 V
        self.assertEqual(lookup_regulator_vref("RECOM R-78B5.0-2.0", "Regulator_Linear:L7805"), (5.0, "fixed_suffix"))
        self.assertEqual(lookup_regulator_vref("R-78B5.0-2.0", "x:y"), (5.0, "fixed_suffix"))



def cap(ref, a, value, b="GND"):
    return part(ref, "capacitor", {"1": ("~", a), "2": ("~", b)}, value)


def plug(ref, *nets, value="Conn", **more):
    return part(ref, "connector", {str(i): (f"Pin_{i}", n) for i, n in enumerate(nets, 1)}, value, **more)


def esp(ref="U1", **pins):
    return part(ref, "ic", {str(i): (k, n) for i, (k, n) in enumerate(pins.items(), 1)}, "ESP32-WROOM-32E")


def npn(ref, base, emitter, collector, value="TIP120"):
    return part(ref, "transistor", {"1": ("B", base), "2": ("C", collector), "3": ("E", emitter)}, value)


class FifthList(unittest.TestCase):
    def test_capacitor_below_the_clamp(self):                                          # ecu C1: 50 V behind an SMBJ33A
        d = diode("D1", "GND", "+12V", "SMBJ33A")
        got = said("PW-015", d, cap("C1", "+12V", "100uF 50V"), cap("C2", "+12V", "2.2uF 100V"))
        self.assertEqual(len(got), 1)
        self.assertIn("C1 on", got[0][1])
        self.assertNotIn("C2", got[0][1])
        self.assertEqual(said("PW-015", d, cap("C2", "+12V", "100nF")), [])            # no rating given
        self.assertEqual(said("PW-015", diode("D1", "GND", "+5V", "SMBJ5.0A"), cap("C1", "+5V", "10uF 6.3V")), [])

    def test_shared_fault_line(self):                                                  # stpc: four card slots
        cards = [plug("J1", "nFAULT"), plug("J2", "nFAULT")]
        mcu = esp(IO4="nFAULT", GND="GND")
        self.assertEqual(len(said("XP-009", mcu, *cards)), 1)
        self.assertEqual(said("XP-009", mcu, *cards, R("R1", "10k", "nFAULT", "+3V3")), [])
        self.assertEqual(said("XP-009", mcu, cards[0]), [])
        self.assertEqual(said("XP-009", esp(IO4="DATA", GND="GND"), plug("J1", "DATA"), plug("J2", "DATA")), [])

    def test_bipolar_drive(self):                                                      # heat: TIP120 on an Arduino
        mcu = esp(IO4="PWM", GND="GND")
        self.assertEqual(len(said("RV-011", mcu, npn("Q1", "PWM", "OUT", "+12V"))), 1)
        self.assertEqual(said("RV-011", mcu, npn("Q1", "PWM", "OUT", "+5V")), [])      # a follower on 5 V may be meant
        self.assertEqual(len(said("SP-003", mcu, npn("Q1", "PWM", "GND", "LOAD"))), 1)
        self.assertEqual(said("SP-003", mcu, npn("Q1", "B", "GND", "LOAD"), R("R1", "1k", "PWM", "B")), [])
        self.assertEqual(said("SP-003", mcu, nmos("Q1", "PWM", "GND", "LOAD")), [])

    def test_battery_switch(self):                                                     # nixos Q1
        q = lambda value: nmos("Q1", "VBUS", "VSEL", "VBAT", value)
        down = R("R3", "100k", "VBUS", "GND")
        load = part("U2", "ic", {"1": ("VIN", "VSEL"), "2": ("GND", "GND")}, "AMS1117")
        self.assertEqual(len(said("PO-009", q("DMG2302U"), down, load)), 1)
        self.assertEqual(said("PO-009", q("DMG2305UX"), down, load), [])
        self.assertEqual(said("PO-009", q("DMG2302U"), down, R("R4", "100k", "VSEL", "ADC")), [])      # only measures the battery
        self.assertEqual(said("PO-009", q("DMG2302U")), [])

    def test_programming_header(self):                                                 # nanoleaf J2
        mcu = esp(TXD0="TX0", RXD0="RX0", GND="GND")
        head = lambda *n: plug("J2", *n, lib="Connector_Generic:Conn_01x03")
        self.assertEqual([x[0] for x in said("XP-010", mcu, head("RX0", "TX0", "+3V3"))], ["warning"])
        self.assertEqual(said("XP-010", mcu, head("RX0", "TX0", "GND")), [])
        self.assertEqual([x[0] for x in said("XP-010", mcu, head("RX0", "TX0", "+3V3"), plug("J3", "GND"))], ["info"])

    def test_battery_plug(self):                                                       # tarsus, alia, bms40
        xt = lambda *n: plug("J1", *n, footprint="Connector_AMASS:AMASS_XT60PW-M_1x02_P7.20mm_Horizontal")
        self.assertEqual([x[0] for x in said("PO-010", xt("VBAT", "GND"))], ["error"])
        self.assertEqual([x[0] for x in said("PO-010", xt("BP", "BM"))], ["error"])
        self.assertEqual(said("PO-010", xt("GND", "VBAT")), [])
        self.assertEqual(said("PO-010", plug("J1", "VBAT", "GND", footprint="Connector_JST:JST_PH_B2B-PH-K")), [])

    def test_pico_and_the_boards_own_supply(self):                                     # stpc: AP63205 on VBUS
        pico = lambda net: part("A1", "ic", {"40": ("VBUS", net), "39": ("VSYS", "VSYS"), "38": ("GND", "GND")}, "RaspberryPi_Pico", lib="MCU_Module:RaspberryPi_Pico")
        buck = part("U1", "ic", {"1": ("FB", "+5V"), "2": ("VIN", "+12V"), "3": ("SW", "SW"), "4": ("GND", "GND")}, "AP63205")
        self.assertEqual(len(said("PW-012", pico("+5V"), buck, L("L1", "SW", "+5V"))), 1)
        self.assertEqual(said("PW-012", pico("VBUS"), buck, L("L1", "SW", "+5V")), [])

    def test_crystal_load_in_the_part_number(self):
        from signal_detectors import crystal_load_by_part as load
        self.assertEqual([load(x) for x in ("X322524MOB4SI", "ABM8G-14.7456MHZ-18-D2Y-T", "ABM8W-24.0000MHZ-4-D1X-T3", "12MHz")], [12.0, 18.0, 4.0, None])

    def test_what_the_tester_found(self):
        mcu = esp(IO4="PWM", INT="nINT", TXD0="TX0", RXD0="RX0", GND="GND")
        self.assertEqual(said("SP-003", mcu, npn("Q1", "PWM", "GND", "LOAD", "PDTC114ET")), [])                      # a resistor inside
        self.assertEqual(len(said("RV-011", mcu, npn("Q1", "B", "OUT", "+12V"), R("R1", "1k", "PWM", "B"))), 1)
        self.assertEqual([said("SP-003", mcu, npn("Q1", "PWM", "GND", "LOAD", v)) for v in ("MMUN2211LT1G", "DRC5114E0L", "KRC102S")], [[], [], []])
        self.assertEqual(said("XP-009", esp(IO4="LED_ERR", GND="GND"), plug("J1", "LED_ERR"), plug("J2", "LED_ERR")), [])
        two = [plug("J1", "nINT"), plug("J2", "nINT")]
        self.assertEqual(len(said("XP-009", mcu, *two, cap("C1", "nINT", "100p"))), 1)
        self.assertEqual(said("XP-009", part("U3", "ic", {"4": ("Y", "nINT", "output")}, "74LVC1G125"), *two), [])
        self.assertEqual(len(said("XP-009", esp(IO4="X", GND="GND"), *two, R("R1", "100", "nINT", "X"))), 1)
        self.assertEqual(said("XP-009", esp(IO4="X", GND="GND"), *two, R("R1", "100", "nINT", "X"), R("R2", "10k", "X", "+3V3")), [])
        head = plug("J3", "RX0", "TX0", "G", lib="Connector_Generic:Conn_01x03")
        self.assertEqual(len(said("XP-010", mcu, head)), 1)
        self.assertEqual(said("XP-010", mcu, head, R("R1", "0", "G", "GND")), [])
        bridge = part("U4", "ic", {"2": ("TXD", "UTX"), "3": ("RXD", "URX"), "1": ("GND", "GND")}, "CH340C")
        self.assertEqual(said("XP-010", mcu, bridge, plug("J4", "TX0", "URX", "RX0", "UTX", lib="Connector_Generic:Conn_02x02")), [])
        self.assertEqual(len(said("PW-015", diode("D1", "GND", "+12V", "1.5KE33A"), diode("D2", "+12V", "VP", "SS34"), cap("C1", "VP", "10uF 35V"))), 1)
        xt = plug("J1", "Net-(F1-Pad1)", "GND", footprint="Connector_AMASS:AMASS_XT30U-M_1x02_P5.0mm_Vertical")
        self.assertEqual(len(said("PO-010", xt, part("F1", "fuse", {"1": ("~", "Net-(F1-Pad1)"), "2": ("~", "VBAT")}, "10A"))), 1)

    def test_i2c_line_to_a_plug(self):                                                 # vandimmer: chip pins called IO8, IO9
        from validation_detectors import validate_i2c_bus
        mcu = esp(IO8="I2C_SDA", IO9="I2C_SCL", GND="GND")
        run = lambda *p: [f["summary"] for f in validate_i2c_bus(circuit(mcu, *p, rails=RAILS))]
        out = plug("J1", "I2C_SDA", "I2C_SCL", "+3V3", "GND")
        self.assertEqual(len(run(out)), 1)
        self.assertIn("SDA or SCL", run(out)[0])
        self.assertEqual(len(run(out, R("R1", "4k7", "I2C_SDA", "+3V3"))), 1)
        self.assertEqual(run(out, R("R1", "4k7", "I2C_SDA", "+3V3"), R("R2", "4k7", "I2C_SCL", "+3V3")), [])
        self.assertEqual(run(), [])
        own = [R("R1", "4k7", "I2C_SDA", "SENSOR_V"), R("R2", "4k7", "I2C_SCL", "SENSOR_V")]
        self.assertEqual(run(out, own[0], own[1], R("R5", "47", "+3V3", "SENSOR_V")), [])      # meanwell's repair: a sensor supply behind 47 ohms
        self.assertEqual(run(out, R("R1", "4k7", "I2C_SDA", "+3V3"), own[1], R("R5", "47", "+3V3", "SENSOR_V")), [])
        self.assertEqual(len(run(out, own[0], own[1])), 1)
        reader = [f for f in validate_i2c_bus(circuit(esp(IO5="RFID_SDA", IO6="RFID_SCK"), plug("J1", "RFID_SDA", "RFID_SCK", "SPI_COPI", "SPI_CIPO"), rails=RAILS))]
        both = validate_i2c_bus(circuit(esp(IO5="ID_SDA", IO6="ID_SCL"), plug("J1", "ID_SDA", "ID_SCL", "SPI_MOSI", "SPI_MISO"), rails=RAILS))
        self.assertEqual(len(both), 1)                                                 # teacup: I2C and SPI on one plug
        self.assertEqual(reader, [])                                                   # an RC522, whose select pin is called SDA

if __name__ == "__main__":
    unittest.main()
