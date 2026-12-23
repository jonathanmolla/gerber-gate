"""The app window's server, and what is carried over from Altium. Made-up input only; needs no KiCad."""
import json
import os
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pcbverify import altium, app
from pcbverify.checks import Check
from pcbverify.sexpr import parse


def design(rules=(), board=None, classes=None):
    d = altium.Design.__new__(altium.Design)
    d.rules, d.board, d.classes, d.count = list(rules), board or {}, classes or {}, {}
    return d


def rule(kind, name, priority=1, scope="All", scope2="All", **k):
    return {"RULEKIND": kind, "NAME": name, "ENABLED": "TRUE", "PRIORITY": str(priority), "SCOPE1EXPRESSION": scope, "SCOPE2EXPRESSION": scope2, **k}


class AltiumFacts(unittest.TestCase):
    def test_rule_records_have_two_extra_bytes(self):
        text = b"|RULEKIND=Clearance|GAP=6mil\0"
        self.assertEqual([r["GAP"] for r in altium.records((b"\x01\x00" + struct.pack("<I", len(text)) + text) * 2, 2)], ["6mil", "6mil"])

    def test_values_are_converted_to_mm(self):
        text, took, left = design([rule("Clearance", "C", GAP="10mil")]).kicad_rules()
        self.assertIn("(constraint clearance (min 0.2540mm))", text)
        self.assertEqual((took, left), (["C"], []))

    def test_highest_priority_comes_last_because_kicad_uses_the_last_match(self):
        text, _, _ = design([rule("Width", "Special", 1, "InNet('A')", MINLIMIT="20mil"), rule("Width", "General", 2, MINLIMIT="6mil")]).kicad_rules()
        self.assertLess(text.index("General"), text.index("Special"))

    def test_net_class_becomes_its_nets(self):
        text, _, _ = design([rule("Width", "P", scope="InNetClass('PWR')", MINLIMIT="20mil")], classes={"PWR": ["V1", "V2"]}).kicad_rules()
        self.assertIn("A.NetName == 'V1' || A.NetName == 'V2'", text)

    def test_rules_not_understood_are_listed_and_never_dropped(self):
        bad = [rule("Clearance", "poly", scope="InPolygon", GAP="8mil"), rule("Clearance", "pair", scope2="InNet('A')", GAP="8mil"),
               rule("Width", "gone", scope="InNetClass('missing')", MINLIMIT="8mil"), rule("Width", "half", scope="InNet('A') Or IsVia", MINLIMIT="8mil"),
               rule("Width", "empty")]
        text, took, left = design(bad).kicad_rules()
        self.assertEqual((took, sorted(left)), ([], ["empty", "gone", "half", "pair", "poly"]))
        self.assertNotIn("(rule", text)

    def test_disabled_rules_are_not_applied(self):
        self.assertEqual(design([{**rule("Clearance", "C", GAP="8mil"), "ENABLED": "FALSE"}]).kicad_rules()[1:], ([], []))

    def test_a_rule_with_a_missing_exception_says_so(self):
        text, took, left = design([rule("Clearance", "C", 2, GAP="8mil"), rule("Clearance", "poly", 1, "InPolygon", GAP="4mil"), rule("Width", "W", MINLIMIT="6mil")]).kicad_rules()
        self.assertIn('"Altium C (exceptions left behind)" (constraint', text)
        self.assertIn('"Altium W" (constraint', text)

    def test_only_the_designs_own_rules_fail_a_converted_board(self):
        from pcbverify.checks import FAIL, INCONCLUSIVE, Check
        from pcbverify.gates.gate import converted_board
        c = [Check("rules", "DRC: clearance", FAIL, note=n) for n in ("(rule 'Altium C' clearance 1 mm)", "(rule 'Altium C (exceptions left behind)' clearance 1 mm)", "zone clearance")]
        self.assertEqual([x.verdict for x in converted_board(c)], [FAIL, INCONCLUSIVE, INCONCLUSIVE])

    def test_altium_copper_is_kept_and_only_empty_planes_are_filled(self):
        from pcbverify.gates.convert import original_pours
        z = lambda u, fill: f'(zone (uuid "{u}")' + (f' (filled_polygon (layer "F.Cu") (pts {fill}))' if fill else "") + ")"
        text, kept, poured = original_pours(f'(kicad_pcb {z("a", "(xy 1 1)")} {z("b", "")})', f'(kicad_pcb {z("a", "(xy 9 9)")} {z("b", "(xy 5 5)")})')
        self.assertEqual((kept, poured), (1, 1))
        self.assertIn("(xy 1 1)", text)
        self.assertIn("(xy 5 5)", text)
        self.assertNotIn("(xy 9 9)", text)

    def test_pours_and_loose_artwork_do_not_fail_a_converted_board(self):
        from pcbverify.gates.gate import certain
        self.assertTrue(certain("Track [A] on Top; Track [B] on Top"))
        self.assertTrue(certain("PTH pad M3 [<no net>] of CN1"))
        self.assertFalse(certain("NPTH pad of H1; Zone [GND] on Top"))
        self.assertFalse(certain("PCB text '1' on Top; Track [A] on Top"))

    def test_stackup_follows_the_links_and_never_invents_loss(self):
        b = {"LAYER1NAME": "Top", "LAYER1NEXT": "39", "LAYER1COPTHICK": "1.4mil", "LAYER1DIELTYPE": "2", "LAYER1DIELCONST": "4.2", "LAYER1DIELHEIGHT": "8mil",
             "LAYER39NAME": "GND", "LAYER39NEXT": "32", "LAYER39COPTHICK": "1.4mil", "LAYER39DIELTYPE": "1", "LAYER39DIELCONST": "4.800", "LAYER39DIELHEIGHT": "12.6mil",
             "LAYER32NAME": "Bottom", "LAYER32NEXT": "0", "LAYER32COPTHICK": "1.4mil"}
        rows = design(board=b).stackup()
        self.assertEqual([r[0] for r in rows], ["Top", "GND", "Bottom"])
        self.assertEqual([r[2]["default"] for r in rows[:-1]], [False, True])
        s = parse(altium.stackup_text(rows, ["F.Cu", "In1.Cu", "B.Cu"]))
        self.assertEqual(len(s.all("layer")), 5)
        self.assertTrue(all(l.get("loss_tangent") is None for l in s.all("layer")))

    def test_looping_stackup_ends(self):
        self.assertEqual(len(design(board={"LAYER1NAME": "Top", "LAYER1NEXT": "1", "LAYER1COPTHICK": "1mil"}).stackup()), 1)


BOARD = '''(kicad_pcb (version 20241229) (generator "t") (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user)) (setup)
(gr_line (start 0 0) (end 10 0) (layer "Edge.Cuts") (uuid "a"))(gr_line (start 10 0) (end 10 10) (layer "Edge.Cuts") (uuid "b"))
(gr_line (start 10 10) (end 0 10) (layer "Edge.Cuts") (uuid "c"))(gr_line (start 0 10) (end 0 0) (layer "Edge.Cuts") (uuid "d"))
(net 0 "") (net 1 "<img src=x>")
(footprint "x" (layer "F.Cu") (uuid "e") (at 3 3) (property "Reference" "R1" (at 0 0) (layer "F.Cu") (uuid "p"))
 (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "<img src=x>") (uuid "f")) (pad "2" smd rect (at 3 0) (size 1 1) (layers "F.Cu") (net 1 "<img src=x>") (uuid "g")))
)'''


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = app.serve()
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.srv.session.tmp.cleanup()

    def call(self, path, body=None, **head):
        data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        r = urllib.request.Request(self.base + path, data=data, headers={"X-Key": self.srv.key, **{k.replace("_", "-"): v for k, v in head.items()}})
        try:
            with urllib.request.urlopen(r) as f:
                return f.status, json.load(f)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def wait(self):
        for _ in range(200):
            j = self.call("/api/job")[1]
            if j["state"] in ("done", "error"):
                return j
            time.sleep(0.05)
        self.fail("no answer")

    def test_other_pages_are_refused(self):
        self.assertEqual(self.call("/api/job", X_Key="wrong")[0], 403)
        self.assertEqual(self.call("/api/job", Host="evil.test")[0], 403)
        self.assertEqual(self.call("/api/check", {}, X_Key="wrong")[0], 403)
        self.assertEqual(self.call("/?key=wrong", X_Key="")[0], 403)

    def test_uploads_stay_in_their_folder(self):
        self.call("/api/upload/start", {})
        for n in ("..%2Fa.kicad_pcb", "a%2F..%2F..%2Fb.kicad_pcb", "C%3A%5Ca.kicad_pcb", ""):
            self.assertEqual(self.call("/api/upload/file", b"x", X_Name=n)[0], 400, n)
        self.assertFalse(self.call("/api/upload/file", b"x", X_Name="a.exe")[1]["kept"])

    def test_opens_a_board_and_escapes_its_names(self):
        self.call("/api/upload/start", {})
        self.assertTrue(self.call("/api/upload/file", BOARD.encode(), X_Name="b.kicad_pcb")[1]["kept"])
        self.call("/api/upload/open", {})
        j = self.wait()
        self.assertEqual(j["state"], "done", j)
        self.assertEqual((j["data"]["size"], j["data"]["parts"]), ([10.0, 10.0], 1))
        self.assertNotIn("<img", j["data"]["picture"]["svg"])

    def test_typed_part_numbers_are_kept_and_bad_ones_explained(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"PCBVERIFY_HOME": d}):
            self.test_opens_a_board_and_escapes_its_names()
            ref = next(iter(self.srv.session.board.info))
            code, r = self.call("/api/labels", {"rows": {ref: {"mpn": "STM32F103C8", "ma": 40}}})
            self.assertEqual((code, r["labels"][ref]), (200, {"mpn": "STM32F103C8", "ma": 40.0}))
            self.assertEqual(self.srv.session.labels()[ref]["ma"], 40.0)
            for bad in ({ref: {"mpn": "chip"}}, {"NOPE1": {"mpn": "STM32F103"}}, ["x"], None):
                code, r = self.call("/api/labels", {"rows": bad})
                self.assertEqual(code, 400, r)
                self.assertTrue(r["message"])

    def test_no_board_and_damaged_board_are_explained(self):
        self.call("/api/upload/start", {})
        self.assertIn("No board", self.call("/api/upload/open", {})[1]["message"])
        self.call("/api/upload/file", b"(kicad_pcb (oops", X_Name="b.kicad_pcb")
        self.call("/api/upload/open", {})
        self.assertEqual(self.wait()["state"], "error")

    def test_nothing_is_exported_after_a_failure(self):
        s = app.Session()
        s.result = {"checks": [Check("rules", "x", app.FAIL)]}
        with self.assertRaises(app.Problem):
            s.export("nowhere")
        s.tmp.cleanup()


class Options(unittest.TestCase):
    def test_bad_numbers_are_named(self):
        for bad in ("x", "nan", "inf", "-100"):
            with self.assertRaisesRegex(app.Problem, "Air"):
                app.number(bad, "Air temperature", -60)

    def test_a_parts_list_must_belong_to_the_board(self):
        from types import SimpleNamespace as NS
        s = app.Session()
        s.board = NS(parts={"R1": "1k"})
        self.assertEqual(s.use_bom("bom.csv", b"Reference,MPN\nR1,ABC\n")["parts"], 1)
        with self.assertRaisesRegex(app.Problem, "another design"):
            s.use_bom("bom.csv", b"Reference,MPN\nQ9,ABC\n")
        with self.assertRaises(ValueError):
            s.use_bom("bom.xlsx", b"not a workbook")
        s.tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
