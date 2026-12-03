# Repaired-graph trace — failed reproduction, 2026-11-30

## Outcome

The fixed one-zero diagnostic did not reproduce the rejected repair. All65 instrumented checkpoints were finite, and the stage2 prefix matched its control, but the repaired embedding did not match its previously retained512-NaN output. The diagnostic therefore failed its required identity check. No first nonfinite checkpoint exists in this execution.

The finite instrumented result does not qualify the unchanged uninstrumented repair. An offline comparison of already retained tensors also shows substantial disagreement with the original FP32 model: cosine−0.0727848374, maximum absolute delta0.4809454381 and RMS delta0.0647278683. This comparison performed no new model session or forward. The instrumented result remains unqualified regardless of finiteness.

## Frozen run and exact results

| Item | Observed |
| --- | --- |
| Source commit | `77934a51efb5f08f4cf9d4b4b3d6e5508b9f6231` |
| Review-plan SHA256 | `9e108b1be70d5581f51bd47019b3faff7a39463ea9b5a61ab619e68634c430df` |
| Execution-plan SHA256, only review flag changed | `4b8fd6a33eeec9c4b6031959d0b520a6afffb4b23aa6383dad1b4988eddcc5c0` |
| Instrumented graph SHA256 | `b3c70ffcf6d1ec37328aa4c9950277348e27940421adb7dceaa68932c0a5abdb` |
| Sessions / zero-input forwards / warmups / image calls | 1 /1 /0 /0 |
| Retained tensors | 65 outputs /12,460,040 bytes |
| Retained NPY files | 12,468,360 bytes |
| Session loading | 471.638ms |
| Forward wall / CPU | 524.644ms /514.688ms |
| Peak cgroup memory | 416,788,480 bytes |
| Memory pressure / OOM events | All counters0 |

The run began at12:21:03.435041 UTC and recorded its result by12:21:05.006163 UTC. CPU100%, memory high768MiB / maximum1GiB, tasks64, OOM score700 / policy stop and90seconds remained enforced. The observed timings are diagnostic measurements, not a product-performance qualification.

## Identity checks

| Check | Result |
| --- | --- |
| Unchanged stage2 prefix | Passed: raw SHA256 `a6f683c29d177eb6cf49299c940fc8eb84214fc940edd2a91b1ce3c5dbdb2fc3` |
| Previously rejected repaired embedding | Failed: expected `34f4b3efd43fd77d16449c5a4fbf63efdf2ed14022e3f5619f8f3ced7a50e104`, observed `0568d7b7167fd778174698c44d333150d192169a9e309dea280d546f17195ea9` |
| Repaired stage3 endpoint | First observation, not a v2-hash gate: all40,960 elements finite; raw SHA256 `347e1a0a2eb1b9a10e37e3caa5838224ce4cff0b420d03bc3f665cd80d1b7703` |

The stage3 endpoint was correctly treated as previously unobserved on the repair. No historical v2 value was imposed. All source pins and the same-session optimized graph stayed unchanged throughout the run.

The instrumented embedding norm is0.9997924566. Its negative cosine to the separately saved original FP32 zero embedding is an additional numerical warning, not a new acceptance criterion or a replacement for the failed reproduction check. The original fixed0.9999 zero-screen threshold and all image-quality/performance gates are unchanged.

## What the observation establishes

The same repaired source graph has different observed outcomes with additional exported intermediate outputs. The only prepared graph changes were output annotations, and the runtime version/options match the previous screen, with optimized-model serialization added to this diagnostic session. This makes effective graph transformation or other instrumentation-sensitive execution behavior a concrete question.

It does not identify an internal failing operator in the uninstrumented repair. It does not prove a specific optimizer pass caused the difference. No uninstrumented optimized graph had been retained from the previous rejected run. Comparing the effective graph from a future single construction without a forward would be the next bounded structural diagnostic; no precision edit or automatic retry is authorized by this result.

## Effective graph, complete raw archive and cleanup

The effective graph was saved by the same single session, before its only forward. It is86,167,794 bytes with SHA256 `0646675b238d161fa2badaf29a7e6116c6f691a9684c4ffcd5ac18ecbb3be84a`, retained at:

`/srv/pureline-poc/quality-20261128/cpu-fp16-repaired-trace-20261130-01/zero-trace/effective-optimized.onnx`.

All65 original NPY outputs remain in place and in the repository archive `tools/filter-quality/evidence/fp16-repaired-zero-trace-20261130-01/raw-outputs.tar.gz`. The archive is8,268,359 bytes, SHA256 `ae7e2966973d78ae23df8f86e11e1990edb107cdfcba4f9cf21aefc0ca554cd8`; every member was reopened and verified against its original digest. The companion analysis contains the complete tensor-to-member mapping and the explicitly observational FP32 comparison.

Run receipt SHA256: `01f3fad7523cd17ffc9379c61ab7d76d9f9739cf7f49074cdcbe28c3b50d5607`.

Cleanup was verified at12:21:31.465657 UTC. Owned PID133430 / start tick756833500 is absent; the unit and cgroup are absent, with no owned trace process remaining. Production PID2286638 / start tick743462794 / NRestarts2 remains active-running. The CPU slot was immediately released.

No production code/model, threshold, prompt bank, label, quality gate or deployment changed.
