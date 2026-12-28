"""Gap 56: well-known parts outside their limits."""
import unittest

from circuit import D, J, R, chip, circuit, part
from gate_checks import _Wiring
from part_limits import check_part_limits


def rules(*parts, rails=None):
    ctx = circuit(*parts, **({"rails": rails} if rails else {}))
    return [(f["rule_id"], f["severity"]) for f in check_part_limits(ctx, _Wiring(ctx))]


def fet(value, g, d, s, lib="Transistor_FET:Q_NMOS"):
    return part("Q1", "transistor", {"1": ("G", g), "2": ("D", d), "3": ("S", s)}, value, lib)


class Shifter(unittest.TestCase):
    def shifter(self, a, b, value="TXB0108PW"):
        return rules(chip("U1", value, more={"V_{CCA}": f"{a}:power_in", "V_{CCB}": f"{b}:power_in"}, GND="GND"), J("J1", "+3V3", "+5V", "GND"))

    def test_sides(self):
        self.assertEqual(self.shifter("+5V", "+3V3"), [("PW-007", "error")])
        self.assertEqual(self.shifter("+3V3", "+5V"), [])
        self.assertEqual(self.shifter("+3V3", "+3V3"), [])
        self.assertEqual(self.shifter("+5V", "+3V3", "SN74LVC8T245"), [])                      # that one takes 5.5 V on both sides


class Gate(unittest.TestCase):
    CPU = chip("U1", "ATMEGA328P", PB0="PWM", PB1="A", PB2="B", PB3="C", VCC="+5V:power_in")

    def test_a_processor_and_a_ten_volt_mosfet(self):
        load = J("J1", "OUT", "+12V")
        self.assertEqual(rules(self.CPU, fet("IRF540N", "PWM", "OUT", "GND"), load), [("PW-008", "warning")])
        self.assertEqual(rules(self.CPU, R("R1", "100R", "PWM", "G"), fet("IRFZ44NPBF", "G", "OUT", "GND"), load), [("PW-008", "warning")])
        self.assertEqual(rules(self.CPU, fet("IRLZ44N", "PWM", "OUT", "GND"), load), [])
        self.assertEqual(rules(chip("U1", "IR2104", LO="PWM:output", VCC="+12V:power_in"), fet("IRF540N", "PWM", "OUT", "GND"), load), [])

    def test_one_lithium_cell(self):
        around = (chip("U1", "TP4056", BAT="VBAT:power_out", VCC="VBUS:power_in", GND="GND"), J("J1", "CELL", "GND"))
        self.assertIn(("PW-008", "warning"), rules(fet("AO4407A", "GND", "CELL", "VBAT", "x:Q_PMOS"), *around))

    def test_too_much_between_gate_and_source(self):
        rails = {"GND", "+24V", "+12V"}
        load = J("J1", "OUT", "+24V", "GND")
        pmos = fet("AO3401A", "G", "OUT", "+24V", "x:Q_PMOS")
        self.assertEqual(rules(pmos, R("R1", "10k", "G", "GND"), load, rails=rails), [("PW-009", "warning")])
        self.assertEqual(rules(pmos, R("R1", "22k", "G", "GND"), R("R2", "10k", "G", "+24V"), load, rails=rails), [])
        self.assertEqual(rules(pmos, R("R1", "10k", "G", "GND"), D("D1", "G", "+24V", "BZT52C12"), load, rails=rails), [])

    def test_a_gate_limit_from_the_datasheet(self):                                 # venusio: AO3401A at 12 V, gate pulled down by a second transistor
        rails, load = {"GND", "+12V", "V12_AUX"}, J("J1", "OUT", "+12V", "GND")
        high = lambda value, source="+12V": fet(value, "G", "OUT", source, "x:Q_PMOS")
        low = part("Q81", "transistor", {"1": ("G", "EN"), "2": ("S", "GND"), "3": ("D", "G")}, "2N7002")
        pull = R("R80", "100k", "+12V", "G")
        self.assertEqual(rules(high("AO3401A"), low, pull, load, rails=rails), [("PW-009", "warning")])
        self.assertEqual(rules(high("AO3407A"), low, pull, load, rails=rails), [])                         # takes 20 V
        self.assertEqual(rules(high("AO3401A"), low, pull, D("D1", "G", "+12V", "BZT52C10"), load, rails=rails), [])
        fused = (high("AO3401A", "IN"), part("F7", "fuse", {"1": ("~", "V12_AUX"), "2": ("~", "IN")}, "4A"), R("R80", "100k", "IN", "G"), J("J1", "OUT", "V12_AUX", "GND"))
        self.assertEqual(rules(*fused, low, rails=rails), [("PW-009", "warning")])
        button = part("SW1", "switch", {"1": ("1", "G"), "2": ("2", "GND")}, "SW_Push")                    # independent test, 2026-12-28
        self.assertEqual(rules(high("DMG2305UX"), button, pull, load, rails=rails), [("PW-009", "warning")])
        self.assertEqual(rules(high("IRLML6401"), chip("U2", "ULN2003A", I1="IN1:input", O1="G:open_collector", GND="GND"), pull, load, rails=rails), [("PW-009", "warning")])


class Charger(unittest.TestCase):
    def test_reverse_protection_in_front_of_a_charger(self):
        pmos = fet("AO3401A", "GND", "CELL", "VBAT", "x:Q_PMOS")
        charger = chip("U1", "MCP73831-2-OT", more={"V_{BAT}": "VBAT:power_out"}, VDD="VBUS:power_in", VSS="GND")
        self.assertEqual(rules(pmos, charger, J("J1", "CELL", "GND")), [("PW-010", "warning")])
        self.assertEqual(rules(pmos, chip("U1", "AP2112K-3.3", VIN="VBAT:power_in", GND="GND"), J("J1", "CELL", "GND")), [])


class Enable(unittest.TestCase):
    def test_a_regulator_with_a_low_enable_pin(self):
        ldo = lambda net, en=None: chip("U1", "TPS70950DBVR", IN=f"{net}:power_in", EN=f"{en or net}:input", OUT="+5V:power_out", GND="GND")     # noqa: E731
        self.assertEqual(rules(ldo("+12V"), J("J1", "+12V", "GND")), [("PW-011", "error")])
        self.assertEqual(rules(ldo("VPACK"), J("J1", "VPACK", "GND")), [("PW-011", "warning")])
        self.assertEqual(rules(ldo("+12V", "ENA"), J("J1", "+12V", "ENA")), [])
        self.assertEqual(rules(chip("U1", "AP2112K-3.3", VIN="+12V", EN="+12V", VOUT="+3V3"), J("J1", "+12V")), [])


if __name__ == "__main__":
    unittest.main()
