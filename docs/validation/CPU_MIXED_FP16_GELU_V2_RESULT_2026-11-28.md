# Mixed precision v2: qualification stopped at numeric warm-up

**Result: rejected; numerical, speed, full-pipeline and release gates remain open.**
The one approved run started on 28 November 2026 at 23:46:17.848 UTC and
stopped at 23:46:39.410 UTC (29 November, 01:46 Israel). It used source
`e048ce591bbdb9271b8c92930a4832256b618f5b` and isolated candidate SHA256
`5ed93c72b5ea5a5dfb5dac52de68bb8a680b047a5223ad0ea4eefbde2b777a69`.
There was no retry or further image study.

## What ran

| Phase | Session loads | Zero warm-up | Measured image forwards | Result |
|---|---:|---|---:|---|
| FP32 before | 1 | 1 accepted | 20 | Complete; raw embeddings and both score projections retained |
| Mixed FP16 v2 | 1 | 1 returned, rejected by numeric gate | 0 | Stopped |
| FP32 after | 0 | 0 | 0 | Not started after the failure |

The planned maximum was 63 forwards. The actual run attempted 22 backend
forwards across two session loads. Forty original/experimental-bank scoring
replays reused the 20 saved FP32 outputs and performed no extra backend
forwards. The experimental bank remains rejected for remote product use.

## Established failure and limits

The complete-FP32-GELU repair resolved the previous session-load error: v2
loaded under the unchanged CPUExecutionProvider, thread counts 1/1,
ORT_SEQUENTIAL and ORT_ENABLE_ALL. Session initialization took 385.766 ms.
The first required all-zero tensor forward returned an array with the expected
`[1,512]` shape and float32 type, then failed `nonfinite-or-zero-output`.
The frozen test requires both all-finite entries and a positive output norm
computed in float64.

The gate stopped before candidate image calls. The receipt does not distinguish
a nonfinite array from a finite array with zero norm; the rejected warm-up
output was not persisted. That specific cause remains **unresolved**. No
NaN, infinity or zero classification is inferred from the combined error.
The candidate embedding NPZ is empty because no measured image forward ran.
A separate diagnostic needs its own reviewed source and model-slot grant.
No qualification gate or warm-up was removed to continue.

The original graph and every prior failure remain intact. The structural
54-group FP32 audit establishes graph properties; numerical acceptance remains
unproven. The v2 graph remains isolated and inactive.

## Timing and resource context

The original phase's measured forward median was 686.468 ms wall and
657.111 ms CPU; wall range was 643.867–2048.330 ms. These are descriptive
values only. There is no v2 measured-image median and no second FP32 phase,
so a speedup and an A/B/A stability result cannot be calculated.

The live unit enforced CPU 100%, MemoryHigh 768 MiB, MemoryMax 1 GiB,
OOMScore 700/OOMPolicy stop, TasksMax 128 and RuntimeMax 300 s, UID/GID 1002.
Peak cgroup memory was 400,171,008 bytes and CPU usage was 17.872795 seconds.
All captured memory high/max/OOM/OOM-kill counters were zero for this run.
The preceding conversion's 416 high-limit events remain a separate result.
The failed unit was observed with MainPID 0 and no remaining cgroup; accounting
was captured before its owned stop request. It remains an empty failed-unit
receipt rather than an active model process.

Host context was recorded without causal attribution. Before launch, available
memory was 3,740,804 KiB and memory PSI full avg10 was 0.00. At 23:48:02 UTC,
about 83 seconds after the run ended, available memory was 3,904,840 KiB and
PSI full avg10 was 4.16. Production was active at both snapshots with
PID 2286638 and NRestarts 2. No manual production restart or deployment occurred.
The CPU slot was explicitly released after the failure was observed.

## Provenance

The reviewed plan SHA256 is
`f7f972dff50d20c1f6ddaf9fef00e066634d50e19878b05e2a4cd7178ee185bf`.
The execution copy SHA256 is
`99875b4e92635a478b7735851909b38c3159706b1942ba898fcf96c0276830d8`;
its only field change is `prepared_for_review_only: true` to `false`.
All 24 file proofs and ten fixed original source assets passed preflight.
The CPU-slot string contains `2347Z` as a human identifier; actual UTC
timestamps in the receipts above are authoritative.

All 15 input/result files, including raw FP32 embeddings, empty candidate
embeddings, scores, partial phase receipts, logs, launch/resource snapshots and
the approved plan are preserved under
`tools/filter-quality/evidence/cpu-mixed-fp16-gelu-v2-qualification-20261128/`.
Its `manifest.json` records each exact source path, length and SHA256.
Runtime originals remain in the two `cpu-fp16-gelu-v2-aba...` directories
under `/srv/pureline-poc/quality-20261128/`.

The first attempt to archive this evidence received an internal connector
error without an execution result. A subsequent read-only check established
that HEAD was still `e048ce5`, and neither the new archive nor report existed.
Only then was the archive operation issued again. The qualification itself was
not repeated.

The fresh fourth corpus of 34 images was not used. Thresholds, labels, prompts,
active model files and production remain unchanged. Final quality, formats,
full-load/soak and release gates remain open.
