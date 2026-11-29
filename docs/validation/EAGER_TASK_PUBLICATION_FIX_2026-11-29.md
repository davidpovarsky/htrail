# Eager task publication and cancellation ownership — 29 November 2026

## Scope and status

Source fix: `ad2fdf1a7587f01e1ab559804758f86bd9196b66`, based on `ffd5b702bca34bd5594d4d579c24952fbf8f55be`. The only production file changed is `tools/filter-quality/downstream/process_pool.py`, from SHA256 `26ad7f191de48372cce3f393a85b584d1b3c03849777cdddfa580c3f20ca5123` to `0a625bac08b087b123cf1feda14f7e9c8f327410d866aa05c5b1f8d2c6aad905`.

Two publication-order defects were reproduced with actual child-process fixture workers and fixed. The final bounded Oracle suite passed 76 case executions. These are no-model scheduling and hook controls; they do not establish real-image quality, gallery performance, or physical-device acceptance. The parent owns the following real-traffic probe and its separate receipt.

All numerical service budgets, queue/body caps, cache semantics, worker cancellation protocol, model files, thresholds and filtering policy are unchanged. In particular, still-image acquisition and actual execution remain 18 seconds; immutable arrival-to-dispatch/finish limits remain 100/120 seconds, and the unique aggregate queue limit remains 72 seconds. No uninspected original is released on failure.

## Retained actual failure

The integrated inline/MIME probe at source `ffd5b702` (03:26:27–03:26:45 UTC) failed: normal, embedded and incorrectly declared image responses became `inspection-timeout` placeholders in approximately 0.16 seconds, with ready workers and zero cache entries. Its original receipt remains at `/mnt/development/projects/pureline-inline-routing-20261129-03/receipt.json`. Runtime identity was `8c2c1e3d733278fc5739803ba02ccc137974d12cfabf5b215e9198c78c88a28c`. Safe replacement and orderly cleanup do not make that delivery test a pass.

The unexecuted review plan `/mnt/development/projects/pureline-throughput-lab-20261128/final-service-budget-v6-ffd5b70-review-plan.json`, SHA256 `f4b89993baac238ba98f59ca041d47664ef8dbc7a3db9e4cda4e6f56134464fc`, is superseded. It was not an accepted matrix result. A replacement plan must pin the corrected runtime and a newly versioned transport oracle.

## Root cause 1: a subscriber was published after eager dispatch

Pinned mitmproxy 12.2.3 enters `asyncio_utils.set_eager_task_factory()` in `mitmproxy/master.py`. That helper sets Python 3.12's `asyncio.eager_task_factory`. A newly created coroutine can therefore run synchronously until its first blocking await.

The pool constructed an empty subscriber-budget dictionary, created the inspection task, then inserted its first subscriber. With an idle warmed worker, the task reached its dispatch eligibility check before the insertion. It correctly saw no eligible subscriber, but that empty state was an implementation ordering error: the caller still had approximately 100 seconds of dispatch budget. The worker received no inspection request.

`reproduce_eager_service_budget.py` preserved the before/after comparison using identical fixture work:

| State | Default factory | Eager factory |
| --- | --- | --- |
| Before | ALLOW, 11.512 ms, one fixture call | `pool-queue` timeout, 0.133 ms, zero calls |
| After first correction | ALLOW, 11.303 ms, one fixture call | ALLOW, 11.219 ms, one fixture call |

The first subscriber token and immutable budget are now inserted before `create_task`. Subsequent subscribers retain their independent deadlines and cancellation ownership. The code does not add a scheduling sleep or extend a deadline.

## Root cause 2: a completed drain could be republished

The follow-up audit forced a terminal-result/cancellation boundary: an actual child result had arrived when the last subscriber was cancelled. Under the eager factory, `_drain_cancel` could complete, release its lease, and remove its bookkeeping before `create_task` returned. `_defer_cancel` then reinserted that already-completed task into the active-drain map.

The retained negative control shows default-factory drain count zero and eager-factory drain count one, although both had a terminal proof and no retained body charge. The correction stores the drain task only if its independent lease is still unreleased. The final test requires zero drains and leases, zero admission/body charges, settled release, no cancelled-result cache publication, and successful reuse of the same worker under both factories.

## Bounded source audit of other task publication sites

This is a source audit, not an assertion that every possible scheduler interleaving has been exercised.

| Site | Ownership or completion ordering reviewed |
| --- | --- |
| Worker start | The start lock/finally and awaited spawn own initialization. No live-subscriber predicate reads a later publication. |
| Pool warm-up | All created tasks are gathered and removed in `finally`; synchronously completed tasks remain included. |
| Recovery | Unavailability is published before task creation; an exact-task done callback removes the registered recovery. Adding a callback schedules it rather than invoking it inline. |
| Exchange reader | The exchange task is tracked and given an exact-task completion callback; its result is awaited and verified by the owner. |
| Shared job completion | The shared map is published before the scheduled completion callback executes. |
| Candidate release callback | Release bookkeeping exists before callback registration; settlement is idempotent, including already-settled futures. |
| Fair admission / bounded body | Neither creates asyncio tasks. Fair ownership is published before settling a waiter future. |
| Embedded reaper | Its first action awaits its interval; no change was made to the independently owned embedded module. |

No further concrete publication-order defect was identified in that bounded audit. Existing close-before-first-drain-step, cancellation, duplicate-survivor and immediate-arrival controls were rerun under the eager factory as part of the suite below.

## Oracle no-model verification

Unit: `pureline-eager-publication-controls-20261129-01.service`.

Output: `/srv/pureline-poc/quality-20261128/eager-publication-controls-20261129-01`.

Actual interval: 03:40:53.928714–03:41:05.934359 UTC. The immutable runner SHA256 is `2ccbd3ac1e7f808430b1084da40e1d3de75fed66bf04a217e3d7390c95d24b7f`. Controls used fixture subprocesses and the pinned mitmproxy hooks, with zero model sessions, zero model forwards and zero sockets. The unit used CPUQuota 100%, MemoryHigh 384 MiB, MemoryMax 512 MiB, TasksMax 32, RuntimeMaxSec 90, PrivateNetwork and control-group cleanup.

| Phase | Case executions | Result |
| --- | ---: | --- |
| Default budget | 10 | PASS |
| Default cancellation | 17 | PASS |
| Default header/pool ownership | 7 | PASS |
| Eager budget | 10 | PASS |
| Eager cancellation | 17 | PASS |
| Eager header/pool ownership | 7 | PASS |
| Pinned eager HTTP hooks | 6 | PASS |
| Terminal-result cancellation, both factories | 2 | PASS |
| Total | 76 | PASS |

Peak cgroup memory was 148,992,000 bytes. All memory events were zero. CPU usage was 6,815,631 microseconds; throttling was 255,079 microseconds over six periods. The final in-unit process count was one, the runner alone. Subsequent systemd observation reported MainPID 0, inactive/dead, Result success, ExecMainStatus 0 and no remaining unit control group.

Raw before/after negatives, final control receipts, logs, runner, source hashes and the cleanup observation are archived under `tools/filter-quality/evidence/eager-task-registration-20261129/`. The earlier failed actual probe remains failed. Neither these controls nor a successful small follow-up can substitute for the pending frozen 10/25/50/100/200 matrix, long soak, real browsing and device gates.
