"""A supply named 5V that the feedback resistors set to 3.3 V, and the like."""
import unittest

from circuit import C, L, R, chip, circuit
from gate_checks import run_gate_checks
from schematic.pipeline import detect_topologies


def found(*parts):
    ctx = circuit(*parts)
    return [(f["severity"], f["summary"]) for f in run_gate_checks(ctx, detect_topologies(ctx)["power_regulators"]) if f["rule_id"] == "RV-001"]


def buck(part, top, bottom, rail="+5V", fb="FB", more=()):
    return (chip("U1", part, **{"VIN": "+12V:power_in", "SW": "SW:output", fb: "FB:input", "GND": "GND:power_in"}), L("L1", "SW", rail),
            R("R1", top, rail, "FB"), R("R2", bottom, "FB", "GND"), C("C1", "22uF", rail), *more)


class OutputVoltage(unittest.TestCase):
    def one(self, severity, words, *parts):
        got = found(*parts)
        self.assertEqual(len(got), 1, got)
        self.assertEqual(got[0][0], severity)
        self.assertIn(words, got[0][1])

    def test_known_reference(self):
        self.assertEqual(found(*buck("TPS54821RHLR", "10k", "1.37k", fb="VSENSE")), [])
        self.one("error", "+5V is set to about 3.33 V", *buck("TPS54821RHLR", "10k", "2.2k", fb="VSENSE"))
        self.one("error", "about 4.98 V, not 3.3 V", *buck("MP2315", "52.3k", "10k", "+3V3"))

    def test_unknown_reference(self):
        self.assertEqual(found(*buck("XYZ123", "73.2k", "10k")), [])                    # 0.6 V
        self.assertEqual(found(*buck("XYZ123", "44.2k", "10k")), [])                    # 0.923 V
        self.one("warning", "unusual 1.91 V reference", *buck("XYZ123", "10k", "6.2k"))

    def test_other_resistor_on_the_feedback_pin(self):
        self.one("warning", "about 3.33 V", *buck("TPS54821RHLR", "10k", "2.2k", fb="VSENSE", more=[R("R3", "47k", "FB", "DAC")]))

    def test_fixed_parts(self):
        ldo = lambda value, rail: (chip("U1", value, VI="+12V:power_in", VO=rail + ":power_out", GND="GND:power_in"), C("C1", "10uF", rail))
        self.assertEqual(found(*ldo("AMS1117-3.3", "+3V3")), [])
        self.one("error", "which is a 5 V part", *ldo("AMS1117-5.0", "+3V3"))

    def test_fixed_buck(self):
        u = lambda v, rail: (chip("U1", v, IN="+12V:power_in", SW="SW:output", FB=rail + ":input", GND="GND:power_in"), L("L1", "SW", rail), C("C1", "22uF", rail))
        self.assertEqual(found(*u("AP63203WU", "+3V3")), [])
        self.one("error", "which is a 3.3 V part", *u("AP63203WU", "+5V"))

    def test_lm317(self):
        u = lambda r2: (chip("U1", "LM317", VI="+12V:power_in", ADJ="ADJ:input", VO="+5V:power_out"), R("R1", "240", "+5V", "ADJ"), R("R2", r2, "ADJ", "GND"))
        self.assertEqual(found(*u("715")), [])
        self.one("error", "not 5 V", *u("2.2k"))

    def test_common_module_chips(self):
        self.one("error", "about 3.33 V", *buck("MP1584EN", "31.6k", "10k"))
        self.assertEqual(found(*buck("MP1584EN", "52.3k", "10k")), [])
        self.one("error", "about 1.8 V", *buck("SY8089AAAC", "20k", "10k", "+3V3"))
        self.one("error", "about 1.8 V", *buck("TLV62569DBV", "200k", "100k", "+3V3"))
        self.one("error", "about 4.99 V", *buck("TPS54331", "10k", "1.91k", "+3V3", fb="VSENSE"))

    def test_switch_pin_called_out(self):
        u = lambda top: (chip("U1", "LM2596S-ADJ", VIN="+12V:power_in", OUT="SW:output", FB="FB:input", GND="GND:power_in"), L("L1", "SW", "+5V"),
                         C("C1", "220uF", "+5V"), R("R1", top, "+5V", "FB"), R("R2", "1k", "FB", "GND"))
        self.assertEqual(found(*u("3.09k")), [])
        self.one("error", "about 3.31 V", *u("1.69k"))

    def test_trimmer(self):
        pot = lambda *a: {**R(*a), "lib_id": "Device:R_Potentiometer", "description": "trimmer"}
        base = [chip("U1", "LM2596S-ADJ", VIN="+12V:power_in", OUT="SW:output", FB="FB:input", GND="GND:power_in"), L("L1", "SW", "+5V"), C("C1", "220uF", "+5V")]
        self.assertEqual(found(*base, pot("RV1", "5k", "+5V", "FB"), R("R2", "1k", "FB", "GND")), [])
        self.assertEqual(found(*base, R("R1", "3.09k", "+5V", "FB"), pot("RV1", "10k", "FB", "GND")), [])
        self.one("error", "not 5 V", *base, pot("RV1", "1k", "+5V", "FB"), R("R2", "1k", "FB", "GND"))

    def test_names_that_promise_no_output(self):
        ldo = lambda rail: (chip("U1", "AMS1117-3.3", VI="+9V:power_in", VO=rail + ":power_out", GND="GND:power_in"), C("C1", "10uF", rail))
        for net in ("EN_5V", "5V_TOL", "PG_5V", "VBAT_12V", "BUCK_12V_5V", "12V_TO_3V3", "VIN_12V"):
            self.assertEqual(found(*ldo(net)), [], net)
        self.one("error", "is a 3.3 V part", *ldo("12V_TO_5V"))

    def test_voltage_code_in_the_part_number(self):
        ldo = lambda value, rail: (chip("U1", value, VIN="+9V:power_in", VOUT=rail + ":power_out", GND="GND:power_in"), C("C1", "10uF", rail))
        for value in ("MCP1700-3302E", "ME6206A33", "XC6206P332MR", "AMS1117 3.3", "HT7333", "HT7833", "ME6217C33"):
            self.one("warning" if 0 else "error", "is a 3.3 V part", *ldo(value, "+5V"))
            self.assertEqual(found(*ldo(value, "+3V3")), [], value)

    def test_net_without_a_voltage(self):
        self.assertEqual(found(*buck("TPS54821RHLR", "10k", "2.2k", "VCC", fb="VSENSE")), [])


if __name__ == "__main__":
    unittest.main()
