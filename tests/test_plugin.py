"""The repository is a Claude plugin and its own marketplace: what an installation needs is there and fits together."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ("datasheets", "emc", "kicad")


def text(path):
    return (ROOT / path).read_text(encoding="utf-8")


class Plugin(unittest.TestCase):
    def test_the_two_files_agree(self):
        plugin, shop = json.loads(text(".claude-plugin/plugin.json")), json.loads(text(".claude-plugin/marketplace.json"))
        self.assertRegex(plugin["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertEqual([(p["name"], p["source"]) for p in shop["plugins"]], [(plugin["name"], "./")])
        self.assertNotIn("version", plugin)                             # without it every commit is an update; with it, one forgotten change keeps users on the old copy
        self.assertIn(f"/plugin install {plugin['name']}@{shop['name']}", text("README.md"))

    def test_every_skill_can_be_found(self):
        self.assertEqual(tuple(sorted(p.parent.name for p in ROOT.glob("skills/*/SKILL.md"))), SKILLS)
        for name in SKILLS:
            head = text(f"skills/{name}/SKILL.md").split("---")[1]
            self.assertRegex(head, rf"(?m)^name: {name}$")
            self.assertIn("${CLAUDE_SKILL_DIR}", text(f"skills/{name}/SKILL.md"))

    def test_scripts_named_in_the_instructions_exist(self):
        for name in SKILLS:
            for path in re.findall(r"<skill-path>/([\w/]+\.(?:py|json|md))", text(f"skills/{name}/SKILL.md")):
                self.assertTrue((ROOT / "skills" / name / path).exists(), f"{name}: {path}")


if __name__ == "__main__":
    unittest.main()
