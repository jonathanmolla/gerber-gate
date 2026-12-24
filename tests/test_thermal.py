"""The heat model against closed forms."""
import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from boards import board, pad, seg, via    # before NumPy: it sets the thread limit
import numpy as np

from pcbverify import checks
from pcbverify.copper import RHO_20C
from pcbverify.kicad import read_board
from pcbverify.thermal import K_CU, K_FR4, Plate, ipc_area, ipc_rise


def plate(w, h, cell, copper=True):
    rect = [(0, 0), (w, 0), (w, h), (0, h), (0, 0)]
    fills = [NS(layer="F.Cu", pts=[(-1, -1), (w + 1, -1), (w + 1, h + 1), (-1, h + 1)])] if copper else []
    return Plate(NS(outline=list(zip(rect, rect[1:])), copper=["F.Cu"], fills=fills, tracks=[],
                    z={"F.Cu": 1.6}), {"F.Cu": 0.035}, cell)


class Heat(unittest.TestCase):
    def test_ipc_known_point(self):
        # 1 mm x 35 um is 54.25 sq mil: I = 0.048 * 10^0.44 * 54.25^0.725 = 2.392 A for 10 K.
        self.assertAlmostEqual(ipc_rise(2.392, 0.035, True), 10, delta=0.02)
        self.assertGreater(ipc_rise(2, 0.035, False), ipc_rise(2, 0.035, True))

    def test_ipc_area_inverts_rise(self):
        self.assertAlmostEqual(ipc_area(3, ipc_rise(3, 0.05, True), True), 0.05, 9)

    def test_even_heating_loses_all_power_to_air(self):
        p = plate(50, 40, 1)
        t = p.solve([([(i, j) for i in range(50) for j in range(40)], 2.0)], 10)
        self.assertAlmostEqual(t.max(), 2.0 / (2 * 10 * 50 * 40e-6), 4)

    def test_long_strip_is_a_cooling_fin(self):
        p = plate(200, 4, 1)
        t = p.solve([([(0, j) for j in range(4)], 0.5)], 10)
        s = K_CU * 0.035 + K_FR4 * 1.6                      # W/K per square
        m = math.sqrt(2 * 10e-6 / s)
        want = 0.5 / (4 * s * m) * math.cosh(m * 199.5) / math.sinh(m * 200)
        self.assertAlmostEqual(t[0].max() / want, 1, delta=0.02)

    def test_copper_spreads_heat(self):
        hot = [plate(50, 50, 1, c).solve([([(25, 25)], 1.0)], 10).max() for c in (True, False)]
        self.assertLess(hot[0], hot[1] / 3)

    def test_round_outline(self):
        c = [(20 + 20 * math.cos(a), 20 + 20 * math.sin(a)) for a in [k * math.pi / 60 for k in range(121)]]
        p = plate(40, 40, 0.5)
        q = Plate(NS(outline=list(zip(c, c[1:])), copper=[], fills=[], tracks=[], z={"F.Cu": 1.6}), {}, 0.5)
        self.assertAlmostEqual(q.area / (math.pi * 400), 1, delta=0.01)
        self.assertAlmostEqual(p.area, 1600, 6)


FOUR, FILM = ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"), 10
TURN = dict(zip(FOUR, FOUR[::-1]))
ROUND = '"F.Cu" "In1.Cu" "In2.Cu" "B.Cu"'


def build(body, gaps):
    """A 60 x 30 mm board: two copper layers for one gap in mm, four for three."""
    names = FOUR if len(gaps) == 3 else ("F.Cu", "B.Cu")
    cu = [f'(layer "{n}" (type "copper") (thickness 0.035))' for n in names]
    mid = [f'(layer "d{k}" (type "core") (thickness {g}))' for k, g in enumerate(gaps)] + [""]
    text = board(body + '(gr_rect (start 0 0) (end 60 30) (layer "Edge.Cuts"))\n', stackup=False)
    text = text.replace("(setup )", "(setup (stackup " + " ".join(a + b for a, b in zip(cu, mid)) + "))")
    if len(names) == 4:
        text = text.replace('(2 "B.Cu" signal)', '(4 "In1.Cu" signal) (6 "In2.Cu" signal) (2 "B.Cu" signal)').replace('(layers "F.Cu" "B.Cu")', f"(layers {ROUND})")
    with tempfile.TemporaryDirectory() as d:
        p = Path(d, "b.kicad_pcb")
        p.write_text(text, encoding="utf-8")
        return read_board(p)


def heated(body, gaps, part=0.0, amps=2.0, film=FILM):
    """Solves net P from J1 to J2. (hottest point, top map, bottom map, what the heat model was given, what it returned)"""
    b = build(body, gaps)
    rail = {"net": "P", "source": checks.pads(b, "J1.1"), "ground": [], "load": [{"name": "J2.1", "at": checks.pads(b, "J2.1"), "amps": amps, "ground": []}]}
    setup = {"board": {"ambient_c": 25, "film_w_m2k": film} if film else {"ambient_c": 25}, "rail": [rail], "part": [{"ref": "U1", "watts": part}] if part else [], "cells": 5000}
    real, seen = Plate.settle, []

    def spy(self, board, parts, joule, *a):
        r = real(self, board, parts, joule, *a)
        seen.append((joule, r, self))
        return r
    with mock.patch.object(Plate, "settle", spy):
        maps = checks.verify_physics(b, setup, workers=1)[1]
    return NS(hot=maps["plate"][1].max() - 25, top=maps["faces"]["top"] - 25, bottom=maps["faces"]["bottom"] - 25, joule=seen[0][0], plate=seen[0][2], board=b)


def ends():
    return pad("J1", 10, 15, 2, 2, layers=ROUND, drill=1) + pad("J2", 50, 15, 2, 2, layers=ROUND, drill=1)


def turned(body):
    """The same body with every layer name swapped for the one on the other side."""
    for a, b in TURN.items():
        body = body.replace(f'"{a}"', f'"<{b}"')
    return body.replace('"<', '"')


class Layers(unittest.TestCase):
    """Copper loss heats the layer that carries the current."""

    def test_turned_over_board_is_as_hot(self):
        chip = pad("U1", 30, 22, 4, 4, net="X")
        for gaps, layer in (((1.53,), "F.Cu"), ((0.2, 1.0, 0.2), "F.Cu"), ((0.2, 1.0, 0.2), "In1.Cu")):
            for part in (0.0, 0.5):
                with self.subTest(layers=len(gaps) + 1, layer=layer, part=part):
                    body = ends() + seg(10, 15, 50, 15, 1, layer) + chip
                    a, b = heated(body, gaps, part), heated(turned(body), gaps[::-1], part)
                    self.assertAlmostEqual(a.hot, b.hot, delta=0.01 * a.hot)
                    np.testing.assert_allclose(a.top, b.bottom, atol=0.01 * a.hot)
                    np.testing.assert_allclose(a.bottom, b.top, atol=0.01 * a.hot)

    def test_bottom_track_is_hottest_at_the_bottom(self):
        for film in (FILM, None):                           # with a set film, and with the one that follows from the temperature
            r = heated(ends() + seg(10, 15, 50, 15, 1, "B.Cu"), (3.2,), film=film)
            self.assertGreater(r.bottom.max(), 1.1 * r.top.max())
            self.assertAlmostEqual(r.hot, r.bottom.max(), 6)

    def test_inner_track_heats_its_own_layer(self):
        for layer, near, far in (("In1.Cu", "top", "bottom"), ("In2.Cu", "bottom", "top")):
            with self.subTest(layer=layer):
                r = heated(ends() + seg(10, 15, 50, 15, 1, layer), (0.4, 0.8, 0.4))
                self.assertGreater(getattr(r, near).max(), getattr(r, far).max())
                self.assertGreater(r.hot, getattr(r, near).max())       # and the reported hottest point is inside the board

    def test_heat_put_in_is_the_copper_loss_and_leaves_through_the_faces(self):
        want = 2 ** 2 * RHO_20C * 38 / 0.035               # 38 mm of track between the pads
        for layer in FOUR:
            with self.subTest(layer=layer):
                r = heated(ends() + seg(10, 15, 50, 15, 1, layer), (0.4, 0.8, 0.4))
                got = sum(j[1] for j in r.joule)
                self.assertAlmostEqual(got / want, 1, delta=0.03)
                p, side = r.plate, 0
                for m in (r.top, r.bottom):
                    rim = m[0].sum() + m[-1].sum() + m[:, 0].sum() + m[:, -1].sum()
                    side += FILM * m.sum() * p.h ** 2 * 1e-6 + (FILM + 8) * rim * p.h * p.thick / 2 * 1e-6
                self.assertAlmostEqual(side / (got * (1 + checks.TCR * (25 + r.hot - 20))), 1, delta=0.01)

    def test_via_heats_the_layers_it_joins(self):
        body = pad("J1", 10, 15, 2, 2) + pad("J2", 50, 15, 2, 2, layers='"B.Cu"') + seg(10, 15, 30, 15, 1) + via(30, 15) + seg(30, 15, 50, 15, 1, "B.Cu")
        r = heated(body, (0.4, 0.8, 0.4))
        got = {}
        for _, w, layer in r.joule:
            got[layer] = got.get(layer, 0) + w
        z, area = [r.board.z[l] for l in FOUR], math.pi * 0.02 * (0.3 - 0.02)
        loss = [2 ** 2 * RHO_20C * (b - a) / area for a, b in zip(z, z[1:])]
        track = 2 ** 2 * RHO_20C * 19 / 0.035
        for layer, want in zip(FOUR, (track + loss[0] / 2, (loss[0] + loss[1]) / 2, (loss[1] + loss[2]) / 2, loss[2] / 2 + track)):
            self.assertAlmostEqual(got[layer] / want, 1, delta=0.03, msg=layer)


if __name__ == "__main__":
    unittest.main()
