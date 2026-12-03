"""A thin CLI. Config comes from the environment only, and a missing setting is named, not
guessed. Secrets are never printed - only whether they are set."""
import os
import sys

from .adapters import HttpJsonSource, HttpHealth, PrintNotifier, RealClock, FileLock
from .rules import RateLimiter, Triage, env_int
from .state import StateStore, StateError
from .watchers import EventFeed

DOC = """usage: python3 -m opskit <watch|show>

  watch   run one watch and print what it decides
  show    print what a watch has recorded, and what it refused
"""
NEEDED = {"show": ("OPSKIT_STATE_DIR",), "watch": ("OPSKIT_STATE_DIR", "OPSKIT_SOURCE_URL")}
SECRET_NAMES = ("OPSKIT_SOURCE_TOKEN",)


def secret(name):
    v = os.environ.get(name)
    if not v:
        return f"{name} is not set; a secret comes from the environment only"
    return f"{name}: {len(v)} chars, value not printed"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(DOC)
        return 0
    cmd = argv[0]
    missing = [k for k in NEEDED[cmd] if not os.environ.get(k)]
    if missing:
        print("refused: " + ", ".join(missing) + " is not set; config comes from the environment only")
        return 1
    state_dir = os.environ["OPSKIT_STATE_DIR"]
    store = StateStore(os.path.join(state_dir, "watch.json"))
    try:
        store.load()
    except StateError as e:
        print(f"refused: {e}")
        return 1
    clock = RealClock()
    if cmd == "show":
        print("recorded: " + str(store.get("seen") or {}))
        print("source: not needed to read a record")
        for line in store.get("log") or []:
            print("record: " + line)
        return 0
    if cmd == "watch":
        source = HttpJsonSource(os.environ["OPSKIT_SOURCE_URL"])
        triage = Triage(store, clock, env_int("OPSKIT_COOLDOWN_MIN", 30), env_int("OPSKIT_ESCALATION_DELTA", 5))
        limiter = RateLimiter(store, clock, env_int("OPSKIT_RATE_MAX", 3), env_int("OPSKIT_WINDOW_MIN", 600))
        feed = EventFeed(source, PrintNotifier(), store, clock, triage, limiter)
        out = feed.run()
        for text in out["sent"]:
            print(text)
        for s in out["suppressed"]:
            print(f"suppressed {s['id']}: {s['reason']}")
        print(f"sent {len(out['sent'])}, suppressed {len(out['suppressed'])}, counted={out['counted']}")
        print(f"credential: {secret('OPSKIT_SOURCE_TOKEN')}")
        return 0
    print(DOC)
    return 1


def lock(path):
    return FileLock(path)
