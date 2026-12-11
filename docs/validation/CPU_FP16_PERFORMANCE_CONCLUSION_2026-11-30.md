# CPU performance and FP16 conclusion — 2026-11-30

## Decision

Stop further sessions, forwards and precision variants on the rejected FP16 candidate. Preserve the negative results. The valid original-FP32 thread probe is separate evidence; it does not activate a new thread setting or close the remaining performance gates.

The proposed follow-up that would serialize the uninstrumented repair through one session and zero forwards was cancelled before execution. No serializer session or forward was constructed, no optimized uninstrumented repair was obtained, and no comparison of that missing graph was performed.

## What remains valid

The original-FP32 probe used six previously observed fixed Pangea tensors and two isolated sessions at one or two intra-op threads. Exactly12 forwards produced six bitwise-identical pairs. It used the unchanged original graph, weights, preprocessing and model input tensors.

| Original-FP32 observation | Measured result |
| --- | ---: |
| One-thread median call latency | 651.221ms |
| Two-thread median call latency | 439.566ms |
| Median of the six paired speedup ratios | 1.495868× |
| One-thread mean CPU time | 641.298ms |
| Two-thread mean CPU time | 696.312ms |
| Additional CPU work at two threads | 8.5784% |
| Output equality | Six of six pairs bitwise identical |
| Forward count | 12 /12 |

The inactive child was explicitly stopped during each other child's call. This is per-session feasibility evidence, not deployed two-worker contention or gallery throughput. The two-thread mode remains inactive because its additional CPU work could worsen a shared-gallery workload on the existing constrained host.

The fixed Pangea case needs38 distinct scene forwards. At the measured two-thread mean call time, those calls alone project to16.983seconds; the historical non-CLIP portion was about6.823seconds. This is a feasibility projection, not a new benchmark result or an excuse to enlarge the18-second deadline.

Reference: `FP32_THREAD_FEASIBILITY_2026-11-30.md` and its retained12-forward receipt SHA256 `3b8de47c13c7ef411708b3cc5ab2edf17654de57ce71d17b65ff784d5a5d8e4c`.

## FP16 numerical failure

The smallest four-chain repair removed eight generated FP32→FP16→FP32 logit casts with exact source-preservation proof. Its single zero-input numerical screen still returned512NaNs. It failed the fixed finite/nonzero-norm/cosine≥0.9999 qualification.

A complete76-output trace of the preserved failed-v2 graph then identified its first observed nonfinite boundary in stage3 block0: finite FP32 QK logits in[-498508.5625,132507.25] were narrowed to33 positive and9369 negative infinities. The following Softmax emitted384NaNs. Both dtype conversions were reconstructed byte-for-byte from retained tensors, and all six positive-infinity Softmax rows matched the six all-NaN rows.

That confirms a real original-v2 defect. It does not prove the four-chain repair removes every numerical defect, and it does not locate the repair's unobserved internal failure.

References: `FP16_LOGITS_ZERO_SCREEN_2026-11-30.md`, `FP16_STAGE3_TRACE_RESULT_2026-11-30.md`, and receipt SHA256 `a424d9284fd83fc99535ca8b0e07b0e11e751bf3fc0eeb741081596c364c9b9a`.

## Instrumentation sensitivity and divergence

The repaired graph was then observed in exactly one further zero-input execution with65 exported checkpoints. All65 were finite, including the stage3 endpoint and embedding. The stage2 prefix matched, but the final repaired embedding failed its historical NaN-byte identity check. The diagnostic was therefore recorded as failed reproduction.

An offline comparison of that already retained finite embedding to the previously saved original FP32 zero embedding gave cosine−0.0727848374, maximum absolute delta0.4809454381 and RMS delta0.0647278683. No baseline or candidate was rerun for this comparison. Finiteness alone therefore provides no evidence that this candidate preserves the original model.

The observed difference makes instrumentation-sensitive optimization/execution a real open question. It does not identify a particular optimizer pass, does not establish causality for the prior uninstrumented failure, and does not qualify the instrumented or uninstrumented repair. The same-session effective graph and all65 original output files are retained.

Reference: `FP16_REPAIRED_TRACE_RESULT_2026-11-30.md`, receipt SHA256 `01f3fad7523cd17ffc9379c61ab7d76d9f9739cf7f49074cdcbe28c3b50d5607`, and complete raw archive SHA256 `ae7e2966973d78ae23df8f86e11e1990edb107cdfcba4f9cf21aefc0ca554cd8`.

## Release preparation direction

The remaining latency gates stay open. No FP16 candidate, thread change, threshold, label, prompt bank, deadline or production service was activated. All owned numerical units/processes have exited; the last verified production identity remained PID2286638 / start743462794 / NRestarts2.

The lane now prepares a bounded Modal/T4 benchmark using unchanged original-FP32 model and exact current runtime sources. Preparation creates no GPU, app, account change or paid commitment. Current saved-cap/applicable-credit verification and required physical browsing evidence remain explicit prerequisites, with account authentication and integration owned by root. Historical GPU timings are background evidence only and cannot close current full-route or physical-device acceptance.

The current remote runtime is a diagnostic target, not release-qualified: frozen remote80 scored ALLOW36/40 and BLOCK35/40 against the unchanged36/40 per-class minimum. Native80's separate37/40 in each class does not qualify remote. The source-only Modal plan preserves these failed/open gates.
