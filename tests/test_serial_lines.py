"""Gap 51: send and receive exchanged."""
import unittest

from circuit import J, R, chip, circuit
from gate_checks import _Wiring
from serial_lines import check_serial_lines


def rules(*parts):
    ctx = circuit(*parts)
    return [(f["rule_id"], sorted(f["components"])) for f in check_serial_lines(ctx, _Wiring(ctx))]


def bridge(tx, rx):
    return chip("U2", "CH340C", TXD=f"{tx}:output", RXD=f"{rx}:input", VCC="+5V:power_in", GND="GND:power_in")


CPU = chip("U1", "ATMEGA328P", more={"PD0/RXD": "A", "PD1/TXD": "B"}, VCC="+5V:power_in", GND="GND:power_in")


class Between(unittest.TestCase):
    def test_two_chips(self):
        self.assertEqual(rules(CPU, bridge(tx="A", rx="B")), [])
        self.assertEqual(rules(CPU, bridge(tx="B", rx="A")), [("XP-006", ["U1", "U2"])])

    def test_through_series_resistors(self):
        self.assertEqual(rules(CPU, bridge(tx="B2", rx="A2"), R("R1", "1k", "A", "A2"), R("R2", "1k", "B", "B2")), [("XP-006", ["U1", "U2"])])
        self.assertEqual(rules(CPU, bridge(tx="B2", rx="A2"), R("R1", "100k", "A", "A2"), R("R2", "100k", "B", "B2")), [])

    def test_one_line_right_says_nothing(self):
        self.assertEqual(rules(CPU, bridge(tx="A", rx="A")), [])

    def test_a_transceiver_goes_straight(self):
        can = lambda txd, rxd: chip("U2", "TJA1051", TXD=f"{txd}:input", RXD=f"{rxd}:output", CANH="H", CANL="L", VCC="+5V:power_in", GND="GND:power_in")     # noqa: E731
        bus = J("J1", "H", "L")
        self.assertEqual(rules(CPU, can("B", "A"), bus), [])
        self.assertEqual(rules(CPU, can("A", "B"), bus), [("XP-006", ["U1", "U2"])])
        self.assertEqual(rules(can("CAN_RX", "CAN_TX"), bus), [("XP-006", ["U2"])])           # only the net names say it
        self.assertEqual(rules(can("CAN_TX", "CAN_RX"), bus), [])


if __name__ == "__main__":
    unittest.main()
