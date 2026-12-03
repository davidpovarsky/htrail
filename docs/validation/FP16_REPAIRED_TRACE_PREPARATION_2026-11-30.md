# Repaired-graph trace — frozen execution preparation, 2026-11-30

The source-only proposal is now concretely prepared. No numerical edit was made: only output observations were added to the already rejected four-chain repair.

| Binding | Value |
| --- | --- |
| Preserved rejected candidate | `51511518ea12ae94edc589d42b9ffad23478b3f79655939858ac46c193a76ab5` |
| Source inventory | `bd586fbc456809962fa2bc3eebab9e049db0620f80d4b35ccaf963195284d3d4` |
| Instrumented graph | `b3c70ffcf6d1ec37328aa4c9950277348e27940421adb7dceaa68932c0a5abdb` |
| Instrumented graph bytes | 86,275,425 |
| Preparation receipt | `1136a9d25885edca1a814fdc84bb445ad47ed582697b757e3d3e2ccb815935c9` |
| Core graph excluding only output annotations | `6f64388e03a38d43e003e942a36357ab4b23fc5ad0cb5e04f84afaf15995cd19` |
| Outputs / retained tensor bytes | 65 /12,460,040 |

The source proof preserves all1124 operators,456 initializers, attributes, opsets, input declarations, existing value-info and all other model fields. The original embedding declaration remains byte-identical. ONNX checking passed. Source preparation used CPU25%, memory high768MiB / maximum1GiB and a90-second timeout; its peak RSS was384,872KiB. It created zero sessions and zero forwards, and its unit and cgroup are now absent.

## Exact one-zero plan

`tools/filter-quality/plans/fp16-repaired-zero-trace-20261130-01.json` binds the prepared graph, source scripts, inventory, preservation proof, original failed-repair receipt and separate prefix-control evidence. Its review-only flag prevents execution until root reviews the source and grants the Oracle slot.

The runner permits exactly one session and one all-zero float32[1,3,256,256] forward, with no warmup or image/quality/prompt calls. CPU100%, one intra-op and one inter-op thread, sequential execution, full graph optimization, CPU arena and memory pattern match the prior wrapper. The diagnostic uses a direct local ORT session only to add optimized-model serialization; it does not alter the production wrapper.

The effective optimized graph is saved by that same session, before the only forward, and must occupy at most100MiB. Its bytes are hashed before and after the forward. There is no second session to obtain it. The runtime remains bounded by memory high768MiB / maximum1GiB, tasks64, OOM score700 / policy stop and90seconds, with at least2GiB host available memory and256MiB free disk before session construction and again before the forward.

Every output name, type and shape is checked both against the session metadata and returned tensors. The65 raw tensors occupy12,460,040 bytes, below12MiB; all are retained with individual file/raw digests and finite/NaN/infinity/range statistics.

The required identity checks are the existing repaired embedding's raw hash and the unchanged stage2 prefix's separately recorded v2 control. The repaired stage3 endpoint is explicitly previously unobserved; its v2 hash is not imposed. The result identifies the first nonfinite selected checkpoint, with any unobserved input interval clearly reported. It cannot claim to observe every operator or that an all-NaN final hash proves identical internal behavior.

No retry, numerical variant, quality qualification, threshold change or deployment is part of this plan.
