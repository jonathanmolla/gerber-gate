"""Currents that come from datasheets instead of placeholders: per supply pin, through a current-limited switch, and out of a rated connector."""
import unittest
import unittest.mock

from boards import seg
from test_supplies import buck, facts, part, two
from pcbverify import analyse, parts, pdn
from pcbverify.auto import ASSUMED, KNOWN, TYPICAL, UNKNOWN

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


class Limits(unittest.TestCase):
    def switch(self, ohm, usb="USB4105-GF-A"):
        return facts(two("J1", "in", "+5V", "GND", y=2), part("U1", "AP22615BWU-7", "1 VBUS OUT power_out", "2 GND GND", "5 SET ISET", "6 +5V IN power_in"),
                     *([two("R1", ohm, "SET", "GND", y=14)] if ohm else []), part("J2", usb, "1 VBUS VBUS", "2 GND GND", lib="conn:USB_C", y=20))

    def test_a_port_draws_at_most_what_its_switch_lets_through(self):
        f = self.switch("12k1")
        self.assertEqual(load_of(f, "VBUS", "J2"), (round(6800 / 12.1, 4), TYPICAL))
        self.assertIn("U1", f.rails["VBUS"]["loads"]["J2"]["why"])

    def test_without_its_resistor_the_limit_is_not_known(self):
        self.assertEqual(load_of(self.switch(None), "VBUS", "J2"), (500, ASSUMED))

    def test_a_resistor_outside_the_range_is_shown(self):
        got = lambda ohm: {c.name: c.verdict for c in parts.circuit(self.switch(ohm))}.get("U1: current limit")
        self.assertEqual((got("12k1"), got("4k7")), ("INCONCLUSIVE", "PASS"))

    def test_a_connector_carries_at_most_its_rating(self):
        f = facts(IN, two("J8", "SM04B-SRSS-TB(LF)(SN)", "+3V3", "GND", y=14))
        self.assertEqual(load_of(f, "+3V3", "J8"), (1000, TYPICAL))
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
