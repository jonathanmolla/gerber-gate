"""Gap 26: a supply that comes in at a connector or through a part in series has a source."""
import unittest

from circuit import C, D, J, L, R, chip, circuit, part
from signal_detectors import audit_rail_sources

REG = chip("U9", "REG", VIN="+12V:power_in", VOUT="+3V3:power_out")


def fuse(ref, a, b):
    return part(ref, "fuse", {"1": ("~", a), "2": ("~", b)}, "1A")


def found(*parts, net="+5V", rails=("GND", "+3V3", "+5V", "+12V", "VBUS", "VCC", "3V3", "5V")):
    load = chip("U1", "X", VDD=net + ":power_in")
    return [(f["severity"], f["summary"]) for f in audit_rail_sources(circuit(load, *parts, rails=set(rails)))
            if f["nets"][0] == net]


class SupplySource(unittest.TestCase):
    def only(self, severity, *parts, **kw):
        got = found(*parts, **kw)
        self.assertEqual([s for s, _ in got], [severity], got)
        return got[0][1]

    def test_nothing_feeds_it(self):
        self.only("warning")
        self.only("warning", C("C1", "1u", "+5V"), R("R1", "10k", "+5V", "SIG"), chip("U2", "MCU", PA0="SIG"))
        self.only("warning", fuse("F1", "+5V", "DEAD"))
        self.only("warning", L("L1", "+5V", "VCC"), chip("U2", "Y", VDD="VCC:power_in"))

    def test_connector_and_battery(self):
        self.assertIn("J1", self.only("info", J("J1", "+5V", "GND")))
        self.assertIn("J1 - F1", self.only("info", J("J1", "VBUS", "GND"), fuse("F1", "VBUS", "+5V")))
        self.only("info", part("BT1", "battery", {"1": ("+", "+5V"), "2": ("-", "GND")}))

    def test_diode_direction(self):
        self.only("info", J("J1", "VBUS"), D("D1", "VBUS", "+5V"))
        self.only("warning", J("J1", "VBUS"), D("D1", "+5V", "VBUS"))

    def test_transistor_gate_is_no_path(self):
        fet = lambda s, d, g: part("Q1", "transistor", {"1": ("G", g), "2": ("S", s), "3": ("D", d)}, "AO3401")
        self.only("info", J("J1", "VBUS"), fet("+5V", "VBUS", "GND"))
        self.only("warning", J("J1", "VBUS"), fet("X", "Y", "+5V"))
        self.only("warning", J("J1", "VBUS"), fet("+5V", "Y", "VBUS"))

    def test_coil_of_the_chip(self):
        self.only("info", L("L1", "+5V", "SW"), chip("U2", "BUCK", LX="SW:passive", VIN="+12V:power_in"))
        self.only("warning", L("L1", "+5V", "SW"), chip("U2", "MT3608", LX="SW:passive", IN="+5V:power_in"))      # a boost converter
        self.only("warning", L("L1", "+5V", "N"), chip("U2", "MCU", PA0="N:output", VDD="+3V3:power_in"))

    def test_clamps_and_outputs_feed_nothing(self):
        mcu = chip("U2", "MCU", PA0="SIG", VDD="+3V3:power_in")
        self.only("warning", J("J1", "SIG", "GND"), D("D1", "SIG", "+5V"), mcu)
        self.only("warning", J("J1", "SIG", "GND"), part("D1", "diode", {"1": ("A", "GND"), "2": ("K", "+5V"), "3": ("COM", "SIG")}, "BAT54S"), mcu)
        self.only("warning", R("R1", "0", "+5V", "N"), chip("U3", "MCU", PA1="N:output"))

    def test_solder_jumpers(self):
        def jumper(kind, a, b, c):
            return part("JP1", "jumper", {"1": ("A", a), "2": ("C", b), "3": ("B", c)}, lib="Jumper:SolderJumper_3_" + kind)
        self.only("warning", J("J1", "VBUS"), jumper("Open", "VBUS", "+5V", "N"))
        self.only("info", J("J1", "VBUS"), jumper("Bridged12", "VBUS", "+5V", "N"))
        self.only("warning", J("J1", "VBUS"), jumper("Bridged12", "N", "VBUS", "+5V"))

    def test_forgotten_regulator(self):
        usb = J("J1", "VBUS", "GND", value="USB_C_Receptacle")
        self.assertIn("J2", self.only("warning", usb, J("J2", "3V3", "GND", "SDA"), net="3V3"))
        self.only("info", usb, J("J2", "3V3", "VBUS", "GND"), net="3V3")          # a module header that carries both
        self.only("info", J("J2", "3V3", "GND"), net="3V3")
        self.only("info", usb, J("J2", "3V3", "GND", *(f"IO{i}" for i in range(20))), net="3V3")      # a module header
        self.only("info", usb, J("J2", "3V3", "+5V", "GND"), net="3V3")
        self.only("info", J("J1", "VBUS", "GND", value="USB_A"), J("J2", "3V3", "GND"), net="3V3")

    def test_relay_contacts_do_not_feed_its_coil(self):
        relay = part("K1", "relay", {"1": ("1", "+5V"), "2": ("2", "COIL"), "3": ("3", "OUT"), "4": ("4", "N")})
        self.only("warning", relay, D("D1", "COIL", "+5V"), J("J2", "OUT"))
        self.only("warning", part("K1", "relay", {"A1": ("~", "+5V"), "A2": ("~", "COIL"), "11": ("~", "OUT")}), J("J2", "OUT"))
        self.only("info", part("K1", "relay", {"A1": ("~", "N"), "A2": ("~", "GND"), "11": ("~", "OUT"), "14": ("~", "+5V")}), J("J2", "OUT"))

    def test_a_node_named_after_a_supply(self):
        for net in ("12V_BOOT", "5V_PHASE", "3V3_MODE2", "CHASSIS"):
            node = circuit(chip("U1", "TPS", A=f"{net}:passive"), C("C1", "100n", net, "SW"), rails={"GND", net})
            self.assertEqual(audit_rail_sources(node), [], net)
        self.assertEqual(self.only("warning", net="5V_SW")[:5], "5V_SW")        # a chip takes its supply from it

    def test_raw_input_with_a_supervisor_on_it(self):
        self.only("info", J("J1", "DCIN", "GND"), D("D1", "DCIN", "+5V"), chip("U2", "TPS3808", SENSE="DCIN:input"))

    def test_same_voltage_under_two_names(self):
        self.assertIn("+3V3", self.only("warning", REG, J("J1", "3V3"), net="3V3"))
        self.only("warning", REG, J("J1", "VDD_3V3"), net="VDD_3V3", rails=("GND", "+3V3", "+12V", "VDD_3V3"))
        self.only("info", REG, J("J1", "+5V"))

    def test_unfitted_fuse(self):
        f = fuse("F1", "VBUS", "+5V")
        f["dnp"] = True
        self.only("warning", J("J1", "VBUS"), f)


if __name__ == "__main__":
    unittest.main()
