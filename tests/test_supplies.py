"""Supplies recognised from the circuit itself, on small made-up boards. Each rule has a board where it must not fire."""
import unittest

from boards import board, zone
from pcbverify import auto
from test_analyse import load

GND = zone([(-5, 30), (60, 30), (60, 40), (-5, 40)], net="GND")


def part(ref, value, *pins, lib="t:t", y=10):
    """pins: "number net name role"; the last two may be left out."""
    rows = [(p.split() + ["", ""])[:4] for p in pins]
    pads = "".join(f' (pad "{n}" smd rect (at {k} 0) (size .5 .5) (layers "F.Cu") (net "{net}") (pinfunction "{name}") (pintype "{role}") (uuid "{ref}{n}{k}"))' for k, (n, net, name, role) in enumerate(rows))
    return f'(footprint "{lib}" (layer "F.Cu") (at 10 {y}) (property "Reference" "{ref}") (property "Value" "{value}"){pads})\n'


def two(ref, value, a, b, **k):
    return part(ref, value, f"1 {a}", f"2 {b}", **k)


def facts(*body, **k):
    return auto.Facts(load(board("".join(body) + GND)), **k)


class Roles(unittest.TestCase):
    def test_pin_roles_are_read(self):
        b = load(board(part("U1", "chip", "1 A VIN power_in", "2 B OUT power_out+no_connect", "3 C X")))
        self.assertEqual(b.info["U1"]["roles"], {"1": "power_in", "2": "power_out", "3": ""})


def buck(sw="PH_1", value="TPS54821RHLR", coil="L1"):
    """12 V from J1, a converter chip with its coil, and 5 V to J2. Nothing but the name of its pin tells which net switches."""
    return (two("J1", "in", "12V", "GND", y=2) + part("U1", value, "1 12V VIN", "2 GND GND", f"3 PHASEA {sw}", "4 FBK VSENSE")
            + two(coil, "3.3uH", "PHASEA", "+5V", y=14) + two("C1", "22uF", "+5V", "GND", y=16) + two("C2", "10uF", "12V", "GND", y=17)
            + two("R1", "10k", "+5V", "FBK", y=18) + two("R2", "1.91k", "FBK", "GND", y=19) + two("J2", "out", "+5V", "GND", y=20))


class Regulators(unittest.TestCase):
    def test_a_switching_pin_may_be_numbered(self):
        for name in ("PH_1", "SW", "LX2", "PHASE", "VSW", "SW_A"):
            f = facts(buck(name))
            self.assertEqual((f.regs["U1"]["source"], f.rails["+5V"]["source"]), ("L1.2", "L1.2"), name)

    def test_a_debug_pin_is_no_switching_pin(self):
        for name in ("SWDIO", "SWCLK", "PHY"):
            self.assertEqual(facts(buck(name)).regs, {}, name)

    def test_a_converter_and_an_amplifier_are_no_regulators(self):
        """A regulator takes its power through a pin called IN. A part that calls it VDD uses the power itself."""
        for pin in ("VDD", "V+"):
            f = facts(part("U1", "DAC8552IDGKR", f"1 +3V3 {pin}", "2 SET VOUT", "3 GND GND", "4 A DIN"))
            self.assertEqual(f.regs, {}, pin)
        self.assertEqual(facts(part("U1", "BUF1", "1 A IN input", "2 B OUT output", "3 GND GND")).regs, {})
        self.assertEqual(facts(part("U1", "LDO", "1 A IN", "2 B OUT", "3 GND GND")).regs["U1"]["source"], "U1.2")

    def test_pin_roles_show_a_large_power_switch(self):
        pins = ["1 A IN power_in", "2 B OUT power_out", "3 GND GND", *(f"{k} N{k} X{k}" for k in range(4, 13))]
        self.assertEqual(facts(part("U1", "chip", *pins)).regs["U1"]["out"], "B")
        self.assertEqual(facts(part("U1", "chip", *(p.replace("power_out", "output") for p in pins))).regs, {})


if __name__ == "__main__":
    unittest.main()
