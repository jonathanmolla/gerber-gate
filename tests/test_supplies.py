"""Supplies recognised from the circuit itself, on small made-up boards. Each rule has a board where it must not fire."""
import re
import unittest

from boards import board, zone
from pcbverify import analyse, auto, parts, pdn, supplies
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

    def test_a_pin_that_only_measures_a_supply_is_no_supply_pin(self):
        body = lambda name, role="": two("J1", "in", "+5V", "GND", y=2) + two("R1", "470", "+5V", "NA", y=3) + two("C1", "1nF", "NA", "GND", y=4) + part("U1", "chip", f"1 NA {name} {role}", "2 GND GND", "3 +5V VDD", y=20)
        self.assertEqual(set(facts(body("VBUS", "input")).rails), {"+5V"})                      # its role says that it takes a signal
        self.assertEqual(set(facts(body("VBUS_SENSE")).rails), {"+5V"})                         # and here its name does
        self.assertEqual(set(facts(body("VBUS", "power_in")).rails), {"+5V", "NA"})
        self.assertEqual(set(facts(two("J1", "in", "+5V", "GND", y=2), two("C1", "1nF", "12V_PWM", "GND", y=4), two("R1", "1k", "12V_PWM", "N1", y=5)).rails), {"+5V"})

    def test_pin_names_with_a_lowered_part(self):
        """KiCad writes V with a small CC under the line as V_{CC}."""
        self.assertEqual(set(facts(*(p.replace("VDD", "V_{CCA}").replace("VCC", "V_{IN}") for p in self.CHIPS)).rails), {"NA"})
        self.assertEqual(load(board(part("U1", "x", "1 A V_{IN}", "2 B ~{RST}", "3 C C_{1}"))).info["U1"]["pins"], {"1": ("A", "V_IN"), "2": ("B", "~{RST}"), "3": ("C", "C_1")})

    def test_a_chips_own_capacitor_pin_is_no_supply(self):
        """Current that never leaves the chip needs no copper across the board."""
        core = part("U1", "chip", "1 CORE VDDCORE power_out", "2 GND GND", "3 CORE VDDCORE power_in") + two("C1", "2.2uF", "CORE", "GND", y=14)
        self.assertEqual(facts(core).rails, {})
        self.assertEqual(set(facts(core, part("U2", "chip", "1 CORE VDD", "2 GND GND", y=16)).rails), {"CORE"})

    def test_a_plus_and_a_v_name_a_supply(self):
        body = lambda net: two("R1", "1k", net, "N1") + two("R2", "1k", net, "N2", y=12)
        self.assertEqual(set(facts(body("+VLED")).rails), {"+VLED"})
        for net in ("+IN", "+VSENSE", "+VLED_EN", "VLED"):
            self.assertEqual(facts(body(net)).rails, {}, net)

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


def switched(gate="DRV"):
    """12 V from J3 through a fuse and a protection transistor to VCC, then through a switched transistor and a fuse to J4."""
    return (two("J3", "in", "VIN", "GND", y=2) + two("F1", "7A", "VIN", "N1", y=3) + mos("Q1", "N1", "PG", "VCC", y=4) + two("R8", "10k", "PG", "GND", y=5)
            + two("C1", "10uF", "VCC", "GND", y=6) + mos("Q2", "N2", gate, "VCC", y=7) + two("R2", "1k", "VCC", gate, y=8) + mos("Q4", gate, "CTRL", "GND", y=9)
            + two("F2", "2A", "N2", "N3", y=10) + two("J4", "valve", "N3", "GND", y=11) + part("D8", "SK34", "1 VCC K", "2 N2 A", y=12))


class Paths(unittest.TestCase):
    def test_a_supply_goes_on_behind_a_transistor_and_a_fuse(self):
        f = facts(switched())
        way = {n: (r["up"], r["source"]) for n, r in f.rails.items()}
        self.assertEqual(way, {"VIN": (None, "J3.1"), "N1": ("VIN", "F1.2"), "VCC": ("N1", "Q1.2"), "N2": ("VCC", "Q2.3"), "N3": ("N2", "F2.2")})
        self.assertIn("fed from N2 through F2", f.rails["N3"]["clues"])
        self.assertIn("goes to connector J4", f.rails["N3"]["clues"])

    def test_the_way_in_is_found_without_any_telling_name(self):
        """Q1 is always on, because its gate only goes to ground. Q2 is switched, so power leaves through it."""
        f = facts(switched().replace('"VIN"', '"N7"').replace('"VCC"', '"N8"') + part("U1", "chip", "1 N8 VDD", "2 GND GND", "3 A X", y=20))
        self.assertEqual({n: r["up"] for n, r in f.rails.items()}, {"N7": None, "N1": "N7", "N8": "N1", "N2": "N8", "N3": "N2"})
        self.assertEqual(f.rails["N7"]["source"], "J3.1")

    def test_what_is_no_path(self):
        base = two("J1", "in", "+5V", "GND", y=2) + two("C1", "10uF", "+5V", "GND", y=3)
        for what in (two("R1", "10k", "+5V", "SDA"), two("R1", "330", "+5V", "LED"), two("D1", "LED RED", "LED", "+5V"),
                     mos("Q1", "SDA_5", "+5V", "SDA"), mos("Q1", "LED", "+5V", "GND"),          # a gate on the supply, and a switch to ground
                     part("D1", "1N4148", "1 +5V K", "2 SDA A")):                               # a clamp points the other way
            body = base + what.replace('"SDA"', '"N1"').replace('"LED"', '"N1"') + two("J2", "out", "N1", "N9", y=20) + two("C2", "1nF", "N1", "GND", y=21)
            self.assertEqual(set(facts(body).rails), {"+5V"}, what[:120])

    def test_a_diode_needs_a_capacitor_behind_it(self):
        body = lambda other: two("J1", "in", "+12V", "GND", y=2) + part("D1", "1N4148", "1 BOOT K", "2 +12V A") + two("C1", "100nF", "BOOT", other, y=3) + part("U1", "drv", "1 BOOT VDD", "2 GND GND", y=20)
        self.assertEqual(facts(body("PHASEA")).rails.get("BOOT"), None)                         # charges a gate drive
        self.assertEqual(facts(body("GND")).rails["BOOT"]["up"], "+12V")

    def test_a_sense_resistor_and_a_filter(self):
        for part_, passes in ((two("R1", "10m", "+5V", "N1"), True), (two("FB1", "600R", "+5V", "N1"), True), (two("L1", "10uH", "+5V", "N1"), True), (two("R1", "10R", "+5V", "N1"), False)):
            f = facts(two("J1", "in", "+5V", "GND", y=2) + part_ + two("C2", "1uF", "N1", "GND", y=3) + part("U1", "chip", "1 N1 AVDD", "2 GND GND", y=20))
            self.assertEqual(f.rails["N1"]["up"], "+5V" if passes else None, part_[:60])
            self.assertEqual(f.rails["N1"]["source"].split(".")[0], part_.split('"Reference" "')[1].split('"')[0])

    def test_a_bypass_does_not_turn_an_input_into_an_output(self):
        """A transistor across a converter joins its input and output; the input still comes from outside."""
        f = facts(single() + mos("Q9", "N3", "G9", "N1", y=30) + two("F1", "5A", "N0", "N1", y=31) + two("J9", "in", "N0", "GND", y=32))
        self.assertEqual((f.rails["N3"]["source"], f.rails["N1"]["up"]), ("L1.2", None))

    def test_a_choke_in_both_wires_of_a_supply(self):
        body = lambda back: part("J1", "in", "1 DC- P1", "2 DC+ P2", y=2) + part("L1", "RN112", "1 DC+", "2 N1", "3 DC-", f"4 {back}", y=3) + two("C1", "10uF", "N1", "GND", y=4) + part("U1", "chip", "1 N1 VIN", "2 GND GND", y=20)
        self.assertEqual({n: r["up"] for n, r in facts(body("GND")).rails.items()}, {"DC+": None, "N1": "DC+"})
        self.assertNotIn("DC+", {r["up"] for r in facts(body("N5")).rails.values()})            # in a pair of signals nothing goes back to ground

    def test_a_resistor_feeds_only_from_another_supply(self):
        body = lambda far: two("J1", "in", "+5V", "GND", y=2) + two("R1", "10R", far, "VCC") + two("C1", "1nF", "N4", "GND", y=3) + part("U1", "chip", "1 VCC VCC", "2 GND GND", y=20)
        self.assertEqual(facts(body("+5V")).rails["VCC"]["source"], "R1.2")
        f = facts(body("N4"))                                                                   # a snubber
        self.assertEqual((f.rails["VCC"]["source"], f.rails["VCC"]["source_why"]), (None, "no source was recognised"))

    def test_a_button_is_no_source(self):
        f = facts(two("SW1", "x", "N4", "VCC") + part("U1", "chip", "1 VCC VCC", "2 GND GND", y=20))
        self.assertIsNone(f.rails["VCC"]["source"])

    def test_a_guessed_source_does_not_lead_back_to_the_same_supply(self):
        """Something unknown makes N4, and the ferrite passes it on to the chip, not the other way round."""
        f = facts(part("TR1", "x", "1 N8", "2 GND", "3 N4", "4 N9") + two("C1", "1uF", "N4", "GND", y=3) + two("FB1", "600R", "N4", "NA", y=4) + two("C2", "1uF", "NA", "GND", y=5) + part("U1", "chip", "1 NA VCC", "2 GND GND", y=20))
        self.assertEqual({n: (r["source"], r["up"]) for n, r in f.rails.items()}, {"N4": (None, None), "NA": ("FB1.2", "N4")})

    def test_a_guess_stops_at_a_net_that_switches(self):
        """Behind the diode of a charge pump or a transformer the voltage goes up and down, so nothing there ends in ground."""
        pump = part("D6", "BAT54", "1 N4 K", "2 N3 A") + two("C5", "1uF", "N4", "N9", y=3) + part("D10", "BAT54", "1 NA K", "2 N4 A", y=4)
        for way in (pump, two("L1", "10uH", "N4", "NA") + part("U7", "x", "1 N4 A1", "2 GND GND", y=30)):
            f = facts(way + two("C2", "1uF", "NA", "GND", y=5) + part("U1", "chip", "1 NA VCC", "2 GND GND", y=20))
            self.assertEqual((set(f.rails), f.rails["NA"]["up"]), ({"NA"}, None))
            self.assertIn(f.rails["NA"]["source"], ("D10.1", "L1.2"))

    def test_the_voltage_goes_along(self):
        f = facts(switched().replace('"VIN"', '"+12V"'))
        self.assertEqual({(n, r["volts"]) for n, r in f.rails.items()}, {(n, 12.0) for n in ("+12V", "N1", "VCC", "N2", "N3")})
        self.assertEqual((f.rails["N1"]["grade"], f.rails["VCC"]["grade"]), (auto.KNOWN, auto.ASSUMED))      # a transistor may drop some

    def test_vbus_is_5_v_only_behind_a_usb_socket(self):
        body = lambda kind: part("J1", kind, "1 VBUS Pin_1", "2 GND Pin_2") + two("C1", "10uF", "VBUS", "GND", y=3) + two("F1", "1A", "VBUS", "VCC", y=4) + part("U1", "chip", "1 VCC VCC", "2 GND GND", y=20)
        self.assertEqual({r["volts"] for r in facts(body("USB_C")).rails.values()}, {5.0})
        self.assertEqual({r["volts"] for r in facts(body("Screw_Terminal")).rails.values()}, {None})


class Drivers(unittest.TestCase):
    def body(self, power="VM", out="OUT1", role="output"):
        return (two("J1", "in", "N1", "GND", y=2) + two("C1", "10uF", "N1", "GND", y=3) + part("U1", "chip", f"1 N1 {power} power_in", "2 GND GND", f"3 N2 {out} {role}", "4 N3 FAULT output", y=20)
                + two("J2", "motor", "N2", "N4", y=30) + two("J3", "header", "N3", "GND", y=31))

    def test_the_outputs_of_a_motor_driver(self):
        for out in ("OUT1", "AOUT2", "OA1", "OUT_A", "1B", "OUTP"):
            f = facts(self.body(out=out))
            r = f.rails["N2"]
            self.assertEqual((set(f.rails), r["source"], r["up"], r["through"]), ({"N1", "N2"}, "U1.3", "N1", "U1"), out)
            self.assertIn("power output U1.3 of a driver", r["clues"])

    def test_the_output_of_an_amplifier_is_a_signal(self):
        self.assertNotIn("N2", facts(self.body(power="VDD")).rails)
        self.assertNotIn("N2", facts(self.body(role="input")).rails)
        self.assertNotIn("N2", facts(self.body(out="SO")).rails)


class Loads(unittest.TestCase):
    CHIP = part("U9", "chip", "1 +5V VDD", "2 GND GND", "3 A X", y=40)

    def loads(self, f, net):
        return {k: (round(1000 * l["amps"]), l["grade"]) for k, l in f.rails[net]["loads"].items()}

    def test_every_connector_on_a_made_supply_may_draw_from_it(self):
        """Nobody knows how the current is shared, so they share one placeholder until it is typed in."""
        both = buck() + part("J3", "out", "1 +5V", "2 GND", "3 +5V", y=21)
        self.assertEqual(self.loads(facts(both), "+5V"), {"J2": (50, "unknown"), "J3": (50, "unknown")})
        self.assertEqual(facts(both).rails["+5V"]["loads"]["J3"]["pads"], ["J3.1", "J3.3"])
        self.assertEqual(self.loads(facts(both, labels={"J3": {"ma": 2000}}), "+5V"), {"J2": (100, "unknown"), "J3": (2000, "known")})

    def test_beside_a_chip_only_a_connector_for_power_counts(self):
        debug = part("J4", "debug", "1 +5V", "2 GND", "3 SWDIO", "4 SWCLK", y=22)
        self.assertEqual(set(facts(buck(), self.CHIP, debug).rails["+5V"]["loads"]), {"U9", "J2"})
        self.assertEqual(set(facts(buck(), debug).rails["+5V"]["loads"]), {"J2", "J4"})

    def test_where_power_comes_in_other_connectors_are_not_assumed_to_draw(self):
        body = two("J1", "in", "+5V", "GND", y=2) + two("J5", "in too", "+5V", "GND", y=3)
        self.assertEqual(set(facts(body, self.CHIP).rails["+5V"]["loads"]), {"U9"})
        self.assertEqual(set(facts(body, self.CHIP, labels={"J5": {"ma": 300}}).rails["+5V"]["loads"]), {"U9", "J5"})
        self.assertEqual(set(facts(body).rails["+5V"]["loads"]), {"J5"})

    def test_a_series_part_passes_on_what_is_drawn_behind_it(self):
        f = facts(switched(), labels={"J4": {"ma": 2000}})
        self.assertEqual({n: self.loads(f, n) for n in f.rails}, {"VIN": {"F1": (2000, "known")}, "N1": {"Q1": (2000, "known")}, "VCC": {"Q2": (2000, "known")}, "N2": {"F2": (2000, "known")}, "N3": {"J4": (2000, "known")}})
        self.assertEqual(f.rails["VCC"]["loads"]["Q2"]["why"], "passes it on to N2")
        self.assertEqual(self.loads(facts(switched()), "VIN"), {"F1": (100, "unknown")})

    def test_a_series_part_does_not_turn_it_into_heat(self):
        s = facts(switched().replace('"VIN"', '"+12V"'), labels={"J4": {"ma": 2000}}).setup()
        self.assertEqual(s["part"], [])
        self.assertEqual({r["net"] for r in s["rail"]}, {"+12V", "N1", "VCC", "N2", "N3"})

    def test_a_series_part_is_no_chip_to_the_other_checks(self):
        f = facts(switched().replace('"VIN"', '"+12V"'), labels={"J4": {"ma": 2000}})
        checks, _ = pdn.review(f)
        self.assertFalse([c.name for c in checks if re.match("[FQ]\\d", c.name)])
        rows = {r["ref"]: r for r in parts.table(f)}
        self.assertTrue(rows["J4"]["socket"])
        self.assertTrue(rows["F1"]["simple"])                       # listed only because its part number is missing, not as a chip
        self.assertFalse(facts(switched()).rails["VCC"]["loads"]["Q2"]["grade"] == "known" or {r["ref"]: r for r in parts.table(facts(switched()))}["Q2"]["asks"])

    def test_the_current_of_a_motor_counts_once(self):
        """It leaves at one output of the driver and comes back at the other, through the same connector."""
        body = two("J1", "in", "N1", "GND", y=2) + two("C1", "10uF", "N1", "GND", y=3) + part("U1", "chip", "1 N1 VM", "2 GND GND", "3 A OUT1", "4 B OUT2", "5 C OUT3", y=20) + two("J2", "motor", "A", "B", y=30) + two("J3", "motor", "C", "GND", y=31)
        f = facts(body, labels={"J2": {"ma": 2000}, "J3": {"ma": 500}, "U1": {"ma": 10}})
        self.assertEqual(self.loads(f, "N1"), {"U1": (2510, "known")})
        self.assertEqual(f.rails["N1"]["loads"]["U1"]["why"], "typed in; passes it on to A, B, C")

    def test_the_return_current_goes_back_to_where_the_supply_came_in(self):
        s = facts(switched()).setup()
        r = next(r for r in s["rail"] if r["net"] == "N3")
        self.assertEqual(([p.name for p in r["ground"]], [p.name for p in r["load"][0]["ground"]]), (["J3.2"], ["J4.2"]))

    def test_an_oscillator_is_no_connector(self):
        f = facts(buck(), part("X1", "TCXO 25MHz", "1 +5V VDD", "2 GND GND", "3 CLK OUT", y=40, lib="Oscillator:X"))
        self.assertEqual(set(f.rails["+5V"]["loads"]), {"J2"})

    def test_a_relay_is_no_connector(self):
        f = facts(buck(), two("K1", "G5V-1", "+5V", "N7", y=40))
        self.assertEqual(set(f.rails["+5V"]["loads"]), {"J2"})


class Words(unittest.TestCase):
    def test_every_supply_says_how_it_was_found(self):
        rows = {r["what"]: r for r in analyse.describe(facts(buck()), [], 25)}
        self.assertEqual(rows["+5V"]["why"], "Voltage: U1, from its feedback resistors. Surely a supply: output of U1, its name, 1 capacitor to ground and goes to connector J2. It starts at L1.2, output of U1")
        self.assertEqual(rows["+5V"]["grade"], "known")                                         # the grade is that of the voltage, as before
        rows = {r["what"]: r for r in analyse.describe(facts(*Clues.CHIPS), [], 25)}
        self.assertEqual(rows["NA"]["why"], "Voltage: not stated anywhere. Likely a supply: supply pins of U1, U2 and 1 capacitor to ground. No source was recognised")

    def test_a_supply_that_cannot_be_judged_is_listed_with_the_reason(self):
        left = facts(*Clues.CHIPS).setup()["left"]
        self.assertEqual(left, {"NA": "no source was recognised"})
        self.assertEqual(facts(two("J1", "in", "+5V", "GND")).setup()["left"], {"+5V": "no part that draws from it was recognised"})
        self.assertEqual(facts(buck(), labels={"J2": {"ma": 0.5}}).setup()["left"]["+5V"], "its loads draw less than 1 mA")
        self.assertEqual(facts(buck()).setup()["left"], {})

    def test_the_app_lists_it_as_not_checked(self):
        checks, _, _, _ = analyse.power(facts(*Clues.CHIPS), 25)
        c = next(c for c in checks if c.name == "NA voltage drop")
        self.assertEqual((c.verdict, c.value), ("NOT CHECKED", None))
        self.assertEqual(c.note, "Likely a supply: supply pins of U1, U2 and 1 capacitor to ground. Not judged: no source was recognised.")


if __name__ == "__main__":
    unittest.main()
