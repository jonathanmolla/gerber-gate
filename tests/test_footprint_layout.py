"""XV-007 and XV-008: where the pads lie, against the module or package that has to fit on them. PN-007: the package that a part number stands for."""
import os
import unittest
from pathlib import Path
from unittest import mock

from circuit import R, chip, circuit, part
import footprint_layout
import kicad_symbols
from footprint_layout import check_modules, check_numbering, layouts, tokens
from packages import check_packages, kinds
from gate_checks import _Wiring


def named(name):
    return next(x for x in layouts() if x["name"].startswith(name))


def board(layout, row=None, mirror=False, turned=False, layer="F.Cu", angle=0, library="x:Module", kind="through_hole"):
    """(pins, footprint) of a module drawn from its layout: left row 1..n, right row onwards."""
    row, pins, at = row or layout["row_mm"], {}, {}
    for side, names in enumerate((layout["left"], layout["right"])):
        for i, name in enumerate(names):
            n = str(len(pins) + 1)
            pins[n] = name.partition("|")[0]
            x, y = row * side, 2.54 * ((len(names) - 1 - i if turned else i) + layout.get("right_starts", 0) if side else i)
            x = -x if mirror != (layer == "B.Cu") else x
            at[n] = [100 + y, 50 - x] if angle else [100 + x, 50 + y]
    return pins, {"library": library, "layer": layer, "type": kind, "pad_at": at, "pad_nets": {}}


class Modules(unittest.TestCase):
    def said(self, text, drawn):
        return [(f["severity"], f["summary"]) for f in check_modules([("A1", text, *drawn)])]

    def test_every_layout_fits_itself_and_not_its_mirror_image(self):
        for x in layouts():
            text = {"Blue Pill": "BluePill", "ESP32-C3 S": "ESP32-C3 SuperMini", "Waveshare": "ESP32-C6-Zero", "ESP32-DevKitC": "ESP32-DevKitC", "ESP32 DevKit": "ESP32_DEVKIT_V1", "Seeed": "XIAO RP2040"}
            text = next((t for k, t in text.items() if x["name"].startswith(k)), x["name"])
            row = x["row_mm"] or 25.4
            for layer in ("F.Cu", "B.Cu"):
                for angle in (0, 90):
                    self.assertEqual(self.said(text, board(x, row, layer=layer, angle=angle)), [], (x["name"], layer, angle))
                    got = self.said(text, board(x, row, mirror=True, layer=layer, angle=angle))
                    self.assertEqual(len(got), 1, x["name"])
                    self.assertIn("mirror image", got[0][1])
            self.assertTrue(x["source"])

    def test_one_row_turned_round(self):                                               # dcprot 1
        got = self.said("BluePill_STM32F103C8T6", board(named("Blue Pill"), turned=True))
        self.assertEqual(got[0][0], "error")
        self.assertIn("one pin row of A1 runs the other way round", got[0][1])

    def test_distance_of_the_rows(self):
        mini = named("ESP32-C3")
        self.assertIn("17.8 mm apart", self.said("ESP32-C3 SuperMini", board(mini, 17.78))[0][1])
        self.assertEqual(self.said("ESP32-C3 SuperMini", board(mini, 17.8, library="x:C3_SMD")), [])      # pads beside the board's edge
        self.assertEqual(self.said("ESP32-C3 SuperMini", board(mini, 17.8, kind="smd")), [])

    def test_a_module_on_a_two_row_header(self):                                        # solar: a 30-pin DevKit on a 2x15 header
        fp = {"library": "Connector_PinHeader_2.54mm:PinHeader_2x15_P2.54mm_Vertical", "layer": "F.Cu", "type": "through_hole", "pad_at": {str(i): [i % 2 * 2.54, i // 2 * 2.54] for i in range(1, 31)}}
        self.assertEqual([x[0] for x in self.said("ESP32_DEVKIT", ({}, fp))], ["warning"])
        self.assertEqual(self.said("ISP plug", ({}, fp)), [])

    def test_kicads_own_feather(self):                                                  # the short row starts four pins lower
        pads = {str(i): [0, 2.54 * (i - 1)] for i in range(1, 17)} | {str(i): [20.32, 38.1 - 2.54 * (i - 17)] for i in range(17, 29)}
        x = named("Adafruit")
        pins = {str(i + 1): n.partition("|")[0] for i, n in enumerate(x["left"])} | {str(28 - i): n.partition("|")[0] for i, n in enumerate(x["right"])}
        fp = {"library": "Module:Adafruit_Feather", "layer": "F.Cu", "type": "through_hole", "pad_at": pads}
        self.assertEqual(self.said("Adafruit_Feather", (pins, fp)), [])
        self.assertEqual(len(self.said("Adafruit_Feather", (pins, {**fp, "pad_at": {n: [-x, y] for n, (x, y) in pads.items()}}))), 1)

    def test_a_connector_for_a_jetson(self):
        fp = {"library": "x:PinSocket_2x20_P2.54mm_Vertical", "layer": "F.Cu", "type": "through_hole", "pad_at": {str(i): [i % 2 * 2.54, i // 2 * 2.54] for i in range(1, 41)}}
        self.assertEqual(self.said("Jetson_Nano_J41", ({}, fp)), [])

    def test_names_that_say_nothing(self):
        pins, fp = board(named("Seeed"), mirror=True)
        self.assertEqual(self.said("XIAO", ({n: f"Pin_{n}" for n in pins}, fp)), [])
        self.assertEqual(self.said("another board", (pins, fp)), [])

    def test_the_names_of_a_pin(self):
        self.assertEqual(tokens("PB9_37", "37"), {"PB9"})
        self.assertEqual(tokens("GPIO5"), {"5"})
        self.assertEqual(tokens("+5V"), {"5V"})
        self.assertIn("TX", tokens("D1/TX_1", "1"))


class Numbering(unittest.TestCase):
    def said(self, library, at, layer="F.Cu", text=""):
        return [(f["severity"], f["summary"]) for f in check_numbering([("U1", text, {}, {"library": library, "layer": layer, "pad_at": at})])]

    # 1 to 4 down the left side, 5 to 8 up the right side
    SO8 = {**{str(i + 1): [0, 1.27 * i] for i in range(4)}, **{str(8 - i): [5.4, 1.27 * i] for i in range(4)}}

    def test_a_chip_numbered_clockwise(self):                                           # spf: U1 and U2, made by a script with y upwards
        turned = {n: [-x, y] for n, (x, y) in self.SO8.items()}
        self.assertEqual(self.said("Package_SO:SOIC-8", self.SO8), [])
        self.assertEqual([x[0] for x in self.said("mine:SOIC-8", turned)], ["error"])
        self.assertEqual(self.said("mine:SOIC-8", turned, "B.Cu"), [])
        self.assertEqual(self.said("mine:SOIC-8_flipped", turned), [])
        self.assertEqual(self.said("mine:sensor", turned), [])

    def test_the_pad_under_the_chip_is_left_out(self):
        self.assertEqual(self.said("x:SOIC-8-1EP", {**self.SO8, "9": [2.7, 1.9]}), [])

    def test_chips_with_a_module_word_in_their_text(self):
        turned = {n: [-x, y] for n, (x, y) in self.SO8.items()}
        for text in ("TPL5110 Nano-power timer", "ESP32-PICO-D4", "Pico module"):
            self.assertEqual(len(self.said("mine:SOIC-8", turned, text=text)), 1, text)

    def test_a_qfn_with_four_thermal_pads(self):
        at = {}
        for i in range(8):
            s = -1.75 + i * .5
            at |= {str(i + 1): [-3.5, s], str(i + 9): [s, 3.5], str(i + 17): [3.5, -s], str(i + 25): [-s, -3.5]}
        at |= {"33": [-.8, -.8], "34": [.8, -.8], "35": [.8, .8], "36": [-.8, .8]}
        self.assertEqual(self.said("x:QFN-32", at), [])
        self.assertEqual(len(self.said("x:QFN-32", {n: [-x, y] for n, (x, y) in at.items()})), 1)

    def test_headers(self):
        right = {str(i): [0 if i % 2 else 2.54, (i - 1) // 2 * 2.54] for i in range(1, 11)}
        left = {n: [-x, y] for n, (x, y) in right.items()}
        self.assertEqual(self.said("Connector:PinHeader_2x05_P2.54mm_Vertical", right), [])
        self.assertEqual([x[0] for x in self.said("mine:PinHeader_2x05_P2.54mm_Vertical", left)], ["warning"])
        self.assertEqual(len(self.said("mine:IDC-Header_2x05_P2.54mm_SMD", {**left, "MP": [6, 5]})), 1)
        self.assertEqual(self.said("Connector:PinSocket_2x05_P2.54mm_Vertical", left), [])              # KiCad draws its sockets this way
        self.assertEqual(self.said("mine:PinHeader_2x05_down_and_back", {str(i): [0, i * 2.54] if i < 6 else [2.54, (11 - i) * 2.54] for i in range(1, 11)}), [])


class Packages(unittest.TestCase):
    def said(self, value, footprint, kind="ic", mpn="", library=None):
        ctx = circuit(part("U1", kind, {"1": ("A", "X"), "2": ("B", "Y"), "3": ("C", "GND")}, value, footprint=footprint, mpn=mpn) | {"mpn": mpn})
        with mock.patch.object(kicad_symbols, "find", lambda names: {n: library for n in names} if library else {}):
            return [(f["severity"], f["summary"]) for f in check_packages(ctx, _Wiring(ctx))]

    def test_letters_of_texas_instruments(self):
        self.assertEqual([x[0] for x in self.said("TPS62177DQC", "Package_SO:SOIC-8", mpn="INA226AIDGSR")], ["error"])
        self.assertEqual(self.said("INA226AIDGSR", "Package_SO:VSSOP-10_3x3mm_P0.5mm"), [])
        self.assertEqual(self.said("TPS259470ARPWR", "x:VQFN-10_2x2mm"), [])                              # RPW is not PW
        self.assertEqual(self.said("TLV7031DPWR", "x:X2SON-5"), [])
        self.assertEqual(self.said("TPS3839K33DBZR", "Package_TO_SOT_SMD:TO-236-3"), [])
        self.assertEqual(self.said("TLV70433DBVR", "Package_TO_SOT_SMD:TSOT-23-5"), [])

    def test_bat54(self):                                                                # o2probe 2
        self.assertEqual([x[0] for x in self.said("BAT54", "Diode_SMD:D_SOD-123", "diode", "BAT54-7-F")], ["error"])
        self.assertEqual(self.said("BAT54", "Diode_SMD:D_SOD-123", "diode", "BAT54T1G"), [])
        self.assertEqual(self.said("BAT54", "Diode_SMD:D_SOD-123", "diode"), [])

    def test_kicads_library(self):                                                       # solar 4
        ina = [{"name": "INA226", "library": "Sensor_Energy", "footprints": ["VSSOP*3x3mm*P0.5mm*"], "pins": {}}]
        self.assertEqual([x[0] for x in self.said("INA226xA", "Package_SO:SOIC-10_3.9x4.9mm_P1mm", library=ina)], ["warning"])
        self.assertEqual(self.said("INA226", "Package_SO:MSOP-10_3x3mm_P0.5mm", library=ina), [])
        dip = [{"name": "PC817", "library": "Isolator", "footprints": ["DIP*W7.62mm*"], "pins": {}}]
        self.assertEqual(self.said("PC817", "Package_SO:SOP-4_4.4x2.8mm", library=dip), [])               # sold in both
        self.assertEqual(self.said("74HC244", "Package_SO:SOIC-20W", library=ina), [])

    def test_a_module_board_is_no_package(self):
        self.assertEqual(self.said("INA226AIDGSR", "mine:INA226_breakout_DIP-8"), [])
        self.assertEqual(kinds("Package_DFN_QFN:QFN-32-1EP_5x5mm"), ["a no-lead package such as QFN or SON"])
        self.assertEqual(kinds("TSSOP-14"), ["a fine-pitch package such as MSOP or TSSOP"])


if __name__ == "__main__":
    unittest.main()
