"""What good boards taught (references/rules.md): the transistor against a reversed supply, its gate, and the capacitors of motor drivers and regulators.

For each check a board that has it right, one that has it wrong, and those where it cannot be decided."""
import unittest
from unittest import mock

from boards import board
from pcbverify import auto, parts, protect
from pcbverify.checks import FAIL, INCONCLUSIVE, NOT_CHECKED, PASS
from test_analyse import load
from test_supplies import GND, part, two

TURN, GATE = "reversed supply", "gate voltage"
FET = "AO4407A"      # P-channel, 25 V


def circuit(*body):
    return parts.circuit(auto.Facts(load(board("".join(body) + GND))))


def said(checks, name):
    return [c for c in checks if name in c.name]


def fet(ref, value, g, d, s, y=20):
    """With the pads that its datasheet shows: SO-8 for the AO4407A, else SOT-23."""
    pads = (f"{g} G", *[f"{s} S"] * 3, *[f"{d} D"] * 4) if value == FET else (f"{g} G", f"{s} S", f"{d} D")
    return part(ref, value, *(f"{n} {p}" for n, p in zip((4, 1, 2, 3, 5, 6, 7, 8) if value == FET else (1, 2, 3), pads)), y=y)


def entry(q, vin="VBAT", load_="VM_IN", socket="Barrel_Jack", lib="t:t", more=""):
    """A connector, what stands behind it, and a chip with its capacitor that takes its power there."""
    return circuit(part("J1", socket, f"1 {vin}", "2 GND", lib=lib), q, two("C1", "10uF", load_, "GND", y=26), part("U1", "AP2112K-3.3", f"1 {load_} VIN", "2 GND GND", "5 +3V3 VOUT", y=28), two("C2", "10uF", "+3V3", "GND", y=32), more)


class Turned(unittest.TestCase):
    """TI SLVA139 p. 2: the body diode points the way the current normally flows."""

    def one(self, checks, verdict, name=TURN, full=True):
        got = said(checks, name)
        self.assertEqual([c.verdict for c in got], [verdict], got)
        self.assertTrue(not full or got[0].xy and got[0].where and got[0].note and (got[0].fix or verdict == PASS), got)
        return got[0]

    def test_drain_at_the_input_is_right(self):
        for pull in ("100k", "0R"):
            self.one(entry(fet("Q1", FET, "G1", "VBAT", "VM_IN") + two("R1", pull, "G1", "GND")), PASS)
        self.one(entry(fet("Q1", FET, "GND", "VBAT", "VM_IN")), PASS)

    def test_source_at_the_input_protects_nothing(self):
        c = self.one(entry(fet("Q1", FET, "GND", "VM_IN", "VBAT")), FAIL)
        self.assertIn("VBAT", c.where)
        self.assertRegex(c.fix, "drain.*to VBAT.*source.*to VM_IN")
        self.one(entry(fet("Q1", FET, "G1", "VM_IN", "VBAT") + two("R1", "100k", "G1", "GND")), FAIL)
        self.one(entry(fet("Q1", FET, "G1", "VM_IN", "VBAT") + two("R1", "10k", "G1", "GND") + two("R2", "10k", "G1", "VBAT")), FAIL)

    def test_pads_come_from_the_datasheet(self):
        """The board may give its pads no names, or the wrong ones: 1 to 3 are the source of an AO4407A, 4 the gate, 5 to 8 the drain."""
        so8 = lambda a, b, name="": part("Q1", FET, *(f"{k} {a} {name}" for k in (1, 2, 3)), f"4 GND {name}", *(f"{k} {b} {name}" for k in (5, 6, 7, 8)))
        self.one(entry(so8("VM_IN", "VBAT")), PASS)
        self.assertIn("5, 6, 7, 8", self.one(entry(so8("VBAT", "VM_IN")), FAIL).fix)

    def test_a_load_switch_is_left_alone(self):
        for driver in (part("Q2", "2N7002", "1 EN G", "2 GND S", "3 G1 D", y=24), part("U5", "STM32F103C8", "1 G1 PA1", "2 GND VSS", "3 +3V3 VDD", y=24), two("R9", "1k", "G1", "PWR_ON", y=24) + part("U5", "STM32F103C8", "1 PWR_ON PA1", "2 GND VSS", "3 +3V3 VDD", y=24) + two("R8", "100k", "G1", "GND", y=25)):
            checks = entry(fet("Q1", FET, "G1", "VM_IN", "VBAT") + two("R1", "100k", "G1", "VBAT") + driver)
            self.assertEqual(said(checks, "Q1"), [], checks)

    def test_a_back_to_back_pair_is_no_mistake(self):
        for a, b in (("VBAT MID", "VM_IN MID"), ("MID VBAT", "MID VM_IN")):       # drain and source of each: sources joined, then drains joined
            checks = entry(fet("Q1", FET, "G1", *a.split()) + fet("Q2", FET, "G1", *b.split(), y=22) + two("R1", "100k", "G1", "GND"))
            self.assertEqual(sorted(c.verdict for c in said(checks, TURN)), [INCONCLUSIVE, PASS], checks)
            self.assertIn("pair", next(c for c in said(checks, TURN) if c.verdict == INCONCLUSIVE).note)

    def test_a_diode_before_it_already_protects(self):
        checks = entry(part("D1", "SS34", "1 VD K", "2 VBAT A") + two("C9", "1uF", "VD", "GND") + fet("Q1", FET, "GND", "VM_IN", "VD"))
        self.one(checks, INCONCLUSIVE)

    def test_a_soft_start_may_be_meant(self):
        c = self.one(entry(fet("Q1", FET, "G1", "VM_IN", "VBAT") + two("R1", "100k", "G1", "GND") + two("C9", "100nF", "G1", "VBAT")), INCONCLUSIVE)
        self.assertIn("C9", c.note)

    def test_what_drives_the_gate_must_be_certain(self):
        self.one(entry(fet("Q1", FET, "G1", "VM_IN", "VBAT") + two("R1", "100k", "G1", "FLOATING")), INCONCLUSIVE)
        self.one(entry(fet("Q1", FET, "G1", "VBAT", "VM_IN") + two("R1", "100k", "G1", "FLOATING")), INCONCLUSIVE)

    def test_the_input_must_be_certain(self):
        self.one(entry(fet("Q1", FET, "GND", "VM_IN", "VBAT"), more=part("J2", "Screw_Terminal", "1 VM_IN", "2 GND", y=36)), INCONCLUSIVE)

    def test_only_a_recognised_input_on_one_side_decides(self):
        jack, header = dict(value="Barrel_Jack"), lambda net: part("J2", "Conn_01x02", f"1 {net}", "2 GND", y=36)
        for right in (True, False):
            q = lambda a, b: fet("Q1", FET, "GND", *((a, b) if right else (b, a)))
            sure = PASS if right else FAIL
            self.one(entry(q("+12V", "VCC"), "+12V", "VCC"), sure)
            for checks in (entry(q("+12V", "VCC"), "+12V", "VCC", more=header("VCC")),                # a connector on both sides
                           entry(q("+12V", "VCC"), "+12V", "VCC", socket="Screw_Terminal"),            # nothing says that this one is the input
                           entry(q("+12V", "VIN"), "+12V", "VIN", socket="Screw_Terminal", more=header("VIN")),
                           entry(q("+12V", "VCC"), "+12V", "VCC", more=two("JP1", "Jumper_Open", "VCC", "V2", y=34) + header("V2"))):
                c = self.one(checks, INCONCLUSIVE)
                self.assertNotIn("Swap", c.fix)
                self.assertNotIn("swap", c.fix)

    def test_a_name_never_rules_an_input_out(self):
        for name in ("VMOT", "+24V_MOTOR", "MOTOR_PWR", "VLED", "V_LOAD"):
            for d, s, first, then in ((name, "VIN", "right", "backwards"), ("VIN", name, "backwards", "right")):
                c = self.one(entry(fet("Q1", FET, "GND", d, s), name, "VIN", socket="Screw_Terminal", more=part("J2", "Conn_01x02", "1 VIN", "2 GND", y=36)), INCONCLUSIVE)
                self.assertRegex(c.note, f"at J1, Q1 is {first}")
                self.assertIn(f"at J2, Q1 is {then}", c.note)

    def test_a_pad_leaves_a_doubt_beside_a_sure_input(self):
        dnp = part("J2", "Conn_01x02", "1 VCC", "2 GND", y=36).replace('(property "Value"', '(attr dnp) (property "Value"')
        for pad in [part(r, "Pad", "1 VCC", y=36) for r in ("TP1", "H1", "PWR1", "JP1", "BT1")] + [dnp]:
            for d, s in (("VBUS", "VCC"), ("VCC", "VBUS")):
                c = self.one(entry(fet("Q1", FET, "GND", d, s), "VBUS", "VCC", socket="USB_A", more=pad), INCONCLUSIVE)
                self.assertNotIn("Swap", c.fix)

    def wires(self, wire, d, s):
        return circuit(part(wire, "BAT+", f"1 {d}"), part("TP2", "BAT-", "1 GND", y=11), fet("Q1", "AO3401A", "GND", d, s), two("C1", "10uF", d, "GND", y=26), two("C2", "1uF", s, "GND", y=22), part("U1", "NCP718BSN330T1G", f"1 {s} VIN", "2 GND GND", "5 +3V3 VOUT", y=28), two("C3", "100nF", "+3V3", "GND", y=32))

    def test_an_input_without_a_connector(self):
        for wire in ("TP1", "H1"):
            for d, s in (("VBAT", "VSYS"), ("VDC", "VSYS")):
                checks = self.wires(wire, d, s)
                self.one(checks, INCONCLUSIVE)
                self.assertIn("no connector", self.one(checks, NOT_CHECKED, GATE).note)
                self.assertEqual([c.verdict for c in said(checks, "U1: output capacitance")], [FAIL])

    def test_a_check_that_breaks_hides_no_other(self):
        for where, broken, left in ((protect, "review", "U1: output capacitance"), (parts, "output_caps", TURN), (parts, "strangers", "U1: output capacitance")):
            with mock.patch.object(where, broken, side_effect=KeyError("x")):
                checks = self.wires("TP1", "VBAT", "VSYS")
            self.assertEqual(len([c for c in checks if c.verdict == INCONCLUSIVE and "could not run" in c.note]), 1, broken)
            self.assertTrue([c for c in said(checks, left) if "could not run" not in c.note], broken)

    def test_direction_and_gate_do_not_hide_each_other(self):
        class Broken:
            def __getattr__(self, name):
                raise KeyError("x")
        for name, new, lost, left, v in (("bypass", mock.Mock(side_effect=KeyError("x")), TURN, GATE, NOT_CHECKED), ("direction", mock.Mock(side_effect=KeyError("x")), TURN, GATE, NOT_CHECKED), ("math", Broken(), GATE, TURN, FAIL)):
            with mock.patch.object(protect, name, new):
                checks = entry(fet("Q1", FET, "GND", "VM_IN", "VBAT"))
            self.assertIn("could not run", self.one([c for c in checks if lost in c.name], INCONCLUSIVE, lost, False).note)
            self.one(checks, v, left)

    def test_no_input_at_all_is_said(self):
        q = lambda g: circuit(fet("Q1", FET, g, "VBUS", "VSUP"), two("C1", "10uF", "VSUP", "GND", y=26), two("R1", "100k", "G1", "VBUS"), part("U5", "STM32F103C8", "1 G1 PA1", "2 GND VSS", y=24), part("U1", "AP2112K-3.3", "1 VSUP VIN", "2 GND GND", "5 +3V3 VOUT", y=28))
        self.assertIn("No input found", self.one(q("GND"), NOT_CHECKED).note)
        self.assertEqual(said(q("G1"), "Q1"), [])

    def test_an_input_that_is_only_pads_is_not_certain(self):
        for pad in ("TP1", "H1", "PWR1"):
            got = said(circuit(part(pad, "Pad", "1 +12V"), fet("Q1", FET, "GND", "VIN", "+12V"), two("C1", "10uF", "+12V", "GND", y=14), part("J2", "Conn_01x02", "1 VIN", "2 GND", y=36), two("C3", "10uF", "VIN", "GND", y=26),
                               part("U1", "AP2112K-3.3", "1 VIN VIN", "2 GND GND", "5 +3V3 VOUT", y=28)), TURN)
            self.assertEqual({c.verdict for c in got} - {INCONCLUSIVE}, set(), pad)

    def test_a_symbol_that_calls_the_pads_otherwise(self):
        q = lambda lib: circuit(part("J1", "Barrel_Jack", "1 +5V", "2 GND"), part("Q1", "AO3401A", "1 GND G", "2 +5V D", "3 VCC S", lib=lib), two("C1", "10uF", "VCC", "GND", y=26))
        for lib, v in (("Package_TO_SOT_SMD:SOT-23", FAIL), ("mine:SOT-23", INCONCLUSIVE)):
            got = said(q(lib), "Q1")
            self.assertEqual([(c.name, c.verdict) for c in got], [("Q1: pads of the transistor", v)], got)
            self.assertIn("pad 2 is S", got[0].note)

    def test_unknown_pad_numbers_never_fail(self):
        q = lambda d, s: entry(part("Q1", "DMP4015SK3", "1 GND G", f"2 {d} D", f"3 {s} S"))
        self.one(q("VBAT", "VM_IN"), PASS)
        self.one(q("VM_IN", "VBAT"), INCONCLUSIVE)

    def test_a_link_around_it(self):
        for d, s in (("VBAT", "VM_IN"), ("VM_IN", "VBAT")):
            self.assertIn("bypassed: R7", self.one(entry(fet("Q1", FET, "GND", d, s), more=two("R7", "0R", "VBAT", "VM_IN")), INCONCLUSIVE).note)
        self.one(entry(fet("Q1", FET, "GND", "VBAT", "VM_IN"), more=part("D9", "SS34", "1 VM_IN K", "2 VBAT A")), PASS)              # this diode conducts the same way as the transistor's own
        self.one(entry(fet("Q1", FET, "GND", "VBAT", "VM_IN"), more=part("D9", "SS34", "1 VBAT K", "2 VM_IN A")), INCONCLUSIVE)

    def test_an_unknown_transistor_is_named(self):
        c = self.one(entry(fet("Q1", "XYZ1234P", "GND", "VM_IN", "VBAT")), NOT_CHECKED)
        self.assertIn("XYZ1234P", c.note)
        self.assertEqual(said(entry(part("Q1", "MMBT3906", "1 B1 B", "2 VBAT E", "3 VM_IN C") + two("R1", "1k", "B1", "GND")), "Q1"), [])      # it has no body diode

    def test_behind_a_regulator_nothing_can_be_reversed(self):
        checks = entry(fet("Q1", FET, "GND", "V3_SW", "+3V3") + two("C5", "1uF", "V3_SW", "GND"), load_="VBAT")
        self.assertEqual(said(checks, TURN), [], checks)

    def low(self, d, s, gate="VBAT", more=""):
        return circuit(part("J1", "Screw_Terminal", "1 VBAT", "2 BATN"), fet("Q1", "AO3400A", "G1", d, s), two("R1", "10k", "G1", gate), two("C1", "10uF", "VBAT", "GND", y=26),
                       part("U1", "AP2112K-3.3", "1 VBAT VIN", "2 GND GND", "5 +3V3 VOUT", y=28), two("C2", "10uF", "+3V3", "GND", y=32), more)

    def test_n_channel_in_the_ground_wire(self):
        self.one(self.low("BATN", "GND"), PASS)
        c = self.one(self.low("GND", "BATN"), FAIL)
        self.assertRegex(c.fix, "drain.*to BATN.*source.*to GND")

    def test_an_output_switched_to_ground_is_left_alone(self):
        checks = self.low("BATN", "GND", "PWM", part("U5", "STM32F103C8", "1 PWM PA1", "2 GND VSS", "3 +3V3 VDD", y=24))
        self.assertEqual(said(checks, "Q1"), [], checks)


class Gate(unittest.TestCase):
    """onsemi AND90146 p. 2: a Zener diode protects the gate when the voltage is too high for it."""
    one = Turned.one

    def gate(self, vin, more="", g="G1", socket="Barrel_Jack", lib="t:t", value=FET):
        return entry(fet("Q1", value, g, vin, "VM_IN") + more, vin, socket=socket, lib=lib)

    zener = staticmethod(lambda value, a="G1", k="VM_IN": part("D1", value, f"1 {k} K", f"2 {a} A", y=22))
    PULL = two("R1", "100k", "G1", "GND")

    def test_an_input_above_the_limit_fails(self):
        c = self.one(self.gate("+36V", g="GND"), FAIL, GATE)
        self.assertEqual((c.value, c.limit), (36, 25))
        self.one(self.gate("+36V", self.PULL), FAIL, GATE)

    def test_a_clamp_below_the_limit_passes_at_any_input(self):
        for vin in ("+36V", "VBAT"):
            c = self.one(self.gate(vin, self.PULL + self.zener("BZX84C12-7-F")), PASS, GATE)
            self.assertEqual(c.value, 12.7)

    def test_a_clamp_only_counts_if_it_can_work(self):
        self.one(self.gate("+36V", self.PULL + self.zener("BZX84C12-7-F"), value="AO3401A"), FAIL, GATE)                  # 12.7 V at a 12 V gate
        self.one(self.gate("+36V", self.PULL + self.zener("BZX84C12-7-F", "VM_IN", "G1")), INCONCLUSIVE, GATE)       # turned round it conducts at 0.7 V
        self.assertIn("ZX99", self.one(self.gate("+36V", self.PULL + self.zener("ZX99-12")), NOT_CHECKED, GATE).note)

    def test_a_zener_with_an_unconnected_pad(self):
        d = part("D1", "BZX84C12-7-F", "1 G1 A", "2 unconnected-(D1-NC-Pad2) NC", "3 VM_IN K", y=22)
        self.one(self.gate("+36V", self.PULL + d), PASS, GATE)

    def test_a_chip_may_ask_usb_for_more(self):
        def usb(ohm):
            q = fet("Q1", "AO3401A", "GND", "VBUS", "VCC") + part("J1", "USB_C_Receptacle", "1 VBUS VBUS", "2 GND GND", "3 CC1 CC1", lib="Connector_USB:USB_C") + two("C1", "10uF", "VCC", "GND", y=26)
            return circuit(q, two("R1", ohm, "CC1", "PCC1" if ohm == "22R" else "GND"), part("U4", "CH224K", "7 PCC1 CC1", "11 GND GND", y=30))
        self.one(usb("5k1"), PASS, GATE)
        self.one(usb("22R"), NOT_CHECKED, GATE)

    def test_a_divider_counts_by_its_sum(self):
        self.one(self.gate("+36V", self.PULL + two("R2", "100k", "G1", "VM_IN")), NOT_CHECKED, GATE)                 # 18 V, and the highest input is not known
        c = self.one(self.gate("+36V", self.PULL + two("R2", "1M", "G1", "VM_IN")), FAIL, GATE)
        self.assertAlmostEqual(c.value, 36 * 10 / 11, 3)

    def test_a_pass_needs_the_highest_input(self):
        c = self.one(self.gate("+12V", self.PULL), NOT_CHECKED, GATE)
        self.assertIn("25 V", c.note)
        self.one(self.gate("VBAT", self.PULL), NOT_CHECKED, GATE)
        self.one(self.gate("VBUS", self.PULL, socket="USB_B", lib="Connector_USB:USB_B"), PASS, GATE)                 # USB gives 5.5 V at most

    def test_n_channel(self):
        c = self.one(Turned.low(self, "BATN", "GND", "VBAT", part("D1", "BZX84C12-7-F", "1 G1 K", "2 GND A")), INCONCLUSIVE, GATE)      # 12.7 V at a 12 V gate, input unknown
        self.assertEqual(c.limit, 12)


class Capacitors(unittest.TestCase):
    def driver(self, *caps, value="DRV8874PWPR"):
        body = part("U1", value, "11 VM_IN VM", "8 OUTA OUT1", "10 OUTB OUT2", "15 GND GND", y=20) + part("J1", "Screw_Terminal", "1 VM_IN", "2 GND") + part("J2", "Motor", "1 OUTA", "2 OUTB", y=14)
        got = said(circuit(body, *(two(f"C{k}", v, "VM_IN", "GND", y=y, lib=lib) for k, (v, y, lib) in enumerate(caps, 1))), "motor supply capacitor")
        self.assertEqual(len(got), 1, got)
        return got[0]

    def test_a_motor_driver_needs_a_small_one_at_its_supply_pin(self):
        self.assertEqual(self.driver(("100nF", 22, "t:C_0402"), ("220uF", 40, "t:CP_Elec")).verdict, PASS)
        self.assertEqual(self.driver(("1uF", 22, "t:C_0402")).verdict, PASS)                    # a larger ceramic will do
        self.assertEqual(self.driver(("220uF", 22, "t:CP_Elec")).verdict, FAIL)
        self.assertEqual(self.driver(("10nF", 22, "t:C_0402")).verdict, FAIL)

    def test_distance_alone_never_fails(self):
        c = self.driver(("100nF", 29, "t:C_0402"))
        self.assertEqual((c.verdict, round(c.value)), (INCONCLUSIVE, 9))
        self.assertIn("C1", c.where)

    def test_a_value_that_cannot_be_read_fails_nothing(self):
        self.assertEqual(self.driver(("cap", 22, "t:C_0402")).verdict, INCONCLUSIVE)

    def test_another_driver_is_named(self):
        c = self.driver(("220uF", 22, "t:CP_Elec"), value="DRV9999X")
        self.assertEqual(c.verdict, NOT_CHECKED)
        self.assertIn("DRV9999X", c.note)

    def test_only_a_ceramic_one_counts_there(self):
        for lib in ("PCM:CAPAE1030X1050N", "Capacitor_THT:C_Radial_D5.0mm_H11.0mm_P2.00mm", "Capacitor_Tantalum_SMD:CP_EIA-3528-21"):
            self.assertEqual(self.driver(("47uF", 22, lib)).verdict, FAIL, lib)
        self.assertEqual(self.driver(("150uF", 22, "t:C_1210")).verdict, PASS)
        c = self.driver(("100nF", 22, "t:C"))
        self.assertEqual(c.verdict, PASS)
        self.assertIn("counted as ceramic", c.note)

    def test_across_a_link_it_is_the_same_net(self):
        got = said(circuit(part("U1", "DRV8874PWPR", "11 VM_F VM", "8 OUTA OUT1", "10 OUTB OUT2", "15 GND GND", y=20), part("J1", "Screw_Terminal", "1 VM_IN", "2 GND"), part("J2", "Motor", "1 OUTA", "2 OUTB", y=14),
                           two("R1", "0R", "VM_IN", "VM_F", y=24), two("C1", "100nF", "VM_IN", "GND", y=22, lib="t:C_0402")), "motor supply capacitor")
        self.assertEqual([c.verdict for c in got], [PASS], got)

    def kinds(self, value, *caps):
        """caps: (value, footprint)."""
        return self.regulator(value, more="".join(two(f"C{k}", v, "+3V3", "GND", y=40 + k, lib=lib) for k, (v, lib) in enumerate(caps, 1)))

    def test_the_kind_and_the_most_that_a_regulator_allows(self):
        elco, mlcc = "t:CP_Elec_8x10", "t:C_0805"
        self.assertEqual(self.kinds("TLV1117LV33DCYR", ("100uF", elco)).verdict, FAIL)
        self.assertEqual(self.kinds("TLV1117LV33DCYR", ("100uF", elco), ("1uF", mlcc)).verdict, PASS)
        self.assertEqual([self.kinds("TPS7B6933QDCYRQ1", ("220uF", k)).verdict for k in (elco, mlcc)], [INCONCLUSIVE] * 2)
        self.assertIn("at most 100 µF", self.kinds("TPS7B6933QDCYRQ1", ("220uF", mlcc)).note)
        self.assertEqual(self.kinds("NCP718BSN330T1G", ("10uF", elco)).verdict, PASS)
        self.assertEqual([self.kinds("LM1117MP-3.3", ("22uF", k)).verdict for k in (elco, mlcc)], [PASS, INCONCLUSIVE])       # it needs some resistance

    def test_values_that_cannot_be_read_are_not_zero(self):
        for value, v in (("NCP718BSN330T1G", INCONCLUSIVE), ("LDO9876X-3.3", NOT_CHECKED)):
            c = self.regulator(value, "see BOM", "see BOM")
            self.assertEqual((c.verdict, c.value), (v, None), value)
            self.assertIn("C1, C2", c.note)
        self.assertAlmostEqual(self.regulator("NCP718BSN330T1G", "CC0402_100NF_16V_10%_X7R", "CC0402_4.7UF_6.3V_20%_X5R").value, 4.8)

    def test_an_example_circuit_only_warns_at_the_input_too(self):
        got = said(circuit(part("U1", "AP2112K-3.3", "1 +5V VIN", "2 GND GND", "5 +3V3 VOUT", y=20), part("J1", "Screw_Terminal", "1 +5V", "2 GND"), two("C1", "100nF", "+5V", "GND"), two("C2", "1uF", "+3V3", "GND", y=24)), "input capacitance")
        self.assertEqual([c.verdict for c in got], [INCONCLUSIVE], got)

    def regulator(self, value, *caps, more=""):
        body = part("U1", value, "1 +5V VIN", "2 GND GND", "3 +3V3 VOUT", y=20) + part("J1", "Screw_Terminal", "1 +5V", "2 GND") + two("C9", "10uF", "+5V", "GND")
        got = said(circuit(body, *(two(f"C{k}", v, "+3V3", "GND", y=20 + 2 * k) for k, v in enumerate(caps, 1)), more), "output capacitance")
        self.assertEqual(len(got), 1, got)
        return got[0]

    def test_a_stated_minimum_can_fail(self):
        for value in ("NCP718BSN330T1G", "TLV1117LV33DCYR", "TPS7B6933QDCYRQ1"):
            self.assertEqual(self.regulator(value, "10uF").verdict, PASS, value)
            self.assertEqual(self.regulator(value, "100nF", "100nF").verdict, FAIL, value)
        self.assertEqual(self.regulator("NCP718BSN330T1G", "470nF", "470nF", "100nF").verdict, PASS)      # added up

    def test_an_effective_minimum_leaves_room_for_the_loss_under_voltage(self):
        self.assertEqual([self.regulator("TPS7B6933QDCYRQ1", v).verdict for v in ("1uF", "2.2uF", "4.7uF")], [FAIL, INCONCLUSIVE, PASS])

    def test_an_example_circuit_only_warns(self):
        for value in ("XC6206P332MR", "AP2112K-3.3"):
            self.assertEqual([self.regulator(value, v).verdict for v in ("100nF", "1uF")], [INCONCLUSIVE, PASS], value)

    def test_capacitors_behind_a_part_in_series(self):
        far = lambda ref, v: two(ref, v, "+3V3", "V3_A", y=40) + two("C8", "10uF", "V3_A", "GND", y=42)
        self.assertEqual(self.regulator("NCP718BSN330T1G", "100nF", more=far("R5", "0R")).verdict, PASS)
        self.assertEqual(self.regulator("NCP718BSN330T1G", "100nF", more=far("FB1", "600R")).verdict, INCONCLUSIVE)

    def test_another_regulator_is_named(self):
        c = self.regulator("LDO9876X-3.3", "10uF")
        self.assertEqual(c.verdict, NOT_CHECKED)
        self.assertIn("LDO9876X-3.3", c.note)


if __name__ == "__main__":
    unittest.main()
