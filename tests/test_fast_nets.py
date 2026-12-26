"""Which nets count as fast, and what GP-001 and RP-001 say about the others."""
import unittest

import circuit  # noqa: F401  (sets the import path)
from emc_rules import _is_clock_net, _is_high_speed_net, _split_crossing_findings, check_clock_near_connector, check_layer_transition_stitching, check_return_path_coverage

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
    return check_return_path_coverage({"return_path_continuity": [{"net": name, "reference_plane_coverage_pct": coverage, "total_trace_mm": more.pop("mm", 40)}], **more})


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
        self.assertIn("SERVO_1 (40% covered over 40 mm)", got[0]["description"])

    def test_short_gap(self):
        """Gap 21: only the length without a plane counts, against how fast the signal is."""
        for mm, want in ((6, "info"), (12, "warning"), (40, "error")):                 # 60% of it has no plane
            self.assertEqual([f["severity"] for f in gaps("SPI1_SCK", 40, mm=mm)], [want], mm)
            self.assertEqual([f["severity"] for f in gaps("HDMI_D0_P", 40, mm=mm)], ["error"], mm)
        self.assertIn("SPI1_SCK (3.6 of 6.0 mm)", gaps("SPI1_SCK", 40, mm=6)[0]["description"])
        plug = [{"reference": "J1", "library": "Connector:HDMI_A", "pad_nets": {"1": {"net": "D_P", "pin": "1"}}}]
        self.assertEqual([[f["severity"] for f in gaps("D_P", 40, mm=6, footprints=p)] for p in (plug, [])], [["error"], ["info"]])

    def test_very_fast_names(self):
        for n in ("/DDR3/DQ0", "DQS0_P", "/DDR3/CK_P", "PETp0", "PERn3", "HSO0_P", "SSRXP", "SS_TXP", "USB3_SS_TX_P", "/USB3/TX1+", "/DSI/D0+", "DP_ML0_P", "DP0_TX0_P", "REFCLK+", "JESD204_TX0_P",
                  "SERDES_TX_P", "MGT_TX0_P", "XFI_TX_P", "RF_OUT", "HDMI_D0_P"):
            self.assertEqual([f["severity"] for f in gaps(n, 0, mm=2)], ["error"], n)
        for n in ("/M.2/SPI_SCK", "/M.2/USB_D-", "SUSCLK", "CSI_MCLK", "/M.2/SDIO_CLK", "USB_DP", "CK_P", "QSPI_DQ0", "SPI_SS", "RF_DATA", "RF433_DATA", "PCIE_CLKREQ#", "PCIE_PRSNT#", "DDR_SA0", "XFI_LOS", "RELAY_ANT1", "D1+", "D1_P"):
            self.assertEqual([f["severity"] for f in gaps(n, 0, mm=2)], ["info"], n)

    def test_memory_data(self):
        def memory(*pins):
            return [{"reference": "U1", "pad_nets": {str(i): {"net": n, "pin": n} for i, n in enumerate(pins)}}]
        self.assertEqual([f["severity"] for f in gaps("DQ0", 0, mm=2, footprints=memory("DQ0", "DQS_P"))], ["error"])
        self.assertEqual([f["severity"] for f in gaps("DQ0", 0, footprints=memory("DQ0", "WE"))], ["info"])      # slow memory

    def test_antenna_behind_its_matching_network(self):
        aerial = {"reference": "AE1", "library": "RF_Antenna:x", "connected_nets": ["Net-(AE1-A)", "GND"]}
        match = {"reference": "C1", "connected_nets": ["Net-(AE1-A)", "Net-(C1-Pad2)"]}
        shunt = {"reference": "L1", "connected_nets": ["Net-(AE1-A)", "GND"]}
        for net in ("Net-(AE1-A)", "Net-(C1-Pad2)"):
            self.assertEqual([f["severity"] for f in gaps(net, 0, mm=4, footprints=[aerial, shunt, match])], ["error"], net)
        self.assertEqual([f["severity"] for f in gaps("Net-(C1-Pad2)", 0, mm=4, footprints=[match])], ["info"])
        trigger = [{"reference": "J1", "library": "Connector:SMA", "connected_nets": ["TRIG", "GND"]}, {"reference": "R1", "value": "10k", "connected_nets": ["TRIG", "PA0"]}]
        self.assertEqual([f["severity"] for f in gaps("PA0", 0, mm=4, footprints=trigger)], ["info"])

    def test_odd_data(self):
        for entry in ({"net": None}, {"net": 5, "reference_plane_coverage_pct": 10}, {"net": "SPI_SCK", "reference_plane_coverage_pct": 10, "total_trace_mm": None}):
            check_return_path_coverage({"return_path_continuity": [entry]})

    def test_clock_at_its_own_connector(self):
        """Gap 14"""
        def near(conn_net, *parts):
            pcb = {"nets": {"1": "/SWCLK"}, "tracks": {"segments": [{"net": 1, "x1": 0, "y1": 0, "x2": 2, "y2": 0}]},
                   "footprints": [{"reference": "J1", "library": "Conn", "value": "", "x": 5, "y": 0, "pad_nets": {"1": {"net": conn_net}}}, *parts]}
            return [f["components"] for f in check_clock_near_connector(pcb, net_id_map={1: "/SWCLK"})]
        series = {"reference": "R1", "connected_nets": ["/SWCLK", "OUT"]}
        self.assertEqual([near("/SWCLK"), near("OUT", series)], [[], []])
        self.assertEqual([near("/DATA"), near("OUT")], [[["J1"]]] * 2)
        self.assertEqual(near("GND", {"reference": "R1", "connected_nets": ["/SWCLK", "GND"]}), [["J1"]])
        pull_up, unfitted = dict(series, value="10k"), dict(series, value="33", dnp=True)
        self.assertEqual([near("OUT", pull_up), near("OUT", unfitted)], [[["J1"]]] * 2)
        two = [{"reference": "R1", "value": "33", "connected_nets": ["/SWCLK", "N"]}, {"reference": "C1", "value": "100n", "connected_nets": ["N", "OUT"]}]
        pack = {"reference": "RN1", "value": "33", "pad_nets": {str(i): {"net": {1: "/SWCLK", 8: "OUT"}.get(i, f"X{i}")} for i in range(1, 9)}}
        self.assertEqual([near("OUT", *two), near("OUT", pack), near("X7", pack)], [[], [], [["J1"]]])
        near("OUT", {"reference": None, "connected_nets": [1, 2]}, {"reference": "R1", "connected_nets": [1, 2]})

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
