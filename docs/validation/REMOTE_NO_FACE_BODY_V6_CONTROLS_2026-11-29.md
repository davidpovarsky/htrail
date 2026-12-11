# V6 no-face body synthetic controls — actual pass

Source commit `0efed75e5a3b52d887dbd5d3faaca1813380add7` passed all49 synthetic geometry/completeness controls on Oracle at2026-11-29T01:48:52.272266–01:48:52.804430 UTC. These are the39 existing controls plus10 focused new controls; no independent quality images were introduced.

The runner replaced actual ORT session construction and YuNet model construction with a rejecting guard. It recorded zero attempted model loads, zero sessions and zero forwards. Existing mock pipeline cases and saved public score receipts remain controls, not new model evaluations.

- Coverage source SHA256: `9c68e887c50cb5585e2ff23d250d50c7c75c052cb086cc8170c816abb0b34fe1`.
- Test source SHA256: `72815911fa6dbb04a158fa375470380652f951574b3a7fa59640faf0da93e482`.
- Actual control report: `f49656ee3d63e9d7103bfafeeb625dfaabf018cdb21f14ccbadd3b3d3ebde799`.
- Guarded runner receipt: `081fbbb634e0d19108d33e0bd2c5a4d3f9b40719fa0ec7d32624e6a8919b398e`.
- Cleanup receipt: `fc13a2138319cea1abcea8883842c90acd0d32eeb3ae85ff2e9fb30112a29cec`.

The owned unit used UID1002, CPUQuota50%, MemoryHigh192MiB, MemoryMax256MiB, TasksMax32, OOMScoreAdjust700/OOMPolicy stop and RuntimeMaxSec60. It exited0, recorded0.609699 CPU-seconds and process ru_maxrss79,520KiB, and was stopped to inactive/dead with MainPID0 at01:49:18.053906 UTC. Its cgroup was already collected at the final poll; cgroup peak/event counters are unavailable and are not claimed zero.

The controls verify full field-of-view retention, existing face geometry, source/ID separation, unchanged one-call delegation, square/other-source compatibility, required-stage errors/cancellation, and additive counters. They do not establish actual classifier accuracy, per-image latency, full-format acceptance or release readiness. The one386-static plus116-format replay plan remains separately subject to root source/runtime review and an explicit actual-model CPU grant. No deployment, corpus/label/threshold/model change or TestFlight action occurred.

Full exact receipts and guarded runner source are archived under `tools/filter-quality/evidence/no-face-body-v6-controls-20261129/`.
