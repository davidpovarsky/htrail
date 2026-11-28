# Mixed-FP16 attempt 01: rejected by the installed CPU runtime

**Outcome: NOT QUALIFIED.** The single fixed candidate could not create an ONNX
Runtime CPU session under the required existing optimization settings. There is
no candidate numerical result and no speedup measurement. No model, prompt,
threshold, service configuration or production file was activated or changed.

The source-frozen protocol is commit
`17a1d8219cef2c1790f58d74e47b22ba4148db9c`, documented in
`CPU_MIXED_FP16_QUALIFICATION_2026-11-28.md`. Root reviewed the full source,
approved the stricter baseline/conservative timing gates, and explicitly
granted an exclusive Oracle model slot before this run.

## Actual run and stop

The unit `pureline-cpu-fp16-aba-20261128-01.service` ran from
2026-11-28 22:56:58.849445 UTC to 22:57:35.420806 UTC
(2026-11-29 00:56:58–00:57:35 Israel time). The runner correctly stopped after
the failed middle phase and did not run FP32-after. No other candidate,
optimization-setting change, precision variation or retry was attempted.

| Phase | Sessions successfully constructed | Warm-up forwards | Measured forwards | Outcome |
|---|---:|---:|---:|---|
| FP32-before | 1 | 1 | 20 | Complete; raw embeddings and both banks' scores retained |
| Mixed-FP16 | 0; one construction attempt failed | 0 | 0 | CPU provider kernel incompatibility |
| FP32-after | 0 | 0 | 0 | Not started, as required after an incomplete phase |

The first phase's 40 scoring replays reused the 20 saved outputs; they made no
additional encoder forward calls. The total real forward count was 21. Both
NPZ files remain in the evidence: the FP32 file contains all 20 outputs, and the
candidate file is explicitly empty. No absent candidate output is treated as
passing numerical evidence.

## Specific runtime failure

The exact candidate remains
`6d9eacc7a42fad94ce58ec06cff7c0eb1eb4669c433984b4a1223c58ab7e5b68`.
Installed ONNX Runtime 1.27.0 rejected its session with `NOT_IMPLEMENTED`:
the optimizer produced `com.microsoft.Gelu(1)` with `tensor(float16)` input,
while this CPUExecutionProvider's available GELU kernel accepts
`tensor(float)` only. The complete unabridged error is retained in
`attempt01/mixed_fp16.json`.

The prepared graph's receipt lists 54 Erf nodes and no Gelu node. The conversion
block list omitted Erf/Gelu. Together with the optimizer error, this points to
an optimizer-generated half-precision activation as the incompatibility; it
does not establish a numerical failure of the model weights. Testing only the
available Conv kernel did not qualify the entire optimized graph. A later
compatibility correction would require its own frozen source and explicit
execution review. This attempt did not disable ORT_ENABLE_ALL or adjust the
approved recipe to make the test load.

The original structural preparation failure and its four identical-Cast alias
repair are retained separately under `preparation/`. The successful structural
check and this later runtime rejection are different stages and both remain
visible.

## Resource and timing evidence

The observed cgroup had `cpu.max=100000 100000`, `memory.high=805306368`,
`memory.max=1073741824`, `pids.max=128`, OOM score 700 and OOMPolicy stop.
Before launch MemAvailable was 3,949,896 KiB. Final unit memory peak was
506,241,024 bytes and CPUUsageNSec was 16,745,953,000. Every saved memory event
counter (`high`, `max`, `oom`, `oom_kill` and the other reported counters) was
zero at each completed checkpoint and at the runner's end. At the later
22:58:15 inspection the process had exited (MainPID 0) and its cgroup had been
removed; no final live counter is claimed after that removal.

FP32-before forward median was 658.7506795 ms wall and 636.39392 ms CPU; its
observed wall range was 628.955228–1,143.224753 ms. Initial session creation took
2,956.663 ms wall; the zero warm-up took 706.925 ms wall. These are descriptive
measurements from the first phase only. Without a successful candidate and
FP32-after there is no baseline-stability test, speed ratio or throughput claim.

Production was observed active with PID 1979963 and NRestarts 1 both before the
run and at 22:59:11 UTC after it. This observation is limited to these
checkpoints; the earlier 21:15 global OOM incident remains separately recorded.
This experiment did not manually deploy or restart production. Oracle CPU
ownership was explicitly released after confirming the stopped unit.

## Evidence and remaining gates

Exact source-run artifacts are archived under
`tools/filter-quality/evidence/cpu-mixed-fp16-qualification-20261128/attempt01/`.
The sibling `archive-manifest.json` records every copied filename, size and
SHA256; launch, preflight, observed-final-state and preparation receipts are
retained beside it. Source artifacts remain at
`/srv/pureline-poc/quality-20261128/cpu-fp16-aba-20261128-01`.

The performance gate remains open, including the existing Pangea animation
deadline. The remote balanced-domain bank remains rejected for its new false
negative; existing independent quality failures remain in their original
denominators. The fresh fourth corpus remains unseen. Production remains the
previous v6 configuration; this experiment supplies no TestFlight, physical
device, deployment or acceptance completion evidence.
