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


if __name__ == "__main__":
    unittest.main()
