"""Bootstrap, crystal and charge-pump capacitors, and charge-pump pins that need no supply."""
import unittest

from circuit import C, J, L, R, chip, circuit, part
from gate_checks import run_gate_checks
from schematic.pipeline import detect_topologies
from signal_detectors import audit_power_pin_dc_paths


def found(*parts):
    ctx = circuit(*parts)
    top = detect_topologies(ctx)
    return [(f["rule_id"], f["severity"]) for f in run_gate_checks(ctx, top["power_regulators"], top["crystal_circuits"]) if f["rule_id"].startswith("HP") and f["rule_id"] != "HP-008"]      # these small circuits have no capacitors at their supplies


def buck(*more, boot="BOOT", value="TPS54821"):
    return (chip("U1", value, VIN="+12V:power_in", SW="SW:output", FB="FB:input", GND="GND:power_in", more={boot: "BT:passive"}), L("L1", "SW", "+5V"), C("C1", "22uF", "+5V"),
            R("R1", "10k", "+5V", "FB"), R("R2", "1.37k", "FB", "GND"), *more)


def driver(*more):
    return (chip("U1", "DRV8874", VM="+12V:power_in", GND="GND:power_in", CPH="A:power_in", CPL="B:power_in", VCP="V:power_in"), *more)


class HelperParts(unittest.TestCase):
    def test_bootstrap(self):
        for boot in ("BOOT", "BST", "VBST", "CBOOT"):
            self.assertEqual(found(*buck(C("C2", "100nF", "BT", "SW"), boot=boot)), [], boot)
            self.assertEqual(found(*buck(boot=boot)), [("HP-001", "error")], boot)
        self.assertEqual(found(*buck(R("R3", "10", "BT", "X"), C("C2", "100nF", "X", "SW"))), [])
        self.assertEqual(len(found(*buck(C("C2", "100nF", "BT", "GND")))), 1)

    def test_other_bootstrap_names(self):
        for boot in ("BS", "CB", "BOOST"):
            self.assertEqual(found(*buck(C("C2", "100nF", "BT", "SW"), boot=boot)), [], boot)
            self.assertEqual(found(*buck(boot=boot)), [("HP-001", "error")], boot)
        self.assertEqual(found(*buck(part("D1", "diode", {"1": ("K", "BT"), "2": ("A", "+5V")}))), [("HP-001", "error")])
        self.assertEqual(found(chip("U1", "SSD1306", BS="X:input", SW="Y")), [])

    def test_gate_driver(self):
        for boot, node in (("VB", "VS"), ("HB", "HS"), ("BST_A", "SH_A")):
            fet = part("Q1", "transistor", {"1": ("G", "HO"), "2": ("D", "+12V"), "3": ("S", "OUT")})
            u = chip("U1", "IR2104", VCC="+12V:power_in", HO="HO", more={boot: "BT", node: "OUT"})
            self.assertEqual(found(u, fet), [("HP-001", "error")], boot)
            self.assertEqual(found(u, fet, C("C1", "100nF", "BT", "OUT")), [], boot)

    def test_description_does_not_make_a_processor(self):
        u, *rest = buck()
        self.assertEqual(found({**u, "description": "Buck converter, fast transient response, for ESP32"}, *rest), [("HP-001", "error")])

    def test_boot_pin_that_is_no_bootstrap(self):
        self.assertEqual(found(chip("U1", "STM32F103", BOOT0="BT:input", SW="SW"), L("L1", "SW", "+3V3")), [])
        self.assertEqual(found(chip("U1", "PMIC", BOOT_A="X:input", SW_A="Y:output", BOOT_B="P:input", SW_B="Q:output"), L("L1", "Q", "+5V"), C("C1", "100nF", "P", "Q")), [])

    def crystal(self, a, b, value="12MHz"):
        return found(part("Y1", "crystal", {"1": ("1", "X1"), "2": ("2", "X2")}, value), chip("U1", "RP2040", XIN="X1:input", XOUT="X2:output"), C("C1", a, "X1"), C("C2", b, "X2"))

    def test_crystal(self):
        self.assertEqual(self.crystal("30pF", "30pF"), [])
        self.assertEqual(self.crystal("12pF", "15pF"), [])
        self.assertEqual(self.crystal("300pF", "30pF"), [("HP-002", "warning")])
        self.assertEqual(self.crystal("100pF", "100pF"), [("HP-002", "warning")])
        self.assertEqual(self.crystal("300pF", "30pF", "crystal"), [("HP-002", "warning")])

    def test_charge_pump(self):
        good = C("C1", "22nF", "A", "B"), C("C2", "100nF", "V", "+12V")
        self.assertEqual(found(*driver(*good)), [])
        self.assertEqual(found(*driver(good[1])), [("HP-003", "error")])
        self.assertEqual(found(*driver(good[0])), [("HP-003", "error")])
        self.assertEqual(found(chip("U1", "MCP6562", more={"C1+": "A:input", "C1-": "B:input"}), J("J1", "A", "B")), [])
        self.assertEqual(found(chip("U1", "MCU", more={"C1+": "A:input", "C1-": "B:input"})), [])

    def test_charge_pump_parts(self):
        pins = {"C1+": "A", "C1-": "B", "C2+": "P", "C2-": "Q"}
        self.assertEqual(found(chip("U1", "MAX3232", more=pins)), [("HP-003", "error")] * 2)
        self.assertEqual(found(chip("U1", "MAX3232", more=pins), C("C1", "100nF", "A", "B"), C("C2", "100nF", "P", "Q")), [])
        self.assertEqual(found(chip("U1", "TLV3702", more=pins), J("J1", "A", "B")), [])
        self.assertEqual(found(chip("U1", "TMC2209", CPO="A", CPI="B", VCP="V")), [("HP-003", "error")] * 2)
        self.assertEqual(found(chip("U1", "DRV8833", VCP="V")), [("HP-003", "error")])

    def test_charge_pump_pins_need_no_supply(self):
        path = lambda *p: [f["summary"] for f in audit_power_pin_dc_paths(circuit(*p))]
        self.assertEqual(path(*driver(C("C1", "22nF", "A", "B"), C("C2", "100nF", "V", "+12V"))), [])


if __name__ == "__main__":
    unittest.main()
