"""The deploy runner: poll, prepare in a copy, swap only a finished build, verify, roll back.

Three rules this file exists to keep:
 - a build that failed must never be swapped into the tree that is serving, so a half-built
   app is never what a visitor sees;
 - a health answer of 200 is not success. Success is 200 from the build we just put in,
   confirmed by the marker that build writes;
 - a lock is a refusal, and a refusal belongs in the record like anything else.
"""
import time

FONT_CACHE_MARKER = "internal/font/google/font"


class DeployRunner:
    def __init__(self, store, clock, vcs, copier, installer, builder, swapper, health,
                 restarter, lock, retries=3, sleep=0):
        self.store, self.clock = store, clock
        self.vcs, self.copier, self.installer, self.builder = vcs, copier, installer, builder
        self.swapper, self.health, self.restarter, self.lock = swapper, health, restarter, lock
        self.retries, self.sleep = int(retries), float(sleep)

    def run(self, target, expected_marker):
        steps = []
        if not self.lock.acquire():
            self._record(None, "refused", "already running; nothing was done")
            return {"result": "refused", "detail": "already running", "steps": ["lock"]}
        steps.append("lock")

        sha = self.vcs.fetch(target)
        steps.append("fetch")
        self.copier.copy()
        steps.append("copy")
        self.vcs.checkout(sha)
        steps.append("checkout")
        self.installer.install()
        steps.append("install")

        build = self._build()
        steps.append("build")
        if not build["ok"]:
            self._record(None, "failed", build["detail"], failed_sha=sha)
            return {"result": "failed", "detail": build["detail"], "steps": steps}

        serving_before = self.store.get("sha")
        self.swapper.swap()
        steps.append("swap")
        self.store.set("sha", sha)
        self.store.append("log", f"swapped in {sha}")
        self.restarter.restart()
        steps.append("restart")

        health = self._health(expected_marker)
        steps.append("health")
        if not health["ok"]:
            self.store.set("sha", serving_before)
            self.swapper.rollback()
            self.restarter.restart()
            self._record(serving_before, "rolled_back", health["detail"], failed_sha=sha)
            return {"result": "rolled_back", "detail": health["detail"], "steps": steps}

        self._record(sha, "ok", f"serving {sha}, marker confirmed")
        return {"result": "ok", "detail": f"serving {sha}", "steps": steps}

    def _build(self):
        first = self.builder.build()
        if first["ok"]:
            return first
        # The cache is moved aside once and kept, not deleted: if the retry also fails, the
        # reader can still see what the build actually choked on.
        if FONT_CACHE_MARKER in first["detail"]:
            kept = self.builder.move_cache_aside()
            self.store.append("log", f"clean-cache retry once (cache kept at {kept})")
            second = self.builder.build()
            if second["ok"]:
                self.store.append("log", "build passed on the clean-cache retry")
                return second
            return {"ok": False, "detail": f"build failed, also with a clean cache; the serving tree was not touched"}
        return {"ok": False, "detail": f"{first['detail']}; the serving tree was not touched"}

    def _health(self, expected_marker):
        detail = None
        for attempt in range(1, self.retries + 1):
            probe = self.health.probe()
            if probe["code"] == 200 and probe["marker"] == expected_marker:
                return {"ok": True, "detail": f"200 with marker {probe['marker']}"}
            detail = f"health attempt {attempt}: {probe['code']}, marker {probe['marker']} != {expected_marker}"
            if self.sleep:
                time.sleep(self.sleep)
        return {"ok": False, "detail": f"health refused after {self.retries} attempts: {detail}"}

    def _record(self, sha, result, detail, failed_sha=None):
        self.store.set("result", result)
        if sha:
            self.store.set("sha", sha)
        if failed_sha:
            self.store.set("failed_sha", failed_sha)
        self.store.append("log", f"{result}: {detail}")
        self.store.flush()
