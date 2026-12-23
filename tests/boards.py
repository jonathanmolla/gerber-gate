"""Builds small .kicad_pcb files with known geometry."""
import math
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")    # must be set before NumPy loads, or the matrix maths can take minutes


def pad(ref, x, y, w=1.0, h=1.0, net="P", shape="rect", layers='"F.Cu"', drill=None, num="1", rot=0, pr=None):
    k = "thru_hole" if drill else "smd"
    d = f"(drill {drill})" if drill else ""
    a = f" {pr}" if pr is not None else ""
    return (f'(footprint "t:t" (layer "F.Cu") (at {x} {y} {rot}) (property "Reference" "{ref}") (property "Value" "v")'
            f' (pad "{num}" {k} {shape} (at 0 0{a}) (size {w} {h}) {d} (layers {layers}) (net "{net}") (uuid "{ref}-{num}")))\n')


def seg(x1, y1, x2, y2, w=1.0, layer="F.Cu", net="P", uuid="s"):
    return f'(segment (start {x1} {y1}) (end {x2} {y2}) (width {w}) (layer "{layer}") (net "{net}") (uuid "{uuid}"))\n'


def via(x, y, size=0.6, drill=0.3, net="P"):
    return f'(via (at {x} {y}) (size {size}) (drill {drill}) (layers "F.Cu" "B.Cu") (net "{net}") (uuid "v"))\n'


def zone(pts, layer="F.Cu", net="P", filled=True):
    xy = " ".join(f"(xy {x} {y})" for x, y in pts)
    f = f'(filled_polygon (layer "{layer}") (pts {xy}))' if filled else ""
    return f'(zone (net "{net}") (layer "{layer}") (fill yes (thermal_gap 0.3)) (polygon (pts {xy})) {f})\n'


def board(body, stackup=True):
    st = ('(stackup (layer "F.Cu" (type "copper") (thickness 0.035)) (layer "d" (type "core") (thickness 1.53))'
          ' (layer "B.Cu" (type "copper") (thickness 0.035)))' if stackup else "")
    return ('(kicad_pcb (version 20260206) (generator "pcbnew") (generator_version "10.0") (general (thickness 1.6))\n'
            f'(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))\n(setup {st})\n{body})')


def spin(pts, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(x * c - y * s, x * s + y * c) for x, y in pts]
