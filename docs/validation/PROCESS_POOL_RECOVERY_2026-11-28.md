# Proactive worker recovery after browser cancellation

## Root cause found during acceptance

The first full-filter Chromium run completed its public-page checks, but the subsequent native WebKit readiness gate returned HTTP 503 with the correct fresh nonce and runtime manifest. An independent request through the same Mac WireGuard proxy confirmed `ready=false`; the gate was not bypassed. The integration owner observed that the candidate service was still running with no worker children, no OOM and no service restart.

`BoundedProcessPool._inspect_once()` stopped a worker after cancellation, timeout or transport failure and then returned that stopped worker to `available`. The replacement was started only by a future `worker.exchange()`. A quiet server therefore remained genuinely unready. Parent-cache hits could continue serving already verified results without ever starting a worker. Earlier tests checked that a **new uncached image** recovered the pool; they did not check idle recovery after the browser cancelled its remaining image requests.

This fix is limited to process lifecycle and its tests. It changes no image policy, classifier threshold, model, original holdout, profile, certificate, or production configuration. The existing health predicate remains unchanged and stays false until workers have actually acknowledged readiness.

## Corrected lifecycle

After a failed inspection reaps its old worker, the slot is held outside the available queue. One owned recovery task starts and warms that slot. It is returned to `available` only after a successful startup acknowledgement, a live process, and a cleared poison state are observed. A replacement never overlaps its old process: a poisoned unreaped process remains attached to its slot, and startup waits for it before spawning.

Recovery tasks contain a worker slot and an empty asynchronous context; they do not capture a request or image payload. There is at most one recovery task per fixed worker slot. Worker startup is serialized per slot. `ready_info` is cleared whenever a worker is stopped or killed, and a new start does not reuse a stale acknowledgement.

Default recovery limits are:

| Setting | Default |
|---|---:|
| Startup acknowledgement deadline per attempt | 60 seconds |
| Attempts per recovery cycle | 2 |
| Delay before the second attempt | 1 second |
| Cooldown after exhausted attempts | 30 seconds |

After exhaustion, the worker remains unavailable and readiness remains false. There is no background busy retry loop. A later valid inspection request, including a verified parent-cache hit, can trigger a new bounded recovery cycle after cooldown. An already expired request does not trigger that work. Serving a verified cache entry does not itself count as a worker readiness acknowledgement.

The pool records recovery attempts, successes, failures, exhaustion, cancellation, active/peak recovery tasks and unavailable slots in its existing `metrics` counter. These counters do not contain request identities, URLs, payloads or credentials.

`close()` closes all slots, cancels and gathers recovery, initial warm-up and both coalesced and noncoalesced inspection tasks, then reaps workers. Cancellation during subprocess creation retains ownership until that creation resolves. `close_now()` closes slots synchronously, cancels owned work where the loop permits it and kills known worker groups; no closed slot can respawn.

## Verification on the changed source

**71 focused cases passed** on `process_pool.py` SHA-256 `56adab819c7f506797d774e1d6b8946358d589b1ae26a08c1132e312ca846141`:

| Suite | Cases | Scope |
|---|---:|---|
| New process recovery controls | 8 | Actual child processes, readiness acknowledgements, failure bounds and shutdown races |
| Existing process bounds | 12 | Deadlines, cancellation, descendants, startup, admission and cleanup |
| Existing admission/cache ownership | 11 | Fairness, coalescing, independent subscriber deadlines and bounded caches |
| Actual mitmproxy network controls | 40 | Real loopback HTTP/HTTPS, H2 multiplexing/reset/reuse, body bounds and safe placeholders |

The new fixture holds a nonblocking operating-system lock for each slot and records whether a predecessor PID still exists when a replacement starts. All tested generations passed both the no-overlap and reap-before-spawn assertions. Its controls cover:

- Cancel every active worker, send **no new image**, and observe genuinely warmed replacements.
- Serve only cached verdicts while replacement ACKs are withheld; readiness remains false until the fixture releases those ACKs.
- Recover after a real inspection deadline without another image request.
- Bound repeated startup failures; prevent retries during cooldown or from expired requests; allow a cache-hit request to trigger a controlled later retry.
- Terminate workers that never acknowledge startup, with both attempts bounded.
- Close while actual subprocess creation is suspended after OS process creation; retain and reap that child before shutdown completes.
- Prevent respawn when `close_now()` occurs during backoff.
- Own and reap startup from a noncoalesced inspection during shutdown.

Two existing assertions were adjusted for the intended new lifecycle: after cancellation, a replacement may legitimately already be warming, so tests check that the **cancelled PID was reaped**, or that pool shutdown reaps all owned processes, rather than requiring the slot to remain permanently empty. The new tests separately establish truthful readiness and bounded replacement ownership.

The network suite passed 50 multiplexed H2 images, queued and active resets, connection reuse after resets, and 10/25/50/100/200 request bursts. Its final snapshot showed two successful proactive recoveries, zero remaining recovery tasks or unavailable slots, and the original body-memory ceiling. These are protocol and lifecycle controls with deterministic workers, **not model-accuracy samples or internet browsing performance benchmarks**.

Receipts are in [`tools/filter-quality/evidence/recovery-20261128`](../../tools/filter-quality/evidence/recovery-20261128), indexed by [process-recovery-acceptance.json](../../tools/filter-quality/evidence/recovery-20261128/process-recovery-acceptance.json).

## Remaining integrated gate

The integration owner must freeze a new runtime manifest, start a fresh isolated full-model candidate and repeat the real browser cancellation → idle health recovery → native WebKit sequence. The pre-fix Chromium receipts and the failed pre-fix WebKit readiness receipt remain preserved. Passing deterministic recovery tests alone does not close that full-model gate, physical iPad acceptance, or the earlier H3 concurrent-cancellation failure.
