"""Every limit in the code must be explained in references/rules.md, with the same value."""
import importlib
import re
import unittest
from pathlib import Path

from pcbverify import highspeed, parts

TEXT = Path(__file__).parent.parent.joinpath("references", "rules.md").read_text(encoding="utf-8")
ROWS = [[c.strip() for c in l.strip().strip("|").split("|")] for l in TEXT.splitlines() if l.startswith("|")]
MODULES = ("pdn", "auto", "supplies", "analyse", "highspeed", "layers", "checks", "copper", "kicad", "network", "radio", "parts", "protect")
PHYSICS = {"network.C0", "network.MU0", "network.SIGMA", "pdn.MU0", "highspeed.C0", "radio.C0"}


class Rules(unittest.TestCase):
    def test_every_limit_is_explained_with_its_value(self):
        said = {r[0].strip("`"): r[1].strip("`") for r in ROWS if r[0].startswith("`")}
        have = {}
        for m in MODULES:
            mod = importlib.import_module(f"pcbverify.{m}")
            src = Path(mod.__file__).read_text(encoding="utf-8")
            for name in {n for line in re.findall(r"^([A-Z][A-Z0-9_]*(?:, [A-Z][A-Z0-9_]*)*) = ", src, re.M) for n in line.split(", ")}:
                v = getattr(mod, name)
                if isinstance(v, (int, float)) or isinstance(v, dict) and v and all(isinstance(x, float) for x in v.values()):
                    if f"{m}.{name}" not in PHYSICS:
                        have[f"{m}.{name}"] = repr(v)
        self.assertGreater(len(have), 15)
        self.assertEqual(have, said)

    def test_every_basis_is_known_and_design_goals_have_a_reason(self):
        for r in ROWS:
            if r[0].startswith("`"):
                self.assertIn(r[2], ("Published", "Formula", "Design goal", "Estimate", "Internal"), r[0])
                self.assertTrue(r[3], r[0])
                if r[2] == "Published":
                    self.assertRegex(r[3], r"\]\[", r[0])

    def test_every_link_is_explained(self):
        rows = {r[0]: r for r in ROWS if len(r) == 5}
        for name, _, ohms, _, _, tol, skew in highspeed.LINKS:
            r = rows[name]
            self.assertIn(f"{ohms} Ω", r[1])
            if tol:
                self.assertIn(f"±{100 * tol:.0f}%", r[1])
            self.assertEqual(r[2], f"{skew:g} ps" if skew else "none", name)
            self.assertEqual(r[3] == "Published" and bool(tol), name in highspeed.BACKED, name)
        for x in highspeed.SINGLE:
            self.assertIn(x[0], TEXT)

    def test_every_chip_has_a_datasheet(self):
        rows = {r[0]: r for r in ROWS if len(r) == 5}
        for name, _, d in parts.LIBRARY:
            r = rows[name]
            self.assertRegex(r[4], r"\]\[", name)
            for v in (d["volts"][0], d["volts"][1]):
                if v is not None:
                    self.assertIn(f"{v:g}", re.sub(r"\.0(?!\d)", "", r[1]), name)
            for v in (d.get("ma"), d.get("most"), d.get("out_ma"), d.get("typ")):
                if v:
                    self.assertIn(f"{v}", r[2], name)
            for _, v, _ in d.get("each", ()):
                self.assertIn(f"{v:g}", r[2] + r[3], name)
            if "limit" in d:
                self.assertIn(f"{d['limit'][1]} V / ", r[2], name)
                self.assertIn("{:g}-{:g} kΩ".format(*d["limit"][2]), r[3], name)
            if "eff" in d:
                self.assertIn("Efficiency {} for outputs of {} V or more".format(*d["eff"]), r[3], name)
            for c in (d.get("cout") and d["cout"](100), d.get("vm")):
                if c:
                    self.assertIn(f"{c * 1e6:g} µF", r[3], name)
            if "top" in d:
                self.assertIn(f"at most {d['top'] * 1e6:g} µF", r[3], name)
            if "esr" in d:
                lo, hi = d["esr"]
                self.assertIn(f"{lo:g} to {hi:g} Ω" if lo else f"at most {hi:g} Ω", r[3], name)
            self.assertEqual(bool(d.get("ceramic")), "no electrolytic" in r[3], name)
        for name, _, t in parts.FETS:
            self.assertEqual(rows[name][1:3], [f"{t['type']}-channel", f"{t['vgs']} V"], name)
            self.assertEqual(rows[name][3], {8: "S 1-3, G 4, D 5-8", 3: "G 1, S 2, D 3", 0: ""}[len(t.get("pads", {}))], name)
            self.assertRegex(rows[name][4], r"\]\[", name)
        for name, _, z in parts.ZENERS:
            self.assertRegex(TEXT, rf"\| {name} \| {z['most']} V \| \[[^\]]+\]\[")
        for name, _, ma in parts.RATED:
            self.assertRegex(TEXT, rf"\| {name} \| {ma} mA[^|]*\| \[[^\]]+\]\[")

    def test_links_in_the_file_exist(self):
        used, given = set(re.findall(r"\]\[([\w-]+)\]", TEXT)), set(re.findall(r"^\[([\w-]+)\]: https://", TEXT, re.M))
        self.assertEqual(used, given)


if __name__ == "__main__":
    unittest.main()
