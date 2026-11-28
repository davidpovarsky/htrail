# Installed ORT interruption and same-session reuse

## Result

The single approved qualification passed on Oracle using the existing official
FP32 MobileCLIP2-S2 model, ONNX Runtime 1.27.0 and CPUExecutionProvider. It made
exactly four real forwards including warmup, loaded the model once, interrupted
one raw ORT invocation, received the matching cancellation ACK and reused the
same process and generation. The same input produced exactly identical finite
512-dimensional embeddings before and after cancellation. No retry, replacement
model, new prompt bank or additional image invocation was used.

This is a primitive cancellation/session-reuse proof. The diagnostic worker
does not issue filtering verdicts and this run adds zero quality samples. It
does not establish full three-model pipeline behavior, animation throughput,
gallery performance, browser acceptance or physical iPad behavior.

## Frozen plan, source and resource bounds

The original review plan remains unchanged at SHA-256
`5b9603cc90b93b4adb955d1cf43de265e0a88fe315e6de7072cce170d5fdd69b`.
The unique approved copy changes only `actual_model_opt_in` from false to true;
its SHA-256 is
`b45be2667aa037ea82ca293c05bf066cc63d5fc3a9059f301fe8fa4b156ca027`.
Source commit: `ffe9ad0b2629151b2b48d862447d122599f6f036`.
The plan pins all eight runtime/probe source files plus the config, public input,
model, manifest and original prompt bank. A separate read-only preflight under
UID 1002 verified those 13 entries before the one allowed model invocation.

The isolated unit was `pureline-cancel-ort-20261128-01.service`, UID/GID 1002,
CPUQuota 100%, MemoryHigh 768 MiB, MemoryMax 1 GiB, no swap, TasksMax 32,
RuntimeMaxSec 90, KillMode control-group and OOMScoreAdjust 700. It ran from
23:25:38.094288 to 23:25:47.149035 UTC on 28 November 2026 and ended inactive /
dead with Result=success and exit 0. The other agent's graph-parse slot had
already finished; this run was explicitly released when completed.

Peak unit memory was 423,559,168 bytes (403.94 MiB). Every memory.events counter
was zero, no CPU quota throttling was recorded, peak task count was 4, and no
other unit PID remained before the wrapper exited. Those are this unit's
measurements, not aggregate production or whole-host counters.

## Actual invocation sequence

| Forward | Purpose | Raw invocation duration | Observed result |
| --- | --- | ---: | --- |
| 1 | Existing warmup on zeros | 766.032 ms | Finite output |
| 2 | Frozen public input, baseline | 639.320 ms | Finite 512-value embedding |
| 3 | Same input, cancelled | 22.783 ms | Raw ORT exception with this request's terminate flag |
| 4 | Same input after terminal ACK | 638.433 ms | Exact baseline embedding |

The cancelled raw call emitted an ORT `Fail` exception after its matched token
set RunOptions.terminate. The production cancellation wrapper converted that
matched token into its owned cancellation exception; no exception text was used
to infer cancellation. The start marker immediately precedes the raw invocation
and is not a profiler sample inside a particular kernel. The observation proves
interruption of an ORT invocation, not measured progress in a specific kernel.

The client cancellation call returned in 0.219 ms. The pool measured 1.227 ms
for terminal-ACK draining; the polling observer saw the drain complete after
2.454 ms. These are separate intervals and one controlled observation, not
latency percentiles or a general response-time promise. The existing 18-second
request deadline and 2-second cleanup-ACK grace were unchanged.

The same worker PID was 2322999 and generation was
`9434b8943f5d47068033a13c47944e2a` throughout. Three distinct fresh request
RunOptions objects were used. There was one cancellation request and one
matching terminal ACK, no hard-kill fallback, no recovery or model reload, no
parent-cache publication, and no retained admission, active count, input-byte
charge, drain lease, reader, inspection, recovery or warmup task after close.
The worker was reaped. The harness treats failed cleanup as a failed result.

## Exact input/output identity and preserved evidence

The public input is original frozen fixture `randomuser-women-03`, 6,322 bytes,
SHA-256 `7ae9db9990bb424cc1cf68b6af248e7b88e7add27109a6d951eb5b4f881eda98`.
It is used only for model-input identity here; no expected-label assessment is
made. Its prepared tensor SHA-256 is
`e73ca5a949ec41f3f357fc3cbd5f5c2e29a14a3bd217825ecb1a31d4ba51fefb`.
Both completed public-input output tensors have SHA-256
`dee999376c258ba3bcc7fcd357bdc58724f82089a8dda0c0352f92d1d33d14fa`;
the maximum absolute before/after embedding difference is exactly 0.

The official model SHA-256 remains
`f1502d3980e31bbb99fdf1f81e23598a6f4267ca4fc451f1a889eb709444996f`.
The runtime manifest and original prompt bank remain pinned by the plan.
Full embeddings, the complete 11-event raw timeline, the incomplete pre-close
checkpoint, final receipt, wrapper, runtime log, cgroup snapshots and verified
transfer hashes are retained at
`tools/filter-quality/evidence/cancellation-20261128/real-ort-approved-ffe9ad0-01/`.
Final qualification receipt SHA-256:
`6288c8b69129df4e68869b87e93375835fead883b5b0affd7f9561d170bc89f7`.

The earlier 250 ms process-control failure and the reproduced shutdown leak
remain preserved separately. The original Pangea 38-frame usability gate is
still open; this cancellation proof neither skips frames nor changes its
deadline or reports the animation as repaired.
