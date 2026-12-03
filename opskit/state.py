"""One JSON record per watch, written atomically.

Two rules this file exists to keep:
 - a missing record is said plainly, because "nothing seen before" is a real state and the
   first sighting must report;
 - a record the program cannot read is never overwritten quietly. Throwing away what you could
   not read is how a run loses an escalation.
"""
import json
import os


class StateError(Exception):
    """The record is not readable, so a write would be a guess."""


class StateStore:
    def __init__(self, path):
        self.path = path
        self.data = {}
        self.missing = not os.path.exists(path)
        self.corrupt = False
        self._parsed = False

    def load(self):
        if self.missing:
            return {}
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (json.JSONDecodeError, ValueError) as e:
            self.corrupt = True
            raise StateError(f"state file {self.path} is not readable JSON: {e}")
        self._parsed = True
        return self.data

    def _ensure(self):
        if not self._parsed and not self.missing:
            self.load()

    def get(self, key, default=None):
        self._ensure()
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value

    def append(self, name, value):
        self.data.setdefault(name, []).append(value)

    def flush(self):
        if not self._parsed and not self.missing:
            try:
                self.load()
            except StateError:
                raise StateError(f"write refused: state file {self.path} is not readable")
        if self.corrupt:
            raise StateError(f"write refused: state file {self.path} is not readable")
        parent = os.path.dirname(self.path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, sort_keys=True, indent=2)
            f.write("\n")
        os.replace(tmp, self.path)
        self.missing = False
        self.corrupt = False
