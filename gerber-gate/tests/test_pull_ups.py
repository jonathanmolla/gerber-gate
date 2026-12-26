"""Pull-up resistors: found behind series parts, and missing ones named."""
import unittest

from circuit import D, J, LED, R, chip, circuit, part
from validation_detectors import validate_i2c_bus, validate_pullups

MCU = "STM32F405"


def sensor(sda="SDA", scl="SCL", value="LSM6DSO32TR"):
    return chip("U1", value, VDD="+3V3:power_in", GND="GND:power_in", SDA=sda, SCL=scl)


def found(*parts):
    c = circuit(*parts)
    return [(f["rule_id"], f["severity"], f["nets"][0] if f["rule_id"] == "PU-001" else f["summary"][-30:].split()[0] and ("SDA" if "SDA " in f["summary"].split(":", 1)[-1].split("/")[-1] or "no SDA" in f["summary"] else "SCL"))
            for f in validate_pullups(c) + validate_i2c_bus(c)]


class PullUps(unittest.TestCase):
    def test_i2c_behind_series_parts(self):
        ups = [R("R1", "4.7k", "+3V3", "BSDA"), R("R2", "4.7k", "+3V3", "BSCL")]
        for ohms in ("0", "33", "330"):
            self.assertEqual(found(sensor(), R("R3", ohms, "SDA", "BSDA"), R("R4", ohms, "SCL", "BSCL"), *ups), [], ohms)
        self.assertEqual(found(sensor(), R("R3", "0", "SDA", "M"), R("R4", "0", "SCL", "N"), R("R5", "33", "M", "BSDA"), R("R6", "33", "N", "BSCL"), *ups), [])
        self.assertEqual([s for _, s, _ in found(sensor(), R("R3", "10k", "SDA", "BSDA"), R("R4", "10k", "SCL", "BSCL"), *ups)], ["error", "error"])

    def test_i2c_none(self):
        self.assertEqual([(r, s) for r, s, _ in found(sensor())], [("PR-001", "error")] * 2)
        self.assertEqual([(r, s) for r, s, _ in found(sensor(), chip("U2", MCU, PB7="SDA", PB6="SCL"))], [("PR-001", "error")] * 2)
        self.assertEqual([(r, s) for r, s, _ in found(sensor(), J("J1", "SDA", "SCL"))], [("PR-001", "warning")] * 2)

    def test_i2c_unknown_device(self):
        u = sensor(value="XYZ123")
        self.assertEqual(found(u, chip("U2", MCU, PB7="SDA", PB6="SCL")), [("PU-001", "warning", "SDA"), ("PU-001", "warning", "SCL")])
        self.assertEqual(found(u, chip("U2", MCU, PB7="SDA", PB6="SCL"), R("R1", "4.7k", "+3V3", "SDA"), R("R2", "4.7k", "+3V3", "SCL")), [])

    def test_fault_pin_names(self):
        mcu = chip("U2", MCU, PA0="FLT")
        for name in ("FAULT_N", "nFAULT", "~{FAULT}", "FAULT", "FLT_N", "ALERT", "PG"):
            u = chip("U1", "DRV8874", VM="+12V:power_in", more={name: "FLT:open_collector"})
            self.assertEqual(found(u, mcu), [("PU-001", "warning", "FLT")], name)
            self.assertEqual(found(u, mcu, R("R9", "10k", "+3V3", "FLT")), [], name)

    def test_says_possible(self):
        c = circuit(chip("U1", "DRV8874", FAULT_N="FLT:open_collector"), chip("U2", MCU, PA0="FLT"))
        f, = validate_pullups(c)
        self.assertTrue(f["summary"].startswith("Possible: "))
        self.assertIn("U2 may do that", f["description"])

    def test_interrupt_and_enable_to_a_processor_are_left_alone(self):
        self.assertEqual(found(chip("U1", "X", INT="A:output", EN="B:input"), chip("U2", MCU, PA0="A", PA1="C"), R("R1", "0", "B", "C")), [])

    def test_enable_alone(self):
        self.assertEqual(found(chip("U1", "X", EN="B:input"), R("R1", "0", "B", "C")), [("PU-001", "warning", "B")])
        self.assertEqual(found(chip("U1", "X", EN="B:input"), R("R1", "100k", "B", "GND")), [])
        self.assertEqual(found(chip("U1", "X", EN="B:input"), J("J1", "B")), [("PU-001", "info", "B")])

    def test_status_pin_that_lights_an_led(self):
        self.assertEqual(found(chip("U1", "X", STAT="S:open_collector"), LED("D1", "M", "S"), R("R1", "1k", "+3V3", "M")), [])
        self.assertEqual(found(chip("U1", "X", STAT="S:open_collector"), R("R1", "1k", "S", "M"), LED("D1", "+3V3", "M")), [])

    def test_shared_pin_without_a_bus(self):
        self.assertEqual(found(chip("U1", "X", more={"LED1/SCL": "LED1"}), R("R7", "470", "LED1", "Q")), [])


if __name__ == "__main__":
    unittest.main()
