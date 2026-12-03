import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class DemoTests(unittest.TestCase):
    def test_the_demo_runs_and_shows_the_refusals_not_only_the_happy_path(self):
        out = subprocess.run([sys.executable, "examples/demo.py"], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("first sighting", out.stdout)
        self.assertIn("duplicate (within cooldown)", out.stdout)
        self.assertIn("refused: rate limit", out.stdout)
        self.assertIn("counted=False", out.stdout)
        self.assertIn("is not a kind this fetcher was given", out.stdout)
        self.assertIn("rolled_back", out.stdout)
        self.assertIn("already running", out.stdout)

    def test_no_secret_value_appears_anywhere_in_the_demo_output(self):
        out = subprocess.run([sys.executable, "examples/demo.py"], cwd=ROOT, capture_output=True, text=True, timeout=60)
        for line in out.stdout.splitlines():
            self.assertNotIn("token", line.lower())


if __name__ == "__main__":
    unittest.main()
