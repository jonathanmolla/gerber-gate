"""Gaps 53 and 55: backwards parts under home-made symbols, and I2C lines of chips that are not on the list."""
import unittest

from circuit import C, D, J, R, chip, circuit, part
from gate_checks import _Wiring, check_diode_polarity
from kicad_core.classify import classify_component
from validation_detectors import validate_i2c_bus


def diodes(*parts):
    ctx = circuit(*parts)
    return [(f["rule_id"], f["severity"], f["components"][0]) for f in check_diode_polarity(ctx, _Wiring(ctx))]


def plain(ref, one, two, value, footprint="Diode_SMD:D_SMB"):
    return part(ref, "diode", {"1": ("1", one), "2": ("2", two)}, value, "x:PASSIVE_2", footprint)


class Diodes(unittest.TestCase):
    def test_a_diode_by_its_letter_and_footprint(self):
        self.assertEqual(classify_component("Z3", "x:PASSIVE_2", "SMBJ15A", footprint="Diode_SMD:D_SMB"), "diode")
        self.assertNotEqual(classify_component("Z1", "x:PASSIVE_2", "50R", footprint="Resistor_SMD:R_0603"), "diode")

    def test_surge_diode_with_numbered_pins(self):
        self.assertEqual(diodes(plain("Z3", "GND", "+12V", "SMBJ15A")), [("PO-002", "error", "Z3")])
        self.assertEqual(diodes(plain("Z3", "+12V", "GND", "SMBJ15A")), [])
        self.assertEqual(diodes(plain("Z3", "GND", "+12V", "SMBJ15CA")), [])                # works both ways

    def test_supply_diode_in_front_of_a_regulator(self):
        ldo = chip("U1", "TPS7A16", IN="VBAT_D:passive", EN="VBAT_D:passive", OUT="+3V3:passive", GND="GND:passive")
        around = (ldo, C("C1", "1u", "VBAT_D"), J("J1", "VBAT", "GND"))
        self.assertEqual(diodes(plain("D5", "VBAT", "VBAT_D", "B5819W schottky"), *around)[0][0], "PO-002")
        self.assertEqual(diodes(plain("D5", "VBAT_D", "VBAT", "B5819W schottky"), *around), [])

    def test_a_bridge_turned_round(self):
        around = (R("R1", "1k", "HV+", "GND"), J("J1", "AC1", "AC2"))
        wrong = (D("D1", "HV+", "AC1", "1N4007"), D("D2", "AC1", "GND", "1N4007"), D("D3", "HV+", "AC2", "1N4007"), D("D4", "AC2", "GND", "1N4007"))
        right = (D("D1", "AC1", "HV+", "1N4007"), D("D2", "GND", "AC1", "1N4007"), D("D3", "AC2", "HV+", "1N4007"), D("D4", "GND", "AC2", "1N4007"))
        self.assertEqual({r[2] for r in diodes(*wrong, *around)}, {"D1", "D3"})
        self.assertEqual(diodes(*right, *around), [])


def bus(*parts):
    return [(f["severity"], f["summary"]) for f in validate_i2c_bus(circuit(*parts)) if "missing pull-up" in f["summary"]]


class Bus(unittest.TestCase):
    CPU = chip("U1", "STM32G030", I2C_SDA="SDA", I2C_SCL="SCL", VDD="+3V3")
    PULL = (R("R1", "4.7k", "SDA", "+3V3"), R("R2", "4.7k", "SCL", "+3V3"))

    def test_a_chip_that_is_not_on_the_list(self):
        dac = chip("U2", "PCM5242", SDA="SDA", SCL="SCL", VDD="+3V3")
        self.assertEqual([s for s, _ in bus(self.CPU, dac)], ["warning", "warning"])
        self.assertTrue(all(t.startswith("Possible") for _, t in bus(self.CPU, dac)))
        self.assertEqual(bus(self.CPU, dac, *self.PULL), [])

    def test_alone_or_with_pull_ups_inside(self):
        self.assertEqual(bus(self.CPU), [])
        self.assertEqual(bus(self.CPU, chip("U2", "MAX-M10S", SDA="SDA", SCL="SCL")), [])

    def test_used_as_spi(self):
        cpu = chip("U1", "STM32G030", PA1="MOSI", PA2="SCK", VDD="+3V3")
        self.assertEqual(bus(cpu, chip("U2", "PCM1863", more={"MOSI/SDA": "MOSI", "MC/SCL": "SCK"})), [])


class GroupInFront(unittest.TestCase):
    def test_a_word_in_front_of_the_letters(self):
        self.assertEqual([classify_component(r, s, "x") for r, s in (("BAT_RA1", "Device:R_Small"), ("BAT_LEDB1", "Device:LED"), ("PWR_Cin", "Device:C_Polarized"))], ["resistor", "led", "capacitor"])
        self.assertEqual(classify_component("CX1", "Device:R", "51pF"), "capacitor")


if __name__ == "__main__":
    unittest.main()
