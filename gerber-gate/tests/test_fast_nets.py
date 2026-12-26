"""Which nets count as fast, and what GP-001 and RP-001 say about the others."""
import unittest

import circuit  # noqa: F401  (sets the import path)
from emc_rules import _is_clock_net, _is_high_speed_net, _split_crossing_findings, check_layer_transition_stitching, check_return_path_coverage

FAST = ["/MCU/USB.D+", "USB_DP", "SPI1_SCK", "/x/QSPI.MOSI_IO0", "Net-(U10-XTAL1_IN)", "Net-(Y1-OSC_IN)", "/Ethernet/RMII.TXD0", "HDMI_D0_P", "LPDDR4_DQ0",
        "/CLKIN/EXTAL", "ETH_TX_P", "RF_OUT", "CLK10MHz", "MCLK2", "SDRAM_D3", "PCLK",
        "D+", "/USB/D_P", "CH340_D-", "OTG_FS_DP", "UD+", "Net-(J1-D+-PadA6)", "GPIO19/USB_D-", "USB_GPIO19_DN", "USB3_TX_P", "TXP", "TD_N", "MDI0_P", "MDIP0", "TPOUT+", "RMII_TX_EN", "CFG_SCK",
        "CONFIG_CLK", "SD_CMD", "SD_D0", "FLASH_IO0", "SIO3", "RFOUT", "LNA_IN", "25MHZ", "25M_OUT", "Net-(Y1-Pad1)", "DCMI_D0", "CSI_D0_P", "/LED/SCK", "/MCU/JTAG.TCK", "OLED_SCK", "OLED_MOSI", "AMOLED_CLK", "ENC_MOSI"]
SLOW = ["/ADDR_0", "ADDRESS", "USB_BOOT", "USB.ID", "USB_GPIO_INT", "USB_GPIO_OUT1", "ETH_LED1", "Net-(USB1-CC1)", "/USB/RESET", "/Clocks/LED1", "PULSE_IN", "FALSE_A", "METHOD",
        "~{QSPI_CS0}", "CLK_EN", "ETH_RST_N", "Net-(J1-SHIELD)", "S1", "SERVO_1", "USB_VBUS", "FLASH_PWR", "PERFORM", "SPINDLE",
        "HDMI_SCL", "HDMI_CEC_A", "HDMI_HPD", "USB_RTS", "UART_USB_TXD", "USB_UART_RX", "USBTX", "USB{slash}TXD", "USB_REXT", "USB_PRTPWR1", "USB_RXLED", "ETH_RSET", "ETH_LEDACT", "ETH_3V3",
        "Net-(U5-ETH_1V8)", "HDMI_+5V", "DDR_VREF", "CLK_3V3", "USB5V", "USBVCC", "VUSB", "USB_V+", "ETH_CHASSIS", "ENC_CLK", "PS2_CLK", "I2C_SCK", "SMBCLK", "CLOCKWISE", "PCIE_~{PERST}",
        "SDIO_CD", "LVDS_BL_PWM", "SPI_DC", "SDA_X", "TX", "RXD", "MODE_D", "GPIO12", "LED_D1", "HX_SCK", "TM_CLK", "DS1302_CLK", "USB_D_PULLUP", "RGBLED_CLK"]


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

    def test_pin_names_with_a_pad_suffix(self):
        for pin, net, sure in (("D+_A6", "N1", "error"), ("XIN", "N1", "error"), ("TD+", "N1", "error"), ("SCK", "SDA", "info"), ("PA5", "N1", "info")):
            part = [{"reference": "J1", "pad_nets": {"1": {"net": net, "pin": pin}}}]
            self.assertEqual([f["severity"] for f in gaps(net, 40, footprints=part)], [sure], pin)

    def test_split_crossing_of_a_net_known_by_its_pin(self):
        change = {"net": "N1", "net_a": "+3V3", "net_b": "+5V", "reference_layer": "In1.Cu", "x": 1, "y": 1, "sample_points": []}
        for pin, n in (("D+", 1), ("PA5", 0)):
            pcb = {"reference_plane_changes": [change], "footprints": [{"reference": "J1", "pad_nets": {"1": {"net": "N1", "pin": pin}}}]}
            self.assertEqual(len(_split_crossing_findings(pcb, set())), n, pin)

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
