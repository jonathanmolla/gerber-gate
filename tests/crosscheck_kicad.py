"""Compares our reader with KiCad's own IPC-D-356 export, pad by pad.

Usage: python tests/crosscheck_kicad.py board.kicad_pcb ...
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from pcbverify.kicad import read_board
from pcbverify.kicad_cli import find_cli


def check(path):
    b = read_board(path)
    with tempfile.TemporaryDirectory() as d:
        out = Path(d, "n.d356")
        subprocess.run([find_cli(), "pcb", "export", "ipcd356", "-o", str(out), str(path)], check=True, capture_output=True)
        text = out.read_text(encoding="utf-8", errors="replace")
    unit = 0.00254 if "UNITS CUST 0" in text else 0.001
    alias = {m[1]: m[2].strip() for m in re.finditer(r"^P\s+(NNAME\d+)\s+(.*)$", text, re.M)}
    rows = []
    for l in text.splitlines():
        if l[:3] in ("317", "327") and l[20:26].strip() not in ("VIA", ""):
            m = re.search(r"X([+-]\d+)Y([+-]\d+)", l)
            net = l[3:17].strip()
            rows.append((l[20:26].strip(), l[27:31].strip(), alias.get(net, net), int(m[1]) * unit, -int(m[2]) * unit))
    ours = [(p.ref, p.number, p.net, *p.at) for p in b.pads]
    # The export has its own origin: line the two up on their mean over shared pads.
    key = lambda r: (r[0][:6], r[1][:4])
    a, c = {}, {}
    for r in ours:
        a.setdefault(key(r), []).append(r)
    for r in rows:
        c.setdefault(key(r), []).append(r)
    both = [k for k in a if k in c and len(a[k]) == len(c[k]) == 1]
    if not both:
        return f"{path.name}: nothing to compare", False
    dx = sorted(a[k][0][3] - c[k][0][3] for k in both)[len(both) // 2]
    dy = sorted(a[k][0][4] - c[k][0][4] for k in both)[len(both) // 2]
    moved = [k for k in both if abs(a[k][0][3] - c[k][0][3] - dx) > .01 or abs(a[k][0][4] - c[k][0][4] - dy) > .01]
    clean = lambda s: re.sub(r"[^A-Z0-9]", "", s.replace("{slash}", "/").upper())
    nets = [k for k in both if clean(a[k][0][2])[-8:] != clean(c[k][0][2])[-8:]]
    # Names are shortened in the export, so also compare which pads share a net.
    m1, m2 = {}, {}
    split = [k for k in both if m1.setdefault(a[k][0][2], c[k][0][2]) != c[k][0][2] or m2.setdefault(c[k][0][2], a[k][0][2]) != a[k][0][2]]
    ok = not moved and not split
    return (f"{path.name}: {len(both)} pads compared of {len(ours)}; {len(moved)} in a different place, "
            f"{len(split)} grouped into different nets {(moved + split)[:4] if not ok else ''}"), ok


if __name__ == "__main__":
    res = [check(Path(p)) for p in sys.argv[1:]]
    print("\n".join(r for r, _ in res))
    sys.exit(not all(ok for _, ok in res))
