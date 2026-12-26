"""Gap 57: wiring faults that were none, on boards with faults that their makers fixed later."""
import unittest

from circuit import C, J, LED, R, chip, circuit, part
from gate_checks import GND, NEG, POS, _Wiring, run_gate_checks
from kicad_types import build_analysis_context
from schematic.system_analyses import _cc_handled_by_chip
from signal_detectors import audit_power_pin_dc_paths
from validation_detectors import validate_i2c_bus


def level(net, *parts):
    return _Wiring(circuit(*parts)).level(net)


class NegativeSupplies(unittest.TestCase):
    AMP = dict(more={"V+": "P15A:power_in", "V-": "N15A_L:power_in"})

    def test_a_supply_known_only_by_the_pin_on_it(self):
        amp = chip("U1", "OPA1612", **self.AMP)
        self.assertEqual(level("N15A_L", amp), NEG)
        self.assertEqual(level("VEE15_L", R("R1", "1k", "VEE15_L", "X")), NEG)
        self.assertIsNone(level("N15A_L", chip("U1", "ADC", more={"V-": "N15A_L:input"})))              # a measuring input

    def test_an_led_from_ground_to_a_negative_supply(self):
        led = LED("D1", "GND", "LED_N15A_L")
        parts = (chip("U1", "OPA1612", **self.AMP), R("R1", "26k7", "N15A_L", "LED_N15A_L"), led, C("C1", "1u", "N15A_L"))
        self.assertEqual([f["summary"] for f in run_gate_checks(circuit(*parts)) if f["rule_id"] == "PO-003"], [])

    def test_the_minus_of_a_battery(self):
        gauge = chip("U1", "BQ40Z50", VSS="CELL_N:power_in", VCC="PACK_P:power_in")
        pack = J("J1", "CELL_N", "PACK_P")
        ctx = circuit(gauge, pack, rails={"CELL_N", "PACK_P", "GND"})
        self.assertEqual(_Wiring(ctx).level("CELL_N"), NEG)
        self.assertEqual([f["summary"] for f in run_gate_checks(ctx) if f["rule_id"] == "PO-006"], [])


class GroundSymbolWithoutValue(unittest.TestCase):
    def ctx(self, lib):
        symbol = part("#PWR01", "power_symbol", {"1": ("~", "__unnamed_0", "power_in")}, "", lib)
        parts = [symbol, chip("U1", "XIAO", GND="__unnamed_0", VBUS="+5V"), C("C1", "1u", "+5V", "__unnamed_0")]
        nets = {}
        for p in parts:
            for num, pin in p["_nets"].items():
                nets.setdefault(pin[1], {"name": pin[1], "pins": [], "labels": [], "no_connect": False})["pins"].append(
                    {"component": p["reference"], "pin_number": num, "pin_name": pin[0], "pin_type": pin[2] if len(pin) > 2 else "passive"})
        return build_analysis_context(parts, nets, {}, source="test")

    def test_the_library_name_says_it(self):
        self.assertEqual(_Wiring(self.ctx("power:GND")).level("__unnamed_0"), GND)
        self.assertEqual(_Wiring(self.ctx("power:+12V")).level("__unnamed_0"), POS)


class OwnReferencePins(unittest.TestCase):
    def said(self, *parts):
        return [(f["severity"], f["pins"][0]) for f in audit_power_pin_dc_paths(circuit(*parts))]

    def test_a_reference_with_its_capacitor(self):
        dac = chip("U2", "PCM1690", VDD="+3V3:power_in", VCOM="__unnamed_1:power_in", GND="GND:power_in")
        self.assertEqual(self.said(dac, C("C1", "10u", "__unnamed_1")), [])
        # the only supply pin that could feed it must be fed itself
        self.assertEqual(len(self.said(chip("U2", "PCM1690", VCOM="__unnamed_1:power_in", GND="GND:power_in"), C("C1", "10u", "__unnamed_1"))), 1)

    def test_a_supply_pin_with_only_a_capacitor_is_possible_when_another_is_fed(self):
        amp = chip("U5", "TPA3255", PVDD="+12V:power_in", DVDD="__unnamed_1:power_in", GND="GND:power_in")
        self.assertEqual(self.said(amp, C("C1", "1u", "__unnamed_1")), [("warning", "U5.2 (DVDD)")])
        alone = chip("U5", "MCU", DVDD="__unnamed_1:power_in", GND="GND:power_in")
        self.assertEqual(self.said(alone, C("C1", "1u", "__unnamed_1")), [("error", "U5.1 (DVDD)")])
        # something else on the net: a wire or a part is missing there
        amp2 = chip("U5", "LDO", VIN="+12V:power_in", VREGIN="__unnamed_1:power_in", GND="GND:power_in")
        self.assertEqual(self.said(amp2, C("C1", "1u", "__unnamed_1"), R("R1", "10k", "__unnamed_1", "SIG")), [("error", "U5.2 (VREGIN)")])


class Addresses(unittest.TestCase):
    BUS = (R("R1", "4k7", "+3V3", "SDA"), R("R2", "4k7", "+3V3", "SCL"))

    def said(self, *straps, name="A0", value="INA219", more=()):
        chips = [chip(f"U{i}", value, SDA="SDA", SCL="SCL", VCC="+3V3:power_in", GND="GND:power_in", more={name: s}) for i, s in enumerate(straps, 1)]
        return [f["components"] for f in validate_i2c_bus(circuit(*chips, *self.BUS, *more)) if "conflict" in f["summary"]]

    def test_address_pins_on_different_nets(self):
        self.assertEqual(self.said("GND", "+3V3"), [])
        self.assertEqual(self.said("GND", "GND"), [["U1", "U2"]])
        self.assertEqual(self.said("GND", "+3V3", "SDA", "SCL", name="ADD0", value="TMP117"), [])
        self.assertEqual(self.said("GND", "+3V3", "GND"), [["U1", "U3"]])

    def test_a_pull_resistor_counts_as_its_far_end(self):
        pull = R("R3", "10k", "STRAP", "+3V3"), R("R4", "10k", "STRAP2", "GND")
        self.assertEqual(self.said("GND", "STRAP", more=pull), [])
        self.assertEqual(self.said("GND", "STRAP2", more=pull), [["U1", "U2"]])

    def test_a_chip_without_address_pins(self):
        self.assertEqual(self.said("+3V3", "GND", name="GPIO"), [["U1", "U2"]])


class UsbC(unittest.TestCase):
    PORT = part("J1", "connector", {"A5": ("CC1", "CC1"), "B5": ("CC2", "CC2"), "A4": ("VBUS", "VBUS"), "A1": ("GND", "GND")}, "USB_C_Receptacle")

    def handled(self, ic, *more):
        ctx = circuit(self.PORT, ic, *more)
        pin = next(p for p in ctx.nets["CC1"]["pins"] if p["component"] == "U1")
        return _cc_handled_by_chip(ctx, ctx.comp_lookup["U1"], pin)

    def test_a_controller_under_a_distributor_number(self):
        self.assertTrue(self.handled(chip("U1", "C544309", CC1="CC1", CC2="CC2", VBUS="VBUS", GND="GND")))
        self.assertFalse(self.handled(chip("U1", "C999", ADC1="CC1", ADC2="CC2", VDD="+3V3", GND="GND")))
        self.assertFalse(self.handled(chip("U1", "CH224D", CC1="CC1", CC2="CC2", VBUS="VBUS", GND="GND")))        # needs 5.1k on the board
        self.assertFalse(self.handled(chip("U1", "TPD4E05U06", CC1="CC1", CC2="CC2", VBUS="VBUS", GND="GND")))

    def test_an_analog_switch_with_the_resistors_behind_it(self):
        switch = chip("U1", "74LVC2G3157", ZA="CC1", ZB="CC2", I0A="S1", I0B="S2", VCC="+5V", GND="GND")
        self.assertTrue(self.handled(switch, R("R1", "5k1", "S1", "GND"), R("R2", "5k1", "S2", "GND")))
        self.assertFalse(self.handled(switch, R("R1", "10k", "S1", "GND"), R("R2", "10k", "S2", "GND")))


if __name__ == "__main__":
    unittest.main()
