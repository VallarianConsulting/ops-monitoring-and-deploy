"""The decisions: is this new, is it an escalation, is it allowed to be said out loud right now.

Every rule here is written so it can be proven to fail. A guard that can never fire is not a
guard, it is decoration.
"""
import os
import time

SEVERITY_ORDER = ("low", "medium", "high", "critical")


def env_int(name, default):
    v = os.environ.get(name)
    try:
        return int(v) if v not in (None, "") else default
    except ValueError:
        return default


def env_float(name, default):
    v = os.environ.get(name)
    try:
        return float(v) if v not in (None, "") else default
    except ValueError:
        return default


def sev_rank(s):
    return SEVERITY_ORDER.index(s) if s in SEVERITY_ORDER else -1


class Triage:
    """Compare against what was last recorded, not against an absolute number."""

    def __init__(self, store, clock, cooldown_min=30, escalation_delta=5):
        self.store, self.clock = store, clock
        self.cooldown_min, self.escalation_delta = int(cooldown_min), int(escalation_delta)

    def decide(self, item, record=True):
        """Decide first, record only if the notice is actually going out. Recording a notice that
        was refused is how an escalation gets lost."""
        seen = self.store.get("seen") or {}
        prior = seen.get(item["id"])
        if prior is None:
            decision, reason = "notify", "first sighting"
        else:
            grew = item["count"] - prior["count"]
            if grew >= self.escalation_delta:
                decision, reason = "notify", f"escalated by {grew} events"
            elif (self.clock.now() - prior["seen_at"]) < self.cooldown_min * 60:
                decision, reason = "suppressed", "duplicate (within cooldown)"
            else:
                decision, reason = "suppressed", f"below threshold (grew by {grew})"
        if decision == "notify" and record:
            self._record(item, first=prior is None)
        return {"id": item["id"], "decision": decision, "reason": reason}

    def commit(self, item):
        prior = (self.store.get("seen") or {}).get(item["id"])
        self._record(item, first=prior is None)

    def _record(self, item, first):
        seen = self.store.get("seen") or {}
        seen[item["id"]] = {"count": item["count"], "users": item["users"], "seen_at": self.clock.now()}
        self.store.set("seen", seen)
        self.store.append("log", f"{item['id']}: {'first sighting' if first else 'escalated'}")
        self.store.flush()


class RateLimiter:
    """A window with a ceiling. A refused notice is not counted as one that was sent."""

    def __init__(self, store, clock, max_per_window=3, window_min=600):
        self.store, self.clock = store, clock
        self.max, self.window = int(max_per_window), int(window_min) * 60

    def allow(self):
        w = self.store.get("window") or {"opened_at": self.clock.now(), "count": 0}
        if self.clock.now() - w["opened_at"] >= self.window:
            w = {"opened_at": self.clock.now(), "count": 0}
            self.store.append("log", "rate window rolled")
        if w["count"] >= self.max:
            self.store.append("log", "refused: rate limit")
            self.store.flush()
            return {"ok": False, "counted": False, "reason": "refused: rate limit"}
        w["count"] += 1
        self.store.set("window", w)
        self.store.flush()
        return {"ok": True, "counted": True, "reason": "allowed"}


def urgent_allowed(clock, severity, day_min="medium", night_min="low", hour_from=7, hour_to=22):
    """Time-of-day severity. Night is the wider threshold on purpose."""
    hour = time.gmtime(clock.now()).tm_hour
    threshold = day_min if hour_from <= hour < hour_to else night_min
    if sev_rank(severity) < sev_rank(threshold):
        return False, f"suppressed by time-of-day rule (needs {threshold}, got {severity})"
    return True, "urgent"


def build_message(items, suppressed=0):
    """One message, not one line per item. What was suppressed is shown, not hidden."""
    head = f"{len(items)} to report" + (f" [{suppressed} suppressed]" if suppressed else "")
    body = "\n".join(f"- {i['title']} ({i['count']} events / {i['users']} users)" for i in items)
    return head + "\n" + body
