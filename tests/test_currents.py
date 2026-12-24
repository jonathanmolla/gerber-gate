"""Currents that come from datasheets instead of placeholders: per supply pin, through a current-limited switch, and out of a rated connector."""
import re
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from boards import seg
from test_supplies import buck, facts, part, two
from pcbverify import analyse, parts, pdn
from pcbverify.auto import ASSUMED, KNOWN, TYPICAL, UNKNOWN
from pcbverify.kicad import read_board

IN = two("J1", "in", "+3V3", "GND", y=2)


def load_of(f, net, ref):
    l = f.rails[net]["loads"][ref]
    return round(1000 * l["amps"], 4), l["grade"]


class PerPin(unittest.TestCase):
    def test_each_supply_pin_has_its_own_figure(self):
        f = facts(IN, part("U1", "STM32H753XIH6TR", "1 +3V3 VDD", "2 +3V3 VDD", "3 VDDA VDDA", "4 VBAT VBAT", "5 VREF VREF+", "6 GND VSS"), two("R1", "0R", "+3V3", "VDDA", y=12), two("R2", "0R", "+3V3", "VBAT", y=13), two("R3", "0R", "+3V3", "VREF", y=14))
        self.assertEqual(load_of(f, "+3V3", "U1"), (620, TYPICAL))            # the whole limit, not a share of it: a share would be a guess
        self.assertEqual(load_of(f, "VDDA", "U1"), (100, TYPICAL))
        self.assertEqual(load_of(f, "VREF", "U1"), (4, TYPICAL))
        self.assertEqual(load_of(f, "VBAT", "U1"), (0.087, KNOWN))

    def test_the_other_stm32s_have_figures_for_their_side_pins(self):
        rows = (("STM32H743ZIT6", 100, 4, 0.087), ("STM32F405RGT6", 240, 1.98, 0.011), ("STM32F103C8T6", 150, 0.44, 0.0022), ("STM32G071RBT6", 100, 4, 0.00225))      # without a limit for VDDA, the whole chip's
        for chip, *want in rows:
            f = facts(IN, *(two(f"R{k}", "0R", "+3V3", n, y=12 + k) for k, n in enumerate(("VDDA", "VREF", "VBAT"))), part("U1", chip, "1 +3V3 VDD", "2 VDDA VDDA", "3 VREF VREF+", "4 VBAT VBAT", "5 GND VSS", "6 A PA0"))
            self.assertEqual([load_of(f, n, "U1")[0] for n in ("VDDA", "VREF", "VBAT")], [round(x, 4) for x in want], chip)
            self.assertAlmostEqual(1000 * f.rails["+3V3"]["amps"], parts.whole(parts.library(chip)[1]) + want[1] + want[2], 6, chip)      # VDDA is part of the total, the others are not
        self.assertNotIn("each", parts.library("STM32F103ZET6")[1])                              # another size, which its sheet does not cover

    def test_pins_that_share_a_supply_are_added(self):
        """The first figure found is not the whole: VDD and VBAT together are not 0.087 mA."""
        got = lambda chip, *names: parts.draws(parts.library(chip)[1], names)[:2]
        self.assertEqual(got("STM32H753XIH6", "VBAT", "VDD"), (620.087, TYPICAL))
        self.assertEqual(got("STM32H753XIH6", "VREF+", "VDDLDO"), (624, TYPICAL))
        self.assertEqual(got("STM32H753XIH6", "VDD", "VDDA", "VDD33_USB"), (620, TYPICAL))
        self.assertEqual(got("STM32H753XIH6", "VDD", "VDD50_USB"), (720, TYPICAL))
        self.assertEqual(got("STM32H753XIH6", "VDDA", "VDD33_USB"), (200, TYPICAL))
        self.assertEqual(got("TXU0304DTRR", "VCCA", "VCCB", "OE"), (136, TYPICAL))
        self.assertEqual(got("LAN8742A-CZ", "VDD1A", "VDD2A", "VDDIO"), (139, TYPICAL))        # 139 mA is for the whole chip
        self.assertEqual(got("FT4232HL", "V_REGIN", "V_CCIO"), (203, TYPICAL))
        f = facts(IN, part("U1", "STM32H753XIH6TR", "1 +3V3 VDD", "2 +3V3 VBAT", "3 GND VSS"))
        self.assertEqual(load_of(f, "+3V3", "U1"), (620.087, TYPICAL))

    def test_only_pins_that_the_total_names_count_inside_it(self):
        """The note on the 620 mA names VDD, VDDA and VDD33USB. The other pins come on top, on whatever net they are."""
        bead = two("FB1", "600R", "+3V3", "A", y=12) + two("C3", "1uF", "A", "GND", y=13)
        for chip in ("STM32H743ZIT6", "STM32H753XIH6"):
            for pins, total in ((("VDDA",), 620), (("VDD33_USB",), 620), (("VDDA", "VREF+"), 624), (("VREF+",), 624), (("VDD50_USB",), 720), (("VDDA", "VDD50_USB"), 720), (("VBAT",), 620.087)):
                f = facts(IN, bead, part("U1", chip, "1 +3V3 VDD", "3 GND VSS", *(f"{4 + k} A {n}" for k, n in enumerate(pins))))
                self.assertAlmostEqual(1000 * f.rails["+3V3"]["amps"], total, 6, (chip, pins))

    def test_another_pin_never_lowers_the_current(self):
        names = ("VDD", "VDDA", "VBAT", "VREF+", "VDD33USB", "VDDLDO", "VCC", "VCCA", "VCCB", "VPHY", "VPLL", "VREGIN", "VCCIO", "VDD1A", "VDDIO", "VS", "IN+", "IN-", "VBUS", "VBUS_DET", "V+")
        for name, _, d in parts.LIBRARY:
            for a in names:
                for b in names:
                    one, two_ = parts.draws(d, [a]), parts.draws(d, [a, b])
                    if one and "each" in d and any(re.search(p, a, re.I) for p, *_ in d["each"]):
                        self.assertGreaterEqual(two_[0], one[0], (name, a, b))

    def test_another_chip_with_a_longer_number_is_not_taken_for_it(self):
        for chip in ("INA2280AIPWR", "FT4232HAQ", "FT4232HPQ"):
            self.assertIsNone(parts.library(chip)[1], chip)
        for chip in ("INA228AQDGSRQ1", "FT4232HL-REEL", "FT4232HQ"):
            self.assertIsNotNone(parts.library(chip)[1], chip)

    def test_a_typed_current_wins(self):
        f = facts(IN, part("U1", "TCAN3414DR", "1 +3V3 VCC", "2 GND GND", "3 A TXD"), labels={"U1": {"ma": 12}})
        self.assertEqual(load_of(f, "+3V3", "U1"), (12, KNOWN))

    def test_a_typical_figure_is_called_typical(self):
        f = facts(IN, part("U1", "VEML7700-TT", "1 +3V3 VDD", "2 GND GND", "3 A SDA"))
        self.assertEqual(load_of(f, "+3V3", "U1"), (0.045, TYPICAL))
        self.assertIn("typical", f.rails["+3V3"]["loads"]["U1"]["why"])

    def test_a_chip_that_is_not_in_the_library_stays_unknown(self):
        f = facts(IN, part("U1", "XYZ1234AB", "1 +3V3 VCC", "2 GND GND", "3 A TXD"))
        self.assertEqual(load_of(f, "+3V3", "U1")[1], UNKNOWN)


class Shared(unittest.TestCase):
    def test_a_backup_or_reference_pin_does_not_take_the_chips_figure_away(self):
        for chip, ma, *more in (("STM32H743ZIT6", 620, 0.087, 4), ("STM32F405RGT6", 240, 0.011, 1.98), ("STM32F103C8T6", 150, 0.0022, 0.44), ("STM32G071RBT6", 100, 0.00225, 4)):
            for pin, own in zip(("VBAT", "VREF+"), more):
                f = facts(IN, part("U1", chip, "1 +3V3 VDD", "3 GND VSS", f"4 +3V3 {pin}"))
                self.assertEqual(load_of(f, "+3V3", "U1"), (round(ma + own, 4), TYPICAL), (chip, pin))
        f = facts(IN, part("U1", "STM32F103ZET6", "1 +3V3 VDD", "3 GND VSS", "4 VBAT VBAT"), two("R2", "0R", "+3V3", "VBAT", y=13))
        self.assertEqual(load_of(f, "VBAT", "U1"), (1, UNKNOWN))                                    # a side pin alone, with no figure for it

    def test_a_chip_outside_the_library_keeps_its_share(self):
        for chip, ma, grade in (("XYZ1234AB", 5, UNKNOWN), ("STM32L476RGT6", None, ASSUMED)):
            alone = load_of(facts(IN, part("U1", chip, "1 +3V3 VDD", "2 GND GND", "3 A TXD")), "+3V3", "U1")
            self.assertEqual(alone[1], grade, chip)
            f = facts(IN, part("U1", chip, "1 +3V3 VDD", "2 GND GND", "3 A TXD", "4 +3V3 VBAT"))
            self.assertEqual(load_of(f, "+3V3", "U1"), alone, chip)

    def test_no_pin_added_to_a_net_lowers_a_chips_current(self):
        chips = [{"STM32F405/407": "STM32F405", "STM32F103x8/B": "STM32F103C8", "MCP73833/4": "MCP73833", "MCP73831/2": "MCP73831"}.get(n, n) for n, *_ in parts.LIBRARY]
        names = ("VDD", "VDDA", "VBAT", "VREF", "VREF+", "VCC", "VCCIO", "VREGIN", "VS", "V+", "VIN+", "VBUS", "VOUT", "")
        def loads(*pins):
            f = facts(IN, *(part(f"U{k}", c, *(f"{n} +3V3 {name}".strip() for n, name in enumerate(pins, 1)), "8 GND GND", "9 A PA0", y=10 + k / 10) for k, c in enumerate(chips)))
            return {k: (l["amps"], l["grade"]) for k, l in f.rails["+3V3"]["loads"].items()}
        for a in names:
            one = loads(a)
            for b in names:
                both = loads(a, b)
                for ref, (amps, grade) in one.items():
                    if grade in (KNOWN, TYPICAL) and ref in both:
                        self.assertGreaterEqual(both[ref][0], amps, (chips[int(ref[1:])], a, b))

    def two_supplies(self, chip="ESP32-S3-WROOM-1"):
        return facts(IN, two("R1", "0R", "+3V3", "VDDA", y=12), part("U1", chip, "1 +3V3 VDD", "2 VDDA VDDA", "3 GND VSS"))

    def test_a_whole_chip_figure_is_counted_on_each_of_its_supplies(self):
        f = self.two_supplies()                                                                      # a peak figure, so KNOWN on one supply
        for net in ("+3V3", "VDDA"):
            self.assertEqual(load_of(f, net, "U1"), (355, TYPICAL), net)
            self.assertIn("counted on each of its supplies", f.rails[net]["loads"]["U1"]["why"])
        f = facts(IN, part("U1", "ESP32-S3-WROOM-1", "1 +3V3 VDD", "3 GND VSS"))
        self.assertEqual(load_of(f, "+3V3", "U1"), (355, KNOWN))

    def ferrite(self, chip, **k):
        """A chip on +3V3 and, behind a bead, on VDDA, with copper that joins it all, as analyse solves it."""
        track = lambda net, *pts: "".join(seg(*a, *b, 0.5, net=net, uuid=f"{net}{i}") for i, (a, b) in enumerate(zip(pts, pts[1:])))
        f = facts(IN, two("FB1", "600R", "+3V3", "VDDA", y=12), part("U1", chip, "1 +3V3 VDD", "2 VDDA VDDA", "3 GND VSS", "4 A PA0", y=20), two("C1", "100nF", "+3V3", "GND", y=8), two("C2", "1uF", "VDDA", "GND", y=16),
                  track("+3V3", (10, 2), (10, 12), (10, 20)), track("VDDA", (11, 12), (11, 14), (9, 14)), track("GND", (11, 2), (14, 2), (14, 20), (12, 20)), **k)
        return f, {c.name: c for c in analyse.power(f, workers=1)[0]}

    def regulated(self, chip, **k):
        """A chip on a 300 mA regulator, with VDD on its output and VDDA behind a bead."""
        return facts(two("J1", "in", "+5V", "GND", y=2), part("U2", "TPS7A2033PDBVR", "1 +5V IN", "2 GND GND", "3 +5V EN", "5 +3V3 OUT", y=8), two("C1", "1uF", "+5V", "GND", y=6), two("C2", "1uF", "+3V3", "GND", y=7),
                     two("FB1", "BLM18HE152SN1D", "+3V3", "VDDA", y=12), two("C3", "1uF", "VDDA", "GND", y=13), part("U1", chip, "1 +3V3 VDD", "2 VDDA VDDA", "3 GND GND"), **k)

    def test_where_all_supplies_of_a_chip_meet_its_figure_is_exact(self):
        for chip, k, ma in (("ESP32-S3-WROOM-1", {}, 355), ("XYZ1234AB", {"labels": {"U1": {"ma": 800}}}, 800)):
            f = self.regulated(chip, **k)
            self.assertEqual([load_of(f, "+3V3", r) for r in ("U1", "FB1")], [(ma, TYPICAL)] * 2, chip)       # the copper of one supply: an upper limit
            self.assertEqual([round(1000 * f.rails[n]["least"], 4) for n in ("+5V", "+3V3", "VDDA")], [ma, ma, 0], chip)
            self.assertEqual([(c.verdict, c.value) for c in parts.circuit(f) if c.name == "U2: load on its output"], [("FAIL", ma)], chip)
            with tempfile.TemporaryDirectory() as d:
                p = Path(d, "b.kicad_pcb")
                p.write_text(f.b.text, encoding="utf-8")
                r = analyse.run(read_board(p), labels={**k.get("labels", {}), "FB1": {"mpn": "BLM18HE152SN1D"}})
            self.assertEqual([(c.verdict, c.value) for c in r["checks"] if c.name == "U2: load on its output"], [("FAIL", ma)], chip)

    LDO = staticmethod(lambda ref, a, b, y: part(ref, "TPS7A2033PDBVR", f"1 {a} IN", "2 GND GND", f"3 {a} EN", f"5 {b} OUT", y=y) + two(f"C{ref[1:]}1", "1uF", a, "GND", y=y + 1) + two(f"C{ref[1:]}2", "1uF", b, "GND", y=y + 2))
    ESP = staticmethod(lambda *nets, ref="U1", y=20: part(ref, "ESP32-S3-WROOM-1", *(f"{k} {n} {name}" for k, (n, name) in enumerate(zip(nets, ("VDD", "VDDA", "VDDIO")), 1)), "9 GND GND", y=y))
    FIVE, OTHER = two("J1", "in", "+5V", "GND", y=2), two("J3", "in", "+1V8", "GND", y=4)

    def judged(self, *body, ref="U2", **k):
        """(verdict, value, note) of the load on a 300 mA regulator that makes +3V3, and the least and the most of that supply in mA."""
        f = facts(self.FIVE, self.LDO("U2", "+5V", "+3V3", 6), *body, **k)
        for n, r in f.rails.items():
            self.assertLessEqual(r["least"], r["amps"], n)
        c = next(c for c in parts.circuit(f) if c.name == f"{ref}: load on its output")
        r = f.rails[f.regs[ref]["out"]]
        return c.verdict, round(c.value, 4), c.note, round(1000 * r["least"], 4), round(1000 * r["amps"], 4)

    def test_a_chip_on_both_sides_of_a_second_regulator_fails_the_first(self):
        got = self.judged(self.LDO("U3", "+3V3", "+1V8", 10), self.ESP("+3V3", "+1V8"))
        self.assertEqual((got[0], got[1], *got[3:]), ("FAIL", 355, 355, 710))
        self.assertIn("at least 355 mA, at most 710 mA", got[2])

    def test_what_is_sure_fails_whatever_else_is_there(self):
        got = self.judged(self.OTHER, two("J8", "SM04B-SRSS-TB", "+3V3", "GND", y=16), part("U1", "TCAN3414DR", "1 +3V3 VCC", "2 +1V8 VCC", "3 GND GND"), labels={"J8": {"ma": 400}})
        self.assertEqual((got[0], got[1]), ("FAIL", 400))
        self.assertIn("at least 400 mA, at most 460 mA", got[2])
        got = self.judged(two("J8", "SM04B-SRSS-TB", "+3V3", "GND", y=16), part("U1", "XYZ1234AB", "1 +3V3 VDD", "2 GND GND", "3 A IO0"), labels={"J8": {"ma": 400}})      # but an unknown chip may be a source
        self.assertEqual(got[0], "INCONCLUSIVE")
        self.assertIn("at least 0 mA, about 405 mA with estimates for U1.", got[2])

    def test_between_the_least_and_the_most_it_is_open(self):
        self.assertEqual(self.judged(self.OTHER, self.ESP("+3V3", "+1V8"))[::3], ("INCONCLUSIVE", 0))
        self.assertEqual(self.judged(self.OTHER, two("FB1", "600R", "+3V3", "VDDA", y=12), self.ESP("+3V3", "VDDA", "+1V8"))[::3], ("INCONCLUSIVE", 0))
        self.assertEqual(self.judged(self.OTHER, part("U1", "XYZ1234AB", "1 +3V3 VDD", "2 +1V8 USB_VDD", "3 GND GND"), labels={"U1": {"ma": 400}})[::3], ("INCONCLUSIVE", 0))
        got = self.judged(self.OTHER, two("J8", "SM04B-SRSS-TB", "+3V3", "GND", y=16), part("U1", "TCAN3414DR", "1 +3V3 VCC", "2 +1V8 VCC", "3 GND GND"), labels={"J8": {"ma": 250}})
        self.assertEqual((got[0], *got[3:]), ("INCONCLUSIVE", 250, 310))

    def test_the_most_within_the_limit_passes(self):
        got = self.judged(self.OTHER, two("J8", "SM04B-SRSS-TB", "+3V3", "GND", y=16), part("U1", "TCAN3414DR", "1 +3V3 VCC", "2 +1V8 VCC", "3 GND GND"), labels={"J8": {"ma": 200}})
        self.assertEqual((got[0], *got[3:]), ("PASS", 200, 260))
        got = self.judged(part("U1", "TCAN3414DR", "1 +3V3 VCC", "2 GND GND", "3 A TXD"))
        self.assertEqual((got[0], got[3]), ("PASS", 60))
        self.assertNotIn("at least", got[2])

    def test_a_connector_on_two_supplies_is_counted_once(self):
        """Nobody knows on which of its supplies the typed current leaves, so it is sure only where both come from."""
        ports = part("J8", "conn", "1 +3V3", "2 +1V8", "3 GND", y=16)
        self.assertEqual(self.judged(self.LDO("U3", "+3V3", "+1V8", 10), ports, labels={"J8": {"ma": 200}})[3], 200)
        self.assertEqual(self.judged(self.LDO("U3", "+5V", "+1V8", 10), ports, labels={"J8": {"ma": 400}})[::3], ("INCONCLUSIVE", 0))

    def test_a_second_way_into_a_supply_makes_nothing_sure(self):
        load = two("J8", "SM04B-SRSS-TB", "+3V3", "GND", y=16)
        k = {"labels": {"J8": {"ma": 400}}}
        self.assertEqual(self.judged(load, **k)[0], "FAIL")
        for name, extra in {"regulator": self.LDO("U3", "+5V", "+3V3", 10), "supply through 0R": self.OTHER.replace("+1V8", "+3V3_IN") + two("R5", "0R", "+3V3_IN", "+3V3", y=17)}.items():
            self.assertEqual(self.judged(load, extra, **k)[::3], ("INCONCLUSIVE", 0), name)
        self.assertEqual(self.judged(load, two("D1", "SS34", "+5V", "+3V3", y=17), **k)[0], "FAIL")     # a diode back to the input is none

    def test_what_counts_as_another_way_into_a_supply(self):
        chip = lambda *pins, value="XYZ1234AB", ref="U1", y=20: part(ref, value, *pins, "9 GND GND", y=y)
        jack = lambda net, y=30: two("J5", "conn", net, "GND", y=y)
        esp, typed, vdd = self.ESP("+3V3"), {"U1": {"ma": 800}}, "1 +3V3 VDD"
        cap = two("C5", "2u2", "CORE", "GND", y=32)
        rows = {                                               # name: (parts, typed currents, whether the known load is sure to come through U2)
            "nothing else": (esp, {}, True),
            "second regulator": (esp + self.LDO("U3", "+5V", "+3V3", 10), {}, False),
            "second output of another regulator": (esp + part("U7", "TLV7103318", "1 +5V IN", "2 GND GND", "3 +1V8 OUT1", "4 +3V3 OUT2", "5 +5V EN", y=34) + two("C71", "1uF", "+1V8", "GND", y=36), {}, False),
            "another regulator that is fed from it": (esp + self.LDO("U3", "+3V3", "+1V8", 10), {}, True),
            "module with an output": (esp + chip("1 +5V VIN", "2 +3V3 VOUT2", value="XYZ-DCDC", ref="U7", y=34), {}, False),
            "battery behind a diode": (esp + two("BT1", "CR2032", "CELL", "GND", y=30) + two("D9", "SS34", "+3V3", "CELL", y=33), {}, False),
            "connector": (esp + jack("+3V3"), {}, True),
            "connector named as an input": (esp + jack("+3V3").replace("conn", "PWR_IN"), {}, False),
            "battery": (esp + jack("+3V3").replace("J5", "BT5"), {}, False),
            "connector behind a bead": (esp + two("FB1", "600R", "+3V3", "VDDX", y=33) + jack("VDDX"), {}, False),
            "connector typed as a load": (esp + jack("+3V3"), {"J5": {"ma": 10}}, True),
            "connector behind 0R": (esp + jack("+3V3_EXT") + two("R5", "0R", "+3V3_EXT", "+3V3", y=33), {}, False),
            "connector behind a fuse and a diode": (esp + jack("N1") + two("F5", "1A", "N1", "N2", y=33) + two("D9", "SS34", "+3V3", "N2", y=35), {}, False),
            "the same diode turned round": (esp + jack("N1") + two("F5", "1A", "N1", "N2", y=33) + two("D9", "SS34", "N2", "+3V3", y=35), {}, True),
            "lower supply behind a diode": (esp + self.OTHER + two("D9", "BAT54", "+3V3", "+1V8", y=33), {}, True),
            "slightly lower supply behind a diode": (esp + self.OTHER.replace("+1V8", "+3V0") + two("D9", "BAT54", "+3V3", "+3V0", y=33), {}, False),
            "equal supply behind a diode": (esp + jack("+3V3_AUX") + two("D9", "BAT54", "+3V3", "+3V3_AUX", y=33), {}, False),
            "unknown part, supply pin": (esp + chip("1 +3V3 VCC", ref="U7", y=34), {}, False),
            "unknown module with VSYS": (esp + chip("1 +5V VIN", "2 +3V3 VSYS", ref="U7", y=34), {}, False),
            "unknown part, its current typed in": (esp + chip("1 +3V3 VCC", ref="U7", y=34), {"U7": {"ma": 5}}, True),
            "supply through 1 ohm": (esp + jack("N1") + two("R5", "1R", "N1", "+3V3", y=33), {}, False),
            "supply through a relay": (esp + jack("N1") + two("K1", "relay", "N1", "+3V3", y=33), {}, False),
            "open jumper to the input": (esp + two("JP1", "Jumper_Open", "+5V", "+3V3", y=33), {}, False),
            "pull-up": (esp + jack("N1") + two("R5", "10k", "N1", "+3V3", y=33), {}, True),
            "test point": (esp + part("TP1", "TestPoint", "1 +3V3", y=33), {}, True),
            "unknown part, unnamed pin": (esp + chip("1 +3V3", ref="U7", y=34), {}, False),
            "unknown part, enable pin": (esp + chip("1 +3V3 EN", ref="U7", y=34), {}, True),
            "own core net": (chip(vdd, "2 CORE VCAP_1", "3 CORE VCAP_2", value="STM32F405RGT6") + cap, typed, True),
            "own core net that looks like a supply": (chip(vdd, "2 +1V2 VDDCR") + cap.replace("CORE", "+1V2"), typed, True),
            "own core net with a test point": (chip(vdd, "2 +1V2 VDDCR") + cap.replace("CORE", "+1V2") + part("TP1", "TestPoint", "1 +1V2", y=33), typed, True),
            "second supply on a pin called BAT": (chip(vdd, "2 +1V8 BAT") + self.OTHER, typed, False),
            "second supply on a pin called VBAT": (chip(vdd, "2 +1V8 VBAT") + self.OTHER, typed, False),
            "core net with a connector": (chip(vdd, "2 +1V2 VDDCR") + cap.replace("CORE", "+1V2") + jack("+1V2"), typed, False),
            **{f"{pin} pin on +5V": (chip(vdd, f"2 +5V {pin}"), typed, sure) for pin, sure in {"VBUS_DET": True, "SENSE": True, "FB": True, "EN": True, "PG": True, "VDD_INT": False, "VDD_SW": False, "VDD_PWM": False, "VSYS": False, "VBUS": False}.items()}}
        for name, (body, labels, sure) in rows.items():
            with self.subTest(name):
                got = self.judged(body, labels=labels)
                self.assertEqual((got[0], got[3] > 300), ("FAIL", True) if sure else ("INCONCLUSIVE", False))
                self.assertEqual("unless J5 feeds this net" in got[2], name == "connector")

    def test_what_a_resistor_brings_in_counts_only_if_it_decides(self):
        r = lambda ohm, net="+5V": self.ESP("+3V3") + two("R5", ohm, net, "+3V3", y=33)
        got = self.judged(r("10R"))                             # (5 - 3.3) V / 10 ohm = 170 mA, and 355 - 170 is within 300 mA
        self.assertEqual(got[0], "INCONCLUSIVE")
        self.assertIn("at least 185 mA, at most 355 mA", got[2])
        for body in (r("10k"), r("33R"), r("10R", "+1V8") + self.OTHER):      # 0.2 mA, 52 mA and nothing
            self.assertEqual(self.judged(body)[:2], ("FAIL", 355))
        self.assertEqual(self.judged(r("10R", "N1"))[0], "INCONCLUSIVE")       # an unknown voltage may be the highest on the board

    def test_only_a_regulator_that_is_fed_can_fail(self):
        load = self.ESP("+3V3") + part("J8", "conn", "1 +3V3", "2 GND", y=30)
        jumper = lambda value: self.LDO("U2", "VLDO", "+3V3", 6) + two("JP1", value, "+5V", "VLDO", y=12)
        for name, body, want in (("fed", self.FIVE + self.LDO("U2", "+5V", "+3V3", 6), "FAIL"), ("closed jumper", self.FIVE + jumper("Jumper_Bridged"), "FAIL"), ("open jumper", self.FIVE + jumper("Jumper_Open"), "INCONCLUSIVE"),
                                 ("nothing on its input", self.LDO("U2", "NC5", "+3V3", 6), "INCONCLUSIVE"), ("fed from its own output", self.LDO("U2", "+5V", "+3V3", 6) + self.LDO("U3", "+3V3", "+5V", 12), "INCONCLUSIVE")):
            with self.subTest(name):
                self.assertEqual([c.verdict for c in parts.circuit(facts(body, load)) if c.name == "U2: load on its output"], [want])

    def test_through_a_converter_only_what_known_voltages_give_is_sure(self):
        f = facts(buck(), labels={"J2": {"ma": 1200}})
        self.assertAlmostEqual(1000 * f.rails["12V"]["least"], 1200 * f.rails["+5V"]["volts"] / 12, 3)                       # without its loss, which is an estimate
        self.assertLess(f.rails["12V"]["least"], f.rails["12V"]["amps"])
        f = facts(buck().replace("12V", "VIN"), labels={"J2": {"ma": 1200}})
        self.assertEqual(f.rails["VIN"]["least"], 0)

    def test_a_loop_of_supplies_ends(self):
        f = facts(self.LDO("U2", "+5V", "+3V3", 6), self.LDO("U3", "+3V3", "+5V", 10), two("J8", "SM04B-SRSS-TB", "+3V3", "GND", y=16), labels={"J8": {"ma": 400}})
        self.assertTrue(f.rails)
        for n, r in f.rails.items():
            self.assertTrue(0 <= r["least"] <= r["amps"], n)

    def test_the_analysis_counts_a_chip_behind_a_ferrite_once(self):
        for chip, k, need, behind in (("STM32H743ZIT6", {}, 0.62, 0.1), ("STM32F405RGT6", {}, 0.24, 0.24), ("XYZ1234AB", {"labels": {"U1": {"ma": 100}}}, 0.1, 0.1)):
            with self.subTest(chip=chip):
                f, got = self.ferrite(chip, **k)
                self.assertEqual([round(f.rails["+3V3"][x], 6) for x in ("amps", "solved")], [need, need])
                self.assertIn(f"draw up to {need:.3g} A", got["+3V3: current it can carry"].note)
                self.assertEqual(load_of(f, "VDDA", "U1")[0], 1000 * behind)
        self.assertEqual([round(p["watts"], 4) for p in f.setup()["part"] if p["ref"] == "U1"], [0.33])      # and it heats once
        f = facts(IN, two("R1", "0R", "+3V3", "A", y=12), two("R2", "0R", "+3V3", "B", y=13), part("U1", "TXU0304DTRR", "1 A VCCA", "2 B VCCB", "3 GND GND", "4 X A1", "5 Y B1"))
        self.assertEqual(round(1000 * f.rails["+3V3"]["amps"], 4), 136)                              # but pins with figures of their own, and none for the whole, add up

    def split(self, chip, *a, **k):
        """A chip with a supply pin on each of two supplies that have nothing to do with each other."""
        return facts(IN, two("J2", "in", "+1V8", "GND", y=4), part("U1", chip, "1 +3V3 VDD", "2 +1V8 VDDIO", "3 GND GND", *a), **k)

    def test_a_typed_current_is_counted_on_each_supply(self):
        f = self.split("XYZ1234AB", labels={"U1": {"ma": 100}})
        for net in ("+3V3", "+1V8"):
            self.assertEqual(load_of(f, net, "U1"), (100, TYPICAL), net)
            self.assertEqual(f.rails[net]["loads"]["U1"]["why"], "typed in, counted on each of its supplies")
        f = facts(IN, part("U1", "XYZ1234AB", "1 +3V3 VDD", "2 +3V3 VDD", "3 GND GND"), labels={"U1": {"ma": 100}})
        self.assertEqual((load_of(f, "+3V3", "U1"), f.rails["+3V3"]["loads"]["U1"]["why"]), ((100, KNOWN), "typed in"))

    def test_an_estimate_is_counted_on_each_supply_and_keeps_its_grade(self):
        for chip, grade in (("STM32L476RGT6", ASSUMED), ("XYZ1234AB", UNKNOWN)):
            whole = load_of(facts(IN, part("U1", chip, "1 +3V3 VDD", "3 GND GND", "4 A PA0")), "+3V3", "U1")
            f = self.split(chip)
            self.assertEqual([load_of(f, n, "U1") for n in ("+3V3", "+1V8")], [whole, whole], chip)
            self.assertEqual(whole[1], grade, chip)
            self.assertIn("counted on each of its supplies", f.rails["+1V8"]["loads"]["U1"]["why"])

    def test_pins_whose_names_say_nothing_are_all_counted_whole(self):
        f = facts(IN, two("J2", "in", "+1V8", "GND", y=4), part("U1", "XYZ1234AB", "1 +3V3 1", "2 +1V8 2", "3 GND 3"), labels={"U1": {"ma": 100}})
        self.assertEqual([load_of(f, n, "U1")[0] for n in ("+3V3", "+1V8")], [100, 100])

    def test_a_load_that_would_pass_on_a_share_does_not_pass(self):
        """400 mA typed: a half would be within the 300 mA of the regulator, the whole is not."""
        f = facts(two("J1", "in", "+5V", "GND", y=2), two("J2", "in", "+1V8", "GND", y=4), part("U2", "TPS7A2033PDBVR", "1 +5V IN", "2 GND GND", "3 +5V EN", "5 +3V3 OUT", y=8),
                  two("C1", "1uF", "+5V", "GND", y=6), two("C2", "1uF", "+3V3", "GND", y=7), part("U1", "XYZ1234AB", "1 +3V3 VDD", "2 +1V8 VDDIO", "3 GND GND"), labels={"U1": {"ma": 400}})
        self.assertEqual({c.name: c.verdict for c in parts.circuit(f)}["U2: load on its output"], "INCONCLUSIVE")

    def test_kicads_names_for_the_amplifier_inputs(self):
        for chip, ma, pins in (("INA228AIDGS", 0.107, ("Vin+", "Vin-")), ("INA187A3IDBV", 0.028, ("Vin+", "+", "-"))):
            for pin in pins:
                self.assertEqual(parts.draws(parts.library(chip)[1], [pin])[0], ma, (chip, pin))
        self.assertEqual(parts.draws(parts.library("INA187A3IDBV")[1], ["V+"])[0], 1.2)


class Limits(unittest.TestCase):
    def switch(self, ohm, usb="USB4105-GF-A"):
        return facts(two("J1", "in", "+5V", "GND", y=2), part("U1", "AP22615BWU-7", "1 VBUS OUT power_out", "2 GND GND", "5 SET ISET", "6 +5V IN power_in"),
                     *([two("R1", ohm, "SET", "GND", y=14)] if ohm else []), part("J2", usb, "1 VBUS VBUS", "2 GND GND", lib="conn:USB_C", y=20))

    def test_a_port_draws_at_most_what_its_switch_lets_through(self):
        f = self.switch("12k1")
        self.assertEqual(load_of(f, "VBUS", "J2"), (round(6800 / 12.1 + 250, 4), TYPICAL))        # 6800 V / R is typical, not the most
        self.assertGreaterEqual(load_of(self.switch("1k94"), "VBUS", "J2")[0], 4200)                # the maximum in its datasheet
        self.assertIn("U1", f.rails["VBUS"]["loads"]["J2"]["why"])

    def test_without_its_resistor_the_limit_is_not_known(self):
        self.assertEqual(load_of(self.switch(None), "VBUS", "J2"), (500, ASSUMED))

    def test_a_resistor_outside_the_range_is_shown(self):
        got = lambda ohm: {c.name: c.verdict for c in parts.circuit(self.switch(ohm))}.get("U1: current limit")
        self.assertEqual((got("12k1"), got("4k7")), ("INCONCLUSIVE", "PASS"))

    MOST = round(6800 / 12.1 + 250, 4)

    def behind(self, *more, ohm="12k1"):
        """The current of a USB port right behind a switch, with more parts on its supply."""
        self.f = facts(two("J1", "in", "+5V", "GND", y=2), part("U1", "AP22615BWU-7", "1 VBUS OUT power_out", "2 GND GND", "5 SET ISET", "6 +5V IN power_in"), two("R9", ohm, "SET", "GND", y=14),
                       two("C9", "10uF", "VBUS", "GND", y=15), two("J2", "USB4105-GF-A", "VBUS", "GND", lib="conn:USB_C", y=20), *more)
        return load_of(self.f, "VBUS", "J2")

    def test_a_part_that_may_feed_the_port_makes_the_limit_an_estimate(self):
        """The switch's limit does not hold then. The current never falls below it, and nothing passes on it."""
        pin = lambda ref, name, *more: part(ref, "XYZ1234AB", f"1 VBUS {name}", "2 GND GND", *more, y=17)
        jack = lambda *link: two("J5", "barrel", "N1", "GND", y=16) + "".join(link)
        cases = {"switch": part("U3", "AP22615BWU-7", "1 VBUS OUT power_out", "2 GND GND", "5 SET2 ISET", "6 +5V IN power_in", y=17) + two("R8", "12k1", "SET2", "GND", y=18), "regulator": part("U3", "TPS7A2033PDBVR", "1 +5V IN", "2 GND GND", "3 +5V EN", "5 VBUS OUT", y=17),
                 "diode": two("D1", "SS34", "VBUS", "+5V", y=17), "0R": two("R5", "0R", "+5V", "VBUS", y=17), "9R1": two("R5", "9R1", "+5V", "VBUS", y=17), "no value": two("R5", "DNP?", "VBUS", "A", y=17), "bead": two("FB1", "600R", "+5V", "VBUS", y=17),
                 "jack": two("J5", "barrel", "VBUS", "GND", y=17), "USB port": two("J3", "USB4105-GF-A", "VBUS", "GND", lib="conn:USB_C", y=22), "header": two("PWR1", "conn", "VBUS", "GND", y=17),
                 "jack and diode": jack(two("D1", "SS34", "VBUS", "N1", y=17)), "jack and fuse": jack(two("F1", "2A", "N1", "N2", y=18), two("D1", "SS34", "VBUS", "N2", y=17)), "jumper": jack(two("JP1", "Jumper", "N1", "VBUS", y=17)),
                 "transistor": jack(part("Q1", "AO3401", "1 G1 G", "2 VBUS S", "3 N1 D", y=17), two("R7", "10k", "G1", "GND", y=21)), "resistor to an unknown supply": jack(two("R5", "1k", "VBUS", "VIN", y=17)).replace("N1", "VIN"),
                 "VOUT": pin("U3", "VOUT", "3 +5V A"), "5V": pin("U3", "5V", "3 A IO0"), "VCC": pin("U3", "VCC", "3 A IO0"), "PMID": pin("U3", "PMID", "3 N1 BAT"), "+Vo": pin("PS1", "+Vo", "3 N1 +Vin"), "test point with two pads": two("TP1", "x", "VBUS", "A", y=17)}
        for name, extra in cases.items():
            self.assertEqual(self.behind(extra), (self.MOST, ASSUMED), name)
        self.assertEqual(self.behind(cases["jack"], ohm="33k"), (500, ASSUMED))                       # never below what a port may take anyway

    def test_a_part_that_adds_nothing_leaves_the_switchs_limit(self):
        for name, extra in {"nothing": "", "capacitor": two("C7", "100nF", "VBUS", "GND", y=17), "clamp": two("D1", "SMF5.0A", "VBUS", "GND", y=17), "bleeder": two("R5", "10k", "VBUS", "GND", y=17), "test point": part("TP1", "TestPoint", "1 VBUS", y=17),
                            "sensing pin": part("U3", "FUSB303BTMX", "1 VBUS VBUS_DET", "2 GND GND", "3 +5V VDD", y=17)}.items():
            self.assertEqual(self.behind(extra), (self.MOST, TYPICAL), name)
            self.assertNotIn("plus", self.f.rails["VBUS"]["loads"]["J2"]["why"], name)

    def test_resistors_add_what_the_highest_supply_drives_through_them(self):
        """The STM32H753 board: an LED, a divider, a test point and a USB-C controller beside the port."""
        got = self.behind(two("R81", "1k", "VBUS", "LED", y=17), two("D9", "LED", "GND", "LED", y=18), two("R102", "33k", "VBUS", "SENSE", y=19), two("R103", "51k", "SENSE", "GND", y=21), part("TP10", "TestPoint", "1 VBUS", y=22),
                          part("U12", "FUSB303BTMX", "1 VBUS VBUS_DET", "2 GND GND", "3 +5V VDD", y=23), two("D10", "PESD5Z5.0F", "VBUS", "GND", y=24))
        self.assertEqual(got, (round(6800 / 12.1 + 250 + 5 + 5 / 33, 4), TYPICAL))
        why = self.f.rails["VBUS"]["loads"]["J2"]["why"]
        self.assertTrue("U1" in why and "R102, R81" in why, why)
        self.assertEqual(self.behind(two("R5", "1k", "VBUS", "LED", y=17), two("J6", "in", "+12V", "GND", y=18), two("C6", "1uF", "+12V", "GND", y=19)), (round(self.MOST + 12, 4), TYPICAL))

    def test_a_typed_port_current_above_the_limit_still_fails_its_regulator(self):
        """1 A typed at a port behind a switch behind a 300 mA regulator, through the whole analysis."""
        f = facts(two("J1", "in", "+5V", "GND", y=2), part("U2", "TPS7A2033PDBVR", "1 +5V IN", "2 GND GND", "3 +5V EN", "5 +3V3 OUT", y=8), two("C1", "1uF", "+5V", "GND", y=6), two("C2", "1uF", "+3V3", "GND", y=7),
                  part("U1", "AP22615BWU-7", "1 VBUS OUT power_out", "2 GND GND", "5 SET ISET", "6 +3V3 IN power_in"), two("R9", "12k1", "SET", "GND", y=14), two("C9", "10uF", "VBUS", "GND", y=15), two("J2", "USB4105-GF-A", "VBUS", "GND", lib="conn:USB_C", y=20))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "b.kicad_pcb")
            p.write_text(f.b.text, encoding="utf-8")
            r = analyse.run(read_board(p), labels={"J2": {"ma": 1000}})
        self.assertFalse(r["blocked"])
        self.assertEqual([(c.verdict, c.value) for c in r["checks"] if c.name == "U2: load on its output"], [("FAIL", 1000)])

    def test_a_usb_input_stays_an_input_beside_a_switched_supply(self):
        """USB_VBUS comes in through a fuse; a switch feeds the same supply two links away. The port is no load."""
        f = facts(two("J4", "aux", "AUX", "GND", y=3), two("J2", "USB4105-GF-A", "USB_VBUS", "GND", lib="conn:USB_C", y=4), part("U1", "AP22615BWU-7", "1 SW5 OUT power_out", "2 GND GND", "5 SET ISET", "6 AUX IN power_in"),
                  two("R9", "6k8", "SET", "GND", y=14), two("C9", "10uF", "SW5", "GND", y=15), two("R5", "0R", "SW5", "MID", y=16), two("R6", "0R", "MID", "SYS", y=21), two("C6", "10uF", "MID", "GND", y=22),
                  two("F1", "2A", "USB_VBUS", "SYS", y=17), two("C8", "10uF", "USB_VBUS", "GND", y=18), two("C7", "10uF", "SYS", "GND", y=19), part("U5", "ESP32-S3-WROOM-1", "1 SYS VDD", "3 GND VSS", y=24))
        self.assertEqual((f.rails["USB_VBUS"]["source"], f.rails["USB_VBUS"]["loads"].get("J2")), ("J2.1", None))

    def test_a_connector_carries_at_most_its_rating(self):
        f = facts(IN, two("J8", "SM04B-SRSS-TB(LF)(SN)", "+3V3", "GND", y=14))
        self.assertEqual(load_of(f, "+3V3", "J8"), (1000, TYPICAL))
        f = facts(IN, part("J8", "SM04B-SRSS-TB(LF)(SN)", "1 +3V3", "2 +3V3", "3 GND"))
        self.assertEqual(load_of(f, "+3V3", "J8"), (2000, TYPICAL))                                 # the rating is for one contact
        self.assertEqual(load_of(facts(IN, two("J8", "header", "+3V3", "GND", y=14)), "+3V3", "J8")[1], UNKNOWN)


class Efficiency(unittest.TestCase):
    def test_a_converter_with_a_curve_is_not_an_estimate(self):
        board = lambda chip: facts(buck(value=chip), labels={"J2": {"ma": 1000}})
        self.assertEqual(board("TPS54821RHLR").rails["12V"]["loads"]["U1"]["grade"], ASSUMED)
        f = board("TPS62A06DRLR")
        got = f.rails["12V"]["loads"]["U1"]
        self.assertEqual((round(got["amps"], 4), got["grade"]), (round(f.rails["+5V"]["volts"] / 12 / 0.83, 4), TYPICAL))

    def test_the_curve_counts_only_where_it_was_read(self):
        """TI's curves show 1.8 V out at 83% or more, and 0.6 V out down to 67%. The A version is worse at a light load."""
        def grade(chip, out):
            f = facts(buck(value=chip).replace("+5V", out), labels={"J2": {"ma": 1000}})
            return f.rails[out]["volts"], f.rails["12V"]["loads"]["U1"]["grade"]
        self.assertEqual(grade("TPS62A06DRLR", "+1V2"), (1.2, ASSUMED))
        self.assertEqual(grade("TPS62A06DRLR", "+3V3")[1], TYPICAL)
        self.assertEqual(grade("TPS62A06ADRLR", "+3V3")[1], ASSUMED)

    def behind(self, *link):
        """The converter's output has no name of its own: a part sits between it and +3V3."""
        return facts(buck(value="TPS62A06DRLR").replace("+5V", "MID"), *link, two("C9", "22uF", "+3V3", "GND", y=24), two("J3", "out", "+3V3", "GND", y=26), labels={"J2": {"ma": 0}, "J3": {"ma": 1000}})

    def test_a_voltage_is_known_on_both_sides_of_a_measuring_resistor(self):
        f = self.behind(two("R9", "0.005", "MID", "+3V3", y=22))
        self.assertEqual((f.rails["MID"]["volts"], f.rails["MID"]["grade"]), (3.3, KNOWN))
        got = f.rails["12V"]["loads"]["U1"]
        self.assertEqual((round(got["amps"], 4), got["grade"]), (round(3.3 / 12 / 0.83, 4), TYPICAL))

    def test_a_diode_does_not_tell_the_voltage_before_it(self):
        f = self.behind(two("D9", "SS34", "+3V3", "MID", y=22))
        self.assertIsNone(f.rails["MID"]["volts"])


class Verdicts(unittest.TestCase):
    def test_a_capacitor_is_demanded_only_at_the_pins_that_ask_for_it(self):
        """ST asks for 100 nF at each VDD pin, and only recommends one at VBAT."""
        f = facts(IN, part("U1", "STM32H753XIH6TR", "1 +3V3 VDD", "4 VBAT VBAT", "6 GND VSS"), two("R2", "0R", "+3V3", "VBAT", y=13))
        got = {c.name: c.verdict for c in pdn.review(f)[0] if "no decoupling" in c.name}
        self.assertEqual(got, {"U1: no decoupling on +3V3": "FAIL", "U1: no decoupling on VBAT": "INCONCLUSIVE"})

    def test_a_pin_without_a_name_still_needs_its_capacitor(self):
        """Many board files hold no pin names. That must not hide a missing capacitor."""
        f = facts(IN, part("U1", "STM32H753XIH6TR", "1 +3V3 VDD", "2 GND VSS", "3 A PA0"))
        with unittest.mock.patch.object(f, "pins", lambda ref: {}):
            self.assertEqual([c.verdict for c in pdn.review(f)[0] if c.name == "U1: no decoupling on +3V3"], ["FAIL"])
        for pins in (("1 +3V3", "2 GND", "3 A"), ("1 +3V3 VDD33USB", "2 GND VSS", "3 A PA0"), ("1 +3V3 VDD", "2 GND VSS", "3 +3V3 VBAT")):
            got = [c.verdict for c in pdn.review(facts(IN, part("U1", "STM32H753XIH6TR", *pins)))[0] if c.name == "U1: no decoupling on +3V3"]
            self.assertEqual(got, ["FAIL"], pins)

    def test_a_warning_says_that_it_counts_the_highest_currents(self):
        said = lambda ma: next(c.note for c in analyse.power(facts(IN, part("U1", "STM32H753XIH6TR", "1 +3V3 VDD", "2 GND VSS", "3 A PA0"), seg(10, 2, 10, 10, 0.1, net="+3V3"), labels={"U1": {"ma": ma}} if ma else None))[0] if c.name == "+3V3 track heating")
        self.assertIn("highest current", said(None))
        self.assertNotIn("highest current", said(620))


if __name__ == "__main__":
    unittest.main()
