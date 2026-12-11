# Header admission follows actual pool ownership

## Observed defect

The frozen `0305011` real-model WireGuard matrix produced one `inspection-queue-full` placeholder in its 50-image cold burst after the request had already waited 42.948 seconds for fair header admission. The inspection call rejected it in 0.073 ms. The complete negative remains in `tools/wireguard-lab/evidence/final-full-runtime-20261129/`.

The header and pool counters represented different lifetimes. A timed-out or disconnected flow released its header permit immediately, while the pool correctly retained its cancelled job's body and slot through the terminal ACK or hard-drain cleanup. A newly granted header could therefore download a body and encounter the still-full pool.

## Narrow correction

`downstream/process_pool.py` now associates each job with an explicit owned-charge release future. Normal completion, bounded rejection, fatal/EOF cleanup and cancellation-drain release settle it after the corresponding pool charge is released. Unstarted tasks have a separate completion callback because cancelling them skips their coroutine's `finally`. Idempotent existing drain leases remain the authority for close-before-drain-start cleanup.

An optional `on_release` subscription hook gives the addon a per-subscriber signal. A departing duplicate signals promptly when another subscriber still represents the same job. The final departing subscriber follows the actual job release future. A new request cannot subscribe to an aggregate already abandoned by its last subscriber. No partial cancelled result is published to the parent cache.

`downstream/pureline_addon_candidate.py` retains that flow's existing header permit while either its inspection coroutine or release signal remains outstanding. A timeout placeholder can return on the existing deadline; its permit remains owned until the pool is actually reusable. Repeated stream resets, errors and client disconnects use this same idempotent release path. Disconnect still cancels payload-free waiters promptly. It no longer bulk-releases active permits through `cancel_owner` before the worker has terminated its work.

The signal callbacks keep only bounded IDs and ownership objects; they do not retain a flow or image body. Tracking entries are removed on settlement. The normal async shutdown awaits the existing pool close path and flushes already-settled signals. The synchronous emergency close remains emergency handling, not proof of successful reusable capacity.

## Unchanged contracts

There is no extra body/queue slot, model call, input retention budget, worker, cache allowance or timeout. The two-worker/eight-queued configuration, four-MiB input limit, eighteen-second acquisition/inspection clock and fifty-four-second header admission clock are unchanged. Non-image critical resources still bypass this image admission path. Filtering policy, thresholds, prompt vectors, model weights and runtime precision are unchanged.

This fix addresses the cross-layer release race. It does not claim to repair the matrix's separate inspection/header deadlines, shared-host CPU contention, cold-gallery latency or the 38-frame GIF gate. Those recorded failures remain open.

## Focused validation

- Existing synthetic-process cancellation suite: 17 cases passed locally on the changed pool, including hard fallback, shared cancellation and close before a drain coroutine starts.
- New `check_inspection_release.py`: 11 cases passed locally with actual synthetic child processes. They cover normal/cache paths, early/typed/fatal rejection, delayed terminal ACK, duplicate departure, repeated last-subscriber cancellation, ownership separation on rejection, worker EOF, hard fallback, close before job/drain start, callback failure, and non-coalesced callers.
- New `check_header_pool_ownership.py`: 7 cases passed on Oracle against the actual imported addon and actual synthetic workers, 01:15:47.001–01:15:47.528 UTC. An explicit test-only drain gate makes the formerly racy interval deterministic. New headers stay blocked until the existing charge is released; JavaScript remains independent; duplicates, disconnect waiters, close and hard-fallback/reap ordering are checked.

These controls create zero model sessions, image forwards, network listeners or production actions. The Oracle runner used UID 1002, CPU quota 100%, MemoryHigh 192 MiB, MemoryMax 256 MiB, TasksMax 32 and a 60-second outer cap. The receipt records exit 0; the transient unit was already collected at the final read, so no retrospective cgroup peak is claimed.

The two runtime files and two new test files are independently hashed in the receipts. The original frozen acceptance worktree remains unchanged. A reviewed real-model targeted race run is still required before the next approved load matrix; no real-model follow-up was performed by these tests.
