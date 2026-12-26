"""Gap 49: wires joined by mistake."""
import unittest

from circuit import C, D, J, LED, R, chip, circuit, part
from gate_checks import _Wiring
from joined_nets import check_joined_nets


def said(*parts, names=None):
    ctx = circuit(*parts)
    for net, labels in (names or {}).items():
        ctx.nets[net]["labels"] = [{"name": n, "type": "label"} for n in labels]
    return [(f["rule_id"], f["severity"], f["summary"]) for f in check_joined_nets(ctx, _Wiring(ctx))]


def fet(g, s, d, value="IRF4905"):
    return part("Q1", "transistor", {"1": ("G", g), "2": ("D", d), "3": ("S", s)}, value)


class Shorted(unittest.TestCase):
    def test_both_ends_on_one_net(self):
        self.assertEqual(said(LED("D1", "GND", "GND"), J("J1", "GND", "A")), [("NT-004", "error", "Both ends of D1 (LED) are on one net, GND")])
        self.assertEqual(said(R("R1", "10k", "A", "A"), R("R2", "10k", "A", "A"), J("J1", "A", "B")), [("NT-004", "error", "Both ends of R1, R2 are on one net, A")])
        self.assertEqual(said(D("D1", "A", "B"), C("C1", "1u", "A"), J("J1", "A", "B")), [])

    def test_a_link_and_a_part_that_is_not_fitted(self):
        self.assertEqual(said(R("R1", "0R", "A", "A"), J("J1", "A", "B")), [])
        self.assertEqual(said(part("R1", "resistor", {"1": ("~", "A"), "2": ("~", "A")}, "10k", dnp=True), J("J1", "A", "B")), [])

    def test_transistors(self):
        around = (R("R1", "10k", "G", "+12V"), J("J1", "OUT", "+12V", "G"))
        self.assertEqual(said(fet("G", "+12V", "G"), *around), [("NT-004", "warning", "Possible: gate and drain of Q1 (IRF4905) are on one net, G")])
        self.assertEqual(said(fet("+12V", "+12V", "OUT"), *around), [("NT-004", "error", "Possible: gate and source of Q1 (IRF4905) are on one net, +12V")])
        self.assertEqual(said(fet("G", "+12V", "OUT"), *around), [])
        npn = part("Q1", "transistor", {"1": ("B", "G"), "2": ("E", "OUT"), "3": ("C", "G")}, "BC847")
        self.assertEqual(said(npn, *around), [])                                                          # used as a diode

    def test_a_transistor_that_is_not_used(self):
        self.assertEqual(said(fet("GND", "GND", "GND"), J("J1", "GND", "A")), [])


class Names(unittest.TestCase):
    def two(self, a, b):
        return said(chip("U1", "X", A="N"), chip("U2", "Y", B="N"), names={"N": [a, b]})

    def test_two_signals(self):
        self.assertEqual(self.two("USB_MUX_SEL", "XMOS_USB_DP"), [("NT-005", "warning", "Possible: USB_MUX_SEL and XMOS_USB_DP are one net")])
        self.assertEqual([r[1] for r in self.two("HVN", "LO_N")], ["warning"])
        for a, b in (("HSPI_MISO", "HSPI_MOSI"), ("I2C_SDA", "I2C_SCL"), ("USB_DP", "USB_DM"), ("DBG_TX", "DBG_RX")):
            self.assertEqual([r[:2] for r in self.two(a, b)], [("NT-005", "error")], a)

    def test_one_signal_with_two_names(self):
        for a, b in (("GND", "AGND"), ("GND", "EPAD"), ("PC10", "AMUTEO"), ("GPIO_15", "USER_IO_3"), ("IN3+", "SIG3+"), ("VC.N1", "VOUT.N1"), ("USB2.D+", "USBH.D+"), ("CAM.SDA", "SDA"),
                     ("FUEL_MON", "FUEL_MON_R"), ("VDD", "VS_Power"), ("USB_VBUSSENSE", "VIN"), ("TP_CHRG", "D2_ANODE"), ("RP2350{slash}43B", "RUN"), ("SAI1_MCLK", "MCLK")):
            self.assertEqual(self.two(a, b), [], (a, b))


if __name__ == "__main__":
    unittest.main()
