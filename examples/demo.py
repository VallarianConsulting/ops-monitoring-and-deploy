# The whole thing, end to end, with doubles: no network, no package manager, no shell.
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from opskit.deploy import DeployRunner
from opskit.fakes import (FakeBuilder, FakeClock, FakeCopier, FakeFetcher, FakeHealth,
                          FakeInstaller, FakeLock, FakeMeter, FakeNotifier, FakeRestarter,
                          FakeSource, FakeSwapper, FakeVCS)
from opskit.rules import RateLimiter, Triage
from opskit.state import StateStore
from opskit.watchers import EventFeed, ReportFetcher, SpendMeter

tmp = tempfile.mkdtemp()
store = StateStore(os.path.join(tmp, "watch.json"))
store.load()
clock = FakeClock(1700000000)            # a fixed clock so the story repeats exactly
notifier = FakeNotifier()
item = {"id": "checkout-fails", "title": "checkout fails on one route", "count": 5, "users": 2, "severity": "medium"}
source = FakeSource([item])
triage = Triage(store, clock, cooldown_min=30, escalation_delta=5)
limiter = RateLimiter(store, clock, max_per_window=2, window_min=600)
feed = EventFeed(source, notifier, store, clock, triage, limiter)

print("A watcher, end to end. Nothing here is real data, and nothing calls a network.\n")

print("1. First sighting reports, because there is no record to compare against.")
r = feed.run()
print("   record: " + store.get("log")[-1])
print("   " + r["sent"][0])

print("\n2. The same thing twice says nothing, and says why.")
r = feed.run()
print("   sent: 0   suppressed: " + r["suppressed"][0]["reason"])

print("\n3. It gets worse past the threshold, so it reports.")
item["count"], item["users"] = 12, 4
clock.t += 31 * 60
print("   " + feed.run()["sent"][0])

print("\n4. The rate limit refuses one and does not count it, so the escalation is still owed.")
item["count"] = 20
r = feed.run()
print("   " + r["suppressed"][0]["reason"] + " (counted=" + str(r["counted"]) + ")")
clock.t += 601 * 60
print("   when the window rolls: " + feed.run()["sent"][0])

print("\n5. The meter only speaks when a reading crosses its threshold.")
meter = FakeMeter({"mtd": 40.0, "day": 3.0})
sm = SpendMeter(meter, notifier, StateStore(os.path.join(tmp, "spend.json")), clock, {"mtd": 50.0, "day": 5.0})
print("   below threshold: " + str(sm.run()["sent"]))
meter.reads = {"mtd": 61.0, "day": 4.0}
print("   crossed: " + sm.run()["sent"][0])
print("   the same reading again: " + str(sm.run()["sent"]))

print("\n6. A fetcher refuses a kind it was not given, before it fetches anything.")
rf = ReportFetcher(FakeFetcher({"daily_sales": {"rows": 3}}), StateStore(os.path.join(tmp, "fetch.json")), allowed=("daily_sales",))
print("   " + rf.fetch("daily_sales")["state"])
print("   " + rf.fetch("daily_sales")["state"])
refused = rf.fetch("customer_pii")
print("   " + refused["state"] + ": " + refused["reason"])

print("\n7. The deploy, on the happy path.")
runner = DeployRunner(StateStore(os.path.join(tmp, "deploy.json")), clock, FakeVCS(), FakeCopier(),
                      FakeInstaller(), FakeBuilder(), FakeSwapper(), FakeHealth(), FakeRestarter(),
                      FakeLock(), retries=3)
out = runner.run("staging", expected_marker="build-2")
print("   " + out["result"] + ": " + ", ".join(out["steps"]))

print("\n8. A 200 from the OLD build is not success.")
dstore = StateStore(os.path.join(tmp, "deploy2.json"))
dstore.load()
health = FakeHealth(code=200, marker="build-1")
runner2 = DeployRunner(dstore, clock, FakeVCS(), FakeCopier(), FakeInstaller(), FakeBuilder(),
                       FakeSwapper(), health, FakeRestarter(), FakeLock(), retries=1)
out2 = runner2.run("staging", expected_marker="build-2")
print("   " + out2["result"] + ": " + out2["detail"])
print("   what the record says: " + dstore.get("log")[-1])

print("\n9. A second run while the lock is held is refused, and the refusal is recorded.")
dstore2 = StateStore(os.path.join(tmp, "deploy3.json"))
dstore2.load()
runner3 = DeployRunner(dstore2, clock, FakeVCS(), FakeCopier(), FakeInstaller(), FakeBuilder(),
                       FakeSwapper(), FakeHealth(), FakeRestarter(), FakeLock(held=True), retries=3)
out3 = runner3.run("staging", expected_marker="build-2")
print("   " + out3["result"] + ": " + out3["detail"])
print("   what the record says: " + dstore2.get("log")[0])
