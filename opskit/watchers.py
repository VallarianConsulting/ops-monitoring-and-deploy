"""Three watchers on one pattern: read, compare against what was recorded, say something only
when there is something to say.

The rule that matters here: a notice that is refused by the rate limit must not be recorded as
if it had been sent. A dropped notice that consumes its escalation is how a watcher goes quiet
while the thing it watches gets worse.
"""
from .rules import build_message


class EventFeed:
    def __init__(self, source, notifier, store, clock, triage, limiter, urgent=None):
        self.source, self.notifier, self.store = source, notifier, store
        self.clock, self.triage, self.limiter, self.urgent = clock, triage, limiter, urgent

    def run(self):
        sent, suppressed, counted = [], [], False
        for item in self.source.items():
            decision = self.triage.decide(item, record=False)
            if decision["decision"] != "notify":
                suppressed.append({"id": item["id"], "reason": decision["reason"]})
                continue
            allowed = self.limiter.allow()
            if not allowed["ok"]:
                # Not recorded: the escalation is still owed on the next run.
                suppressed.append({"id": item["id"], "reason": allowed["reason"]})
                continue
            counted = counted or allowed["counted"]
            self.triage.commit(item)
            if self.urgent and not self.urgent(self.clock, item["severity"])[0]:
                suppressed.append({"id": item["id"], "reason": self.urgent(self.clock, item["severity"])[1]})
                continue
            text = build_message([item], suppressed=len(suppressed))
            self.notifier.send(text)
            sent.append(text)
        return {"sent": sent, "suppressed": suppressed, "counted": counted}


class SpendMeter:
    def __init__(self, meter, notifier, store, clock, thresholds):
        self.meter, self.notifier, self.store, self.clock = meter, notifier, store, clock
        self.thresholds = {k: float(v) for k, v in thresholds.items()}

    def run(self):
        reading = self.meter.read()
        last = self.store.get("last") or {}
        sent = []
        for name, value in sorted(reading.items()):
            value = float(value)
            threshold = self.thresholds.get(name)
            if threshold is None:
                continue
            if value < threshold:
                continue
            already = last.get(name) or {}
            if already.get("alerted_at") is not None and already.get("crossed") is True:
                continue
            self.store.set("last", {**last, name: {"value": value, "crossed": True, "alerted_at": self.clock.now()}})
            self.store.append("log", f"{name}: crossed {threshold}")
            self.store.flush()
            sent.append(f"{name} crossed {threshold} (now {value})")
        if sent:
            self.notifier.send("\n".join(sent))
        return {"sent": sent, "suppressed": [], "counted": bool(sent)}


class ReportFetcher:
    """A fetcher may only ask for the kinds it was given, and a refused request records nothing."""

    def __init__(self, fetcher, store, allowed):
        self.fetcher, self.store, self.allowed = fetcher, store, tuple(allowed)

    def fetch(self, name):
        if name not in self.allowed:
            self.store.append("log", f"refused: {name} is not a kind this fetcher was given")
            self.store.flush()
            return {"state": "refused", "reason": f"{name} is not a kind this fetcher was given"}
        records = self.store.get("records") or {}
        if name in records:
            return {"state": "nothing changed", "reason": "already fetched"}
        data = self.fetcher.fetch(name)
        records[name] = data
        self.store.set("records", records)
        self.store.append("log", f"fetched: {name}")
        self.store.flush()
        return {"state": "fetched", "data": data}
