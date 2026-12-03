import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from opskit.state import StateStore, StateError


class Clock:
    def __init__(self, t): self.t = t
    def now(self): return self.t


class StateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "watch.json")

    def test_a_missing_state_file_is_said_plainly_and_the_default_is_nothing_seen(self):
        s = StateStore(self.path)
        self.assertTrue(s.missing, "the first run must know it is reading a default, not a record")
        self.assertEqual(s.load(), {})

    def test_a_write_is_atomic_and_leaves_no_temporary_file_behind(self):
        s = StateStore(self.path)
        s.set("seen", {"a": 1})
        s.flush()
        leftovers = [f for f in os.listdir(self.tmp) if f.endswith(".tmp")]
        self.assertEqual(leftovers, [], "the rename must not leave a .tmp behind")
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["seen"]["a"], 1)

    def test_an_unreadable_state_file_is_not_overwritten_quietly(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{not json")
        s = StateStore(self.path)
        with self.assertRaises(StateError) as e:
            s.load()
        self.assertIn("not readable", str(e.exception))
        # The control that proves the guard can fail: a write over an unreadable file
        # must be refused, because it would throw away a record the run cannot read.
        s2 = StateStore(self.path)
        s2.set("seen", {"a": 1})
        with self.assertRaises(StateError) as e:
            s2.flush()
        self.assertIn("refused", str(e.exception))
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(f.read(), "{not json", "the unreadable record must still be there")

    def test_history_is_kept_per_watch_and_a_second_run_sees_the_first(self):
        s = StateStore(self.path)
        s.set("seen", {"a": 2})
        s.append("log", "first")
        s.flush()
        again = StateStore(self.path)
        self.assertEqual(again.get("seen")["a"], 2)
        self.assertEqual(again.get("log"), ["first"])
