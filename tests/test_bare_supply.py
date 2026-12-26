"""Gap 52: a supply without any capacitor (HP-008). NT-006: the parts that most checks skip are named."""
import unittest

from circuit import C, J, L, R, chip, circuit, part
from gate_checks import run_gate_checks


def said(rule, *parts, off=()):
    ctx = circuit(*parts)
    for ref in off:
        ctx.comp_lookup[ref]["on_board"] = False
    return [(f["severity"], f["summary"]) for f in run_gate_checks(ctx) if f["rule_id"] == rule]


def mcu(net="+3V3", **pins):
    return chip("U1", "STM32F405", VDD=f"{net}:power_in", GND="GND:power_in", PA0="A", PA1="B", **pins)


class BareSupply(unittest.TestCase):
    def test_no_capacitor(self):
        self.assertEqual(said("HP-008", mcu()), [("warning", "No capacitor anywhere on +3V3, which supplies U1 (VDD)")])
        self.assertEqual(said("HP-008", mcu(), C("C1", "100nF", "+3V3")), [])

    def test_a_home_made_symbol_that_calls_its_supply_an_input(self):
        self.assertEqual(len(said("HP-008", chip("U1", "TP4056", VCC="+5V:input", GND="GND:input", PROG="A:input"))), 1)

    def test_a_capacitor_behind_a_coil_bead_or_small_resistor(self):
        self.assertEqual(said("HP-008", mcu(), L("L1", "+3V3", "RAW"), C("C1", "100nF", "RAW")), [])
        self.assertEqual(said("HP-008", mcu(), R("R1", "2.2", "+3V3", "RAW"), C("C1", "100nF", "RAW")), [])
        self.assertEqual(len(said("HP-008", mcu(), R("R1", "10k", "+3V3", "RAW"), C("C1", "100nF", "RAW"))), 1)

    def test_the_switched_output_of_a_gate_driver_is_no_supply(self):
        def driver(**more):
            return chip("U1", "IR2104", VCC="+12V:power_in", HO="HO", COM="GND:power_in", VS="OUT", **more)
        self.assertEqual(said("HP-008", driver(VB="BT"), C("C1", "1u", "+12V"), C("C2", "100nF", "BT", "OUT"), J("J1", "OUT", "GND")), [])
        self.assertEqual(said("HP-008", driver(VB="BT"), C("C1", "1u", "+12V"), J("J1", "OUT", "GND")), [])

    def test_vs_is_a_supply_on_other_chips(self):
        u = chip("U1", "LM35", VS="+5V:power_in", VOUT="A", GND="GND:power_in")
        self.assertEqual(said("HP-008", u), [("warning", "No capacitor anywhere on +5V, which supplies U1 (VS)")])


class LeftOut(unittest.TestCase):
    def test_a_second_board_is_named(self):
        parts = (mcu(), C("C1", "100nF", "+3V3"), chip("U2", "LM393", VCC="+5V:power_in", GND="GND:power_in", OUT="X"), R("R2", "10k", "X", "+5V"))
        self.assertEqual(said("NT-006", *parts), [])
        self.assertEqual(said("NT-006", *parts, off=("U2", "R2")), [("info", '2 parts marked "Exclude from board", so most checks skip them: U2, R2')])

    def test_screws_and_plugs_are_not_worth_a_line(self):
        parts = (mcu(), C("C1", "100nF", "+3V3"), J("J1", "A", "B"), part("H1", "mounting_hole", {"1": ("1", "GND")}))
        self.assertEqual(said("NT-006", *parts, off=("J1", "H1")), [])


if __name__ == "__main__":
    unittest.main()
