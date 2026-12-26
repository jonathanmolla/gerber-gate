"""Parts that belong at the board edge, and missing paperwork."""
import tempfile
import unittest
from pathlib import Path

import circuit  # noqa: F401  (sets the import path)
from pcb.assembly import analyze_fiducials, analyze_placement
from schematic.audits import audit_datasheet_coverage, audit_sourcing_gate

CORNERS = [(0, 0), (50, 0), (50, 50), (0, 50)]
OUTLINE = {"edges": [{"type": "line", "start": list(a), "end": list(b)} for a, b in zip(CORNERS, CORNERS[1:] + CORNERS[:1])],
           "bounding_box": {"min_x": 0, "min_y": 0, "max_x": 50, "max_y": 50, "width": 50, "height": 50}}


def fp(ref, x, library="", pads=((0, 0),), half=2.0):
    return {"reference": ref, "value": "", "library": library, "layer": "F.Cu", "x": x, "y": 25.0,
            "courtyard": {"min_x": x - half, "max_x": x + half, "min_y": 23, "max_y": 27},
            "pads": [{"number": str(i), "abs_x": x + dx, "abs_y": 25 + dy, "type": "smd"} for i, (dx, dy) in enumerate(pads, 1)]}


def edge(part):
    got = analyze_placement([part], OUTLINE).get("edge_clearance_warnings") or []
    return [(f["rule_id"], f["severity"]) for f in got]


class Edge(unittest.TestCase):
    def test_connectors_marks_and_logos(self):
        for part in (fp("J1", 49, "mylib:XT30"), fp("P4", 47.8), fp("USB1", 49), fp("FD1", 47.2), fp("G***", 47.2, pads=()), fp("H1", 47.6), fp("X9", 49, "Connector_USB:USB_C"), fp("SW1", 49), fp("JP1", 47.8), fp("RV1", 49), fp("SW_RESET1", 49), fp("ENC1", 49), fp("USB_C1", 49), fp("J3", 50)):
            with self.subTest(part["reference"]):
                self.assertEqual(edge(part), [("PM-002", "info")])

    def test_other_parts_and_stray_pads(self):
        self.assertEqual(edge(fp("C1", 47.8)), [("PM-002", "error")])
        self.assertEqual(edge(fp("U1", 49)), [("PM-002", "error")])
        self.assertEqual(edge(fp("J1", 49.5, pads=((-1, 0), (1, 0)))), [("PM-002", "error")])
        self.assertEqual(edge(fp("J1", 60)), [("PM-002", "warning")])
        self.assertEqual(edge(fp("J1", 25)), [])

    def test_copper_keeps_the_boards_own_distance(self):
        for x, limit, want in ((49.3, 0.5, "error"), (49.3, 0.1, "info"), (49.3, None, "info"), (48.9, 0.5, "info")):
            part = fp("J5", x)
            part["pads"][0].update(width=1.0, height=1.0, shape="rect")
            got = analyze_placement([part], OUTLINE, copper_edge_mm=limit)["edge_clearance_warnings"]
            self.assertEqual([f["severity"] for f in got], [want], (x, limit))


class Paperwork(unittest.TestCase):
    PARTS = [{"reference": "R1", "value": "10k", "type": "resistor", "footprint": "R_0402", "in_bom": True}, {"reference": "U1", "value": "X", "type": "ic", "footprint": "SOIC", "in_bom": True}]

    def test_missing_part_numbers_are_information(self):
        with tempfile.TemporaryDirectory() as d:
            project = Path(d) / "a" / "b"
            project.mkdir(parents=True)
            got = audit_datasheet_coverage(self.PARTS, str(project)) + audit_sourcing_gate(self.PARTS)
            self.assertEqual({f["rule_id"]: f["severity"] for f in got}, {"DS-001": "info", "SS-001": "info"})

    def test_datasheet_folder_names(self):
        for name in ("05-datasheets", "Data Sheets", "docs/datasheets-pdf", "05_Datasheet", "component-datasheets", "parts/datasheets", "hardware/docs/datasheets", "datasheets"):
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                project = Path(d) / "a" / "b"
                (project / name).mkdir(parents=True)
                (project / name / "x.pdf").write_bytes(b"%PDF")
                self.assertNotIn("DS-001", [f["rule_id"] for f in audit_datasheet_coverage(self.PARTS, str(project))])

    def test_fiducials_are_information(self):
        self.assertEqual({f["severity"] for f in analyze_fiducials([fp("U1", 20)])["findings"]}, {"info"})


if __name__ == "__main__":
    unittest.main()
