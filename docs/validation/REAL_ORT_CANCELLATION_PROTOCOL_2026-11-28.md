# Four-forward cancellation qualification protocol

Status: source prepared for review; no actual ORT/model invocation by this
change. Root owns the exclusive Oracle CPU grant and run. The prior process
controls use deterministic providers and do not establish real-kernel behavior.

## Scope and fixed budget

One isolated diagnostic child loads the existing official FP32 MobileCLIP2-S2
ONNX model once. It uses the pinned Vendor OnnxSession, CPUExecutionProvider,
one intra-op and one inter-op thread, and the original model metadata and prompt
bank. The model/manifest/bank, config, public single-frame fixture, runtime
contract and all changed probe/IPC source files are hashed in a reviewed plan
before execution. The original model file is
`official_mobileclip2_s2_image_encoder.onnx`, SHA-256
`f1502d3980e31bbb99fdf1f81e23598a6f4267ca4fc451f1a889eb709444996f`.
The existing MobileCLIP input preparation is reused without pixel or threshold
changes. No production configuration, runtime, cache or network listener is used.

There are exactly four actual backend forwards: one normal warmup, a baseline
on the fixed public fixture, one forward cancelled in progress, and the same
fixture after cancellation. Every forward, including warmup, is counted before
entering the raw session. A fifth call fails before entering ORT. An unexpected
worker restart sees the prior event file and fails before a second model load.
The caller must set `PURELINE_ACTUAL_MODEL_QUALIFICATION=cancellation-ack-v1`;
otherwise the harness stops before model imports or output creation.

The parent uses the production pool's 18-second request deadline and default
2-second cancellation ACK grace, one worker, no queue, no parent result cache
and no coalescing. The child uses the production cancellation adapter, worker
service, generation/request identity and private control pipe. Its diagnostic
pipeline accepts only the ordered baseline/cancel/after commands and emits an
explicit incomplete diagnostic result. These outputs are not filtering
verdicts, do not admit original bytes to a browser, and add no accuracy samples.

## Proof required to pass

The parent waits for a timestamped raw ORT call to begin and remain active for
at least 20 ms before cancelling its aggregate task. A call that already
completed is an unqualified failure; there is no retry to select a better
timing. The raw wrapper must observe a provider exception after the matched
token sets that call's RunOptions terminate flag. The error text is not used
to identify cancellation. A post-completion checkpoint alone does not pass.
The start marker is immediately before the raw native invocation; it is not a
profiler sample inside a particular kernel. This qualifies interruption of a
raw ORT invocation, not measured progress or preemption of a specific kernel.

The matching terminal ACK must arrive without hard-kill fallback. Admission,
active count, retained input bytes and drain leases must be zero before the
subsequent inspection. PID, generation, model-load count and worker spawn count
must remain unchanged. Three distinct request RunOptions objects must be used.
The before/after input hashes must match and every finite 512-dimensional raw
embedding value must match exactly (`maximum absolute difference == 0`). The
client cancellation latency and observed drain time are recorded separately.
Shutdown must reap the child and clear all tracked ownership. A close exception,
retained process or nonzero lease/admission/byte/reader/task state makes the
final result fail, even if inference/reuse previously passed. The partial
receipt survives close errors. The complete result, event timeline, failed gates
and source/asset hashes are retained even if qualification fails.

Root should run the frozen plan under an owned transient unit with CPUQuota
100%, MemoryMax 1 GiB, TasksMax 32, KillMode control-group and RuntimeMaxSec 90. The bound includes model
construction and warmup; no new dependency or model download is required.
The probe script itself does not create units or request broader privileges.

## Separate unchanged 250 ms process diagnostic

`diagnose_recovery_deadline.py` runs the existing fake-worker sequence against
one frozen package at a time: warm, kill the 30-second sleep at the original
250 ms request deadline, then submit the existing immediate recovery request
with the same 250 ms deadline. Its spawn/read-ready timestamps distinguish
process launch from Python/IPC readiness and request queue wait. It forbids
the fixture's artificial startup-delay environment override.

The planned Oracle comparison is baseline before, fixed candidate, baseline
after, each in a fresh interpreter with identical fake-worker SHA. If the
recovery request times out, the failure remains failed. Up to two additional
seconds may observe background readiness without submitting another request
or changing either request deadline. This explains a failure; it cannot turn
the failed request into a pass. The first Oracle negative is preserved.

The local candidate diagnostic at 23:07:28 UTC completed the unchanged recovery
request in 31.626 ms; cold ready took 30.719 ms after spawn. This local x86_64
receipt is not an explanation or substitute for the earlier Oracle ARM64
failure. The subsequent isolated Oracle comparison is separately documented
in `CANCELLATION_PROCESS_RESULTS_2026-11-28.md`; actual-model qualification still
requires its own reviewed plan and exclusive execution grant.

## Remaining gates

This small primitive test proves only the installed ORT API, production IPC
cancellation path and reuse of that one real session. It does not qualify the
entire three-model pipeline, all codecs, sustained traffic, accuracy or Safari.
Full-runtime cancellation/quality acceptance remains with integration. The
38-frame Pangea animation's original 18-second usability failure remains open;
there is no frame cursor, frame skipping, deadline increase or animation claim
in this change.
