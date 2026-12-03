import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from opskit.rules import Triage, RateLimiter
from opskit.state import StateStore
from opskit.watchers import EventFeed, SpendMeter, ReportFetcher
from opskit.fakes import FakeSource, FakeMeter, FakeFetcher, FakeNotifier, FakeClock


class WatcherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = StateStore(os.path.join(self.tmp, "watch.json"))
        self.store.load()
        self.clock = FakeClock(1700000000)
        self.triage = Triage(self.store, self.clock, cooldown_min=30, escalation_delta=5)
        self.limiter = RateLimiter(self.store, self.clock, max_per_window=2, window_min=60)

    def test_first_run_notifies_the_second_identical_run_does_nothing(self):
        src = FakeSource([{"id": "a", "title": "checkout fails", "count": 5, "users": 2, "severity": "medium"}])
        n = FakeNotifier()
        feed = EventFeed(src, n, self.store, self.clock, self.triage, self.limiter)
        r1 = feed.run()
        self.assertEqual(len(r1["sent"]), 1)
        r2 = feed.run()
        self.assertEqual(r2["sent"], [])
        self.assertEqual(r2["suppressed"][0]["reason"], "duplicate (within cooldown)")
        self.assertEqual(len(n.sent), 1, "a suppressed item must not be sent")

    def test_a_refused_notice_does_not_consume_the_escalation(self):
        src = FakeSource([{"id": "b", "title": "queue stuck", "count": 10, "users": 1, "severity": "medium"}])
        limiter = RateLimiter(self.store, self.clock, max_per_window=1, window_min=60)
        n = FakeNotifier()
        feed = EventFeed(src, n, self.store, self.clock, Triage(self.store, self.clock, 30, 5), limiter)
        feed.run()
        src.items_list = [{"id": "b", "title": "queue stuck", "count": 20, "users": 1, "severity": "medium"}]
        self.clock.t += 31 * 60
        r = feed.run()
        self.assertEqual(r["sent"], [], "the rate limit refused this one")
        self.assertFalse(r["counted"], "a refused notice is not counted")
        self.assertIn("refused", r["suppressed"][0]["reason"])
        # the control: the same escalation still fires when the window rolls
        self.clock.t += 61 * 60
        r2 = feed.run()
        self.assertEqual(len(r2["sent"]), 1, "a dropped notice must not swallow the escalation")

    def test_the_spend_meter_only_moves_when_the_reading_moves_past_its_threshold(self):
        meter = FakeMeter({"mtd": 40.0, "day": 3.0})
        n = FakeNotifier()
        sm = SpendMeter(meter, n, self.store, self.clock, {"mtd": 50.0, "day": 5.0})
        self.assertEqual(sm.run()["sent"], [], "below the threshold, nothing to say")
        meter.reads = {"mtd": 60.0, "day": 4.0}   # only mtd crossed
        r = sm.run()
        self.assertEqual(len(r["sent"]), 1)
        self.assertIn("mtd", r["sent"][0])
        r2 = sm.run()
        self.assertEqual(r2["sent"], [], "the same reading must not alert twice")

    def test_a_fetcher_refuses_a_kind_it_was_not_given_before_it_fetches_anything(self):
        f = FakeFetcher({"daily_sales": {"rows": 3}})
        store = StateStore(os.path.join(self.tmp, "fetch.json"))
        store.load()
        rf = ReportFetcher(f, store, allowed=("daily_sales",))
        r = rf.fetch("daily_sales")
        self.assertEqual(r["state"], "fetched")
        self.assertIn("rows", store.get("records")["daily_sales"])
        r2 = rf.fetch("daily_sales")
        self.assertEqual(r2["state"], "nothing changed")
        bad = rf.fetch("customer_pii")
        self.assertEqual(bad["state"], "refused")
        self.assertNotIn("customer_pii", store.get("records"), "a refused fetch must record nothing")
        self.assertEqual(f.calls, ["daily_sales"], "refused before it fetched")


if __name__ == "__tests__":
    unittest.main()
