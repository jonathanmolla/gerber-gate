"""Gap 47: pins of an ESP32 that the module needs itself."""
import unittest

from circuit import C, J, LED, R, chip, circuit, part
from esp_pins import _octal, check_esp_pins
from gate_checks import _Wiring

REST = {"IO1": "A4", "IO23": "A5", "3V3": "+3V3", "GND": "GND"}


def said(value, pins, *parts, info=False):
    ctx = circuit(chip("U1", value, more={**REST, **pins}), J("J9", "A4", "A5"), *parts)
    return [(f["rule_id"], f["severity"], f["summary"]) for f in check_esp_pins(ctx, _Wiring(ctx)) if info or f["severity"] != "info"]


def button(net):
    return part("SW1", "switch", {"1": ("1", net), "2": ("2", "GND")}, "SW_Push")


def fet(gate, ref="Q1"):
    return part(ref, "transistor", {"1": ("G", gate), "2": ("S", "GND"), "3": ("D", "LOAD")}, "2N7002")


class Memory(unittest.TestCase):
    def test_which_s3_has_octal_memory(self):
        for name, octal in (("ESP32-S3-WROOM-1-N16R8", True), ("ESP32-S3-WROOM-1(N8R8)", True), ("ESP32-S3R8V", True), ("ESP32-S3-WROOM-2-N32R16V", True), ("ESP32-S3-WROOM-1-N8R2", False),
                            ("ESP32-S3-WROOM-1-N8", False), ("ESP32-S3-WROOM-1U-N4", False), ("ESP32-S3-MINI-1", False), ("ESP32-S3FH4R2", False), ("ESP32-S3-WROOM-1", None)):
            self.assertIs(_octal(name), octal, name)

    def test_s3(self):
        pins, more = {"SPIIO7/GPIO36/FSPICLK": "JS_UP"}, (button("JS_UP"), R("R1", "10k", "JS_UP", "+3V3"))
        self.assertEqual(said("ESP32-S3-WROOM-1-N16R8", pins, *more), [("EP-001", "error", "U1 (ESP32-S3-WROOM-1-N16R8): GPIO36 (JS_UP) belongs to the memory inside the module")])
        self.assertEqual(said("ESP32-S3-WROOM-1", pins, *more), [("EP-001", "warning", "Possible: U1 (ESP32-S3-WROOM-1): GPIO36 (JS_UP) belongs to the memory inside the module")])
        self.assertEqual(said("ESP32-S3-WROOM-1-N8", pins, *more), [])
        self.assertEqual(said("ESP32-S3-WROOM-1-N16R8", {"IO36": "X"}), [])                              # goes nowhere

    def test_the_first_esp32(self):
        self.assertEqual([r[:2] for r in said("ESP32-WROOM-32E", {"IO9": "KEY"}, button("KEY"))], [("EP-001", "error")])
        self.assertEqual([r[:2] for r in said("ESP32-WROVER-E", {"IO16": "KEY"}, button("KEY"))], [("EP-001", "error")])
        self.assertEqual(said("ESP32-WROOM-32E-N4", {"IO16": "KEY"}, button("KEY")), [])
        self.assertEqual([r[:2] for r in said("ESP32-WROOM-32E-N4R2", {"IO16": "KEY"}, button("KEY"))], [("EP-001", "error")])

    def test_a_bare_chip_with_its_own_flash(self):
        flash = chip("U2", "W25Q128JV", CLK="FCLK", CS="FCS", VCC="+3V3", GND="GND")
        self.assertEqual(said("ESP32-S3", {"SPICLK/GPIO30": "FCLK", "SPICS0/GPIO29": "FCS"}, flash), [])


class ReadsOnly(unittest.TestCase):
    def test_a_pin_without_an_output(self):
        self.assertEqual(said("ESP32-WROOM-32E", {"SENSOR_VP/GPIO36": "FAN"}, fet("FAN"), R("R1", "10k", "FAN", "GND")), [("EP-002", "error", "U1 (ESP32-WROOM-32E): GPIO36 (FAN) can only read, but it should switch Q1")])
        self.assertEqual([r[0] for r in said("ESP32-WROOM-32E", {"IO35": "LED"}, R("R1", "1k", "LED", "K"), LED("D1", "+3V3", "K"))], ["EP-002"])
        self.assertEqual(said("ESP32-S3-WROOM-1-N8", {"IO35": "FAN"}, fet("FAN")), [])

    def test_measuring_is_what_it_is_for(self):
        self.assertEqual(said("ESP32-WROOM-32E", {"IO35": "SENSE"}, R("R1", "100k", "VBAT", "SENSE"), R("R2", "100k", "SENSE", "GND"), C("C1", "100n", "SENSE")), [])
        self.assertEqual(said("ESP32-WROOM-32E", {"IO35": "TACH"}, J("J1", "TACH", "GND"), fet("TACH")), [])            # the plug may drive both


class StartUp(unittest.TestCase):
    def test_the_boot_pin_held_low(self):
        for value, pin in (("ESP32-WROOM-32E", "IO0"), ("ESP32-S3-WROOM-1-N8", "IO0"), ("ESP32-C3-MINI-1", "IO9"), ("ESP32-C6-WROOM-1", "IO9"), ("ESP32-C5-WROOM-1", "IO28")):
            self.assertEqual([r[:2] for r in said(value, {pin: "BOOT"}, R("R1", "10k", "BOOT", "GND"), button("BOOT"))], [("EP-003", "error")], value)
            self.assertEqual(said(value, {pin: "BOOT"}, R("R1", "10k", "BOOT", "+3V3"), button("BOOT"), info=True), [], value)
        self.assertEqual(said("ESP32-S3-WROOM-1-N8", {"IO0": "BOOT"}, R("R1", "1M", "BOOT", "GND")), [])              # weaker than the pull inside

    def test_the_memory_voltage_pin(self):
        self.assertEqual([r[:2] for r in said("ESP32-WROOM-32E", {"IO12": "SEL"}, R("R1", "10k", "SEL", "+3V3"), button("SEL"))], [("EP-003", "warning")])
        self.assertEqual(said("ESP32-S3-WROOM-1-N8", {"IO12": "SEL"}, R("R1", "10k", "SEL", "+3V3"), button("SEL")), [])

    def test_the_list_of_start_up_pins(self):
        got = said("ESP32-S3-WROOM-1-N8", {"IO3": "BLUE", "IO39": "OE"}, R("R1", "100", "BLUE", "B"), R("R2", "10k", "OE", "+3V3"), info=True)
        self.assertEqual(got, [("EP-004", "info", "U1 (ESP32-S3-WROOM-1-N8) uses pins that it reads at start-up: GPIO3")])

    def test_the_library_name_does_not_make_a_chip_an_esp32(self):
        ctx = circuit(part("U3", "ic", {"1": ("IO1", "A"), "2": ("IO2", "B")}, "USBLC6-2SC6", "esp32tap:SYM_U3"), J("J1", "A", "B"))
        self.assertEqual(check_esp_pins(ctx, _Wiring(ctx)), [])


if __name__ == "__main__":
    unittest.main()
