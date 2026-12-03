"""Doubles for every interface. No test in this repo makes a network call, runs a shell
command, or touches a package manager."""


class FakeClock:
    def __init__(self, t=0): self.t = t
    def now(self): return self.t


class FakeSource:
    def __init__(self, items): self.items_list = items
    def items(self): return self.items_list


class FakeMeter:
    def __init__(self, reads): self.reads = reads
    def read(self): return dict(self.reads)


class FakeFetcher:
    def __init__(self, data):
        self.data, self.calls = data, []
    def fetch(self, name):
        self.calls.append(name)
        return self.data[name]


class FakeNotifier:
    def __init__(self): self.sent = []
    def send(self, text):
        self.sent.append(text)
        return True


class FakeVCS:
    def __init__(self): self.fetched, self.checked_out = 0, []
    def fetch(self, target):
        self.fetched += 1
        return "sha-1"
    def checkout(self, ref): self.checked_out.append(ref)


class FakeCopier:
    def __init__(self): self.copied = 0
    def copy(self): self.copied += 1


class FakeInstaller:
    def __init__(self): self.installed = 0
    def install(self): self.installed += 1


class FakeBuilder:
    def __init__(self, fail=False, fail_first_with=None, always_fail=False):
        self.fail, self.fail_first_with, self.always_fail = fail, fail_first_with, always_fail
        self.attempts, self.cache_kept, self.cache_moved = 0, False, False

    def build(self):
        self.attempts += 1
        if self.fail:
            return {"ok": False, "detail": "build failed"}
        if self.fail_first_with and self.attempts == 1:
            return {"ok": False, "detail": f"build failed on {self.fail_first_with}"}
        if self.always_fail:
            return {"ok": False, "detail": "build failed"}
        return {"ok": True, "detail": "built"}

    def move_cache_aside(self):
        # moved aside, kept - the point is that it is not deleted
        self.cache_kept = True
        self.cache_moved = True
        return "cache-kept"


class FakeSwapper:
    def __init__(self): self.swapped, self.rolled_back = 0, 0
    def swap(self): self.swapped += 1
    def rollback(self): self.rolled_back += 1


class FakeHealth:
    def __init__(self, code=200, marker="build-2"):
        self.code, self.marker, self.probes = code, marker, 0
    def probe(self):
        self.probes += 1
        return {"code": self.code, "marker": self.marker}


class FakeRestarter:
    def __init__(self): self.restarts = 0
    def restart(self): self.restarts += 1


class FakeLock:
    def __init__(self, held=False): self.held = held
    def acquire(self): return not self.held
