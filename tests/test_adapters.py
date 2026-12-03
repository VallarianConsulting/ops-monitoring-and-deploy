import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys_path = os.path  # noqa
import sys
sys.path.insert(0, ROOT)
from opskit.adapters import AdapterError, DirCopier, FileLock, RenameSwapper


class AdapterTests(unittest.TestCase):
    """The two adapters that can be proven without a network are proven for real."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_the_lock_refuses_a_second_holder_for_real(self):
        path = os.path.join(self.tmp, "deploy.lock")
        a, b = FileLock(path), FileLock(path)
        self.assertTrue(a.acquire())
        self.assertFalse(b.acquire(), "a lock that lets two runs in is not a lock")
        a.release()
        self.assertIsNone(a.fd, "a released lock does not keep a handle")
        b.release()
        self.assertTrue(b.acquire())

    def test_the_swap_is_two_renames_and_the_old_tree_survives_for_a_rollback(self):
        serving = os.path.join(self.tmp, "serving")
        incoming = os.path.join(self.tmp, "incoming")
        previous = os.path.join(self.tmp, "previous")
        os.makedirs(serving); os.makedirs(incoming)
        with open(os.path.join(serving, "build"), "w", encoding="utf-8") as f:
            f.write("old")
        with open(os.path.join(incoming, "build"), "w", encoding="utf-8") as f:
            f.write("new")
        s = RenameSwapper(serving, incoming, previous)
        s.swap()
        with open(os.path.join(serving, "build"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "new")
        with open(os.path.join(previous, "build"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "old", "the old tree must survive, or there is nothing to roll back to")
        s.rollback()
        with open(os.path.join(serving, "build"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "old", "the rollback puts the tree that was serving back")

    def test_a_swap_refuses_when_the_new_tree_was_never_prepared(self):
        s = RenameSwapper(os.path.join(self.tmp, "serving"), os.path.join(self.tmp, "incoming"), os.path.join(self.tmp, "previous"))
        with self.assertRaises(AdapterError) as e:
            s.swap()
        self.assertIn("was not prepared", str(e.exception))

    def test_the_copier_skips_what_the_copy_rebuilds(self):
        src = os.path.join(self.tmp, "src")
        dst = os.path.join(self.tmp, "dst")
        os.makedirs(os.path.join(src, "node_modules"))
        with open(os.path.join(src, "package.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        with open(os.path.join(src, "node_modules", "x"), "w", encoding="utf-8") as f:
            f.write("x")
        DirCopier(src, dst).copy()
        self.assertTrue(os.path.exists(os.path.join(dst, "package.json")))
        self.assertFalse(os.path.exists(os.path.join(dst, "node_modules")), "node_modules is rebuilt in the copy")

    def test_a_real_adapter_names_what_it_cannot_do_rather_than_failing_quietly(self):
        from opskit.adapters import CommandRunner
        r = CommandRunner(self.tmp)
        with self.assertRaises(AdapterError) as e:
            r.run(["definitely-not-a-command", "x"])
        self.assertIn("not available", str(e.exception))


if __name__ == "__main__":
    unittest.main()
