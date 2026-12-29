"""ES-003, CL-001 and CL-002: where the tracks run between a connector, its surge protector and the chip, and how long clock tracks are."""
import unittest

import circuit  # noqa: F401
from cross_analysis import check_pad_nets  # noqa: F401
from pcb.paths import analyze_clock_paths, analyze_protection_paths


def pad(x, y, net, number="1", **more):
    return {"number": number, "type": "smd", "shape": "rect", "abs_x": x, "abs_y": y, "angle": 0, "width": 1.0, "height": 1.0, "net_name": net, "layers": ["F.Cu"], **more}


def fp(ref, value, *pads, **more):
    return {"reference": ref, "value": value, "library": "", "pads": list(pads), **more}


def tracks(net, *points, layer="F.Cu"):
    return [{"x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1], "width": 0.2, "layer": layer, "_net_name": net} for a, b in zip(points, points[1:])]


def board(*segments, vias=()):
    return {"segments": [s for x in segments for s in x]}, {"vias": [{"x": x, "y": y, "size": 0.6, "_net_name": n} for x, y, n in vias]}


class Protector(unittest.TestCase):
    PLUG, CHIP = fp("J1", "USB", pad(0, 0, "DP")), fp("U1", "ESP32", pad(40, 0, "DP"))

    def rules(self, guard, t, v, net="DP"):
        return [f["summary"] for f in analyze_protection_paths([self.PLUG, self.CHIP, guard], t, v)]

    def test_the_track_runs_over_its_pad(self):
        guard = fp("D1", "USBLC6-2SC6", pad(10, 0, "DP"))
        self.assertEqual(self.rules(guard, *board(tracks("DP", (0, 0), (10, 0), (40, 0)))), [])
        self.assertEqual(self.rules(guard, *board(tracks("DP", (0, 0), (40, 0)))), [])                # straight across the pad

    def test_a_side_branch(self):
        t = board(tracks("DP", (0, 0), (40, 0)), tracks("DP", (20, 0), (20, 12)))
        got = self.rules(fp("D1", "USBLC6-2SC6", pad(20, 12, "DP")), *t)
        self.assertEqual(len(got), 1)
        self.assertIn("side branch of 12 mm", got[0])
        t = board(tracks("DP", (0, 0), (40, 0)), tracks("DP", (20, 0), (20, 2)))
        self.assertEqual(self.rules(fp("D1", "USBLC6-2SC6", pad(20, 2, "DP")), *t), [])

    def test_behind_the_chip(self):
        t = board(tracks("DP", (0, 0), (40, 0), (55, 0)))
        self.assertIn("reaches U1 first", self.rules(fp("D1", "USBLC6-2SC6", pad(55, 0, "DP")), *t)[0])

    def test_it_belongs_to_the_nearest_connector(self):
        far = fp("J2", "HDR", pad(45, 30, "DP"))
        t = board(tracks("DP", (0, 0), (10, 0), (40, 0), (45, 30)))
        self.assertEqual(analyze_protection_paths([self.PLUG, self.CHIP, far, fp("D1", "USBLC6-2SC6", pad(10, 0, "DP"))], *t), [])
        t = board(tracks("DP", (0, 0), (40, 0), (45, 30)), tracks("DP", (15, 0), (15, 9)))
        self.assertEqual(len(analyze_protection_paths([self.PLUG, self.CHIP, far, fp("D1", "USBLC6-2SC6", pad(15, 9, "DP"))], *t)), 1)

    def test_not_a_signal_or_not_routed(self):
        guard = fp("D1", "USBLC6-2SC6", pad(20, 12, "DP"))
        self.assertEqual(self.rules(guard, *board(tracks("DP", (0, 0), (5, 0)))), [])
        for net in ("VBUS", "+5V", "/usb/VBUS_IN", "Net-(J1-VBUS)"):
            parts = [fp("J1", "USB", pad(0, 0, net)), fp("U1", "ESP32", pad(40, 0, net)), fp("D1", "USBLC6-2SC6", pad(20, 12, net))]
            self.assertEqual(analyze_protection_paths(parts, *board(tracks(net, (0, 0), (40, 0)), tracks(net, (20, 0), (20, 12)))), [])


class Clocks(unittest.TestCase):
    @staticmethod
    def chip(ref, x, net, function="", value="RP2040"):
        return fp(ref, value, pad(x, 0, net, pinfunction=function), *(pad(x, 5 + i, f"N{ref}{i}", str(i + 2)) for i in range(7)))

    def crystal(self, length, vias=()):
        parts = [fp("Y1", "12MHz", pad(0, 0, "XIN")), self.chip("U1", length, "XIN")]
        way = [(0, 0), *((x, 0) for x in vias), (length, 0)]
        legs = [tracks("XIN", a, b, layer="B.Cu" if i % 2 else "F.Cu") for i, (a, b) in enumerate(zip(way, way[1:]))]
        t, v = board(*legs, vias=[(x, 0, "XIN") for x in vias])
        return [f["summary"] for f in analyze_clock_paths(parts, t, v)]

    def test_crystal(self):                                                            # ds2000: 13 mm and two vias
        self.assertEqual(self.crystal(14), [])
        self.assertIn("changes layer 2 times", self.crystal(14, (4, 9))[0])
        self.assertEqual(self.crystal(8, (3, 6)), [])
        self.assertIn("30 mm long", self.crystal(30)[0])

    def test_flash_clock(self):
        def run(length, function="QSPI_SCLK", net="CLK"):
            parts = [self.chip("U1", 0, net, function), self.chip("U2", length, net, "CLK", "W25Q32")]
            return [f["rule_id"] for f in analyze_clock_paths(parts, *board(tracks(net, (0, 0), (length, 0))))]
        self.assertEqual(run(35), ["CL-002"])
        self.assertEqual(run(35, "", "Net-(U1-QSPI_SCLK)"), ["CL-002"])
        self.assertEqual(run(20), [])
        self.assertEqual(run(35, "GPIO5"), [])

    def test_an_arc_is_measured_along_its_curve(self):                                # half a circle, 22 mm across, 35 mm long
        parts = [fp("Y1", "12MHz", pad(0, 0, "XIN")), self.chip("U1", 22, "XIN")]
        arc = {"start": [0, 0], "mid": [11, 11], "end": [22, 0], "width": 0.2, "layer": "F.Cu", "_net_name": "XIN"}
        self.assertIn("35 mm long", analyze_clock_paths(parts, {"segments": [], "arcs": [arc]}, {"vias": []})[0]["summary"])
        grounded = [fp("Y1", "12MHz", pad(0, 0, "XIN"), pad(3, 3, "GND", "2")), parts[1]]
        self.assertEqual(len(analyze_clock_paths(grounded, {"segments": [], "arcs": [arc]}, {"vias": []})), 1)
        powered = [fp("Y1", "SiT8008 16MHz", pad(0, 0, "XIN"), pad(3, 3, "+3V3", "4")), parts[1]]
        self.assertEqual(analyze_clock_paths(powered, {"segments": [], "arcs": [arc]}, {"vias": []}), [])
        parts[0].update(value="24MHz OSC", library="Oscillator:Oscillator_SMD")       # has a strong output
        self.assertEqual(analyze_clock_paths(parts, {"segments": [], "arcs": [arc]}, {"vias": []}), [])

    def test_names_from_the_boards_net_list(self):
        t = {"segments": [{"x1": 0, "y1": 0, "x2": 30, "y2": 0, "width": 0.2, "layer": "F.Cu", "net": 7}]}
        parts = [fp("Y1", "12MHz", pad(0, 0, "XIN")), self.chip("U1", 30, "XIN")]
        self.assertEqual(len(analyze_clock_paths(parts, t, {"vias": []}, {7: "XIN"})), 1)


if __name__ == "__main__":
    unittest.main()
