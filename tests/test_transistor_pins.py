"""Gap 48: transistors and three-pin regulators with two pins exchanged."""
import unittest

from circuit import C, D, J, LED, R, chip, circuit, part
import kicad_symbols
from gate_checks import _Wiring
from transistor_pins import check_transistor_pins

SOT23, DPAK = "Package_TO_SOT_SMD:SOT-23", "Package_TO_SOT_SMD:TO-252-3_TabPin2"


def fet(order, footprint=SOT23, value="XYZ55", nets=("GATE", "LOAD", "GND"), lib="my:NFET"):
    net = dict(zip("GDS", nets))
    return part("Q1", "transistor", {str(i + 1): (t, net[t]) for i, t in enumerate(order)}, value, lib, footprint)


def said(*parts):
    ctx = circuit(*parts, J("J1", "GATE", "LOAD", "GND", "+5V"))
    return [(f["rule_id"], f["summary"]) for f in check_transistor_pins(ctx, _Wiring(ctx))]


class Package(unittest.TestCase):
    def test_a_mosfet_with_drain_and_source_exchanged(self):
        self.assertEqual(said(fet("GDS")), [("PN-003", "Possible: Q1 (XYZ55) has two pins exchanged: pin 2 is the drain here and usually the source, pin 3 is the source here and usually the drain")])
        self.assertEqual(said(fet("GSD")), [])
        self.assertEqual([r[0] for r in said(fet("GSD", DPAK))], ["PN-003"])
        self.assertEqual(said(fet("GDS", DPAK)), [])

    def test_a_bipolar_transistor(self):
        def npn(order, footprint):
            net = {"B": "GATE", "C": "LOAD", "E": "GND"}
            return part("Q1", "transistor", {str(i + 1): (t, net[t]) for i, t in enumerate(order)}, "XYZ13", "my:NPN", footprint)
        self.assertEqual([r[0] for r in said(npn("BCE", SOT23))], ["PN-003"])
        self.assertEqual(said(npn("BEC", SOT23)), [])
        self.assertEqual(said(npn("BCE", "Package_TO_SOT_THT:TO-220-3_Vertical")), [])
        self.assertEqual(said(npn("EBC", "Package_TO_SOT_THT:TO-92_Inline")), [])                     # each maker has its own order there

    def test_other_kinds_and_packages(self):
        self.assertEqual(said(fet("DSG", value="MMBFJ201")), [])
        self.assertEqual(said(fet("GDS", "Package_SO:SC-59")), [])
        self.assertEqual(said(fet("GDS", "Package_TO_SOT_SMD:SOT-23-6")), [])
        self.assertEqual(said(fet("GDS", "")), [])

    def test_the_small_vishay_package(self):
        pins = {"1": ("S", "LOAD"), "2": ("S", "LOAD"), "3": ("G", "GATE"), "4": ("D", "+5V"), "5": ("D", "+5V"), "6": ("D", "+5V")}
        self.assertEqual([r[0] for r in said(part("Q1", "transistor", pins, "SiA999DJ", "my:PMOS", "Package_TO_SOT_SMD:Vishay_PowerPAK_SC70-6L_Single"))], ["PN-003"])


class Direction(unittest.TestCase):
    def pnp(self, c, e, value="BC857BW"):
        return part("Q1", "transistor", {"1": ("B", "BASE"), "2": ("E", e), "3": ("C", c)}, value, "", "")

    def test_a_pnp_with_its_collector_on_the_supply(self):
        load = (R("R1", "10k", "BASE", "GATE"), LED("D1", "LOAD", "GND"))
        self.assertEqual(said(self.pnp("+5V", "LOAD"), *load), [("PO-007", "Q1 (BC857BW) is reversed: its collector is on +5V and its emitter drives LOAD")])
        self.assertEqual(said(self.pnp("LOAD", "+5V"), *load), [])
        self.assertEqual(said(self.pnp("+5V", "LOAD", "BC847BW"), *load), [])                          # an NPN emitter follower

    def test_load_sharing_with_a_battery(self):
        def q(d, s):
            return part("Q1", "transistor", {"1": ("G", "VBUS"), "2": ("S", s), "3": ("D", d)}, "AO3401A", "", "")
        load = (D("D1", "VBUS", "VSYSTEM", "1N5819"), R("R1", "100k", "VBUS", "GND"))
        self.assertEqual(said(q("VSYSTEM", "VBAT"), *load), [("PO-007", "Q1 (AO3401A) is reversed: its body diode charges VBAT from VSYSTEM without any control")])
        self.assertEqual(said(q("VBAT", "VSYSTEM"), *load), [])


class Regulators(unittest.TestCase):
    def test_names_of_the_same_pin(self):
        """XC6206 in SOT-23: 1 ground, 2 output, 3 input (KiCad: GND, VO, VI)."""
        library = {"1": "GND", "2": "VO", "3": "VI"}
        self.assertEqual([m[0] for m in kicad_symbols.moved_pins({"1": "GND", "2": "Vin", "3": "Vout"}, library)], ["2", "3"])
        self.assertEqual(kicad_symbols.moved_pins({"1": "VSS", "2": "OUT", "3": "IN"}, library), [])


class References(unittest.TestCase):
    def test_a_group_name_in_front(self):
        from kicad_core.classify import classify_component as kind
        for ref, lib, value, is_a in (("BAT_Q1", "Transistor_FET:AO3401A", "AO3401A", "transistor"), ("BAT_R1", "Device:R_Small", "1k", "resistor"), ("PWR_LED1", "x:LED", "Red", "led"),
                                      ("R_LED1", "Device:R", "1k", "resistor"), ("SW_D1", "Switch:SW_Push", "", "switch"), ("RS_D1", "Device:R", "1k", "resistor")):
            self.assertEqual(kind(ref, lib, value, pins=[{}] * 2), is_a, ref)
        self.assertEqual(kind("BAT_TP1", "ErgoCai:TP4056", "TP4056", pins=[{}] * 8), "ic")
        self.assertEqual(kind("USB_TP1", "Connector:TestPoint", "", pins=[{}]), "test_point")


class Capacitors(unittest.TestCase):
    """Gap 52: a supply without a capacitor anywhere."""
    def said(self, *parts):
        from gate_checks import check_bare_supply_nets
        ctx = circuit(*parts)
        return [f["summary"] for f in check_bare_supply_nets(ctx, _Wiring(ctx), (), ())]

    def u(self, ref="U1", net="+3V3", name="VDD", value="LPS22", **more):
        return chip(ref, value, more={"SDA": "SDA", "SCL": "SCL", **more}, **{name: net, "GND": "GND"})

    def test_none_at_all(self):
        self.assertEqual(self.said(self.u(), J("J1", "+3V3", "GND")), ["No capacitor anywhere on +3V3, which supplies U1 (VDD)"])
        self.assertEqual(self.said(self.u(), self.u("U2"), J("J1", "+3V3", "GND")), ["No capacitor anywhere on +3V3, which supplies U1 (VDD), U2 (VDD)"])

    def test_one_somewhere_or_behind_a_bead(self):
        self.assertEqual(self.said(self.u(), C("C1", "100n", "+3V3")), [])
        self.assertEqual(self.said(self.u(net="VDDA"), part("FB1", "ferrite_bead", {"1": ("~", "VDDA"), "2": ("~", "+3V3")}), C("C1", "100n", "+3V3")), [])
        self.assertEqual(self.said(self.u(net="VDDA"), R("R1", "4.7", "VDDA", "+3V3"), C("C1", "100n", "+3V3")), [])

    def test_a_backup_cell_needs_none_but_a_charger_does(self):
        cell, clock = part("BT1", "battery", {"1": ("+", "VBAT"), "2": ("-", "GND")}, "CR2032"), C("C1", "100n", "+3V3")
        self.assertEqual(self.said(self.u(VBAT="VBAT"), cell, clock), [])
        self.assertEqual(self.said(self.u(value="nPM1300", VBAT="VBAT", VBUSIN="VUSB", ISET="X"), cell, clock), ["No capacitor anywhere on VBAT, which supplies U1 (VBAT)"])

    def test_a_module_has_its_own(self):
        self.assertEqual(self.said(self.u(value="ESP32-DevKitC"), J("J1", "+3V3", "GND")), [])


if __name__ == "__main__":
    unittest.main()
