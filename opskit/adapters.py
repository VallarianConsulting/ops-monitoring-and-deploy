"""Real adapters. The suite does not make a network call, so these are thin and are named as
such. Two of them can be proven without a network and are tested: the lock, and the swap by two
renames. The rest take the same interfaces the doubles implement, so a production run and a test
run go through the same code.
"""
import fcntl
import json
import os
import shutil
import subprocess
import time
import urllib.request


class AdapterError(Exception):
    """A real adapter was asked to do something it cannot do from where it stands."""


class RealClock:
    def now(self):
        return int(time.time())


class FileLock:
    def __init__(self, path):
        self.path, self.fd = path, None

    def __del__(self):
        # A lock holder that is dropped must not leave a handle behind. The close can fail during
        # interpreter shutdown, which is the only case this guards.
        if self.fd:
            try:
                self.fd.close()
            except Exception:
                pass

    def acquire(self):
        parent = os.path.dirname(self.path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self.fd = open(self.path, "w", encoding="utf-8")
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            # A failed acquisition does not get to keep a handle open.
            self.fd.close()
            self.fd = None
            return False
        return True

    def release(self):
        if self.fd:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            self.fd.close()
            self.fd = None


class DirCopier:
    """Copy a tree beside the live one. node_modules and the build output are rebuilt in the
    copy, so copying them would only be wasted work."""

    def __init__(self, source, target, skip=("node_modules", ".next")):
        self.source, self.target, self.skip = source, target, tuple(skip)

    def copy(self):
        if not os.path.isdir(self.source):
            raise AdapterError(f"cannot copy {self.source}: not a directory")
        shutil.copytree(self.source, self.target, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(*self.skip))
        return self.target


class RenameSwapper:
    """Two renames, nothing else. A copy into the serving tree is where a half-built tree gets
    served; a rename is atomic, and the old tree survives at `previous` so a rollback is possible."""

    def __init__(self, serving, incoming, previous):
        self.serving, self.incoming, self.previous = serving, incoming, previous
        self.swapped = False

    def swap(self):
        if not os.path.isdir(self.incoming):
            raise AdapterError(f"cannot swap: {self.incoming} was not prepared")
        if os.path.isdir(self.serving):
            os.rename(self.serving, self.previous)
        os.rename(self.incoming, self.serving)
        self.swapped = True
        return self.serving

    def rollback(self):
        if not self.swapped or not os.path.isdir(self.previous):
            raise AdapterError("nothing to roll back to")
        if os.path.isdir(self.serving):
            shutil.rmtree(self.serving)
        os.rename(self.previous, self.serving)
        return self.serving


class CommandRunner:
    def __init__(self, cwd=None):
        self.cwd = cwd

    def run(self, argv, timeout=120):
        try:
            p = subprocess.run(argv, cwd=self.cwd, capture_output=True, text=True, timeout=timeout)
        except FileNotFoundError:
            raise AdapterError(f"{argv[0]} is not available")
        return {"ok": p.returncode == 0, "detail": (p.stdout or p.stderr).strip()[:400]}


class GitVCS:
    def __init__(self, repo, runner=None):
        self.repo, self.runner = repo, runner or CommandRunner(repo)

    def fetch(self, target):
        r = self.runner.run(["git", "fetch", "origin", target])
        if not r["ok"]:
            raise AdapterError(f"git fetch origin {target} failed: {r['detail']}")
        sha = self.runner.run(["git", "rev-parse", "FETCH_HEAD"])
        if not sha["ok"]:
            raise AdapterError(f"cannot name the commit: {sha['detail']}")
        return sha["detail"]

    def checkout(self, ref):
        r = self.runner.run(["git", "checkout", "-f", "-B", "opskit", ref])
        if not r["ok"]:
            raise AdapterError(f"git checkout {ref} failed: {r['detail']}")


class HttpHealth:
    """The marker is what the serving build says it is. A 200 with the old marker is not a
    success, which is why probe returns both."""

    def __init__(self, url, marker_path=None, timeout=5):
        self.url, self.marker_path, self.timeout = url, marker_path, timeout

    def probe(self):
        try:
            with urllib.request.urlopen(self.url, timeout=self.timeout) as r:
                code = r.status
        except Exception as e:
            return {"code": 000, "marker": f"unreachable ({type(e).__name__})"}
        marker = None
        if self.marker_path and os.path.exists(self.marker_path):
            with open(self.marker_path, encoding="utf-8") as f:
                marker = f.read().strip()
        return {"code": code, "marker": marker}


class HttpJsonSource:
    def __init__(self, url, key="items", timeout=20):
        self.url, self.key, self.timeout = url, key, timeout

    def items(self):
        req = urllib.request.Request(self.url, headers={"User-Agent": "opskit/1.0 (watcher)"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.load(r)
        except Exception as e:
            raise AdapterError(f"cannot read {self.url}: {type(e).__name__}")
        return data.get(self.key) if isinstance(data, dict) else data


class PrintNotifier:
    def send(self, text):
        print(text)
        return True
