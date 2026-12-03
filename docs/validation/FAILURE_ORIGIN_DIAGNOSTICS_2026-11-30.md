# Fixed failure-origin diagnostics — 30 November 2026

## Outcome and scope

The runtime now preserves two bounded diagnostic details that the Wikipedia collection could not retain: the existing timeout phase and a fixed worker failure-origin category. This is an observability change, not a causal repair or a successful public acceptance run. The original Wikipedia observation remains one timeout and one broad worker failure; its actual underlying phases cannot be recovered retrospectively.

Only three staged runtime files changed: `process_pool.py`, `pureline_addon_candidate.py` and `pureline_addon_v2.py`. The new runtime identity is `670fb88422b83a94edf97f3b84232291946f6fef8f53d0400f84880bdb963fff`, compared with the prior `9d9a99abb83bed0cc100573cda95a946da0b5c851f9ff8f37bb2cad8c14f8e16`. No worker service, private wire protocol, model, classifier, threshold, label, weight, budget, retry, policy action or response representation was changed.

Twenty-one actual addon response snapshots match the pre-change baseline byte for byte and header for header. The existing 37 reason-counter controls and 85 focused origin/privacy controls passed. No real model or public/network request was used.

## Data path and fixed vocabulary

`InspectionFailure` retains its existing reason and every positional exception argument. Its new `diagnostic_category` comes only from a fixed mapping of existing internal error codes or the explicitly allowlisted category at an existing private response check. The worker already emits the fixed private codes `pipeline-failure` and `control-protocol`. The parent now distinguishes those two codes without changing their encoding or the decision to terminate a faulty worker.

| Category | Actual fixed origin |
| --- | --- |
| lifecycle-closed | Closed worker slot or pool. |
| readiness | Existing worker-not-ready check. |
| protocol-handshake | Existing version, generation or cancel capability mismatch. |
| protocol-overlap | Existing overlapping-request check. |
| protocol-response | Invalid, malformed or unexpected terminal reply shape. |
| protocol-identity | Existing stale generation or request identity check. |
| pipeline | The worker's existing explicit pipeline-failure reply. |
| control-protocol | The worker's existing explicit control-protocol failure reply. |
| dispatch-state | Existing terminal-before-dispatch inconsistency. |
| drain-ownership | Existing cancellation drain ownership inconsistency. |
| cancel-control | Existing unavailable cancellation control boundary. |
| service-budget | Existing missing image service budget. |
| exchange-error | The existing broad catch for otherwise uncategorized exchange errors. |
| unknown | Missing, unrecognized or invalidly typed category/code. |

The broad exchange category does not attribute a provider, model or transport root cause. A private failure reply with an unrecognized error field maps to unknown; no arbitrary field value becomes diagnostic text. Exact string types are required, so lists, objects, numbers, booleans and string subclasses cannot become dynamic counter keys.

The candidate keeps the category only in private flow metadata. It adds no response header. Existing timeout metadata provides the fixed phases acquisition, dispatch, service, pool-queue and execution. The aggregate response counter consumes the phase or category only for its corresponding existing failure reason. Detail and reason increments occur before the existing aggregate flush, so one persisted snapshot contains all three increments.

The added fixed counter prefixes are `image_pipeline_failure_timeout_phase_` and `image_pipeline_failure_worker_category_`, with hyphens normalized to underscores and an explicit unknown bucket. They retain no raw exception text, arbitrary class name, URL, hostname, source bytes or body. No logger, standard output or per-image event expansion was added.

Acquisition reaches the same caught-inspection response path and aggregate counter as the other four phases. Worker recovery and cleanup do not count a response. The controls verify one detail, one reason and one aggregate increment for each terminal failure, followed by idempotent cancellation/cleanup, and a real synthetic worker failure followed by successful recovery without recounting the earlier failure.

## Meaningful controls and exact response comparison

A standalone baseline probe was frozen before the runtime mutation. It drives the real candidate, inherited HTTP and pool timing hooks with injected failures and a fixed module-local clock. Its 21 cases cover all five timeout phases, thirteen fixed/unknown internal origins, two explicit private failure categories and queue capacity. The pre-change baseline SHA256 is `b86c102aee647c4e0cd1cf133436af30ff871e570a58eda53f9df60d613726aa`. The edited runtime produces identical status, body length/hash and complete header lists for every case. No model or child process starts in this mode.

The first baseline preparation attempt lacked the standalone mitmproxy logger fixture. Its source and failure log remain archived. A test-only logger fixture corrected that harness setup, after which all 21 baseline snapshots were captured before any runtime source edit. This does not relabel the first attempt as successful.

The existing reason-counter suite still passes all six methods and 37 cases. Its only expectation adjustment is for the two explicit unknown-detail buckets now attached to timeout and worker failure reasons.

The new origin suite passes six methods and 85 completed cases. It exercises actual worker readiness and parent response checks; actual private worker service framing and control-reader cleanup; malformed, stale, unrecognized and invalidly typed responses; unchanged successful, rejected and cancelled replies; the broad exchange exception boundary; fixed reason/detail/aggregate flush behavior; exception argument preservation; and privacy canaries. A real small synthetic child process fails through the production private service, is reaped, recovers with a second child, and returns a successful subsequent response. This fixture loads no model session.

## Bounded execution and cleanup

The root-approved origin suite ran from 13:04:18.262 to 13:04:20.799 UTC in `pureline-network-origin-controls-20261130-01.service`, with CPUQuota 50%, MemoryMax 512 MiB, TasksMax 32 and RuntimeMaxSec 60. The service reported 2.254 seconds runtime, 893 milliseconds CPU, 98.4 MiB peak memory and zero swap peak. The highest sampled memory peak was 103,239,680 bytes.

Main PID 251696 and child PIDs 251762 and 251765 were verified absent. The transient unit and cgroup were absent after collection. Production remained active with PID 229474, start_ticks 757045842 and NRestarts 3 throughout this bounded control interval. This is a scoped pre/post observation; it does not overwrite the separate earlier Wikipedia production identity or the parent's intervening infrastructure investigation.

All subsequent work in this lane was source staging and archival. No further public request, model run, soak, production change or release is authorized or claimed by these controls.

## Durable evidence

`tools/wireguard-lab/evidence/20261130-failure-origin-diagnostics/` retains the exact baseline source snapshots, initial baseline harness failure, successful before/after response snapshots, existing counter results, fixed origin plan, unit launch/resource/terminal evidence, all source hashes and the new staged runtime manifest. The archive manifest binds every payload file. The staged manifest comparison independently confirms that exactly the three diagnostic runtime files changed and no new runtime file was introduced.

The source and evidence must be reviewed and pinned before any separately approved next public diagnostic. That future result may identify a narrower failure boundary; these synthetic controls do not establish that the live Wikipedia defect is resolved.
