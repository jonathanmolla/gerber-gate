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

    def test_net_without_a_voltage(self):
        self.assertEqual(found(*buck("TPS54821RHLR", "10k", "2.2k", "VCC", fb="VSENSE")), [])


if __name__ == "__main__":
    unittest.main()
