import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from opskit.deploy import DeployRunner
from opskit.state import StateStore
from opskit.fakes import FakeVCS, FakeCopier, FakeInstaller, FakeBuilder, FakeSwapper, FakeHealth, FakeRestarter, FakeLock, FakeClock


def env(retries=3):
    tmp = tempfile.mkdtemp()
    store = StateStore(os.path.join(tmp, "deploy.json"))
    store.load()
    clock = FakeClock(1700000000)
    return {
        "store": store, "clock": clock, "tmp": tmp,
        "vcs": FakeVCS(), "copier": FakeCopier(), "installer": FakeInstaller(),
        "builder": FakeBuilder(), "swapper": FakeSwapper(), "health": FakeHealth(),
        "restarter": FakeRestarter(), "lock": FakeLock(), "retries": retries,
    }


class DeployTests(unittest.TestCase):
    def test_the_happy_path_prepares_then_swaps_then_asserts_the_new_build(self):
        e = env()
        r = DeployRunner(**{k: e[k] for k in ("store", "clock", "vcs", "copier", "installer", "builder", "swapper", "health", "restarter", "lock")}, retries=3)
        out = r.run("staging", expected_marker="build-2")
        self.assertEqual(out["result"], "ok", out)
        self.assertEqual(out["steps"], ["lock", "fetch", "copy", "checkout", "install", "build", "swap", "restart", "health"])
        self.assertEqual(e["swapper"].swapped, 1)
        self.assertEqual(e["health"].probes, 1)
        self.assertEqual(e["store"].get("sha"), "sha-1")
        self.assertEqual(e["store"].get("result"), "ok")

    def test_a_failed_build_never_touches_the_serving_tree(self):
        e = env()
        e["builder"].fail = True
        r = DeployRunner(store=e["store"], clock=e["clock"], vcs=e["vcs"], copier=e["copier"], installer=e["installer"],
                         builder=e["builder"], swapper=e["swapper"], health=e["health"], restarter=e["restarter"],
                         lock=e["lock"], retries=3)
        out = r.run("staging", expected_marker="build-2")
        self.assertNotEqual(out["result"], "ok")
        self.assertIn("serving tree was not touched", out["detail"])
        self.assertEqual(e["swapper"].swapped, 0, "a build that failed must not be swapped in")
        self.assertEqual(e["restarter"].restarts, 0, "no restart on a build that never produced a tree")
        self.assertEqual(e["store"].get("failed_sha"), "sha-1")
        self.assertIsNone(e["store"].get("sha"), "the state must still name what is actually serving")

    def test_a_200_from_the_old_build_is_not_a_success_and_rolls_back(self):
        e = env()
        # The control that proves this guard can fail: the same runner accepts the new marker.
        e["health"].code = 200
        e["health"].marker = "build-1"          # still the previous build answering
        r = DeployRunner(store=e["store"], clock=e["clock"], vcs=e["vcs"], copier=e["copier"], installer=e["installer"],
                         builder=e["builder"], swapper=e["swapper"], health=e["health"], restarter=e["restarter"],
                         lock=e["lock"], retries=3)
        out = r.run("staging", expected_marker="build-2")
        self.assertNotEqual(out["result"], "ok")
        self.assertIn("marker", out["detail"])
        self.assertEqual(e["swapper"].rolled_back, 1, "the tree that answered was not the one we built")
        self.assertEqual(e["store"].get("result"), "rolled_back")

    def test_health_retries_are_bounded_and_a_refused_health_rolls_back(self):
        e = env(retries=3)
        e["health"].code = 500
        r = DeployRunner(store=e["store"], clock=e["clock"], vcs=e["vcs"], copier=e["copier"], installer=e["installer"],
                         builder=e["builder"], swapper=e["swapper"], health=e["health"], restarter=e["restarter"],
                         lock=e["lock"], retries=3)
        out = r.run("staging", expected_marker="build-2")
        self.assertEqual(e["health"].probes, 3, "the retry count is part of the interface")
        self.assertEqual(e["swapper"].rolled_back, 1)
        self.assertIn("health", out["detail"])

    def test_the_lock_refuses_a_second_run_and_records_the_refusal(self):
        e = env()
        e["lock"].held = True
        r = DeployRunner(store=e["store"], clock=e["clock"], vcs=e["vcs"], copier=e["copier"], installer=e["installer"],
                         builder=e["builder"], swapper=e["swapper"], health=e["health"], restarter=e["restarter"],
                         lock=e["lock"], retries=3)
        out = r.run("staging", expected_marker="build-2")
        self.assertEqual(out["result"], "refused")
        self.assertIn("already running", out["detail"])
        self.assertEqual(e["vcs"].fetched, 0, "nothing was done")
        self.assertIn("refused", " ".join(e["store"].get("log") or []), "a refusal belongs in the record")

    def test_the_build_cache_is_retried_once_and_kept_not_deleted(self):
        e = env()
        e["builder"].fail_first_with = "internal/font/google/font"
        r = DeployRunner(store=e["store"], clock=e["clock"], vcs=e["vcs"], copier=e["copier"], installer=e["installer"],
                         builder=e["builder"], swapper=e["swapper"], health=e["health"], restarter=e["restarter"],
                         lock=e["lock"], retries=3)
        out = r.run("staging", expected_marker="build-2")
        self.assertEqual(out["result"], "ok", out)
        self.assertEqual(e["builder"].attempts, 2)
        self.assertTrue(e["builder"].cache_kept, "the cache was moved aside, not deleted")
        self.assertIn("clean-cache retry", " ".join(e["store"].get("log") or []))
        # and when the retry also fails, it is called broken rather than retried forever
        e2 = env(); e2["builder"].fail_first_with = "internal/font/google/font"; e2["builder"].always_fail = True
        r2 = DeployRunner(store=e2["store"], clock=e2["clock"], vcs=e2["vcs"], copier=e2["copier"], installer=e2["installer"],
                          builder=e2["builder"], swapper=e2["swapper"], health=e2["health"], restarter=e2["restarter"],
                          lock=e2["lock"], retries=3)
        out2 = r2.run("staging", expected_marker="build-2")
        self.assertEqual(e2["builder"].attempts, 2, "once, not forever")
        self.assertIn("also with a clean cache", out2["detail"])


if __name__ == "__main__":
    unittest.main()
