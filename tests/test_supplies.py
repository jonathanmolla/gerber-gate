"""Supplies recognised from the circuit itself, on small made-up boards. Each rule has a board where it must not fire."""
import unittest

from boards import board, zone
from pcbverify import auto, supplies
from test_analyse import load

GND = zone([(-5, 30), (60, 30), (60, 40), (-5, 40)], net="GND")


def part(ref, value, *pins, lib="t:t", y=10):
    """pins: "number net name role"; the last two may be left out."""
    rows = [(p.split() + ["", ""])[:4] for p in pins]
    pads = "".join(f' (pad "{n}" smd rect (at {k} 0) (size .5 .5) (layers "F.Cu") (net "{net}") (pinfunction "{name}") (pintype "{role}") (uuid "{ref}{n}{k}"))' for k, (n, net, name, role) in enumerate(rows))
    return f'(footprint "{lib}" (layer "F.Cu") (at 10 {y}) (property "Reference" "{ref}") (property "Value" "{value}"){pads})\n'


def two(ref, value, a, b, **k):
    return part(ref, value, f"1 {a}", f"2 {b}", **k)


def facts(*body, **k):
    return auto.Facts(load(board("".join(body) + GND)), **k)


class Roles(unittest.TestCase):
    def test_pin_roles_are_read(self):
        b = load(board(part("U1", "chip", "1 A VIN power_in", "2 B OUT power_out+no_connect", "3 C X")))
        self.assertEqual(b.info["U1"]["roles"], {"1": "power_in", "2": "power_out", "3": ""})


def buck(sw="PH_1", value="TPS54821RHLR", coil="L1"):
    """12 V from J1, a converter chip with its coil, and 5 V to J2. Nothing but the name of its pin tells which net switches."""
    return (two("J1", "in", "12V", "GND", y=2) + part("U1", value, "1 12V VIN", "2 GND GND", f"3 PHASEA {sw}", "4 FBK VSENSE")
            + two(coil, "3.3uH", "PHASEA", "+5V", y=14) + two("C1", "22uF", "+5V", "GND", y=16) + two("C2", "10uF", "12V", "GND", y=17)
            + two("R1", "10k", "+5V", "FBK", y=18) + two("R2", "1.91k", "FBK", "GND", y=19) + two("J2", "out", "+5V", "GND", y=20))


class Regulators(unittest.TestCase):
    def test_a_switching_pin_may_be_numbered(self):
        for name in ("PH_1", "SW", "LX2", "PHASE", "VSW", "SW_A"):
            f = facts(buck(name))
            self.assertEqual((f.regs["U1"]["source"], f.rails["+5V"]["source"]), ("L1.2", "L1.2"), name)

    def test_a_debug_pin_is_no_switching_pin(self):
        for name in ("SWDIO", "SWCLK", "PHY"):
            self.assertEqual(facts(buck(name)).regs, {}, name)

    def test_a_converter_and_an_amplifier_are_no_regulators(self):
        """A regulator takes its power through a pin called IN. A part that calls it VDD uses the power itself."""
        for pin in ("VDD", "V+"):
            f = facts(part("U1", "DAC8552IDGKR", f"1 +3V3 {pin}", "2 SET VOUT", "3 GND GND", "4 A DIN"))
            self.assertEqual(f.regs, {}, pin)
        self.assertEqual(facts(part("U1", "BUF1", "1 A IN input", "2 B OUT output", "3 GND GND")).regs, {})
        self.assertEqual(facts(part("U1", "LDO", "1 A IN", "2 B OUT", "3 GND GND")).regs["U1"]["source"], "U1.2")

    def test_pin_roles_show_a_large_power_switch(self):
        pins = ["1 A IN power_in", "2 B OUT power_out", "3 GND GND", *(f"{k} N{k} X{k}" for k in range(4, 13))]
        self.assertEqual(facts(part("U1", "chip", *pins)).regs["U1"]["out"], "B")
        self.assertEqual(facts(part("U1", "chip", *(p.replace("power_out", "output") for p in pins))).regs, {})


def mos(ref, d, g, s, **k):
    return part(ref, "FET", f"1 {g} G", f"2 {s} S", f"3 {d} D", **k)


def single(low="2 GND A", **k):
    """A buck converter from a transistor, a diode and a coil. No part number and no net name says so."""
    return two("J1", "in", "N1", "GND", y=2) + two("C1", "10uF", "N1", "GND", y=3) + mos("Q1", "N1", "DRV", "N2") + part("D1", "SK34", "1 N2 K", low, y=12) \
        + two("L1", "33uH", "N2", "N3", y=14) + two("C2", "470uF", "N3", "GND", y=16) + two("J2", "out", "N3", "GND", y=20)


class Converters(unittest.TestCase):
    def test_a_converter_from_single_parts(self):
        x = facts(single()).regs["Q1"]
        self.assertEqual((x["in"], x["in_pad"], x["out"], x["source"], x["sw"]), ("N1", "Q1.3", "N3", "L1.2", "N2"))

    def test_a_filter_coil_is_no_converter(self):
        self.assertEqual(facts(single(low="2 N9 A")).regs, {})                                 # nothing pulls the net to ground
        self.assertEqual(facts(single() + two("C3", "10uF", "N2", "GND", y=22)).regs, {})      # a switching net cannot hold a capacitor to ground
        self.assertEqual(facts(single() + two("J3", "in", "N2", "GND", y=22)).regs, {})        # power comes in here

    def test_capacitors_may_end_behind_a_sense_resistor(self):
        for ohm, want in (("10m", {"Q1"}), ("0R010", {"Q1"}), ("10k", set())):
            body = single().replace('(net "GND") (pinfunction "") (pintype "") (uuid "C2', '(net "RTN") (pinfunction "") (pintype "") (uuid "C2')
            self.assertEqual(set(facts(body + two("R9", ohm, "RTN", "GND", y=24)).regs), want, ohm)

    def test_a_boost_converter_feeds_through_its_diode(self):
        """The coil hangs on the input here, so its far side must not be taken for the output."""
        coil = two("L1", "10uH", "VBAT", "N2", y=14) + part("D1", "SS34", "1 VB K", "2 N2 A", y=15) + two("C1", "22uF", "VBAT", "GND", y=16) + two("C2", "22uF", "VB", "GND", y=17)
        f = facts(coil + mos("Q1", "N2", "DRV", "GND"))
        self.assertEqual((f.regs["L1"]["in"], f.regs["L1"]["out"], f.regs["L1"]["source"]), ("VBAT", "VB", "D1.1"))
        f = facts(coil + part("U1", "MT3608", "1 N2 SW", "2 GND GND", "3 F FB", "4 VBAT EN", "5 VBAT IN"))
        self.assertEqual((f.regs["U1"]["in"], f.regs["U1"]["out"], f.regs["U1"]["source"]), ("VBAT", "VB", "D1.1"))

    def test_a_chip_nobody_knows_with_a_coil(self):
        """No part number and no pin names, as on boards from old libraries: the diode to ground shows what the coil does."""
        body = lambda *names, coil="33uH", low="GND": two("C1", "10uF", "N1", "GND", y=3) + part("U1", "chip", f"1 N1 {names[0]}", "2 GND", f"3 N2 {names[1]}", "4 N8") \
            + part("D1", "SK34", "1 N2 K", f"2 {low} A", y=12) + two("L1", coil, "N2", "N3", y=14) + two("C2", "470uF", "N3", "GND", y=16)
        x = facts(body("", "")).regs["U1"]
        self.assertEqual((x["in_pad"], x["out"], x["source"]), ("U1.1", "N3", "L1.2"))
        self.assertEqual(facts(body("", "SW", low="N7")).regs["U1"]["out"], "N3")              # with a named pin it needs no diode
        self.assertEqual(facts(body("", "", low="N7")).regs, {})
        for coil in ("2R2", "4u7", "SRP1265A-3R3M"):                                           # 2R2 is how a 2.2 uH coil is marked
            self.assertIn("U1", facts(body("", "", coil=coil)).regs, coil)
        for coil in ("10nH", "600R"):                                                          # a coil of a radio, and a ferrite
            self.assertEqual(facts(body("", "", coil=coil)).regs, {}, coil)

    def test_a_controller_draws_through_its_transistor(self):
        body = single().replace("DRV", "HO") + part("U1", "LM5145", "1 N1 VIN", "2 N2 SW", "3 HO HO", "4 GND GND", y=30)
        self.assertEqual(facts(body).regs["U1"]["in_pad"], "Q1.3")
        self.assertEqual(facts(buck()).regs["U1"]["in_pad"], "U1.1")


class Clues(unittest.TestCase):
    CHIPS = (part("U1", "chip", "1 NA VDD", "2 GND GND", "3 S1 X"), part("U2", "chip", "1 NA VCC", "2 GND GND", "3 S1 X", y=12), two("C1", "10uF", "NA", "GND", y=14))

    def test_clues_add_up_without_a_telling_name(self):
        f = facts(*self.CHIPS)
        self.assertEqual(set(f.rails), {"NA"})
        self.assertEqual(f.rails["NA"]["clues"], ["supply pins of U1, U2", "1 capacitor to ground"])
        self.assertEqual(f.rails["NA"]["sure"], "likely")
        self.assertEqual(facts(*self.CHIPS[:2]).rails, {})                                     # one clue is not enough
        self.assertEqual(facts(buck()).rails["+5V"]["sure"], "sure")

    def test_the_role_of_a_pin_counts_like_its_name(self):
        body = [p.replace('"VDD"', '"P1"').replace('"VCC"', '"P1"') for p in self.CHIPS]
        self.assertEqual(facts(*body).rails, {})
        body = [p.replace('(pinfunction "P1") (pintype "")', '(pinfunction "P1") (pintype "power_in")') for p in body]
        self.assertEqual(set(facts(*body).rails), {"NA"})

    def test_signals_are_no_supplies(self):
        reset = two("R1", "10k", "+3V3", "NRST", y=20) + two("C5", "100nF", "NRST", "GND", y=21) + part("U5", "chip", "1 NRST RST input", "2 GND GND", "3 +3V3 VDD", y=22)
        enable = "".join(part(f"U{k}", "gate", "1 VBUS_EN EN input", "2 GND GND", "3 +3V3 VDD", y=22 + k) for k in (6, 7)) + two("C6", "1nF", "VBUS_EN", "GND", y=31)
        self.assertEqual(set(facts(reset, enable).rails), {"+3V3"})

    def test_a_chips_own_capacitor_pin_is_no_supply(self):
        """Current that never leaves the chip needs no copper across the board."""
        core = part("U1", "chip", "1 CORE VDDCORE power_out", "2 GND GND", "3 CORE VDDCORE power_in") + two("C1", "2.2uF", "CORE", "GND", y=14)
        self.assertEqual(facts(core).rails, {})
        self.assertEqual(set(facts(core, part("U2", "chip", "1 CORE VDD", "2 GND GND", y=16)).rails), {"CORE"})

    def test_a_teardrop_is_no_pour(self):
        body = part("U1", "chip", "1 NA X", "2 GND GND") + part("U2", "chip", "1 NA VCC", "2 GND GND", y=12)
        drop, pour = ([(10, 9.8), (10.4, 10), (10, 10.2)], [(0, 0), (9, 0), (9, 9), (0, 9)])
        clues = lambda pts: [t for t, _ in supplies.clues(facts(body, zone(pts, net="NA")), "NA")]
        self.assertEqual((clues(drop), clues(pour)), (["supply pins of U2"], ["supply pins of U2", "poured copper"]))

    def test_a_switching_net_and_a_return_are_no_supplies(self):
        f = facts(buck().replace("PHASEA", "+5V_LX").replace('(pinfunction "PH_1") (pintype "")', '(pinfunction "PH_1") (pintype "power_out")'))
        self.assertNotIn("+5V_LX", f.rails)
        shunt = two("J1", "in", "VIN", "VIN_RTN") + two("R1", "10m", "VIN_RTN", "GND", y=12) + two("C1", "10uF", "VIN", "VIN_RTN", y=14)
        self.assertEqual(set(facts(shunt).rails), {"VIN"})
        pair = two("J1", "out", "VOUT+", "VOUT-") + two("J2", "out", "VOUT+", "VOUT-", y=11) + two("C1", "10uF", "VOUT+", "VOUT-", y=12) + two("C2", "10uF", "VOUT+", "GND", y=14)
        self.assertEqual(set(facts(pair).rails), {"VOUT+"})


if __name__ == "__main__":
    unittest.main()
