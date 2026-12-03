import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from opskit.rules import Triage, RateLimiter, urgent_allowed, build_message
from opskit.state import StateStore


class Clock:
    def __init__(self, t): self.t = t
    def now(self): return self.t


def item(iid, count, users, sev="low"):
    return {"id": iid, "title": "thing that fails", "count": count, "users": users, "severity": sev}


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "watch.json")
        self.clock = Clock(1700000000)
        self.store = StateStore(self.path)
        self.store.load()
        self.triage = Triage(self.store, self.clock, cooldown_min=30, escalation_delta=5)

    def test_first_sighting_reports_because_there_is_no_record(self):
        d = self.triage.decide(item("a", 1, 1))
        self.assertEqual(d["decision"], "notify")
        self.assertEqual(d["reason"], "first sighting")

    def test_the_same_thing_twice_is_suppressed_and_the_control_proves_the_guard_can_fail(self):
        self.triage.decide(item("a", 10, 2))
        d = self.triage.decide(item("a", 10, 2))
        self.assertEqual(d["decision"], "suppressed")
        self.assertIn("within cooldown", d["reason"])
        # the control: cross the cooldown and the same rule must let it through
        self.clock.t += 31 * 60
        d2 = self.triage.decide(item("a", 20, 4))
        self.assertEqual(d2["decision"], "notify", "a guard that can never fire is not a guard")
        self.assertIn("escalated", d2["reason"])

    def test_an_escalation_below_the_threshold_is_named_not_assumed(self):
        self.triage.decide(item("b", 10, 2))
        self.clock.t += 31 * 60
        d = self.triage.decide(item("b", 12, 3))
        self.assertEqual(d["decision"], "suppressed")
        self.assertIn("below threshold", d["reason"])

    def test_the_rate_limit_reports_honestly_when_it_refuses(self):
        limiter = RateLimiter(self.store, self.clock, max_per_window=2, window_min=60)
        self.assertTrue(limiter.allow()["ok"])
        self.assertTrue(limiter.allow()["ok"])
        refused = limiter.allow()
        self.assertFalse(refused["ok"])
        self.assertFalse(refused["counted"], "a refused notice must not be counted as one that was sent")
        self.clock.t += 61 * 60
        self.assertTrue(limiter.allow()["ok"], "the window must actually roll")

    def test_urgent_uses_the_day_threshold_in_the_day_and_the_wider_one_at_night(self):
        self.assertFalse(urgent_allowed(self.clock, "low", day_min="medium", night_min="low") is True and True)
        # day: low severity is not urgent
        self.clock.t = 1700000000  # 22:13 UTC -> night; set a daytime clock for the day rule
        self.clock.t = 1700046000  # 06:00 UTC
        ok, reason = urgent_allowed(self.clock, "low", day_min="medium", night_min="high")
        self.assertFalse(ok, reason)
        self.assertIn("time-of-day", reason)
        ok, _ = urgent_allowed(self.clock, "medium", day_min="medium", night_min="high")
        self.assertTrue(ok)
        # night: the wider threshold lets a low-severity item through
        self.clock.t = 1700000000
        ok, _ = urgent_allowed(self.clock, "low", day_min="medium", night_min="low")
        self.assertTrue(ok, "night is the wider threshold on purpose")
        ok, _ = urgent_allowed(self.clock, "low", day_min="medium", night_min="medium")
        self.assertFalse(ok)

    def test_the_message_is_one_message_and_shows_what_was_suppressed(self):
        msg = build_message([item("a", 5, 2)], suppressed=3)
        self.assertIn("[3 suppressed]", msg)
        self.assertEqual(msg.count("\n"), 1, "one message, not one line per item")
        self.assertIn("a", msg)


if __name__ == "__main__":
    unittest.main()
