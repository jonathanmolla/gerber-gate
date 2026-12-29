"""The settings file: .gerber-gate.json, and the old name only in a folder without it."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "kicad" / "scripts"))
from kicad_core.project import CONFIG_FILENAME, OLD_CONFIG_FILENAME, load_user_config
from project_config import _discover_config_paths, load_config


class SettingsFile(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home, self.board = Path(d.name, "home"), Path(d.name, "work", "board")
        self.home.mkdir(), self.board.mkdir(parents=True)
        p = mock.patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home)})
        p.start(), self.addCleanup(p.stop)

    def put(self, folder, name, who):
        Path(folder, name).write_text(json.dumps({"version": 1, "project": {"name": who}, "datasheets": {"allow_private_hosts": who == "yes"}}), encoding="utf-8")

    def test_the_name(self):
        self.assertEqual(CONFIG_FILENAME, ".gerber-gate.json")

    def test_new_name_is_read(self):
        self.put(self.board, CONFIG_FILENAME, "new")
        self.assertEqual(load_config(str(self.board))["project"]["name"], "new")

    def test_old_name_is_read_when_alone(self):
        self.put(self.board, OLD_CONFIG_FILENAME, "old")
        self.assertEqual(load_config(str(self.board))["project"]["name"], "old")

    def test_new_name_replaces_the_old_in_one_folder(self):
        self.put(self.board, OLD_CONFIG_FILENAME, "old")
        self.put(self.board, CONFIG_FILENAME, "new")
        self.assertEqual([os.path.basename(p) for p in _discover_config_paths(str(self.board))], [CONFIG_FILENAME])

    def test_nearer_folder_wins_whatever_the_name(self):
        self.put(self.board.parent, CONFIG_FILENAME, "far")
        self.put(self.board, OLD_CONFIG_FILENAME, "near")
        self.assertEqual(load_config(str(self.board))["project"]["name"], "near")

    def test_home_only_settings(self):
        self.put(self.board, CONFIG_FILENAME, "yes")
        self.assertEqual(load_user_config(), {})
        self.put(self.home, OLD_CONFIG_FILENAME, "yes")
        self.assertTrue(load_user_config()["datasheets"]["allow_private_hosts"])
        self.put(self.home, CONFIG_FILENAME, "no")
        self.assertFalse(load_user_config()["datasheets"]["allow_private_hosts"])


if __name__ == "__main__":
    unittest.main()
