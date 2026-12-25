"""The heat model against closed forms."""
import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from boards import board, pad, seg, via    # before NumPy: it sets the thread limit
import numpy as np

from pcbverify import analyse, checks, kicad
from pcbverify.copper import RHO_20C, NetModel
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


EDGE = '(gr_rect (start 0 0) (end 60 30) (layer "Edge.Cuts"))\n'


def build(body, gaps, edge=EDGE, leave=()):
    """A 60 x 30 mm board: two copper layers for one gap in mm, four for three. `leave`: layers to leave out of the stackup."""
    names = FOUR if len(gaps) == 3 else ("F.Cu", "B.Cu")
    cu = [f'(layer "{n}" (type "copper") (thickness 0.035))' for n in names]
    mid = [f'(layer "d{k}" (type "core") (thickness {g}))' for k, g in enumerate(gaps)] + [""]
    text = board(body + edge, stackup=False)
    text = text.replace("(setup )", "(setup (stackup " + " ".join((a if n not in leave else "") + b for n, a, b in zip(names, cu, mid)) + "))")
    if len(names) == 4:
        text = text.replace('(2 "B.Cu" signal)', '(4 "In1.Cu" signal) (6 "In2.Cu" signal) (2 "B.Cu" signal)').replace('(layers "F.Cu" "B.Cu")', f"(layers {ROUND})")
    with tempfile.TemporaryDirectory() as d:
        p = Path(d, "b.kicad_pcb")
        p.write_text(text, encoding="utf-8")
        return read_board(p)


def heated(body, gaps, part=0.0, amps=2.0, film=FILM, **k):
    """Solves net P from J1 to J2. (hottest point, top map, bottom map, what the heat model was given, what it returned)"""
    b = build(body, gaps, **k)
    rail = {"net": "P", "source": checks.pads(b, "J1.1"), "ground": [], "load": [{"name": "J2.1", "at": checks.pads(b, "J2.1"), "amps": amps, "ground": [], "max_drop_mv": 1e6}]}
    setup = {"board": {"ambient_c": 25, "film_w_m2k": film} if film else {"ambient_c": 25}, "rail": [rail], "part": [{"ref": "U1", "watts": part}] if part else [], "cells": 5000}
    real, seen = Plate.settle, []

    def spy(self, board, parts, joule, *a):
        r = real(self, board, parts, joule, *a)
        seen.append((joule, r, self))
        return r
    with mock.patch.object(Plate, "settle", spy):
        out, maps = checks.verify_physics(b, setup, workers=1)
    drop = next((c for c in out if " drop at " in c.name), None)
    if "plate" not in maps:
        return NS(hot=None, drop=drop, out=out, board=b)
    return NS(out=out, drop=drop, result=seen[0][1], hot=maps["plate"][1].max() - 25, top=maps["faces"]["top"] - 25, bottom=maps["faces"]["bottom"] - 25, joule=seen[0][0], plate=seen[0][2], board=b)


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


def line(a, b, kind="gr", **k):
    return f'({kind}_line (start {a[0]} {a[1]}) (end {b[0]} {b[1]}) (layer "Edge.Cuts"))\n'


def ring(*pts):
    return "".join(line(a, b) for a, b in zip(pts, pts[1:] + pts[:1]))


def says(r):
    return next(c for c in r.out if c.suite == "thermal")


class Outline(unittest.TestCase):
    """Heat may never vanish because the outline was not read."""
    TRACK = ends() + seg(10, 15, 50, 15, 1)

    def test_outline_in_a_footprint_is_read_where_it_lies(self):
        """KiCad saves a footprint on the back already mirrored, so both sides need only its position and rotation."""
        want = heated(self.TRACK, (1.53,))
        corners = [(-30, -15), (30, -15), (30, 15), (-30, 15)]
        for side, deg in (("F.Cu", 0), ("B.Cu", 0), ("F.Cu", 90), ("B.Cu", 180)):
            with self.subTest(side=side, deg=deg):
                a = math.radians(deg)                       # the corners as seen from the footprint
                at = [(round(x * math.cos(a) - y * math.sin(a), 6), round(x * math.sin(a) + y * math.cos(a), 6)) for x, y in corners]
                body = "".join(line(p, q, "fp") for p, q in zip(at[:3], at[1:]))
                edge = f'(footprint "t:edge" (layer "{side}") (at 30 15 {deg}) (property "Reference" "H1")\n{body})\n' + line((0, 30), (0, 0))     # three sides in a footprint, one on the board
                r = heated(self.TRACK, (1.53,), edge=edge)
                self.assertIsNotNone(r.hot, says(r).note)
                self.assertAlmostEqual(r.hot, want.hot, delta=0.01 * want.hot)

    def test_every_shape_in_a_footprint_is_read(self):
        shapes = {"rect": '(fp_rect (start -10 -5) (end 10 5) {})', "circle": '(fp_circle (center 0 0) (end 8 0) {})', "poly": '(fp_poly (pts (xy -10 -5) (xy 10 -5) (xy 10 5) (xy -10 5)) {})',
                  "arc": '(fp_arc (start -8 0) (mid 0 -8) (end 8 0) {}) (fp_line (start 8 0) (end -8 0) {})', "curve": '(fp_curve (pts (xy 0 0) (xy 0 8) (xy 8 8) (xy 8 0)) {}) (fp_line (start 8 0) (end 0 0) {})'}
        area = {"rect": 200, "circle": 64 * math.pi, "poly": 200, "arc": 32 * math.pi, "curve": 38.4}
        for kind, text in shapes.items():
            with self.subTest(kind):
                b = build("", (1.53,), edge=f'(footprint "t:e" (layer "F.Cu") (at 30 15 30) (property "Reference" "H1") {text.replace("{}", chr(40) + "layer " + chr(34) + "Edge.Cuts" + chr(34) + ")")})\n')
                self.assertEqual((b.loose, b.unread), ([], []))
                got = abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in b.outline)) / 2
                self.assertAlmostEqual(got / area[kind], 1, delta=0.01)

    def test_ends_within_kicads_tolerance_are_joined(self):
        r = heated(self.TRACK, (1.53,), edge=ring((0, 0), (60, 0), (60, 30)).replace("(end 0 0)", "(end 0 30)") + line((0.009, 30), (0, 0.009)))
        self.assertAlmostEqual(r.hot, heated(self.TRACK, (1.53,)).hot, 3)
        self.assertEqual(r.board.loose, [])

    def test_open_outline_gets_no_temperature_and_says_where(self):
        for gap in (0.011, 4):
            with self.subTest(gap=gap):
                r = heated(self.TRACK, (1.53,), edge=line((0, 0), (60, 0)) + line((60, 0), (60, 30)) + line((60, 30), (0, 30)) + line((0, 30), (0, gap)))
                self.assertIsNone(r.hot)
                self.assertEqual(says(r).verdict, checks.NOT_CHECKED)
                self.assertRegex(says(r).note, rf"\(0\.00, (0\.00|{gap:.2f})\).* {gap:g} mm apart")

    def test_shape_that_cannot_be_read_gets_no_temperature(self):
        r = heated(self.TRACK, (1.53,), edge=EDGE + '(gr_spiral (start 1 1) (end 5 5) (layer "Edge.Cuts"))\n')
        self.assertIsNone(r.hot)
        self.assertIn("gr_spiral", says(r).note)

    def test_heat_outside_the_outline_gets_no_temperature(self):
        chip = pad("U1", 55, 25, 2, 2, net="X")
        for name, body, edge, part in (("copper", self.TRACK, ring((0, 0), (20, 0), (20, 30), (0, 30)), 0), ("part", self.TRACK + chip, ring((0, 0), (60, 0), (60, 20), (0, 20)), 0.5),
                                       ("hole", self.TRACK, EDGE + ring((24, 9), (36, 9), (36, 21), (24, 21)), 0)):
            with self.subTest(name):
                r = heated(body, (1.53,), part, edge=edge)
                self.assertIsNone(r.hot)
                self.assertEqual(says(r).verdict, checks.NOT_CHECKED)
                self.assertRegex(says(r).note, r"mW of heat falls outside the board outline.* at \(")

    def test_heat_along_the_edge_is_kept(self):
        """Heat positions are rounded to 1 mm, which must not push them off the board."""
        body = pad("J1", 10, 15.45, 0.3, 0.3) + pad("J2", 50, 15.45, 0.3, 0.3) + seg(10, 15.45, 50, 15.45, 0.2)
        r = heated(body, (1.53,), amps=0.5, edge=EDGE + ring((20, 9), (40, 9), (40, 15.3), (20, 15.3)))
        self.assertGreater(r.hot, heated(body, (1.53,), amps=0.5).hot)          # a slot beside the track makes it hotter, not cooler
        self.assertEqual(r.result["lost"], 0)


class Unknown(unittest.TestCase):
    """What is judged when the temperature is not known, or lacks heat."""
    BODY = ends() + seg(10, 15, 50, 15, 1)

    def drop(self, limit, edge=EDGE, amps=2, **board):
        b = build(self.BODY, (1.53,), edge)
        rail = {"net": "P", "source": checks.pads(b, "J1.1"), "ground": [], "load": [{"name": "J2.1", "at": checks.pads(b, "J2.1"), "amps": amps, "ground": [], "max_drop_mv": limit}]}
        out = checks.verify_physics(b, {"board": {"ambient_c": 25, **board}, "rail": [rail], "part": [], "cells": 5000}, workers=1)[0]
        return next(c for c in out if " drop at " in c.name)

    def test_drop_without_a_temperature_never_passes_and_fails_only_when_cold(self):
        cold = 2 * RHO_20C * 38 / 0.035 * 1e3 * (1 + checks.TCR * 5)         # mV with copper at 25 °C
        hot = lambda t: cold * (1 + checks.TCR * (t - 20)) / (1 + checks.TCR * 5)
        gap = line((0, 0), (60, 0)) + line((60, 0), (60, 30)) + line((60, 30), (0, 30)) + line((0, 30), (0, 0.05))
        part = ring((0, 0), (20, 0), (20, 30), (0, 30))      # some of the heat falls off the board
        for edge in (gap, part, ""):
            for limit, more, want in ((10 * hot(85), {}, checks.INCONCLUSIVE), (1.15 * hot(85), {}, checks.INCONCLUSIVE), (1.06 * hot(85), {}, checks.INCONCLUSIVE), (1.15 * hot(45), {}, checks.INCONCLUSIVE), (0.93 * cold, {}, checks.INCONCLUSIVE),
                                      (0.85 * cold, {}, checks.FAIL), (1.15 * hot(85), {"max_board_c": 125}, checks.INCONCLUSIVE)):
                with self.subTest(edge=edge[:60], limit=limit / cold, **more):
                    c = self.drop(limit, edge, **more)
                    self.assertEqual(c.verdict, want)
                    self.assertAlmostEqual(c.value / hot(85), 1, delta=0.03)
                    self.assertEqual("holds only if the copper stays under 85 °C" in c.note, limit > 1.1 * hot(85))
                    self.assertRegex(c.note, "temperature could not be worked out.*(does not close|falls outside|is missing)")

    def test_drop_when_the_temperature_did_not_settle(self):
        real = Plate.settle
        with mock.patch.object(Plate, "settle", lambda *a: {**real(*a), "settled": False}):
            c = self.drop(1.15 * 2 * RHO_20C * 38 / 0.035 * 1e3 * (1 + checks.TCR * 25))
        self.assertEqual(c.verdict, checks.INCONCLUSIVE)
        self.assertIn("did not settle", c.note)

    def test_open_outline_never_passes_where_the_copper_is_hotter_than_the_limit(self):
        """Four amps take this track far past 85 °C: a limit that holds at 85 °C does not hold at the real temperature."""
        gap = line((0, 0), (60, 0)) + line((60, 0), (60, 30)) + line((60, 30), (0, 30)) + line((0, 30), (0, 0.05))
        at85 = self.drop(1e6, gap, amps=4)
        real = self.drop(1.12 * at85.value, amps=4)
        self.assertGreater(real.value, 1.12 * at85.value)
        self.assertNotEqual(real.verdict, checks.PASS)
        self.assertEqual(self.drop(1.12 * at85.value, gap, amps=4).verdict, checks.INCONCLUSIVE)

    def test_edge_drawn_twice_is_one_edge(self):
        for again in (line((0, 0), (60, 0)), line((60, 0), (0, 0))):
            b = build("", (1.53,), ring((0, 0), (60, 0), (60, 30), (0, 30)) + again)
            self.assertEqual((len(b.outline), b.loose), (4, []))

    def missing(self, part, limit, body="", theta=None):
        b = build(self.BODY + pad("J3", 10, 25, net="Q") + pad("J4", 50, 25, net="Q") + pad("U1", 30, 22, 4, 4, net="X") + body, (1.53,))
        rail = lambda n, a, c: {"net": n, "source": checks.pads(b, a), "ground": [], "load": [{"name": c, "at": checks.pads(b, c), "amps": 1, "ground": [], "max_drop_mv": 1000}]}
        u1 = {"ref": "U1", "watts": part, **({"theta_jb": 1, "max_tj_c": 900} if theta else {})}
        parts = [u1] + ([{"ref": "U9", "watts": 1.0}] if body else [])
        return checks.verify_physics(b, {"board": {"ambient_c": 25, "max_board_c": limit}, "rail": [rail("P", "J1.1", "J2.1")] + ([] if body else [rail("Q", "J3.1", "J4.1")]), "part": parts}, workers=1)[0]

    def test_missing_heat_cannot_pass_but_can_fail(self):
        lone = '(footprint "t:t" (layer "F.Cu") (at 40 25) (property "Reference" "U9") (property "Value" "v") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu")))\n'
        for name, body in (("Q", ""), ("U9", lone)):         # a supply without copper to its load, and a part without a connected pad
            for watts, limit, want in ((0.05, 120, checks.INCONCLUSIVE), (3.0, 40, checks.FAIL)):
                with self.subTest(name, limit=limit):
                    c = next(c for c in self.missing(watts, limit, body) if c.name == "Hottest point on the board")
                    self.assertEqual(c.verdict, want)
                    self.assertRegex(c.note, rf"(is missing|has no place).*: {name}\.")
        c = next(c for c in self.missing(0.05, 120, theta=True) if "junction" in c.name)
        self.assertEqual(c.verdict, checks.INCONCLUSIVE)


    def test_neck_of_an_unsolved_supply_blocks_a_pass(self):
        """The hottest copper of B is a narrow neck, 60 mm from its pads."""
        body = pad("J1", 85, 15, net="A") + pad("J2", 115, 15, net="A") + seg(85, 15, 115, 15, .5, net="A") + pad("K1", 5, 17, 4, 4, net="B") + pad("K2", 195, 17, 4, 4, net="B")
        body += seg(5, 17, 70, 17, 3, net="B") + seg(70, 17, 130, 17, 0.12, net="B") + seg(130, 17, 195, 17, 3, net="B")
        b = build(body, (1.53,), edge=ring((0, 0), (200, 0), (200, 30), (0, 30)))
        rail = {"net": "A", "source": checks.pads(b, "J1.1"), "ground": [], "load": [{"name": "J2.1", "at": checks.pads(b, "J2.1"), "amps": 1, "ground": [], "max_drop_mv": 1000}]}
        out = checks.verify_physics(b, {"board": {"ambient_c": 25, "max_board_c": 85}, "part": [], "cells": 5000, "rail": [rail], "cold": ["B"], "bound": {"B": 15.0}}, workers=1)[0]
        self.assertEqual({c.verdict for c in out if " drop at " in c.name or c.name.startswith("Hottest")}, {checks.INCONCLUSIVE})

    def solved(self, f):
        with mock.patch.object(analyse, "verify_physics", side_effect=InterruptedError) as v, self.assertRaises(InterruptedError):
            analyse.power(f, workers=1)
        return v.call_args[0][1]

    def test_every_supply_with_a_known_current_is_solved(self):
        grade = {f"N{k}": "unknown" if k in (3, 18) else "typical" for k in range(20)}
        rails = {n: {"volts": 3.3, "grade": "known", "loads": {"U1": {"amps": 1 - int(n[1:]) / 100, "grade": g, "why": ""}}} for n, g in grade.items()}
        f = NS(b=NS(copper=["F.Cu"], thickness={"F.Cu": .035}, text=""), rails=rails, by_net=dict.fromkeys(rails, [NS(ref="J1"), NS(ref="U1")]), fitted=lambda r: True,
               setup=lambda a: {"board": {}, "part": [], "left": {}, "rail": [{"net": n, "load": [{"name": "U1", "amps": r["loads"]["U1"]["amps"]}]} for n, r in rails.items()]})
        s = self.solved(f)
        self.assertEqual({r["net"] for r in s["rail"]}, set(rails) - {"N18"})
        self.assertEqual(s["cold"], ["N18"])

    def test_supply_counts_as_unpowered_only_if_its_feed_is_open(self):
        from test_supplies import facts, part, two
        chip = part("U2", "chip", "1 VX VDD", "2 GND GND") + two("C5", "1uF", "VX", "GND", y=12) + two("R7", "10k", "VX", "GND", y=13)
        off, jumper = two("R10", "0R (DNP)", "+5V", "VX", y=14), lambda how: two("JP1", how, "+5V", "VX", y=14, lib=f"Jumper:SolderJumper-2_{how}")
        for name, more, cold in (("R10 not fitted", off, False), ("open jumper", jumper("Open"), True), ("test point beside R10", off + part("TP1", "tp", "1 VX", y=16), True), ("jumper beside R10", off + jumper("Open"), True), ("connector not fitted", off + two("J4", "in (DNP)", "VX", "GND", y=16), True), ("closed jumper", jumper("Bridged"), True), ("R10 fitted", two("R10", "0R", "+5V", "VX", y=14), True), ("nothing shows it", "", True),
                                 *((ref, two(ref, "in", "VX", "GND", y=16), True) for ref in ("CN1", "CON2", "J3")), *((ref + " beside R10", off + two(ref, "in", "VX", "GND", y=16), True) for ref in ("CN1", "CON2", "J3", "D1", "Q1")),
                                 ("second chip", off + part("U3", "chip", "1 VX VDD", "2 GND GND", y=18), True), ("pull-up", off + two("R8", "1k", "+3V3", "VX", y=16), True)):
            with self.subTest(name):
                f = facts(chip + more)
                f.rails = {"VX": {"volts": None, "grade": "assumed", "loads": {"U2": {"amps": 0.1, "grade": "typical", "why": ""}}}}
                f.setup = lambda a: {"board": {}, "rail": [], "part": [], "left": {"VX": "no source was recognised"}}
                self.assertEqual(self.solved(f)["cold"], ["VX"] if cold else [])


class Vias(unittest.TestCase):
    GAPS = (0.4, 0.8, 0.4)

    def rise(self, layer, more=""):
        """The rise maps of a 40 mm track that loses 50 mW evenly, read from a file."""
        b = build(seg(10, 15, 50, 15, 1, layer) + more, self.GAPS)
        p = Plate(b, b.thickness, 0.5)
        return b, p.settle(b, [], [([p.cell(x, 15)], 0.05 / 40, layer) for x in range(10, 50)], 25, film=10)["layers"]

    def test_via_joins_only_the_layers_it_spans(self):
        some = lambda a, b, kind="": "".join(via(x + .25, y, net="X").replace('"F.Cu" "B.Cu"', f'"{a}" "{b}"').replace("(via ", f"(via {kind} ") for x in range(10, 50) for y in (14, 15, 16))
        plain = self.rise("In2.Cu")[1].max()
        for kind in ("blind", "micro"):                     # they never touch the track's layer
            b, r = self.rise("In2.Cu", some("F.Cu", "In1.Cu", kind))
            self.assertEqual({v.layers for v in b.vias}, {("F.Cu", "In1.Cu")})
            self.assertAlmostEqual(r.max() / plain, 1, delta=0.02, msg=kind)
        for a, c, kind in (("In1.Cu", "In2.Cu", "buried"), ("In2.Cu", "B.Cu", "blind"), ("F.Cu", "B.Cu", "")):
            self.assertLess(self.rise("In2.Cu", some(a, c, kind))[1].max(), 0.98 * plain, (a, c))

    def test_blind_via_on_a_board_with_many_layers(self):
        """Layers are put together on such a board, unless a via ends among them."""
        names = ["F.Cu"] + [f"In{k}.Cu" for k in range(1, 7)] + ["B.Cu"]
        def rise(layers):
            b = build(seg(10, 15, 50, 15, 1, "B.Cu"), (1.53,))
            b.copper, b.z = names, {n: 0.02 + 0.22 * k for k, n in enumerate(names)}
            b.vias = [kicad.Via("X", (x + .25, 15 + d), 0.6, 0.3, layers, "") for x in range(11, 49) for d in (-1, 1)]
            p = Plate(b, dict.fromkeys(names, 0.035), 0.5)
            return p.settle(b, [], [([p.cell(x, 15)], 0.01, "B.Cu") for x in range(11, 49)], 25, film=10)["layers"].max()
        self.assertGreater(rise(("F.Cu", "In1.Cu")), 1.02 * rise(tuple(names)))
        self.assertAlmostEqual(rise(("In1.Cu", "In2.Cu")) / rise(("F.Cu", "In1.Cu")), 1, delta=0.01)

    def test_pin_hole_goes_through_the_whole_board(self):
        pins = "".join(pad(f"J{x}", x + .25, 15, 1, 1, net="X", layers=ROUND, drill=0.3) for x in range(10, 50))
        vias = "".join(via(x + .25, 15, net="X") for x in range(10, 50))
        a, b, c = (self.rise("B.Cu", m)[1] for m in ("", vias, pins))
        np.testing.assert_allclose(b, c, rtol=1e-6)
        self.assertLess((c[-1] - c[0]).max(), 0.5 * (a[-1] - a[0]).max())


class Stackup(unittest.TestCase):
    def test_layer_missing_from_the_stackup_gets_a_clear_result(self):
        b = build(ends() + seg(10, 15, 50, 15, 1, "In2.Cu"), (0.4, 0.8, 0.4), leave=("In2.Cu",))
        rail = {"net": "P", "source": checks.pads(b, "J1.1"), "ground": [], "load": [{"name": "J2.1", "at": checks.pads(b, "J2.1"), "amps": 2, "ground": []}]}
        for um in ({}, {"copper_um": 35}):                  # a thickness for all layers still does not say how deep this one lies
            out, maps = checks.verify_physics(b, {"board": {"ambient_c": 25, **um}, "rail": [rail], "part": []}, workers=1)
            self.assertEqual([(c.name, c.verdict) for c in out], [("Copper thickness", checks.INCONCLUSIVE)])
            self.assertIn("In2.Cu", out[0].note)
            self.assertNotIn("plate", maps)
        with self.assertRaisesRegex(kicad.BoardError, "stackup does not list In2.Cu"):
            b.z["In2.Cu"]


class Local(unittest.TestCase):
    """Copper has the resistance of its own temperature, not of the hottest spot on the board."""

    def test_far_hot_part_does_not_warm_the_copper(self):
        body = pad("J1", 4, 15, 2, 2) + pad("J2", 24, 15, 2, 2) + seg(4, 15, 24, 15, 1)
        cold, warm = (heated(body + pad("U1", 56, 15, 4, 4, net="X"), (1.53,), w) for w in (0, 1.0))
        self.assertGreater(warm.hot, 60)
        p = warm.plate
        there = [max(float(m[p.cell(x, 15)]) for m in (warm.top, warm.bottom)) for x in range(4, 25)]
        r20 = 2 * RHO_20C * 18 / 0.035 * 1e3                # mV over 18 mm of track between the pads
        f = lambda t: 1 + checks.TCR * (25 + t - 20)
        self.assertLess(warm.drop.value, 0.93 * r20 * f(warm.hot))              # not the hottest spot
        self.assertGreater(warm.drop.value, 0.98 * r20 * f(min(there)))
        self.assertGreater(warm.drop.value, cold.drop.value)

    def test_copper_heat_follows_the_local_temperature(self):
        """In a board that is much hotter elsewhere, the loss is that of copper at its own temperature."""
        body = pad("J1", 4, 15, 2, 2) + pad("J2", 24, 15, 2, 2) + seg(4, 15, 24, 15, 1) + pad("U1", 56, 15, 4, 4, net="X")
        r = heated(body, (1.53,), 1.0)                      # one watt in the part, the rest in the copper
        p, side = r.plate, 0
        for m in (r.top, r.bottom):
            rim = m[0].sum() + m[-1].sum() + m[:, 0].sum() + m[:, -1].sum()
            side += FILM * m.sum() * p.h ** 2 * 1e-6 + (FILM + 8) * rim * p.h * p.thick / 2 * 1e-6
        copper, w = side - 1.0, sum(j[1] for j in r.joule)
        at = r.result["layers"][0][p.cell(14, 15)]
        self.assertAlmostEqual(copper / (w * (1 + checks.TCR * (5 + at))), 1, delta=0.03)
        self.assertTrue(r.result["settled"])

    def test_drop_is_never_below_a_new_solve_with_the_hot_copper(self):
        """Uneven heat moves current to the colder of two ways; the estimate has to cover that, with several loads and a pour."""
        rng = np.random.default_rng(1)
        body = pad("J1", 5, 15) + pad("J2", 50, 15) + pad("J3", 30, 5) + seg(5, 15, 5, 5, .5) + seg(5, 5, 50, 5, .5) + seg(50, 5, 50, 15, .5) + seg(5, 15, 20, 15, .5) + seg(35, 15, 50, 15, .8) + seg(20, 15, 20, 5, .3)
        body += "(zone (net \"P\") (layer \"F.Cu\") (fill yes (thermal_gap 0.3)) (polygon (pts (xy 19 12) (xy 36 12) (xy 36 18) (xy 19 18))) (filled_polygon (layer \"F.Cu\") (pts (xy 19 12) (xy 36 12) (xy 36 18) (xy 19 18))))\n"
        b = build(body, (1.53,))
        key = lambda ps: [(p.name, p.uuid, p.at) for p in ps]
        amps = {"J2.1": 1.0, "J3.1": 3.0}
        r = checks._job((b, "P", b.thickness, 0.02, 1.0, None, key(checks.pads(b, "J1.1")), {n: (key(checks.pads(b, n)), a) for n, a in amps.items()}, [], list(amps)))
        for k in range(12):
            slope, c = rng.normal(size=2), rng.random()
            warm = lambda x, y: 1 + 0.6 * c + 0.4 * math.tanh((slope[0] * (x - 30) + slope[1] * (y - 10)) / 10)
            m = NetModel(b, "P", 20, b.thickness, 0.02)
            a = np.array([max(warm(x, y) for x, y, _ in ps) for ps in r["spots"]])
            for e, f in zip(m.el, a):
                e.ohms *= f
            xyz = np.array(m.u.xyz)
            m.pour_edges = [(l, i, j, g / [warm(*q) for q in np.rint(xyz[i, :2]).tolist()]) for l, i, j, g in m.pour_edges]
            hot = m.solve(checks.pads(b, "J1.1"), {n: (checks.pads(b, n), v) for n, v in amps.items()})
            for n in amps:
                got = checks._local(r, n, a)[1] * r["drop"][n]
                self.assertGreaterEqual(got, hot.drop[n] * (1 - 1e-6))
                self.assertLess(got, 1.25 * hot.drop[n])


if __name__ == "__main__":
    unittest.main()
