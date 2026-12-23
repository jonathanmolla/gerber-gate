"""The test runner must never call a file OK unless its tests ran and passed."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HEAD = "import os\nimport unittest\nclass T(unittest.TestCase):\n    def test_a(self): "


def run(files, *names):
    """A copy of run.py over made-up test files, with no thread limit set from outside."""
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(Path(__file__).with_name("run.py"), d)
        for name, text in files.items():
            Path(d, name).write_text(text)
        env = {k: v for k, v in os.environ.items() if k != "OPENBLAS_NUM_THREADS"}
        return subprocess.run([sys.executable, str(Path(d, "run.py")), *names], capture_output=True, text=True, env=env, timeout=60)


class Runner(unittest.TestCase):
    def test_passing_file_that_prints(self):
        p = run({"test_a.py": HEAD + "print('x')\n"})
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_no_tests_is_a_failure(self):
        for name, files in (("empty file", {"test_a.py": ""}), ("pytest style", {"test_a.py": "def test_a(): assert False\n"}), ("no files", {})):
            with self.subTest(name):
                p = run(files)
                self.assertNotEqual(p.returncode, 0, p.stdout)

    def test_early_exit_is_a_failure_and_later_files_still_run(self):
        for name, text in (("silent", HEAD + "os._exit(0)\n"), ("after a print", "import os\nprint('x', flush=True)\nos._exit(0)\n")):
            with self.subTest(name):
                p = run({"test_a.py": text, "test_b.py": HEAD + "pass\n"})
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                self.assertIn("1 of 2 files OK", p.stdout)

    def test_children_get_the_thread_limit(self):
        p = run({"test_a.py": HEAD + "self.assertEqual(os.environ.get('OPENBLAS_NUM_THREADS'), '2')\n"})
        self.assertEqual(p.returncode, 0, p.stdout)


if __name__ == "__main__":
    unittest.main()
