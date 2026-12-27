"""Pull-up resistors: found behind series parts, and missing ones named."""
import unittest

from circuit import C, D, J, LED, R, chip, circuit, part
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
        self.assertEqual(found(u, chip("U2", MCU, PB7="SDA", PB6="SCL")), [("PR-001", "warning", "SDA"), ("PR-001", "warning", "SCL")])       # said once
        self.assertEqual(found(u, chip("U2", MCU, PB7="SDA", PB6="SCL"), R("R1", "4.7k", "+3V3", "SDA"), R("R2", "4.7k", "+3V3", "SCL")), [])

    def test_i2c_with_bosch_pin_names(self):                                         # pouch: a BMA400 calls them SDX and SCX
        bma = lambda sda, scl: chip("U1", "XBMA400", VDD="+3V3:power_in", GND="GND:power_in", SDX=sda, SCX=scl, CSB="+3V3")
        cpu = lambda sda, scl: chip("U2", MCU, PB7=sda, PB6=scl)
        self.assertEqual(found(bma("ACC_SDA", "ACC_SCL"), cpu("ACC_SDA", "ACC_SCL")), [("PR-001", "warning", "SDA"), ("PR-001", "warning", "SCL")])
        self.assertEqual(found(bma("MOSI", "SCK"), cpu("MOSI", "SCK")), [])            # used for SPI

    def test_fault_pin_names(self):
        mcu = chip("U2", MCU, PA0="FLT")
        for name in ("FAULT_N", "nFAULT", "~{FAULT}", "FAULT", "FLT_N", "ALERT", "PG"):
            u = chip("U1", "DRV8874", VM="+12V:power_in", more={name: "FLT:open_collector"})
            self.assertEqual(found(u, mcu), [("PU-001", "warning", "FLT")], name)
            self.assertEqual(found(u, mcu, R("R9", "10k", "+3V3", "FLT")), [], name)

    def test_sensor_pins_named_for_spi(self):
        def bme(csb):
            return chip("U1", "BME280", VDD="+3V3:power_in", SDI="A", SCK="B", CSB=csb)
        self.assertEqual([(r, s) for r, s, _ in found(bme("+3V3"), chip("U2", MCU, PB7="A", PB6="B"))], [("PR-001", "error")] * 2)
        self.assertEqual(found(bme("+3V3"), chip("U2", MCU, PB7="A", PB6="B"), R("R1", "4.7k", "+3V3", "A"), R("R2", "4.7k", "+3V3", "B")), [])
        self.assertEqual(len(found(bme("CSB"), chip("U2", MCU, PB7="A", PB6="B"), R("R5", "10k", "+3V3", "CSB"))), 2)
        self.assertEqual(found(bme("CS"), chip("U2", MCU, PB7="A", PB6="B", PB5="CS")), [])
        u = chip("U1", "LSM6DSO", VDD="+3V3:power_in", SDA="MOSI", SCL="SCK", CS="CS")
        self.assertEqual(found(u, chip("U2", MCU, PB7="MOSI", PB6="SCK", PB5="CS")), [])

    def test_i2c_pulled_up_elsewhere(self):
        shifter = chip("U3", "TXS0108E", VCCA="+3V3:power_in", A1="SDA", A2="SCL")
        self.assertEqual(found(sensor(), shifter), [])
        self.assertEqual(found(sensor(), R("R1", "4.7k", "SENS", "SDA"), R("R2", "4.7k", "SENS", "SCL"), chip("U2", MCU, PA1="SENS")), [])
        self.assertEqual(len(found(sensor(), R("R1", "4.7k", "SENS", "SDA"), R("R2", "4.7k", "SENS", "SCL"))), 2)       # a mistyped supply name

    def test_outputs_that_only_pull_down(self):
        for value, pin, net in (("DS3231M", "~{INT}/SQW", "X"), ("PCF8574", "~{INT}", "X"), ("DS18B20", "DQ", "X"), ("LM393", "OUT1", "X:open_collector")):
            mcu = chip("U2", MCU, PA0="X")
            self.assertEqual(found(chip("U1", value, more={pin: net}), mcu), [("PU-001", "warning", "X")], value)
            self.assertEqual(found(chip("U1", value, more={pin: net}), mcu, R("R1", "10k", "+3V3", "X")), [], value)

    def test_open_collector_that_nobody_reads(self):
        self.assertEqual(found(chip("U1", "LMZ31704", more={"RT/CLK": "X:open_collector"}), R("R1", "90k", "X", "GND")), [])
        self.assertEqual(found(chip("U1", "TPS3840", more={"~{MR}": "X:input"}), part("SW1", "switch", {"1": ("~", "X"), "2": ("~", "GND")})), [])

    def test_push_pull_and_inside_pull_ups(self):
        self.assertEqual(found(chip("U1", "MPU-6000", INT="X:output"), J("J1", "X")), [])
        self.assertEqual(found(chip("U1", MCU, NRST="RST"), C("C1", "100nF", "RST")), [])
        self.assertEqual(found(chip("U1", "APX803", more={"~{RESET}": "RST:open_collector"}), chip("U2", MCU, NRST="RST")), [])
        self.assertEqual(found(chip("U1", "MCP23017", more={"~{RESET}": "RST:input"}), C("C1", "100nF", "RST")), [("PU-001", "warning", "RST")])
        for value in ("TPS54331", "MP1584EN", "XL6009E1"):
            self.assertEqual(found(chip("U1", value, EN="X:input"), C("C1", "10nF", "X")), [], value)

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


def switch(ref, a, b, c, kind="switch", **more):
    return part(ref, kind, {"1": ("A", a), "2": ("B", b), "3": ("C", c)}, "SW_SPDT", **{"lib": "Switch:SW_SPDT", **more})


class HeldAnotherWay(unittest.TestCase):
    """Gap 23: a level set by a switch, a 0 ohm link or another chip, and a pin that sets a time."""
    BOOT = staticmethod(lambda net="B": chip("U1", MCU, VDD="+3V3:power_in", BOOT0=net))

    def test_selector_switch(self):
        self.assertEqual(found(self.BOOT(), switch("SW1", "GND", "B", "+3V3")), [])
        self.assertEqual(found(self.BOOT(), R("R1", "10k", "B", "S"), switch("SW1", "GND", "S", "+3V3")), [])
        self.assertEqual(found(self.BOOT(), R("R1", "10k", "GND", "S"), switch("SW1", "S", "B", "+3V3")), [])
        self.assertEqual(found(self.BOOT(), switch("JP1", "GND", "B", "+3V3", kind="jumper")), [])

    def test_common_contact_at_the_end(self):       # K3-1270L-F1
        self.assertEqual(found(self.BOOT(), R("R1", "10k", "GND", "S"), switch("SW1", "S", "+3V3", "B", kind="other", lib="x:K3-1270L-F1 SPDT")), [])

    def test_switch_that_leaves_the_pin_open(self):
        for sw in (switch("SW1", "GND", "+3V3", "B"), switch("SW1", "+3V3", "B", "N")):
            self.assertEqual(found(self.BOOT(), sw), [("PU-001", "warning", "B")])
        push = part("SW1", "switch", {"1": ("A", "B"), "2": ("B", "+3V3")}, "SW_Push")
        cased = part("SW1", "switch", {"1": ("1", "B"), "2": ("2", "+3V3"), "3": ("SH", "GND")}, "SW_Push", lib="Switch:SW_Push_Shielded")
        same = part("SW1", "switch", {"1": ("1", "B"), "2": ("2", "GND"), "3": ("3", "GND")}, "TS-1187")
        centre_off = switch("SW1", "GND", "B", "+3V3", lib="Switch:SW_SPDT_MSM")
        slide = switch("SW1", "B", "+3V3", "GND", lib="x:SS12D00")
        encoder = switch("SW1", "B", "GND", "+3V3", lib="Device:RotaryEncoder")
        for sw in (cased, same, centre_off, slide, encoder):
            self.assertEqual(found(self.BOOT(), sw), [("PU-001", "warning", "B")], sw["lib_id"])
        self.assertEqual(found(self.BOOT(), push), [("PU-001", "warning", "B")])
        self.assertEqual(found(self.BOOT()), [("PU-001", "warning", "B")])

    def test_mode_pin_tied_high_or_to_the_supply_pin(self):
        def mux(mode="M", vin="X"):
            return chip("U1", "TPS2116", VIN1=vin + ":power_in", MODE=mode + ":input")
        self.assertEqual(found(mux(), R("R1", "0", "M", "X")), [])
        self.assertEqual(found(mux(), R("R1", "10k", "M", "+3V3")), [])
        self.assertEqual(found(mux()), [("PU-001", "warning", "M")])
        self.assertEqual(found(mux(), chip("U2", MCU, PA3="M")), [])
        self.assertEqual(found(mux(), chip("U2", "CH423", IO1="M:passive")), [])       # an imported symbol
        self.assertEqual(found(self.BOOT(), R("R1", "10k", "B", "+3V3")), [("PU-001", "warning", "B")])

    def test_line_held_by_another_chip_through_a_resistor(self):
        radio = chip("U1", "RM2", IRQ="I")
        self.assertEqual(found(radio, R("R1", "10k", "I", "DAT"), chip("U2", MCU, GPIO38="DAT")), [])
        self.assertEqual(found(radio, R("R1", "10k", "I", "DAT")), [("PU-001", "warning", "I")])
        self.assertEqual([s for _, s, _ in found(chip("U1", "X", FAULT="I"), R("R1", "10k", "I", "D"), chip("U2", MCU, PA1="D"))], ["warning"])
        self.assertEqual(found(chip("U1", "ME6211", EN="E:input"), R("R1", "10k", "E", "G"), chip("U3", "BME280", CSB="G:input")), [("PU-001", "warning", "E")])

    def test_timing_capacitor(self):
        self.assertEqual(found(chip("U1", "AP1511B", CE="T:input"), C("C1", "10u", "T")), [])
        self.assertEqual(found(chip("U1", "ME6211C33", CE="T:input"), C("C1", "10u", "T")), [("PU-001", "warning", "T")])


if __name__ == "__main__":
    unittest.main()
