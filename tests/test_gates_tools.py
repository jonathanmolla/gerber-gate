"""Gates that need KiCad and ngspice. Skipped, visibly, when they are not installed."""
import re
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from boards import board, pad, seg, via, zone
from pcbverify.checks import FAIL, INCONCLUSIVE, PASS
from pcbverify.gates import gate, spice
from pcbverify.gates.common import Refused
from pcbverify.kicad import read_board
from pcbverify.kicad_cli import find_cli

EDGE = "".join(f'(gr_line (start {a} {b}) (end {c} {d}) (stroke (width 0.05) (type solid)) (layer "Edge.Cuts") (uuid "0000000{i}-0000-0000-0000-000000000000"))\n'
               for i, (a, b, c, d) in enumerate(((-5, -10, 45, -10), (45, -10, 45, 10), (45, 10, -5, 10), (-5, 10, -5, -10))))
text = lambda size, w: (f'(gr_text "abc" (at 20 5 0) (layer "F.SilkS") (uuid "00000099-0000-0000-0000-000000000000")'
                        f' (effects (font (size {size} {size}) (thickness {w}))))\n')
hole = lambda x, d: (f'(footprint "t:n" (layer "F.Cu") (at {x} 0) (uuid "00000098-0000-0000-0000-0000000000{x:02d}")'
                     f' (pad "" np_thru_hole circle (at 0 0) (size {d} {d}) (drill {d}) (layers "*.Cu" "*.Mask") (uuid "00000097-0000-0000-0000-0000000000{x:02d}")))\n')
TH = dict(layers='"*.Cu" "*.Mask"')
FAULTS = {   # rule name -> a board that breaks it
    "track width": seg(0, 0, 10, 0, 0.08),
    "copper spacing": seg(0, 0, 10, 0, 0.2) + seg(0, 0.28, 10, 0.28, 0.2, net="Q"),
    "copper to board edge": seg(0, 9.8, 10, 9.8, 0.2),
    "via diameter": via(5, 0, 0.22, 0.15),
    "hole size": via(5, 0, 0.5, 0.12),
    "unplated hole size": hole(5, 0.4),
    "ring around plated holes": pad("A", 5, 0, 1.3, 1.3, "P", "circle", drill=1.0, **TH),
    "hole to hole": via(5, 0) + via(5.45, 0),
    "pad hole to pad hole": pad("A", 5, 0, 1.4, 1.4, "P", "circle", drill=1, **TH) + pad("B", 6.4, 0, 1.4, 1.4, "P", "circle", drill=1, **TH),
    "hole to copper": hole(5, 1) + seg(0, 0.75, 10, 0.75, 0.2),
    "plated hole to track": pad("A", 5, 0, 1.0, 1.0, "P", "circle", drill=0.9, **TH) + seg(0, 0.8, 10, 0.8, 0.2, net="Q"),
    "legend text height": text(0.7, 0.16),
    "legend line width": text(1.2, 0.1),
}
GOOD = (seg(0, 0, 10, 0, 0.2) + via(10, 0) + hole(20, 2) + text(1.2, 0.2) + seg(0, 3, 10, 3, 0.2, net="Q")
        + pad("A", 30, 0, 1.8, 1.8, "P", "circle", drill=1, **TH) + pad("B", 32.54, 0, 1.8, 1.8, "Q", "circle", drill=1, **TH))


def shift(body, dy, dx):
    """Moves a board part. Pad positions (at 0 0) are relative to their footprint and stay."""
    move = lambda m: m[0] if m[1] == "at" and float(m[2]) == float(m[3]) == 0 else f"({m[1]} {float(m[2]) + dx} {float(m[3]) + dy}"
    return re.sub(r"\((at|start|end) ([-\d.]+) ([-\d.]+)", move, body)


def on_disk(d, body):
    d.mkdir()
    t = board(EDGE + body).replace('(25 "Edge.Cuts" user)', '(25 "Edge.Cuts" user) (5 "F.SilkS" user "F.Silkscreen") (7 "B.SilkS" user "B.Silkscreen") (1 "F.Mask" user) (3 "B.Mask" user)')
    for u in ('(uuid "s")', '(uuid "v")'):
        while u in t:                                     # KiCad needs real, unique ids
            on_disk.n += 1
            t = t.replace(u, f'(uuid "10000000-0000-0000-0000-{on_disk.n:012d}")', 1)
    p = d / "b.kicad_pcb"
    p.write_text(t, encoding="utf-8")
    return p


on_disk.n = 0


@unittest.skipUnless(find_cli(), "kicad-cli not found")
class Jlcpcb(unittest.TestCase):
    def test_every_rule_can_fail_and_a_good_board_passes(self):
        faults = "".join(b if k == "copper to board edge" else shift(b, -7.5 + n % 5 * 3.4, n // 5 * 14 - 3) for n, (k, b) in enumerate(FAULTS.items()))
        with tempfile.TemporaryDirectory() as d, ThreadPoolExecutor(2) as ex:
            bad, good = ex.map(lambda p: gate.maker(read_board(p), find_cli()), [on_disk(Path(d, "bad"), faults), on_disk(Path(d, "good"), GOOD)])
        self.assertEqual([c.verdict for c in good if c.name.startswith("JLCPCB track, spacing")], [PASS], good)
        found = {c.name.split(":")[0][7:] for c in bad if c.verdict != PASS}
        self.assertEqual(set(FAULTS) - found, set())

    def test_renamed_layers_and_ignored_rules(self):
        """KiCad silently drops a rule file that names a layer the board does not have."""
        with tempfile.TemporaryDirectory() as d, ThreadPoolExecutor(2) as ex:
            p = on_disk(Path(d, "p"), FAULTS["track width"])
            p.write_text(p.read_text(encoding="utf-8").replace("F.Silkscreen", "Top Overlay").replace("B.Silkscreen", "Bottom Overlay"), encoding="utf-8")
            job = ex.submit(gate.maker, read_board(p), find_cli())
            q = on_disk(Path(d, "q"), FAULTS["track width"])
            b = read_board(q)
            out = job.result()
            with mock.patch.object(gate.makers, "rules", lambda *a: '(version 1)\n(rule "JLCPCB x" (layer "No Such") (constraint track_width (min 1mm)))\n'):
                broken = gate.maker(b, find_cli())
        self.assertTrue(any(c.name.startswith("JLCPCB track width") and c.verdict == FAIL for c in out), out)
        self.assertEqual([c.verdict for c in broken], [INCONCLUSIVE])

    def test_export_is_complete_and_never_mixes_with_old_files(self):
        with tempfile.TemporaryDirectory() as d:
            b = read_board(on_disk(Path(d, "p"), GOOD))
            out = gate.export(b, find_cli(), Path(d, "r"))
            self.assertEqual([c.verdict for c in out], [PASS], out)
            with self.assertRaises(Refused):
                gate.export(b, find_cli(), Path(d, "r"))


@unittest.skipUnless(find_cli() and spice.find_ngspice(), "ngspice not found")
class Ngspice(unittest.TestCase):
    def run_deck(self, deck, *checks, timeout=30):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "x.cir")
            p.write_text("title\n" + deck, encoding="utf-8")
            res, out, _ = spice.simulate(p, list(checks), timeout)
            return out + (spice.judge_all(res, checks) if res else [])

    def one(self, analysis, expr, **k):
        return {"name": "m", "analysis": analysis, "expr": expr, **k}

    def test_known_answers(self):
        deck = "V1 in 0 DC 10 AC 1\nR1 in out 1k\nR2 out 0 3k\n.op\n.end\n"
        self.assertEqual([c.verdict for c in self.run_deck(deck, self.one("op", "v(out)", min=7.499, max=7.501))], [PASS])
        self.assertEqual([c.verdict for c in self.run_deck(deck, self.one("op", "v(out)", max=7.4))], [FAIL])

    def test_failures_name_the_net_or_the_model(self):
        op = self.one("op", "v(a)", min=-99, max=99)
        names = lambda deck, c=op: " | ".join(x.name for x in self.run_deck(deck, c) if x.verdict != PASS)
        self.assertIn("mid", names("V1 a 0 1\nC1 a mid 1u\nC2 mid 0 1u\n.op\n.end\n"))
        self.assertIn("Model missing", names("V1 a 0 1\nR1 a b 1k\nD1 b 0 nomodel\n.op\n.end\n"))
        self.assertIn("Model missing", names("V1 a 0 1\nX1 a 0 nosub\n.op\n.end\n"))
        self.assertNotEqual("", names("V1 a 0 1\nR1 a 0 1\n.op\n.end\n", self.one("op", "v(zz)", max=1)))
        self.assertNotEqual("", names("V1 a 0 1\nR1 a 0 1\n.op\n.end\n", self.one("tran", "v(a)", max=2)))
        self.assertNotEqual("", names("V1 a 0 1\nV2 a 0 2\nR1 a 0 1\n.op\n.end\n"))

    def test_worker_ignores_files_beside_the_deck(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "json.py").write_text("raise SystemExit('ran')")
            p = Path(d, "x.cir")
            p.write_text("title\nV1 in 0 DC 10\nR1 in out 1k\nR2 out 0 3k\n.op\n.end\n")
            checks = [self.one("op", "v(out)", min=7.499, max=7.501)]
            res, out, _ = spice.simulate(p, checks, 30)
        self.assertEqual([c.verdict for c in out + spice.judge_all(res, checks)], [PASS])

    def test_worker_keeps_user_packages(self):
        """Some Pythons hold NumPy in the user's own site-packages, which -I would hide."""
        with mock.patch.object(spice.subprocess, "run", wraps=subprocess.run) as run:
            self.run_deck("V1 a 0 1\nR1 a 0 1\n.op\n.end\n", self.one("op", "v(a)", max=2))
        argv = run.call_args.args[0]
        ask = "import sys; print(sys.flags.no_user_site, sys.flags.safe_path)"
        got = subprocess.run(argv[:argv.index("-c")] + ["-c", ask], capture_output=True, text=True).stdout.split()
        self.assertEqual(got, ["0", "True"])

    def test_micro_signs_mean_micro(self):
        for u in ("\u00b5", "\u03bc"):                    # micro sign, Greek mu
            with self.subTest(hex(ord(u))):
                deck = f"V1 in 0 DC 10\nR1 in out 1k\nR2 out 0 3000000000{u}\n.op\n.end\n"
                self.assertEqual([c.verdict for c in self.run_deck(deck, self.one("op", "v(out)", min=7.499, max=7.501))], [PASS])
                deck = f"V1 in 0 DC 10\nR1 in out 1k\nC1 out 0 1n\n.tran 1{u}s\n+ 5{u}s\n.end\n"
                got = self.run_deck(deck, self.one("tran", "time", min=4.9e-6, max=5.1e-6))
                self.assertEqual([c.verdict for c in got], [PASS], got)

    def test_deck_cannot_run_commands(self):
        with self.assertRaises(Refused):
            self.run_deck("V1 a 0 1\n.control\nshell echo hi\n.endc\n.end\n", self.one("op", "v(a)", max=2))


if __name__ == "__main__":
    unittest.main()
