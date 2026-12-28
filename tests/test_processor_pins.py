"""Gap 76: a processor pin that cannot do what the board asks of it (EP-002 for the Nano, EP-005 to EP-007)."""
import unittest

from circuit import C, J, LED, R, chip, circuit, part
from gate_checks import run_gate_checks

RAILS = ["+5V", "+3V3", "+BATT", "GND"]
REST = {"IO1": "A4", "IO23": "A5", "GPIO1": "A4", "GPIO2": "A5", "D2": "A4", "D3": "A5", "GND": "GND"}


def said(value, pins, *parts):
    ctx = circuit(chip("U1", value, more={**REST, **pins}), J("J9", "A4", "A5"), J("J8", "+3V3", "+5V", "+BATT", "GND"), *parts, rails=RAILS)
    return [(f["rule_id"], f["severity"]) for f in run_gate_checks(ctx) if f["rule_id"].startswith("EP") and f["severity"] != "info"]


def button(net, to="GND"):
    return part("SW1", "switch", {"1": ("1", net), "2": ("2", to)}, "SW_Push")


def pot(net, low="GND", high="+3V3"):
    return part("RV1", "resistor", {"1": ("1", high), "2": ("2", net), "3": ("3", low)}, "10k", lib="Device:R_Potentiometer")


def ntc(net, to="GND"):
    return part("TH1", "thermistor", {"1": ("1", net), "2": ("2", to)}, "10k", lib="Device:Thermistor_NTC")


class OnlyReads(unittest.TestCase):
    def test_nano_pins_that_should_drive(self):                                      # step: MS1 and MS2 of the stepper drivers on A6 and A7
        driver = chip("A1", "Pololu_Breakout_A4988", MS1="MS1:input", MS2="MS2:input")
        self.assertEqual(said("Arduino_Nano_v3.x", {"A6": "MS1", "A7": "MS2"}, driver), [("EP-002", "error")] * 2)
        self.assertEqual(said("ATmega328P-AU", {"ADC6": "MS1", "PC0": "X"}, driver), [("EP-002", "error")])
        self.assertEqual(said("Arduino_Nano_v3.x", {"A0": "MS1", "A1": "MS2"}, driver), [])
        self.assertEqual(said("Arduino_Nano_Every", {"A6": "MS1", "A7": "MS2"}, driver), [])         # another chip, with outputs there
        self.assertEqual(said("Arduino_Nano_v3.x", {"A6": "LAMP"}, LED("D1", "LAMP", "N"), R("R1", "1k", "N", "GND")), [("EP-002", "error")])

    def test_esp32_to_a_chip(self):
        dac = chip("U2", "MCP4921", SCK="SCK:input", SDI="SDI:input")
        self.assertEqual(said("ESP32-WROOM-32E", {"IO34": "SCK", "IO25": "SDI"}, dac), [("EP-002", "error")])
        flash = chip("U2", "MAX31855", SO="DO:input", SCK="SCK:input")                      # a symbol that calls every pin an input
        self.assertEqual(said("ESP32-WROOM-32E", {"IO34": "DO", "IO25": "SCK"}, flash), [])
        self.assertEqual(said("ESP32-WROOM-32E", {"IO34": "SCK", "IO25": "SDI"}, dac, J("J1", "SCK", "GND")), [])       # something else may drive it


    def test_after_the_recheck(self):
        gate = part("Q1", "transistor", {"1": ("G", "ON"), "2": ("S", "GND"), "3": ("D", "LOAD")}, "2N7002")
        self.assertEqual(said("ESP32-WROOM-32E", {"SENSOR_VP": "ON"}, gate), [("EP-002", "error")])
        self.assertEqual(said("ESP32-WROOM-32E", {"IO35": "ON"}, chip("U2", "ULN2003A", I1="ON:input", O1="LAMP")), [("EP-002", "error")])
        self.assertEqual(said("ESP32-WROOM-32E", {"IO34": "TX"}, chip("U2", "SIM800L", RXD="TX:input")), [("EP-002", "error")])
        self.assertEqual(said("ESP32-WROOM-32E", {"IO34": "RX"}, chip("U2", "SIM800L", TXD="RX:output")), [])


class Floating(unittest.TestCase):
    def test_an_optocoupler(self):
        opto = part("U5", "ic", {"1": ("A", "A4"), "2": ("K", "GND"), "3": ("E", "GND"), "4": ("C", "KEY")}, "PC817")
        self.assertEqual(said("ESP32-WROOM-32E", {"IO34": "KEY"}, opto), [("EP-005", "error")])
        self.assertEqual(said("ESP32-WROOM-32E", {"IO34": "KEY"}, opto, R("R1", "10k", "KEY", "+3V3")), [])

    def test_button(self):
        for value, pin in (("ESP32-WROOM-32E", "IO35"), ("ESP32-DevKitC", "SENSOR_VP/GPIO36"), ("Arduino_Nano_v3.x", "A7")):
            self.assertEqual(said(value, {pin: "KEY"}, button("KEY")), [("EP-005", "error")], value)
            self.assertEqual(said(value, {pin: "KEY"}, button("KEY"), C("C1", "100nF", "KEY")), [("EP-005", "error")], value)
            self.assertEqual(said(value, {pin: "KEY"}, button("KEY"), R("R1", "10k", "KEY", "+3V3")), [], value)
        self.assertEqual(said("ESP32-WROOM-32E", {"IO32": "KEY"}, button("KEY")), [])
        self.assertEqual(said("ESP32-S3-WROOM-1-N8", {"IO35": "KEY"}, button("KEY")), [])
        self.assertEqual(said("ESP32-WROOM-32E", {"IO35": "KEY"}, button("OTHER"), R("R1", "1k", "KEY", "OTHER"), R("R2", "10k", "OTHER", "+3V3")), [])
        self.assertEqual(said("ESP32-WROOM-32E", {"IO35": "KEY"}, button("OTHER"), R("R1", "1k", "KEY", "OTHER")), [("EP-005", "error")])

    def test_what_sets_the_level(self):
        three = part("SW1", "switch", {"1": ("A", "+3V3"), "2": ("B", "KEY"), "3": ("C", "GND")}, "SW_SPDT")
        self.assertEqual(said("ESP32-WROOM-32E", {"IO35": "KEY"}, three), [])
        self.assertEqual(said("ESP32-WROOM-32E", {"IO35": "KEY"}, button("KEY"), J("J1", "KEY", "GND")), [])           # the pull-up can be on the other board
        opto = part("Q1", "transistor", {"1": ("B", "B"), "2": ("E", "GND"), "3": ("C", "KEY")}, "2N3904")
        self.assertEqual(said("ESP32-WROOM-32E", {"IO35": "KEY"}, opto, R("R3", "1k", "B", "A4")), [("EP-005", "error")])


class Analog(unittest.TestCase):
    def test_pin_without_an_analog_input(self):
        for value, bad, good in (("ESP32-WROOM-32E", "IO18", "IO33"), ("ESP32-S3-WROOM-1-N8", "IO38", "IO4"), ("RaspberryPi_Pico", "GPIO15", "GPIO26_ADC0"), ("ESP32-C3-MINI-1", "IO7", "IO3"),
                                 ("Arduino_Nano_v3.x", "D5", "A1"), ("ATmega328P-A", "PD5", "PC1"), ("RP2350B", "GPIO26", "GPIO41"), ("ESP32-C6-WROOM-1", "IO18", "IO3")):
            self.assertEqual(said(value, {bad: "KNOB"}, pot("KNOB")), [("EP-007", "error")], value)
            self.assertEqual(said(value, {good: "KNOB"}, pot("KNOB")), [], value)

    def test_what_is_analog(self):
        pin, bad = "ESP32-WROOM-32E", {"IO18": "SIG"}
        self.assertEqual(said(pin, bad, ntc("SIG"), R("R1", "10k", "SIG", "+3V3")), [("EP-007", "error")])
        self.assertEqual(said(pin, bad, R("R1", "100k", "SIG", "+BATT"), R("R2", "100k", "SIG", "GND"), C("C1", "100nF", "SIG")), [("EP-007", "error")])
        self.assertEqual(said(pin, bad, chip("U3", "INA240A1", OUT="SIG:output")), [("EP-007", "error")])
        self.assertEqual(said(pin, bad, pot("RAW"), R("R1", "1k", "RAW", "SIG"), C("C1", "100nF", "SIG")), [("EP-007", "error")])
        self.assertEqual(said(pin, {"IO18": "VBAT_ADC"}, R("R1", "10k", "VBAT_ADC", "X"), J("J1", "X")), [("EP-007", "warning")])
        self.assertEqual(said(pin, bad, R("R1", "10k", "SIG", "+5V"), R("R2", "20k", "SIG", "GND")), [])            # is the 5 V there? a digital pin can tell
        self.assertEqual(said(pin, bad, pot("SIG", low="X")), [])                          # not a knob between two supplies
        self.assertEqual(said(pin, {"IO18": "ADC_CS"}, R("R1", "10k", "ADC_CS", "+3V3"), J("J1", "ADC_CS")), [])

    def test_adc2(self):
        self.assertEqual(said("ESP32-WROOM-32E", {"IO25": "KNOB"}, pot("KNOB")), [("EP-006", "warning")])
        self.assertEqual(said("ESP32-C3-MINI-1", {"IO5": "KNOB"}, pot("KNOB")), [("EP-006", "warning")])
        self.assertEqual(said("ESP32-S3-WROOM-1-N8", {"IO12": "KNOB"}, pot("KNOB")), [])


if __name__ == "__main__":
    unittest.main()
