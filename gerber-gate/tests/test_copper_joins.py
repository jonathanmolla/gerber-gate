"""Copper areas join what overlaps them by real shape, and nothing else."""
import unittest

import circuit  # noqa: F401  (sets the import path)
from pcb.connectivity import build_connectivity_graph
from pcb.geometry import ZoneFills


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def islands(pads, tracks=(), fills=()):
    fps = [{"reference": f"P{i}", "pads": [{"number": "1", "net_name": "V", "abs_x": x, "abs_y": y, "width": w, "height": h, "shape": "rect", "type": "smd", "layers": ["F.Cu"]}]}
           for i, (x, y, w, h) in enumerate(pads)]
    segs = [{"x1": a, "y1": b, "x2": c, "y2": d, "width": 0.2, "layer": "F.Cu", "net": 1} for a, b, c, d in tracks]
    zf, zones = ZoneFills(), []
    for f in fills:
        zf.add(len(zones), "F.Cu", f)
        zones.append({"net_name": "V", "layers": ["F.Cu"]})
    got = build_connectivity_graph(fps, {"segments": segs}, {"vias": []}, zf, zones, {1: "V"})["V"]["components"]
    return len({v for k, v in got.items() if k.startswith("P")})


class CopperJoins(unittest.TestCase):
    def test_track_that_only_crosses_an_area(self):
        pads = [(0, 0, 1, 1), (10, 5, 1, 1)]
        self.assertEqual(islands(pads, [(0, 0, 20, 0)], [box(9, -1, 11, 6)]), 1)
        self.assertEqual(islands(pads, [(0, 0, 20, 0)], [box(9, 0.2, 11, 6)]), 2)

    def test_area_that_touches_a_pad_corner(self):
        pads = [(0, 0, 4, 1), (10, 0, 1, 1)]
        self.assertEqual(islands(pads, (), [box(1.9, 0.45, 11, 0.6)]), 1)
        self.assertEqual(islands(pads, (), [box(2.1, 0.45, 11, 0.6)]), 2)

    def test_two_areas(self):
        pads = [(0, 0, 1, 1), (10, 0, 1, 1)]
        self.assertEqual(islands(pads, (), [box(-1, -1, 5, 1), box(4.9, -1, 11, 1)]), 1)
        self.assertEqual(islands(pads, (), [box(-1, -1, 5, 1), box(5.2, -1, 11, 1)]), 2)
        self.assertEqual(islands(pads, (), [box(-1, -1, 4, 1), box(3.9, -1, 6, 1), box(5.9, -1, 11, 1)]), 1)


if __name__ == "__main__":
    unittest.main()
