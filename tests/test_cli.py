import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from opskit.cli import main, secret
from opskit.state import StateStore


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        for k in ("OPSKIT_STATE_DIR", "OPSKIT_SOURCE_URL", "OPSKIT_SOURCE_TOKEN"):
            os.environ.pop(k, None)

    def tearDown(self):
        for k in ("OPSKIT_STATE_DIR", "OPSKIT_SOURCE_URL", "OPSKIT_SOURCE_TOKEN"):
            os.environ.pop(k, None)

    def test_it_refuses_to_run_without_config_and_names_what_is_missing(self):
        out = subprocess.run([sys.executable, "-m", "opskit", "watch"], cwd=ROOT,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 1)
        self.assertIn("refused", out.stdout)
        self.assertIn("OPSKIT_STATE_DIR", out.stdout)
        self.assertIn("OPSKIT_SOURCE_URL", out.stdout)

    def test_a_missing_secret_is_said_plainly_and_a_secret_value_is_never_printed(self):
        message = secret("OPSKIT_SOURCE_TOKEN")
        self.assertIn("not set", message)
        os.environ["OPSKIT_SOURCE_TOKEN"] = "a-value-that-must-never-be-printed"
        shape = secret("OPSKIT_SOURCE_TOKEN")
        self.assertIn("chars, value not printed", shape)
        self.assertNotIn("a-value-that-must-never-be-printed", shape)
        os.environ.pop("OPSKIT_SOURCE_TOKEN", None)

    def test_show_reports_what_a_watch_recorded_without_inventing_anything(self):
        os.environ["OPSKIT_STATE_DIR"] = self.tmp
        store = StateStore(os.path.join(self.tmp, "watch.json"))
        store.load()
        store.set("seen", {"x": {"count": 3, "users": 1, "seen_at": 1}})
        store.append("log", "refused: rate limit")
        store.flush()
        out = subprocess.run([sys.executable, "-m", "opskit", "show"], cwd=ROOT,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertIn("refused: rate limit", out.stdout)
        self.assertIn("x", out.stdout)


if __name__ == "__main__":
    unittest.main()
