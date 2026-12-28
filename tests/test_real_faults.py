"""Gap 27: faults that makers found in their own boards and Gerber Gate missed (docs/study/real_faults.txt)."""
import unittest

from circuit import C, D, J, R, chip, circuit, part
from gate_checks import run_gate_checks

SMA = "Diode_SMD:D_SMA"


def found(*parts, **kw):
    return [(f["rule_id"], f["components"][0], f["severity"]) for f in run_gate_checks(circuit(*parts, **kw)) if f["rule_id"] not in ("PN-002", "DT-006")]


class PlainSymbolOnAPolarisedFootprint(unittest.TestCase):
    def cap(self, a, b, footprint="Capacitor_SMD:CP_Elec_10x7.9", value="330uF"):
        return C("C6", value, a, b, lib="Device:C", footprint=footprint, description="Unpolarized capacitor")

    def test_buck_converter(self):
        self.assertEqual(found(self.cap("GND", "+5V")), [("PO-001", "C6", "error")])
        self.assertEqual(found(self.cap("+5V", "GND")), [])

    def test_no_polarity(self):
        self.assertEqual(found(self.cap("GND", "+5V", "Capacitor_SMD:C_1210_3225Metric")), [])
        for value in ("10uF bipolar", "10uF NP", "10uF N.P.", "10uF BP", "10uF non polar", "10uF non-polarized", "10uF NPL", "100uFNP"):
            self.assertEqual(found(self.cap("GND", "+5V", value=value)), [], value)


class DiodeWithoutPinNames(unittest.TestCase):
    def flyback(self, one, two, footprint=SMA):
        fet = part("Q1", "transistor", {"1": ("G", "PWM"), "2": ("S", "GND"), "3": ("D", "LIGHT")}, "AO3400")
        diode = part("D3", "diode", {"1": ("1", one), "2": ("2", two)}, "SS34", lib="x:Flyback", footprint=footprint)
        return found(diode, fet, J("J7", "+12V", "LIGHT"))

    def test_the_footprint_says_which_pad_is_the_cathode(self):
        self.assertEqual(self.flyback("LIGHT", "+12V"), [("PO-002", "D3", "error")])
        self.assertEqual(self.flyback("+12V", "LIGHT"), [])

    def test_parts_known_to_conduct_one_way(self):
        for value in ("B340A", "UF4007", "FR107", "MUR160", "M7", "1SS355", "RB160M-60", "SL44", "DSK34", "CDBA340", "SMAJ5.0A", "SMBJ12A", "P6KE6.8A", "1N4148W", "SS14"):
            diode = part("D1", "diode", {"1": ("1", "GND"), "2": ("2", "+5V")}, value, footprint=SMA)
            self.assertEqual(found(diode), [("PO-002", "D1", "error")], value)
        self.assertEqual(found(part("D1", "diode", {"1": ("1", "GND"), "2": ("2", "+5V")}, "SMBJ12CA", footprint=SMA)), [])

    def test_a_part_that_may_work_both_ways(self):
        for value in ("PSD05C", "LESD5D5.0CT1G", "SP1003", "UCLAMP0511T", "ESDA5V3L", "TPD1E10B06"):
            esd = part("D1", "diode", {"1": ("1", "GND"), "2": ("2", "+5V")}, value, footprint="Diode_SMD:D_SOD-323")
            self.assertEqual(found(esd), [], value)

    def test_an_unknown_footprint_says_nothing(self):
        self.assertEqual(self.flyback("LIGHT", "+12V", "x:my_sma"), [])


class ReverseProtectionWithAFuse(unittest.TestCase):
    def board(self, d, s, behind="+24V"):
        return found(J("J1", "IN", "GND"), part("Q1", "transistor", {"1": ("G", "G"), "2": ("S", s), "3": ("D", d)}, "AO3401A", lib="x:Q_PMOS_GDS"),
                     R("R4", "10k", "G", "GND"), part("F1", "fuse", {"1": ("~", behind), "2": ("~", "MID")}, "2A"), chip("U1", "REG", VIN="+24V:power_in"),
                     rails={"GND", "+24V"})

    def clamped(self, d, s, *more):
        return found(J("J1", "IN", "GND"), part("Q1", "transistor", {"1": ("G", "G"), "2": ("S", s), "3": ("D", d)}, "AO3401A", lib="x:Q_PMOS_GDS"),
                     R("R4", "1k", "G", "N"), R("R1", "100k", "N", "GND"), D("D3", "N", s, "10V Zener", lib="Device:D_Zener"),
                     part("F1", "fuse", {"1": ("~", "+24V"), "2": ("~", "MID")}, "2A"), chip("U1", "REG", VIN="+24V:power_in"), *more, rails={"GND", "+24V"})

    def test_gate_with_a_clamp(self):
        self.assertEqual(self.clamped("MID", "IN"), [("PO-004", "Q1", "warning")])
        self.assertEqual(self.clamped("IN", "MID"), [])
        self.assertEqual(self.clamped("MID", "IN", chip("U2", "MCU", PA0="N")), [])        # a switch, not protection

    def test_gate_straight_to_ground(self):
        def board(d, s):
            return found(J("J1", "IN", "GND"), part("Q1", "transistor", {"1": ("G", "GND"), "2": ("S", s), "3": ("D", d)}, "AO3401A", lib="x:Q_PMOS_GDS"),
                         chip("U1", "BUCK", VIN="+5V:power_in", FB="FB"), R("R1", "100k", "+5V", "FB"), R("R2", "10k", "FB", "GND"), C("C1", "22p", "+5V", "FB"))
        self.assertEqual((board("+5V", "IN"), board("IN", "+5V")), ([("PO-004", "Q1", "warning")], []))

    def test_a_load_switch(self):
        switch = [J("J1", "IN", "GND"), part("Q1", "transistor", {"1": ("G", "G"), "2": ("S", "IN"), "3": ("D", "+5V")}, "AO3401A", lib="x:Q_PMOS_GDS"),
                  R("R1", "1k", "G", "N"), R("R2", "100k", "N", "GND"), chip("U1", "REG", VIN="+5V:power_in")]
        self.assertEqual(found(*switch), [("PO-004", "Q1", "warning")])
        self.assertEqual(found(*switch, D("D1", "OFF", "N"), chip("U2", "MCU", PA="OFF")), [])
        self.assertEqual(found(*switch, C("C1", "100nF", "IN", "G")), [])                 # turns on slowly

    def test_air_sensor(self):
        self.assertEqual(self.board(d="MID", s="IN"), [("PO-004", "Q1", "warning")])
        self.assertEqual(self.board(d="IN", s="MID"), [("PW-009", "Q1", "warning")])        # the right way round, but 24 V on a gate that stands 12 V
        self.assertEqual(self.board(d="MID", s="IN", behind="OTHER"), [])


class ChipSuppliedBackwards(unittest.TestCase):
    def test_port_expander(self):
        bad = chip("U1", "MCP23017", more={"V_{DD}": "GND:power_in", "V_{SS}": "+3V3:power_in", "A0": "+3V3:input"})
        good = chip("U1", "MCP23017", more={"V_{DD}": "+3V3:power_in", "V_{SS}": "GND:power_in", "A0": "GND:input"})
        self.assertEqual((found(bad), found(good)), ([("PO-006", "U1", "error")], []))

    def test_only_the_ground_pin(self):
        self.assertEqual(found(chip("U1", "X", VCC="SIG:power_in", GND="+5V:power_in")), [("PO-006", "U1", "warning")])

    def test_floating_and_returned_supplies(self):
        self.assertEqual(found(chip("U1", "BQ29200", VDD="+VBAT2:power_in", VSS="+VBAT1:power_in"), rails={"+VBAT1", "+VBAT2"}), [])
        self.assertEqual(found(chip("U1", "X", VCC="+5V:power_in", GND="5V_RTN:power_in"), rails={"+5V", "5V_RTN"}), [])

    def test_other_pin_names(self):
        for ground, supply in (("V-", "V+"), ("GND_1", "VCC"), ("GND@1", "VM"), ("GNDPWR", "PVIN"), ("GND/EP", "VDDIO"), ("VSSIO", "IOVDD"), ("SGND", "VCC"),
                               ("GNDS", "VCC"), ("GNDREF", "VCC"), ("GND_D", "VCC"), ("VSSP", "VCC")):
            with self.subTest(ground):
                self.assertEqual(found(chip("U1", "X", more={supply: "GND:power_in", ground: "+5V:power_in"})), [("PO-006", "U1", "error")])
        self.assertEqual(found(chip("U1", "INA", more={"V+": "GND:input", "V-": "+5V:input"})), [])          # measuring inputs

    def test_split_and_unused_supplies(self):
        self.assertEqual(found(chip("U1", "TL072", VCC="+12V:power_in", VSS="-12V:power_in")), [])
        self.assertEqual(found(chip("U1", "MCU", VDD="+3V3:power_in", VDDA="GND:power_in", VSS="GND:power_in")), [])


class UsbCContacts(unittest.TestCase):
    NAMES = {"1": "GND", "12": "GND", "4": "VBUS", "9": "VBUS", "5": "CC", "6": "D+", "7": "D-"}
    NETS = {"GND": "GND", "VBUS": "VBUS", "CC": "CC1", "D+": "USB_P", "D-": "USB_N"}

    def socket(self, swap=None, numbers=None, **more):
        names = {**self.NAMES, **(swap or {})}
        pins = {numbers(s, k) if numbers else s + k: (v, self.NETS[v]) for s in "AB" for k, v in names.items()}
        return found(part("J1", "connector", pins, "USB_C_Receptacle", lib="Connector:USB_C_Receptacle", **more))

    def test_right(self):
        self.assertEqual(self.socket(), [])

    def test_power_contacts_swapped(self):
        self.assertEqual(self.socket({"1": "VBUS", "9": "GND"}), [("XP-002", "J1", "error")])

    def test_data_contacts_swapped(self):
        self.assertEqual(self.socket({"6": "D-", "7": "D+"}), [("XP-002", "J1", "error")])

    def test_joined_contacts(self):
        pins = {"A1B12": ("GND", "GND"), "A4B9": ("VBUS", "VBUS"), "B1A12": ("GND", "GND"), "B4A9": ("VBUS", "VBUS"), "A5": ("CC1", "CC"), "S1": ("SHIELD", "GND")}
        self.assertEqual(found(part("J1", "connector", pins, "USB4105")), [])
        self.assertEqual(found(part("J1", "connector", {**pins, "A4B9": ("VBUS", "GND")}, "USB4105")), [("XP-002", "J1", "error")])

    def test_a_plug_has_vconn(self):
        for b5 in (("VCONN", "+5V"), ("VCONN", "GND")):
            pins = {s + k: (v, self.NETS[v]) for s in "AB" for k, v in self.NAMES.items()}
            self.assertEqual(found(part("P1", "connector", {**pins, "B5": b5}, "USB_C_Plug")), [])
        self.assertEqual(self.socket({"5": "VBUS"}), [("XP-002", "J1", "error")])

    def test_other_usb_connectors(self):
        pins = {"A1": ("A1", "+5V"), "A4": ("A4", "GND"), "A9": ("A9", "GND"), "A12": ("A12", "+5V")}
        for value in ("USB_breakout_header", "PCIe x1 to USB3 riser", "USB_CONN"):
            self.assertEqual(found(part("J1", "connector", pins, value)), [])

    def test_other_connectors_with_the_same_numbers(self):
        self.assertEqual(found(part("J1", "connector", {"A1": ("A1", "+5V"), "A4": ("A4", "GND"), "A9": ("A9", "GND"), "A12": ("A12", "+5V")}, "PCIe x1")), [])


if __name__ == "__main__":
    unittest.main()
