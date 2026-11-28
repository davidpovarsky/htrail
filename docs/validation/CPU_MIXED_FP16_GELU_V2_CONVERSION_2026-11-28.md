# Mixed precision v2: complete FP32 GELU conversion receipt

Status: **structurally prepared, not numerically or performance qualified**.
The one authorized conversion ran from `c50ced4e9a4111bf51e91746d471aa17819a86be`
on 28 November 2026, 23:39:53.873–23:40:08.912 UTC
(29 November, 01:39:53–01:40:08 Israel). It exited 0 with zero model
sessions and zero image forwards. Production, active model files, thresholds,
prompts and labels were unchanged.

## Result and exact identities

The candidate is `official-image-mixed-fp16-gelu-fp32-v2.onnx`,
86,272,413 bytes, SHA256
`5ed93c72b5ea5a5dfb5dac52de68bb8a680b047a5223ad0ea4eefbde2b777a69`.
The ONNX structural checker and strict inferred-type audit passed. All 54
original GELU groups retain every arithmetic input/output in FP32 and their
original scalar bits. The audit found zero internal half-precision round trips.

The real converter produced 58 identical Cast aliases, all deduplicated.
The narrowly scoped repair rewired 378 original internal edges and removed
756 now-unconsumed converter Cast nodes. No shared Cast remained in this
particular real graph; shared-consumer protection remains covered by the pure
controls. The final graph retains 210 necessary Cast nodes and 189 convolution
nodes. Its initializer types are 430 FLOAT16 and 26 FLOAT. The exact original
checkpoint, all original activation formulas and the existing optimizer level
remain pinned. There was no precision sweep or image-driven operator choice.

The complete original topology still matches SHA256
`8180a7a2525f2d0d7dbd47958cb53a9f04de5ec802673fc0453ebba380e1dfab`.
The final 54-group audit SHA256 is
`1dfbae01cb5ef8587de794e3eda5d8055223dda74ca9fed6ef14acd45e0c1cfd`.
The repair receipt SHA256 is
`b26d88b7421bb57347d9d114d905b45f5d73f3061d31d86d9d516d0bcdea9932`.

## Measured resource context

The owned unit was `pureline-fp16-gelu-v2-conversion-20261128-01.service`,
UID/GID1002, CPU100%, MemoryHigh768MiB, MemoryMax1GiB, OOMScore700,
OOMPolicy stop, TasksMax128, RuntimeMax120s. These properties were observed
from inside the live unit and preserved in `conversion-resource.json`.

Wall time was 15.0389 seconds. Cgroup CPU usage increased by 5.7260 seconds.
Peak cgroup memory was **805,740,544 bytes**; peak child RSS was
768,256 KiB. **416 memory.high events occurred**, showing soft-limit reclaim
pressure. The maximum-limit, OOM and OOM-kill counters remained zero. Absence
of OOM is not evidence of absence of memory pressure.

At the later readback the transient unit was inactive with no main PID;
systemd had unloaded its accounting properties. The late default/infinite
values are therefore not substituted for the live in-unit resource receipt.
No numerical benchmark or inference latency was measured during conversion.

## Exact receipts and preservation

Runtime originals are under
`/srv/pureline-poc/quality-20261128/cpu-fp16-gelu-v2-qualification-20261128/`.
Exact small receipts, original topology, per-edge repair, full audit and launch
wrapper are committed under
`tools/filter-quality/evidence/cpu-mixed-fp16-gelu-v2-conversion-20261128/`.
Its manifest SHA256 is
`70a3b39bb9193fca086456498b7cc269cb8d15cd1fa1051754114e053e2dca5f`.
The 86MB graph is retained in the isolated runtime directory, not duplicated
in Git. The archive's first copy attempt encountered a runtime-directory
permission error before copying any artifact; that attempt is recorded. An
authorized host read passed the exact bytes to the Ubuntu repository writer;
no directory permissions or active runtime files were changed.

Both prior v1 failures remain in their original receipts. The failed v1
FP32-before phase will not count as a fresh stable baseline for v2.

## Frozen next experiment, not yet executed

The new review plan is
`tools/filter-quality/evidence/mixed-fp16-gelu-v2-qualification-plan-20261128.json`,
SHA256 `f7f972dff50d20c1f6ddaf9fef00e066634d50e19878b05e2a4cd7178ee185bf`. It reuses the unchanged harness
`784d2a341fee0670a13dfc6ef516cbf0b7f47841863135bbf6e95e8dab030ac2`.
Only candidate/provenance and fresh output/unit identities differ from the
previous fixed recipe. All ten image IDs, source bytes, preparation, model
settings, two projection banks, call budgets and numerical/timing gates are
identical. The experimental bank remains rejected for remote activation.

A root CPU grant is required before any session is opened. The planned run
has fresh FP32-before, v2, and FP32-after sessions in sequence, each with one
zero warm-up plus two rounds of the same ten inputs: 63 forwards total.
Candidate cosine must be at least .9999; every probability difference at
most .01, with the same winning class for both banks. FP32 repeat cosine
must be at least .999999 and probability differences at most 1e-6.
Baseline median ratio must be at most 1.15; conservative candidate speedup
must be at least 1.5. ORT_ENABLE_ALL and CPU thread settings 1/1 stay fixed.
The bound remains CPU100%, MemoryHigh768MiB/Max1GiB, OOM700/stop,
Tasks128, Runtime300s. No fresh34, quality inference or activation is included.
A pass would justify a subsequent full-pipeline study only.
