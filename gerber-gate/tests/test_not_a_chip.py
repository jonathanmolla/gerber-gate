"""Connectors and diodes that the designer named U or IC."""
import unittest

import circuit  # noqa: F401
from kicad_core.classify import classify_component

NUM = lambda n: [str(i + 1) for i in range(n)]  # noqa: E731


def kind(value, footprint, names, lib="lib:part", ref="U8"):
    return classify_component(ref, lib, value, False, footprint, in_bom=True, pins=None if names is None else [{"name": n} for n in names])


class Kinds(unittest.TestCase):
    def test_connectors(self):
        for value, fp, names in (
                ("SM06B-SRSS-TB(LF)(SN)", "lib:CONN-SMD_SM06B-SRSS-TB-LF-SN", NUM(8)),
                ("SM04B-SRSS-TB", "", NUM(6)),
                ("B2B-PH-K-S", "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", ["Pin_1", "Pin_2"]),
                ("HDR-1x4", "easyeda:HDR-TH_4P-P2.54-V-M", NUM(4)),
                ("MKDS-1,5-2", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2", NUM(2)),
                ("GH-2P", "easyeda:CONN-SMD_2P-P1.25", NUM(2) + ["EH1", "G1"]),
                ("U.FL", "easyeda:RF-SMD_U.FL-R-SMT", ["1", "2"]),
                ("TYPE-C-31-M-12", "easyeda:USB-C-SMD_TYPE-C-31-M-12", ["VBUS", "GND", "CC1", "CC2", "DP1", "DN1", "EH"]),
                ("USB", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12", ["VBUS", "D+", "D-", "GND"]),
                ("AFC01", "easyeda:FPC-SMD_P0.50-24P", NUM(24) + ["MP"])):
            with self.subTest(value):
                self.assertEqual(kind(value, fp, names), "connector")

    def test_diodes(self):
        self.assertEqual(kind("SS26_C5350986", "footprints:SMA_L4.3-W2.6-LS5.1-RD", ["K", "A"]), "diode")
        self.assertEqual(kind("SMBJ12A", "Diode_SMD:D_SMB", ["1", "2"]), "diode")
        self.assertEqual(kind("BAT54C", "Package_TO_SOT_SMD:SOT-23", ["A1", "A2", "K"], ref="IC3"), "diode")
        self.assertEqual(kind("BAV99", "x:SOT-23", ["K1", "A2", "K2A1"]), "diode")
        self.assertEqual(kind("SMAJ5.0CA", "x:SMA(DO-214AC)", ["A1", "A2"]), "diode")
        self.assertEqual(kind("BD2.7", "x:DO-41_BD2.7", ["+", "-"]), "diode")
        self.assertEqual(kind("red", "LED_SMD:LED_0603", ["1", "2"]), "led")
        self.assertEqual(kind("LED_RED", "LED_SMD:LED_0603", ["K", "A"]), "led")

    def test_chips_stay_chips(self):
        for value, fp, names, lib in (
                ("OLED 0.96", "Connector_PinHeader_2.54mm:PinHeader_1x04", ["GND", "VCC", "SCL", "SDA"], "lib:OLED"),
                ("USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6", ["I/O1", "GND", "I/O2", "I/O2", "VBUS", "I/O1"], "Power_Protection:USBLC6-2SC6"),
                ("LM4040DBZ-3", "Package_TO_SOT_SMD:SOT-23", ["K", "A"], "Reference_Voltage:LM4040DBZ-3"),
                ("LM4040", "x:SOT-23", ["K", "A"], "mine:LM4040"),
                ("TL431", "Package_TO_SOT_SMD:SOT-23", ["REF", "K", "A"], "mine:TL431"),
                ("USB7252C", "antmicro-footprints:VQFN-100", NUM(100), "lib:USB7252C"),
                ("CH340C", "Package_SO:SOIC-16", NUM(16), "lib:CH340C"),
                ("AMS1117", "Package_TO_SOT_SMD:SOT-223-3", NUM(3), "lib:AMS1117"),
                ("ESP32 module", "easyeda:HDR-TH_38P", ["3V3", "EN", "GND"], "lib:ESP32"),
                ("MB85RS64", "x:SOP-8", ["", "", "", "", "", "", "", ""], "lib:FRAM"),
                ("2.5V", "Package_TO_SOT_SMD:SOT-23", ["K", "A"], "Reference_Voltage:LM4040DBZ-2.5"),
                ("2.5V", "x:SOT-23", ["K", "A"], "mine:LM4040"),
                ("ZXRE4041DFTA", "x:SOT-23", ["K", "A"], "mine:ref"),
                ("AS385-2.5", "x:SOD-323", ["K", "A"], "mine:ref"),
                ("NSI45020AT1G", "Diode_SMD:D_SOD-123", ["K", "A"], "mine:ccr"),
                ("Unknown", "x:SOT-23", ["K", "A"], "mine:thing"),
                ("HLK-PM01", "easyeda:PWRM-TH_HLK-PM01", NUM(4), "lib:HLK-PM01"),
                ("R-78E5.0-1.0", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical", NUM(3), "lib:R-78E"),
                ("NEO-6M", "Connector_PinHeader_2.54mm:PinHeader_1x04", [""] * 4, "lib:NEO-6M"),
                ("SSD1306", "Connector_FFC-FPC:Hirose_FH12-30S", NUM(30), "lib:SSD1306"),
                ("SS49E", "Package_TO_SOT_SMD:SOT-23", NUM(3), "lib:SS49E"),
                ("RS1117-3.3", "x:SOT-223", NUM(3), "lib:RS1117-3.3"),
                ("0.96 OLED FPC", "easyeda:FPC-SMD_30P", NUM(30), "lib:OLED"),
                ("ESP32 socket", "Connector_PinSocket_2.54mm:PinSocket_2x19", NUM(38), "lib:ESP32"),
                ("Arduino Nano Connect", "Connector_PinHeader_2.54mm:PinHeader_1x15", NUM(30), "lib:Nano"),
                ("DC-DC", "x:DC-TH_B0505", NUM(4), "lib:B0505"),
                ("LM358", "", None, "lib:LM358")):
            with self.subTest(value):
                self.assertEqual(kind(value, fp, names, lib), "ic")

    def test_other_letters_are_left_alone(self):
        self.assertEqual(kind("SS26", "Diode_SMD:D_SMA", ["K", "A"], ref="D4"), "diode")
        self.assertEqual(kind("10k", "Connector_JST:x", NUM(2), ref="R4"), "resistor")


if __name__ == "__main__":
    unittest.main()
