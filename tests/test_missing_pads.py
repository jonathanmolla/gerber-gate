"""Gap 54: pads that the symbol does not have."""
import unittest

from circuit import J, chip, circuit, part
from gate_checks import _Wiring
from missing_pads import check_missing_pads

EP = "Package_SO:SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.29x3mm"


def said(*parts):
    ctx = circuit(*parts, J("J9", "GND", "+5V"))
    return [(f["rule_id"], f["severity"], f["summary"]) for f in check_missing_pads(ctx, _Wiring(ctx))]


def eight(value, footprint, **more):
    return {**chip("U1", value, **{f"P{i}": f"N{i}" for i in range(1, 9 - len(more))}, **more), "footprint": footprint}


class Underneath(unittest.TestCase):
    def test_a_pad_the_symbol_lacks(self):
        self.assertEqual([r[:2] for r in said(eight("MP1584EN", EP))], [("PN-004", "warning")])
        self.assertIn("(pad 9)", said(eight("MP1584EN", EP))[0][2])

    def test_a_symbol_with_the_pad_or_a_plain_package(self):
        with_pad = {**chip("U1", "MP1584EN", **{f"P{i}": f"N{i}" for i in range(1, 9)}, EP="GND"), "footprint": EP}
        self.assertEqual(said(with_pad), [])
        self.assertEqual(said(eight("MP1584EN", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm")), [])

    def test_a_charger_that_always_has_one(self):
        self.assertEqual([r[0] for r in said(eight("TP4056", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"))], ["PN-004"])
        self.assertEqual(said(eight("TP4056", "x:ESOP-8")), [])
        self.assertEqual(said(eight("TP4056", "")), [])


class PinWithoutPad(unittest.TestCase):
    PLAIN = "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"

    def chip(self, value, footprint, pad="GND", ground="N3"):
        return {**part("U1", "ic", {**{str(i): (f"P{i}", f"N{i}") for i in range(1, 9)}, "3": ("GND", ground), "9": ("EP", pad)}, value, "x:y", footprint)}

    def test_the_only_ground_pin(self):
        self.assertEqual([r[:2] for r in said(self.chip("IP5306", self.PLAIN))], [("PN-004", "error")])
        self.assertEqual(said(self.chip("IP5306", EP)), [])
        self.assertEqual(said(self.chip("IP5306", "mine:SOIC-8")), [])

    def test_another_pin_makes_the_connection(self):
        self.assertEqual(said(self.chip("MCP6242T-E/SN", self.PLAIN, ground="GND")), [])
        self.assertEqual([r[:2] for r in said(self.chip("TP4056", self.PLAIN, ground="GND"))], [("PN-004", "warning")])

    def test_the_pad_of_the_charger_on_its_supply(self):
        self.assertEqual([r[:2] for r in said(self.chip("TP4056", EP, pad="+5V", ground="GND"))], [("PN-004", "error")])
        self.assertEqual(said(self.chip("TP4056", EP, ground="GND")), [])
        self.assertEqual(said(self.chip("TP4056", EP, pad="__unnamed_9", ground="GND")), [])


class UsbC(unittest.TestCase):
    def socket(self, *names):
        return part("J1", "connector", {n: (n, f"N_{n}") for n in names}, "USB_C_2.0", footprint="Connector_USB:USB_C_Receptacle_GCT_USB4085")

    def test_one_side_only(self):
        self.assertIn("one side only (A6 and A7)", said(self.socket("A1", "A4", "A5", "A6", "A7", "B5"))[0][2])
        self.assertEqual(said(self.socket("A1", "A4", "A5", "A6", "A7", "B5", "B6", "B7")), [])
        self.assertEqual(said(self.socket("A1", "A4", "A5", "B5")), [])                      # power only


class Letters(unittest.TestCase):
    def fet(self, ref, numbers, footprint):
        return part(ref, "transistor", {n: (x, f"N{x}") for n, x in zip(numbers, "GDS")}, "AO3400A", "Device:Q_NMOS", footprint)

    def test_one_line_for_all_parts(self):
        got = said(self.fet("Q1", "GDS", "Package_TO_SOT_SMD:SOT-23"), self.fet("Q2", "GDS", "Package_TO_SOT_SMD:SOT-23"))
        self.assertEqual([r[:2] for r in got], [("PN-005", "error")])
        self.assertIn("Q1, Q2", got[0][2])

    def test_numbers_or_a_footprint_of_the_maker(self):
        self.assertEqual(said(self.fet("Q1", "123", "Package_TO_SOT_SMD:SOT-23")), [])
        self.assertEqual(said(self.fet("Q1", "GDS", "mylib:SOT-23_GDS")), [])

    def test_a_ball_grid(self):
        self.assertEqual(said(part("U1", "ic", {"A1": ("X", "NX"), "B2": ("Y", "NY")}, "STWLC38", "x:y", "Package_CSP:WLCSP-40")), [])


class Diode(unittest.TestCase):
    def diode(self, value, footprint, pins="12"):
        return part("D1", "diode", {n: (x, f"N{n}") for n, x in zip(pins, "KA")}, value, "Device:D_Schottky", footprint)

    def test_two_pins_on_three_pads(self):
        self.assertEqual([r[:2] for r in said(self.diode("BAT54", "Package_TO_SOT_SMD:SOT-23"))], [("PN-006", "error")])
        self.assertEqual([r[:2] for r in said(self.diode("BAV99", "Package_TO_SOT_SMD:SOT-23"))], [("PN-006", "warning")])
        self.assertEqual(said(self.diode("BAT54", "Package_TO_SOT_SMD:SOT-23", "31")), [])
        self.assertEqual(said(self.diode("BAT54", "Diode_SMD:D_SOD-123")), [])
        self.assertEqual(said(self.diode("ESD", "Package_TO_SOT_SMD:SOT-23-6")), [])


class Qwiic(unittest.TestCase):
    def plug(self, *nets, lib="x:StemmaQtController", footprint="Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal"):
        return [r[0] for r in said(part("J1", "connector", {str(i): ("", n) for i, n in enumerate(nets, 1)}, "", lib, footprint))]

    def test_order(self):
        self.assertEqual(self.plug("SCL", "SDA", "+3V3", "GND"), ["XP-007"])
        self.assertEqual(self.plug("GND", "+3V3", "SDA", "SCL"), [])
        self.assertEqual(self.plug("GND", "+3V3", "I2C_SDA", "I2C_SCL", lib="x:Qwiic"), [])
        self.assertEqual(self.plug("GND", "+3V3", "A", "B"), [])

    def test_another_plug(self):
        self.assertEqual(self.plug("SCL", "SDA", "+3V3", "GND", lib="Connector:Conn_01x04"), [])
        self.assertEqual(self.plug("SCL", "SDA", "+3V3", "GND", footprint="Connector_JST:JST_PH_S4B-PH-K"), [])      # STEMMA with 2 mm pitch has another order


if __name__ == "__main__":
    unittest.main()
