# ops-monitoring-and-deploy

Two small things that share one record: a watcher that decides whether something changed and
whether it is worth saying out loud, and a deploy runner that polls, prepares a build away from
what is serving, swaps it in only when it is finished, verifies it, and rolls back when it is not.

The reason these exist is the failure mode: a watcher that re-alerts the same thing forever, a
refusal reported as a success, a half-built tree served to a visitor, a health check that answered
200 from the build that was there before. Each of those is a real defect this repo carries a test
for.

Standard library only. No network call in any test.

## How it works

- **Read, compare, say.** A watcher reads a source, compares against what it last recorded, and
  reports only a first sighting or a change past a threshold. Suppressed items are counted and
  shown, not quietly dropped.
- **One record per watch**, JSON, written through a temp file and renamed. A record it cannot read
  is never overwritten quietly - that is how a run loses an escalation.
- **A refused notice is not recorded as if it were sent.** If the rate limit refuses, the
  escalation is still owed on the next run.
- **The deploy runs in a copy.** Fetch, checkout, install, build happen beside the live tree; the
  swap is two renames, so a half-built tree can never be what a visitor gets. Health is not a
  status code: it is the marker that the build we just put in writes.
- **Every external touch is an interface** (`Source`, `Meter`, `Fetcher`, `Notifier`, `VCS`,
  `Copier`, `Installer`, `Builder`, `Swapper`, `Health`, `Restarter`, `Lock`, `Clock`). Tests use
  doubles; the real adapters in `opskit/adapters.py` are thin and take the same interfaces. Two of
  them - the lock and the rename swap - are tested for real, because they can be proven without a
  network.
- **Config comes from the environment only**, and a missing setting is named rather than guessed.
  Secrets are never printed; only their shape is.

## The parts that are not obvious

- A guard that can never fire is not a guard. Every rule here has a control that proves it can
  fail: the same item after the cooldown passes, a threshold that does not fire, a rate limit that
  refuses, a lock that is already held, a health answer of 200 with the wrong marker.
- `counted` is honest: it says whether this run actually counted a notice, not whether it intended
  to.
- The build cache is moved aside once and **kept**, not deleted, so a reader can still see what the
  build choked on. If the retry also fails, the commit is called broken instead of retried forever.
- The record keeps what is actually serving separate from what failed: a failed run must not make
  the record claim a build that is not serving.
- A refused fetch records nothing, and refuses before it asks for anything.
- A missing record is reported as missing. The known-good default is "nothing seen before", so the
  first sighting always reports.

## Running it

```bash
python3 -m unittest discover -s tests
python3 examples/demo.py
python3 -m opskit show          # reads a record; needs no source
python3 -m opskit watch         # needs OPSKIT_STATE_DIR and OPSKIT_SOURCE_URL
```

No install step. Python 3.10 or newer. Settings are in `.env.example`; nothing in it is a real host
or product.

## Example (real output of `python3 examples/demo.py`)

```
A watcher, end to end. Nothing here is real data, and nothing calls a network.

1. First sighting reports, because there is no record to compare against.
   record: checkout-fails: first sighting
   1 to report
- checkout fails on one route (5 events / 2 users)

2. The same thing twice says nothing, and says why.
   sent: 0   suppressed: duplicate (within cooldown)

3. It gets worse past the threshold, so it reports.
   1 to report
- checkout fails on one route (12 events / 4 users)

4. The rate limit refuses one and does not count it, so the escalation is still owed.
   refused: rate limit (counted=False)
   when the window rolls: 1 to report
- checkout fails on one route (20 events / 4 users)

5. The meter only speaks when a reading crosses its threshold.
   below threshold: []
   crossed: mtd crossed 50.0 (now 61.0)
   the same reading again: []

6. A fetcher refuses a kind it was not given, before it fetches anything.
   fetched
   nothing changed
   refused: customer_pii is not a kind this fetcher was given

7. The deploy, on the happy path.
   ok: lock, fetch, copy, checkout, install, build, swap, restart, health

8. A 200 from the OLD build is not success.
   rolled_back: health refused after 1 attempts: health attempt 1: 200, marker build-1 != build-2
   what the record says: rolled_back: health refused after 1 attempts: health attempt 1: 200, marker build-1 != build-2

9. A second run while the lock is held is refused, and the refusal is recorded.
   refused: already running
   what the record says: refused: already running; nothing was done
```

## Test results

Literal output of `python3 -m unittest discover -s tests` from a clean clone:

```
..............................
----------------------------------------------------------------------
Ran 30 tests in 0.209s

OK
```

Covered, each with a control that proves the guard can fail: atomic write with no temp left behind;
a write refused over an unreadable record; first sighting reports; the same item twice is suppressed
and the same rule lets it through after the cooldown; an escalation below the threshold is named, not
assumed; the rate limit reports honestly when it refuses and the window actually rolls; time-of-day
severity uses the day threshold in the day and the wider one at night; a refused notice does not
consume its escalation; the meter only speaks when a reading crosses its threshold; a fetcher refuses
a kind it was not given before it fetches anything; the deploy prepares in a copy and swaps only
after a successful build; a 200 from the old build is a failure and rolls back; health retries are
bounded; a lock refuses a second run and the refusal is recorded; the cache retry happens once and
the cache is kept; the real lock and the real two-rename swap are tested against the filesystem; the
CLI names what is missing instead of guessing, and no output prints a credential value.

The tests run with warnings as errors (`-W error::ResourceWarning`) so an unclosed file is a failure,
not noise.

## Layout

```
opskit/
  state.py       the record: atomic write, refused over an unreadable file
  rules.py       dedupe, escalation, rate limit, time-of-day severity
  watchers.py    event feed, meter, report fetcher
  deploy.py      the runner: prepare in a copy, swap, verify, roll back
  interfaces.py  the shapes everything above depends on
  adapters.py    real, thin adapters (two proven without a network)
  fakes.py       the doubles the demo and tests use
  cli.py         thin CLI, env config only
tests/           one file per area
examples/demo.py
```

MIT licensed.
