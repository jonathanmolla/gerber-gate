"""Gap 50: supply chips wired in a way that cannot work."""
import unittest

from circuit import C, J, L, R, chip, circuit
from gate_checks import _Wiring
from supply_wiring import check_supply_wiring


def rules(*parts):
    ctx = circuit(*parts)
    return [(f["rule_id"], f["severity"]) for f in check_supply_wiring(ctx, _Wiring(ctx))]


def buck(sw="SW", vin="+12V", **more):
    c = chip("U1", "TPS54331", VIN=f"{vin}:power_in", GND="GND:power_in", SW=f"{sw}:output", FB="FB:input", BOOT="BT")
    return {**c, "description": "3A step-down converter", **more}


AROUND = (C("C1", "10u", "+12V"), C("C2", "10u", "+5V"), R("R1", "10k", "+5V", "FB"), R("R2", "3k", "FB", "GND"), J("J1", "+12V", "GND"), C("C3", "100n", "BT", "SW"))


class Input(unittest.TestCase):
    def test_power_input_on_ground(self):
        self.assertEqual(rules(chip("U1", "MCP73871", IN="GND:power_in", OUT="+5V:power_out", VSS="GND:power_in"), J("J1", "+5V", "GND")), [("PW-003", "error")])
        self.assertEqual(rules(chip("U1", "MCP73871", IN="VBUS:power_in", OUT="+5V:power_out", VSS="GND:power_in"), J("J1", "+5V", "GND")), [])

    def test_the_input_of_an_amplifier_may_be_on_ground(self):
        self.assertEqual(rules(chip("U1", "PAM8302", IN="GND:input", OUT="SPK:output", VDD="+5V:power_in", GND="GND:power_in"), J("J1", "SPK", "+5V")), [])


class Coil(unittest.TestCase):
    def test_none_at_the_switching_pin(self):
        self.assertEqual(rules(buck(), *AROUND), [("PW-004", "error")])
        self.assertEqual(rules(buck(), *AROUND, L("L1", "SW", "+5V")), [])

    def test_behind_a_jumper(self):
        link = {**R("JP1", "", "SW", "SW2"), "type": "jumper"}
        self.assertEqual(rules(buck(), *AROUND, link, L("L1", "SW2", "+5V")), [])

    def test_a_load_switch_or_an_outside_transistor(self):
        fet = {**R("Q1", "", "SW", "+5V"), "type": "transistor"}
        self.assertEqual(rules(buck(), *AROUND, fet), [])

    def test_wrong_side(self):
        self.assertEqual(rules(buck(), *AROUND, L("L1", "SW", "+12V")), [("PW-005", "error")])
        up = {"description": "step-up converter"}
        self.assertEqual(rules(buck(**up), *AROUND, L("L1", "SW", "+5V")), [("PW-005", "error")])
        self.assertEqual(rules(buck(**up), *AROUND, L("L1", "SW", "+12V")), [])


class Enable(unittest.TestCase):
    def charger(self, ce, value="BQ24230RGT"):
        return rules(chip("U1", value, IN="VBUS:power_in", OUT="+5V:power_out", BAT="VBAT:power_out", VSS="GND:power_in", CE=f"{ce}:input"), J("J1", "VBUS", "GND", "VBAT"))

    def test_active_low_and_high(self):
        self.assertEqual(self.charger("VBUS"), [("PW-006", "error")])
        self.assertEqual(self.charger("GND"), [])
        self.assertEqual(self.charger("VBUS", "TP4056"), [])                        # its CE is active high


if __name__ == "__main__":
    unittest.main()
