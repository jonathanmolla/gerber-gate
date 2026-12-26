"""Which nets count as fast, and what GP-001 and RP-001 say about the others."""
import unittest

import circuit  # noqa: F401  (sets the import path)
from emc_rules import _is_clock_net, _is_high_speed_net, check_layer_transition_stitching, check_return_path_coverage

FAST = ["/MCU/USB.D+", "USB_DP", "SPI1_SCK", "/x/QSPI.MOSI_IO0", "Net-(U10-XTAL1_IN)", "Net-(Y1-OSC_IN)", "/Ethernet/RMII.TXD0", "HDMI_D0_P", "LPDDR4_DQ0",
        "/CLKIN/EXTAL", "ETH_TX_P", "RF_OUT", "CLK10MHz", "MCLK2", "SDRAM_D3", "PCLK"]
SLOW = ["/ADDR_0", "ADDRESS", "USB_BOOT", "USB.ID", "USB_GPIO_INT", "USB_GPIO_OUT1", "ETH_LED1", "Net-(USB1-CC1)", "/USB/RESET", "/Clocks/LED1", "PULSE_IN", "FALSE_A", "METHOD",
        "~{QSPI_CS0}", "CLK_EN", "ETH_RST_N", "Net-(J1-SHIELD)", "S1", "SERVO_1", "USB_VBUS", "FLASH_PWR", "PERFORM", "SPINDLE"]


def gaps(name, coverage, **more):
    return check_return_path_coverage({"return_path_continuity": [{"net": name, "reference_plane_coverage_pct": coverage, "total_trace_mm": 20}], **more})


def vias(*names, **more):
    return check_layer_transition_stitching({
        "nets": {"1": "GND"}, "board_outline": {"bounding_box": {"width": 50, "height": 50}}, "vias": {"vias": [{"net": 1, "x": 90, "y": 90}, {"net": 2, "x": 10, "y": 10}]},
        "layer_transitions": [{"net": n, "copper_layers": ["F.Cu", "B.Cu"], "via_positions": [{"x": 10, "y": 10}]} for n in names], "zones": [], **more})


class FastNets(unittest.TestCase):
    def test_names(self):
        for n in FAST:
            with self.subTest(n):
                self.assertTrue(_is_high_speed_net(n))
        for n in SLOW:
            with self.subTest(n):
                self.assertFalse(_is_high_speed_net(n) or _is_clock_net(n))

    def test_plane_gap(self):
        self.assertEqual([f["severity"] for f in gaps("USB_DP", 40)], ["error"])
        got = gaps("SERVO_1", 40)
        self.assertEqual([(f["severity"], f["nets"]) for f in got], [("info", ["SERVO_1"])])
        self.assertIn("SERVO_1 (40% covered over 20 mm)", got[0]["description"])

    def test_pin_name_tells(self):
        part = [{"reference": "U1", "pad_nets": {"1": {"net": "DATA_A", "pin": "D+"}, "2": {"net": "X7", "pin": "PA5/SPI1_SCK"}}}]
        self.assertEqual([f["severity"] for f in gaps("DATA_A", 40, footprints=part)], ["error"])
        self.assertEqual([f["severity"] for f in gaps("X7", 40, footprints=part)], ["info"])

    def test_layer_changes_make_one_finding_each_kind(self):
        got = vias("SPI_SCK", "USB_DP", "LED1", "S2")
        self.assertEqual([(f["severity"], f["nets"]) for f in got], [("warning", ["SPI_SCK", "USB_DP"]), ("info", ["LED1", "S2"])])

    def test_named_pair_is_fast(self):
        pcb = {"nets": {"1": "GND"}, "vias": {"vias": [{"net": 1, "x": 90, "y": 90}]}, "zones": [],
               "layer_transitions": [{"net": "A_P", "copper_layers": ["F.Cu", "B.Cu"], "via_positions": [{"x": 1, "y": 1}]}]}
        got = check_layer_transition_stitching(pcb, {"design_analysis": {"differential_pairs": [{"positive": "A_P", "negative": "A_N"}]}})
        self.assertEqual([f["severity"] for f in got], ["warning"])


if __name__ == "__main__":
    unittest.main()
