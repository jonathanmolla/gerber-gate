"""Gaps 34 to 44: faults that makers fixed in their own boards and the skill missed, and the false lines beside them."""
import os
import tempfile
import unittest

from circuit import C, D, J, L, R, chip, circuit, part
from gate_checks import run_gate_checks
from kicad_core.classify import bare_reference, classify_component
from kicad_core.values import parse_value
from signal_detectors import audit_power_pin_dc_paths

SYMBOL = '''(kicad_symbol_lib (version 20241209) (generator "x")
\t(symbol "ESP-12F"
\t\t(property "ki_fp_filters" "ESP?12F*" (at 0 0 0))
\t\t(symbol "ESP-12F_0_1"
%s
\t\t)
\t)
\t(symbol "ABC1234xT"
\t\t(extends "ESP-12F")
\t\t(property "ki_fp_filters" "QFP*" (at 0 0 0))
\t)
)
'''


def library(pins, alternates=()):
    rows = "\n".join(f'\t\t\t(pin bidirectional line (at 0 0 0) (length 2) (name "{n}") (number "{i}")' + "".join(f' (alternate "{a}" bidirectional line)' for a in dict(alternates).get(n, ())) + ")"
                     for i, n in pins.items())
    return SYMBOL % rows


def rules(*parts, regulators=(), rule=None, rails=None, symbols=None):
    with tempfile.TemporaryDirectory() as tmp:
        if symbols:
            with open(os.path.join(tmp, "MCU.kicad_sym"), "w", encoding="utf-8") as f:
                f.write(symbols)
        before = os.environ.get("GERBER_GATE_SYMBOLS")
        os.environ["GERBER_GATE_SYMBOLS"] = tmp if symbols else ""
        try:
            got = run_gate_checks(circuit(*parts, **({"rails": rails} if rails else {})), list(regulators), [])
        finally:
            os.environ.pop("GERBER_GATE_SYMBOLS") if before is None else os.environ.__setitem__("GERBER_GATE_SYMBOLS", before)
    return [f for f in got if rule is None or f["rule_id"] == rule]


class SheetLetters(unittest.TestCase):
    def test_reference(self):
        for ref, want in (("dU1", "U1"), ("bC10", "C10"), ("aJ2", "J2"), ("U1", "U1"), ("Module1", "Module1"), ("d1", "d1"), ("PU1", "PU1")):
            self.assertEqual(bare_reference(ref), want)

    def test_type(self):
        self.assertEqual(classify_component("dU1", "x:UCC27211D", "UCC27211D", False), "ic")
        self.assertEqual(classify_component("bC10", "x:Y", "100nF", False), "capacitor")
        self.assertEqual(classify_component("zz9", "x:Y", "Y", False), "other")


class Values(unittest.TestCase):
    def test_rating_in_front(self):
        for text, want in (("50V 330nF", 330e-9), ("25V 10uF", 10e-6), ("0805 100nF", 100e-9), ("16V/22uF", 22e-6), ("330nF 50V", 330e-9)):
            self.assertAlmostEqual(parse_value(text, "capacitor"), want, delta=want / 1e6)
        self.assertEqual(parse_value("1% 10k", "resistor"), 10000)
        self.assertEqual(parse_value("5V 3A"), 5)


class Supplies(unittest.TestCase):
    def test_enable_from_its_own_output(self):
        reg = {"ref": "U7", "output_rail": "+3V3", "input_rail": "+12V"}
        buck = chip("U7", "AP62300", VIN="+12V:power_in", EN="EN1:input", GND="GND:power_in", FB="FB")
        load = chip("U1", "MCU", VDD="+3V3:power_in", GND="GND:power_in")
        got = rules(buck, load, R("R5", "100k", "EN1", "+3V3"), regulators=[reg], rule="PW-001")
        self.assertEqual([(f["severity"], f["components"]) for f in got], [("error", ["U7", "R5"])])
        self.assertFalse(rules(buck, load, R("R5", "100k", "EN1", "+12V"), regulators=[reg], rule="PW-001"))
        self.assertFalse(rules(buck, load, R("R5", "100k", "EN1", "+3V3"), R("R6", "100k", "EN1", "+12V"), regulators=[reg], rule="PW-001"))
        # a connector on the output may start it
        self.assertEqual(rules(buck, load, J("J1", "+3V3", "GND"), R("R5", "100k", "EN1", "+3V3"), regulators=[reg], rule="PW-001")[0]["severity"], "warning")

    def test_chip_without_a_supply(self):
        switch = dict(GND="GND", OUT1="VA", EN1="E1", IN1="N1", IN2="N2")
        self.assertEqual([f["severity"] for f in rules(chip("U12", "TPS2053", **{k: v + ":unspecified" for k, v in switch.items()}), rule="PW-002")], ["error"])
        self.assertFalse(rules(chip("U12", "TPS2053", **{**switch, "IN1": "+5V"}), rule="PW-002"))
        self.assertFalse(rules(chip("U1", "74HC04", IN1="N1", OUT1="N2", GND="GND", VCC="+5V:power_in"), rule="PW-002"))

    def test_supply_through_a_diode(self):
        bad = lambda *p: [f for f in audit_power_pin_dc_paths(circuit(*p)) if f["severity"] != "info"]     # noqa: E731
        ldo = chip("U3", "LDO", IN="__unnamed_1:power_in", GND="GND:power_in", OUT="+3V3:power_out")
        self.assertFalse(bad(ldo, D("D1", "+5V", "__unnamed_1", "1PS79SB30"), C("C14", "1uF", "__unnamed_1")))
        self.assertTrue(bad(ldo, D("D1", "__unnamed_1", "+5V", "1PS79SB30"), C("C14", "1uF", "__unnamed_1")))
        self.assertTrue(bad(ldo, C("C14", "1uF", "__unnamed_1")))

    def test_capacitor_between_two_pins_of_one_chip(self):
        sensor = chip("U1", "PMW3610", VDD="+3V3:power_in", GND="GND:power_in", NET1="__unnamed_1:power_in", NET2="__unnamed_2:power_in")
        self.assertFalse([f for f in audit_power_pin_dc_paths(circuit(sensor, C("C4", "100nF", "__unnamed_1", "__unnamed_2"))) if f["severity"] != "info"])
        self.assertTrue([f for f in audit_power_pin_dc_paths(circuit(sensor, C("C4", "100nF", "__unnamed_1"))) if f["severity"] != "info"])

    def test_fixed_regulator_with_a_divider(self):
        def reg(value):
            return {"ref": "U1", "output_rail": "+3V3", "input_rail": "+5V", "estimated_vout": 3.3, "vref_source": "lookup",
                    "feedback_divider": {"r_top": {"ref": "R1"}, "r_bottom": {"ref": "R2"}}}, chip("U1", value, VIN="+5V:power_in", GND="GND:power_in", FB="FB", VOUT="+3V3:power_out")
        for value, n in (("TPS630701RNMR", 1), ("TPS63070RNMR", 0)):
            r, u = reg(value)
            got = rules(u, R("R1", "330k", "+3V3", "FB"), R("R2", "100k", "FB", "GND"), regulators=[r], rule="RV-001")
            self.assertEqual(len(got), n, value)


class Polarity(unittest.TestCase):
    def test_one_way_surge_diode_with_two_a_pins(self):
        def tvs(value, one, two):
            return part("D1", "diode", {"1": ("A1", one), "2": ("A2", two)}, value, footprint="Diode_SMD:D_SMA", lib="Diode:" + value)
        self.assertEqual([f["rule_id"] for f in rules(tvs("SMAJ20A", "GND", "+12V")) if f["rule_id"].startswith("PO")], ["PO-002"])
        self.assertFalse([f for f in rules(tvs("SMAJ20A", "+12V", "GND")) if f["rule_id"].startswith("PO")])
        self.assertFalse([f for f in rules(tvs("SMAJ20CA", "GND", "+12V")) if f["rule_id"].startswith("PO")])

    def test_negative_supply_called_vn(self):
        def cap(plus, minus):
            return part("C1", "capacitor", {"1": ("+", plus), "2": ("-", minus)}, "15u", "Device:C_Polarized")
        amp = chip("U1", "TL072", VP="VP_L:power_in", VN="VN_L:power_in")
        self.assertFalse(rules(amp, cap("GND", "VN_L"), rule="PO-001", rails={"GND", "VP_L", "VN_L"}))


class Gates(unittest.TestCase):
    def bridge(self, ohms, farads):
        driver = chip("U2", "A4957", CA="CA", GHA="GHA", SA="SA", GLA="GLA", VBB="+12V:power_in", GND="GND:power_in")
        fet = part("Q1", "transistor", {"1": ("G", "G1"), "2": ("S", "SA"), "3": ("D", "+12V")}, "PSMN1R0")
        return rules(driver, fet, R("R1", ohms, "GHA", "G1"), C("C7", farads, "CA", "SA"))

    def test_bootstrap_and_gate_values(self):
        self.assertEqual(sorted(f["rule_id"] for f in self.bridge("1K", "1nF") if f["rule_id"].startswith("HP")), ["HP-004", "HP-005"])
        self.assertFalse([f for f in self.bridge("10", "330nF") if f["rule_id"].startswith("HP")])

    def test_small_bootstrap_of_a_chip_with_its_own_transistors(self):
        # TI LM5164: 1.5 to 2.5 nF, SNVSAU4C
        def buck(value):
            return rules(chip("U9", "LM5164", BST="B1", SW="SW1", VIN="+12V:power_in", GND="GND:power_in"), C("C22", value, "B1", "SW1"), L("L1", "SW1", "+5V"), rule="HP-004")
        self.assertFalse(buck("2.2nF"))
        self.assertTrue(buck("220pF"))

    def test_floating_gate(self):
        def board(*more):
            mcu = chip("IC1", "ESP32", IO1="G1", **{f"IO{i}": f"X{i}" for i in range(2, 6)}, VDD="+3V3:power_in", GND="GND:power_in")
            fet = part("Q2", "transistor", {"1": ("G", "G1"), "2": ("S", "GND"), "3": ("D", "M1")}, "AO3400", "Device:Q_NMOS_GSD")
            return rules(mcu, fet, J("J1", "+12V", "M1"), *more, rule="HP-006")
        self.assertEqual([f["severity"] for f in board()], ["warning"])
        self.assertFalse(board(R("R1", "10k", "G1", "GND")))


    def test_gate_divider(self):
        def board(down, *way):
            fet = part("Q1", "transistor", {"1": ("G", "G1"), "2": ("S", "GND"), "3": ("D", "M1")}, "2N7002", "Device:Q_NMOS_GSD")
            return rules(fet, R("R2", down, "G1", "GND"), *way, J("J1", "+5V", "M1"), rule="HP-007")
        through_a_diode = R("R1", "100k", "+5V", "N1"), D("D1", "N1", "G1")
        self.assertEqual([(f["severity"], f["components"]) for f in board("10k", *through_a_diode)], [("warning", ["R2", "Q1", "R1"])])
        self.assertFalse(board("1M", *through_a_diode))
        self.assertTrue(board("10k", R("R1", "100k", "+5V", "G1")))
        self.assertFalse(board("10k", R("R1", "100k", "+12V", "G1")))
        self.assertFalse(board("10k", *through_a_diode, chip("U1", "MCU", PA0="N1", VDD="+3V3:power_in")))        # the chip drives it


class TesterCases(unittest.TestCase):
    def test_two_parts_of_one_value_keep_both_pin_tables(self):
        def ldo(ref, lib, *names):
            return part(ref, "ic", {str(i): (n, f"{ref}{i}", "bidirectional") for i, n in enumerate(names, 1)}, "LDO", lib, "x:SOT")
        got = rules(ldo("U1", "Own:LDO_A", "VIN", "GND", "VOUT"), ldo("U2", "Own:LDO_B", "GND", "VOUT", "VIN"), symbols=library(PINS), rule="PN-002")
        self.assertIn("U1 LDO: 1 VIN, 2 GND, 3 VOUT", got[0]["description"])
        self.assertIn("U2 LDO: 1 GND, 2 VOUT, 3 VIN", got[0]["description"])

    def test_supplied_through_a_pin_with_another_name(self):
        self.assertFalse(rules(chip("U1", "NRF", VBAT="N1", GND="GND", IO1="X", more={"3V3": "+3V3"}), rule="PW-002"))

    def test_other_sources_of_the_output(self):
        reg = {"ref": "U1", "output_rail": "+3V3", "input_rail": "+5V"}
        buck, pull = chip("U1", "AP62300", VIN="+5V:power_in", EN="E1", GND="GND"), R("R5", "100k", "E1", "+3V3")
        self.assertTrue(rules(buck, pull, regulators=[reg], rule="PW-001"))
        self.assertFalse(rules(buck, pull, chip("U2", "MODULE", VO="+3V3:power_out"), regulators=[reg], rule="PW-001"))
        self.assertFalse(rules(buck, pull, D("D1", "SW", "+3V3", "SS14"), L("L1", "+5V", "SW"), regulators=[reg], rule="PW-001"))

    def test_a_counter_is_no_processor(self):
        fet = part("Q1", "transistor", {"1": ("G", "G1"), "2": ("S", "GND"), "3": ("D", "M1")}, "AO3400", "Device:Q_NMOS_GSD")
        self.assertFalse(rules(chip("U1", "CD4017", Q1="G1", Q2="X2", Q3="X3", Q4="X4", Q5="X5"), fet, J("J1", "+12V", "M1"), rule="HP-006"))

    def test_capacitor_marking_codes(self):
        for value in ("104", "0402", "104/50V", "104 50V"):
            self.assertFalse(rules(chip("U9", "BUCK", BST="B1", SW="SW1", VIN="+12V:power_in"), C("C1", value, "B1", "SW1"), L("L1", "SW1", "+5V"), rule="HP-004"), value)

    def test_rp2040_as_a_slave(self):
        def board(*more):
            return rules(chip("U1", "RP2040", GPIO0="SPI_MOSI", GPIO3="SPI_MISO"), *more, rule="XP-004")
        self.assertFalse(board(J("J1", "SPI_MOSI", "SPI_MISO")))
        self.assertTrue(board(chip("U2", "FLASH", CS="CS1:input", CLK="SCK1", DI="SPI_MOSI", DO="SPI_MISO")))
        self.assertTrue(board(part("J2", "connector", {"2": ("CMD", "SPI_MOSI"), "7": ("DAT0", "SPI_MISO")}, "microSD")))

    def test_a_strap_pin_is_no_supply(self):
        for pin in ("A0", "WP", "RESET", "VREF", "MODE", "FB", "SDA"):
            self.assertTrue(rules(chip("U1", "EEPROM", VCC="N1", GND="GND", more={pin: "+3V3"}), rule="PW-002"), pin)
        for pin in ("3V3", "VSYS", "5V", "1V8", "VDDIO"):
            self.assertFalse(rules(chip("U1", "NRF", VBAT="N1", GND="GND", more={pin: "+3V3"}), rule="PW-002"), pin)

    def test_enable_of_a_buck_boost_or_beside_a_clamp(self):
        reg = {"ref": "U1", "output_rail": "+3V3", "input_rail": "+5V"}
        buck, pull = chip("U1", "TPS63070", VIN="+5V:power_in", EN="E1", GND="GND"), R("R5", "100k", "E1", "+3V3")
        self.assertTrue(rules(buck, pull, regulators=[{**reg, "topology": "buck-boost"}], rule="PW-001"))
        self.assertTrue(rules(buck, pull, D("D9", "SIG", "+3V3", "BAT54"), regulators=[reg], rule="PW-001"))
        self.assertFalse(rules(buck, pull, D("D1", "SW", "+3V3", "SS14"), L("L1", "+5V", "SW"), regulators=[reg], rule="PW-001"))

    def test_processors_with_other_names_first(self):
        fet = part("Q1", "transistor", {"1": ("G", "G1"), "2": ("S", "GND"), "3": ("D", "M1")}, "AO3400", "Device:Q_NMOS_GSD")
        for names in (("AREF/PB0", "PB1", "PB2", "XTAL1/PB3"), ("AN0/RA0", "RC0", "RC1", "RC2")):
            mcu = chip("U1", "MCU", more={n: f"G{i}" for i, n in enumerate(names, 1)})
            self.assertTrue(rules(mcu, fet, J("J1", "+12V", "M1"), rule="HP-006"), names)

    def test_supply_names_that_stay_errors(self):
        for pin in ("3V3", "IOVDD", "5V", "1V8"):
            got = [f for f in audit_power_pin_dc_paths(circuit(chip("U1", "X", GND="GND:power_in", more={pin: "__unnamed_1:power_in"}), C("C1", "100nF", "__unnamed_1"))) if f["components"] == ["U1"]]
            self.assertEqual([f["severity"] for f in got], ["error"], pin)


class Connections(unittest.TestCase):
    def test_antenna_shield(self):
        def ant(shield):
            return rules(part("J1", "connector", {"1": ("In", "ANT"), "2": ("Ext", shield)}, "ANTENNA", footprint="Connector_Coaxial:U.FL_Hirose"), chip("U1", "RF", RF="ANT"), rule="XP-003")
        self.assertEqual(len(ant("N1")), 1)
        self.assertFalse(ant("GND"))

    def test_surge_part_on_misspelt_nets(self):
        def board(one, two):
            return rules(chip("U8", "USBLC6-4SC6", IO1=one, GND="GND", IO2=two, VBUS="+5V"), J("J1", "MIPI0_D0_P", "MIPI0_D0_N", "+5V", "GND"), rule="XP-005")
        self.assertEqual([(f["severity"], f["components"]) for f in board("MIPI_D0_P", "MIPI_D0_N")], [("warning", ["U8"])])
        self.assertFalse(board("MIPI0_D0_P", "MIPI0_D0_N"))

    def test_two_enables_of_a_charger(self):
        reg = {"ref": "U4", "output_rail": "VSYS", "input_rail": "+5V"}
        self.assertFalse(rules(chip("U4", "BQ24074", IN="+5V:power_in", EN1="GND", EN2="VSYS", OUT="VSYS"), regulators=[reg], rule="PW-001", rails={"GND", "+5V", "VSYS"}))

    def test_i2c_at_the_wrong_rp2040_pins(self):
        def board(a, b):
            return rules(chip("U1", "RP2040", GPIO4=a, GPIO5=b, VDD="+3V3:power_in"), chip("U2", "SENSOR", SDA="I2C_SDA", SCL="I2C_SCL"), rule="XP-004")
        self.assertEqual([f["severity"] for f in board("I2C_SCL", "I2C_SDA")], ["warning"])
        self.assertFalse(board("I2C_SDA", "I2C_SCL"))


PINS = {str(i): n for i, n in enumerate(["RST", "ADC", "EN", "IO16", "IO14", "IO12", "IO13", "VCC", "GND", "IO15", "IO2", "IO0"], 1)}


class KiCadSymbols(unittest.TestCase):
    def esp(self, names, value="ESP-12F", footprint="RF_Module:ESP-12F"):
        return part("U1", "ic", {i: (n, f"N{i}", "bidirectional") for i, n in names.items()}, value, "mine:ESP", footprint)

    def test_other_pin_numbers(self):
        swapped = {**PINS, "8": "GND", "9": "VCC", "11": "IO0", "12": "IO2"}
        got = rules(self.esp(swapped), symbols=library(PINS), rule="PN-001")
        self.assertEqual([(f["severity"], f["components"]) for f in got], [("error", ["U1"])])
        self.assertIn("pin 8 is GND here and VCC", got[0]["summary"])
        self.assertFalse(rules(self.esp(PINS), symbols=library(PINS), rule="PN-001"))

    def test_a_wrong_pin_table_that_also_lacks_a_pin_is_said_once(self):
        lacking = {n: name for n, name in PINS.items() if n != "9"}
        self.assertEqual(len(rules(self.esp(lacking), symbols=library(PINS), rule="PN-004")), 1)
        swapped = {**lacking, "8": "GND", "11": "IO0", "12": "IO2"}
        self.assertEqual(len(rules(self.esp(swapped), symbols=library(PINS), rule="PN-001")), 1)
        self.assertFalse(rules(self.esp(swapped), symbols=library(PINS), rule="PN-004"))

    def test_another_package_says_nothing(self):
        swapped = {**PINS, "8": "GND", "9": "VCC"}
        self.assertFalse(rules(self.esp(swapped, footprint="mine:SO-12"), symbols=library(PINS), rule="PN-001"))

    def test_unknown_parts_are_listed_with_their_pins(self):
        got = rules(self.esp(PINS, value="ICM-42688-P"), symbols=library(PINS), rule="PN-002")
        self.assertEqual([f["severity"] for f in got], ["info"])
        self.assertIn("8 VCC", got[0]["description"])

    def test_processor_pins_from_kicad(self):
        lib = library(PINS, {"IO2": ["SPI4_MISO"], "IO0": ["SPI4_MOSI"]})
        def board(two, zero):      # noqa: E306
            nets = {i: (n, {"IO2": two, "IO0": zero}.get(n, f"N{i}"), "bidirectional") for i, n in PINS.items()}
            return rules(part("U1", "ic", nets, "ABC12349T", "mine:ABC", "mine:LQFP"), symbols=lib, rule="XP-004")
        self.assertEqual(len(board("RF_MOSI", "RF_MISO")), 1)
        self.assertFalse(board("RF_MISO", "RF_MOSI"))

    def test_a_longer_number_is_another_part(self):
        import kicad_symbols
        self.assertIsNone(kicad_symbols._fits("TPS63070", "TPS630701"))
        self.assertEqual(kicad_symbols._fits("TPS63070RNM", "TPS63070RNMR"), 1)


class UsbSupplyCapacitor(unittest.TestCase):
    def test_behind_a_diode(self):
        from schematic.system_analyses import analyze_usb_compliance
        usb = part("J1", "connector", {"1": ("VBUS", "VBUS"), "2": ("D-", "DM"), "3": ("D+", "DP"), "4": ("GND", "GND")}, "USB_B", "Connector:USB_B")
        def check(*names):      # noqa: E306
            diode = part("D1", "diode", {"1": (names[0], "+5V"), "2": (names[1], "VBUS")}, "SS14", "Device:D_Schottky")
            return analyze_usb_compliance(circuit(usb, diode, C("C1", "10uF", "+5V")), {})["connectors"][0]["checks"]["vbus_decoupling"]
        self.assertEqual([check("K", "A"), check("~", "~"), check("A", "K")], ["pass", "pass", "fail"])


class Connectors(unittest.TestCase):
    def test_which_footprints_are_connectors(self):
        from emc_rules import _connector_refs
        def is_one(ref, lib):      # noqa: E306
            return bool(_connector_refs([{"reference": ref, "value": "x", "library": lib}]))
        for ref, lib in (("X1", "Connector_Phoenix_MSTB:PhoenixContact_MSTBA"), ("X3", "Connector_BarrelJack:BarrelJack_Horizontal"), ("U4", "EasyEDA_connectors:TYPE-C-31-M-12"), ("J1", "x:y"), ("aJ2", "x:y"), ("U3", "proj:USB_C_Receptacle")):
            self.assertTrue(is_one(ref, lib), ref)
        for ref, lib in (("U1", "USB-LiDAR:QFN-16"), ("C3", "USB-LiDAR:C_0402"), ("TP5", "SparkFun-Connector:Pad")):
            self.assertFalse(is_one(ref, lib), ref)


if __name__ == "__main__":
    unittest.main()
