# FP32 attention-logit boundary repair — zero-only rejection

## Result

The single authorized zero-input numerical screen **failed**. The narrowly corrected mixed-FP16 graph loaded successfully, then returned a float32[1,512] embedding containing **512 NaNs and zero finite elements**. Removing the four FP32→FP16→FP32 attention-logit roundtrips was insufficient to resolve the existing numerical failure. No retry, wider precision change, image inference or activation followed.

The candidate output raw SHA256, `34f4b3efd43fd77d16449c5a4fbf63efdf2ed14022e3f5619f8f3ced7a50e104`, matches the retained rejected-v2 all-NaN output. Equal NaN bytes do not establish an identical internal causal path. The candidate's first failing operator remains unobserved.

Cosine, maximum absolute embedding difference and RMS difference are reported as **null** because a numerical comparison to the finite original-FP32 reference is undefined. NaNs were not replaced, dropped, clipped or turned into quality scores. Original FP32 remains the active model.

## Source-based hypothesis, independent of quality outcomes

The retained v2 zero trace established finite selected endpoints through stage2 and all-NaN stage3, with later Gemm output already invalid before terminal normalization. It did not identify the first failing operator.

A source-only parse of the exact rejected graph identified four structurally identical paths:

```text
FP32 QK MatMul → generated Cast(FP16) → generated Cast(FP32) → FP32 Softmax
```

Each generated half-precision value had exactly one cast-up consumer; each cast-up value had exactly one Softmax consumer. None of the eight values was exported. The actual typed graph, including the four complete paths, is retained in [fp16-attention-source-audit-20261130.json](../../tools/filter-quality/evidence/fp16-attention-source-audit-20261130.json), SHA256 `178af64453246c80b012c3ea51a9c92df1beed77b8700dc59cece6450d918cb9`. That audit imported ONNX, not ONNX Runtime, and created zero sessions/forwards.

This is a concrete numerical-risk mechanism: a finite FP32 logit above the largest finite binary16 value, 65,504, can become infinity at the narrowing cast before stabilized FP32 Softmax subtracts its maximum. A pure arithmetic control with [70000,0] demonstrates that the direct stable FP32 calculation is finite while the narrowed calculation is nonfinite. This control is a general arithmetic witness, not an observed model logit or an inference over any quality case.

The retained trace had no QKV or attention-logit values, so overflow on these particular edges was a hypothesis. The exact structural correction and its zero-only plan were selected from graph/data-type evidence; no fifth80 pixels, predictions, failures, policy thresholds, prompts or labels were used.

## Exact isolated correction

The original rejected source remains `official-image-mixed-fp16-gelu-fp32-v2.onnx`, SHA256 `5ed93c72b5ea5a5dfb5dac52de68bb8a680b047a5223ad0ea4eefbde2b777a69`. The new inactive candidate is `official-image-mixed-fp16-fp32-logits.onnx`, **86,269,569 bytes**, SHA256 `51511518ea12ae94edc589d42b9ffad23478b3f79655939858ac46c193a76ab5`.

[repair_fp16_logits.py](../../tools/filter-quality/repair_fp16_logits.py) finds the four paths from producer/consumer topology and exact inferred types, without relying on semantic node names. It reconnects each existing Softmax directly to its existing FP32 MatMul result, removes only the eight generated Cast nodes and their now-unused intermediate descriptors, and retains original node order.

An independent post-edit comparison proves:

- Exactly eight generated casts were removed and four Softmax input edges were reconnected.
- Every other node and attribute remains byte-identical and in the same order.
- All **456 initializer** data, dtypes, values and order remain byte-identical to rejected v2.
- Graph inputs/outputs, opsets, functions and other graph/model metadata remain byte-identical.
- No exported or multiply consumed roundtrip edge changed.

The unchanged remainder SHA256 is `e2dc3a0dcfafc54dfa6440bafadafe0a4e90e64e586c76454a674b57ecdbc9a4`. ONNX checker accepted the new graph. The [conversion receipt](../../tools/filter-quality/evidence/fp16-logits-conversion-20261130-01/conversion-receipt.json), SHA256 `011283a9582a6e688f3160b1434454339315db35090dccede9ae856ac588e95b`, records the complete edits and proofs.

Source conversion used a bounded transient task with CPU25%, MemoryHigh768MiB/Max1GiB, TasksMax64 and a90-second outer limit. It completed successfully with zero ONNX Runtime imports, zero sessions and zero forwards; process peak RSS was658,600KiB. The converted graph is retained only in its isolated runtime evidence directory. Production and the failed v2 graph were unchanged.

## Pure controls

All **14** [source controls](../../tools/filter-quality/test_fp16_logits_repair.py) passed in0.028s, without a runtime session or image input. They cover the four exact paths with opaque names; extra consumers; exported narrowing outputs; wrong cast targets or attributes; missing/contradictory shape metadata; unknown domains; unexpected path counts; duplicate producers; and an independent proof rejecting altered weights, operator attributes or graph outputs. The general arithmetic overflow witness is separate from real-model evidence.

Exact control receipt: [fp16-logits-source-controls-20261130.json](../../tools/filter-quality/evidence/fp16-logits-source-controls-20261130.json). Pure structural success was not treated as numerical acceptance.

## Frozen numerical screen

Preparation was committed cleanly as `19bfc845093ba5a33d8e04d1c47de0564b974234`. The [review plan](../../tools/filter-quality/plans/fp16-logits-zero-screen-20261130-01.json) SHA256 is `a82dc50bb0a623e36e25f4342ded1108b8794698689a8ea7615af7ed7a269a2a`. The execution copy SHA256 is `ad8026e7baa44f97bb49155e0465bdb8fa67f6e9f55aa99215c88f3886c4777a`; its sole change is the reviewed execution flag.

[screen_fp16_logits_zero.py](../../tools/filter-quality/screen_fp16_logits_zero.py), SHA256 `c396a5d3d4089154decae0739d9136be027cff453e795ca721f0f5c17736a604`, permits one session and one all-zero float32[1,3,256,256] forward. There are zero warmups, images, prompts or policy calls. The input SHA256 is `599c1bb5ffd4b87229a81958f33f1060821cd01cd7aa7ccafa0d862f4522f3f6`.

The reference is the already-saved original-FP32 zero result from29November; it was not replayed. Its NPY SHA256 is `028e9b40cbcb69fbed6c24ee5568c6f325b1d03501cc0c86b1f800efcf4241bd`, and raw tensor SHA256 is `b42fb38cd21305b8ff016d9b29aef9732a89968035220c1ed247235209dfb3d9`. The fixed screen required finite candidate elements, a positive float64 norm and cosine at least0.9999. Maximum absolute and RMS differences were observation fields, not adjustable gates.

## Actual execution and resources

The run began **2026-11-30 11:34:42.912 UTC** and finished **11:34:44.260 UTC**.

| Observation | Result |
| --- | --- |
| Session attempts / successful sessions | 1 / 1 |
| Forward attempts / returns | 1 / 1 |
| Warmups / image calls / prompt or policy calls | 0 / 0 / 0 |
| Session initialization | 398.825ms |
| Only zero forward wall / CPU time | 555.462 / 521.206ms |
| Output | float32[1,512],512NaNs,0finite values |
| Positive-norm / finite gate | FAIL |
| Cosine / maximum absolute difference / RMS difference | Undefined,null |
| Numerical-screen result | FAIL |
| Original pinned inputs after run | Unchanged |

Session options remained CPUExecutionProvider, intra/inter1/1, ORT_SEQUENTIAL, ORT_ENABLE_ALL, memory arena/pattern enabled and ONNX Runtime1.27.0. These one-zero timings are not an A/B benchmark or an inference speedup claim.

The live cgroup enforced CPU100%, MemoryHigh805,306,368B/Max1,073,741,824B, TasksMax64, OOMScoreAdjust700/OOMPolicy stop and a90-second maximum runtime. Pre-dispatch MemAvailable was3,525,062,656B, above the fixed2GiB floor.

In-process cgroup memory.peak was312,672,256B; completed systemd peak was313,798,656B, including teardown. Both observations are retained. All recorded memory low/high/max/OOM/OOM-kill counters were0. The unit's preserved exit1 is the actual numerical rejection.

At **11:35:41.724 UTC**, the failure state was archived before resetting only the empty owned unit's metadata. Independent cleanup confirmed LoadState not-found, inactive/dead, MainPID0, no cgroup and no matching owned process. Production remained active/running with PID2286638, NRestarts2 and MemoryCurrent690,909,184B. The CPU slot was explicitly released to the next authorized network acceptance task.

## Evidence and limits

The exact approved plan, dispatch, stdout/stderr, raw candidate NPY, fsynced event journal, result, failed-unit state and cleanup are archived under [fp16-logits-zero-screen-20261130-01](../../tools/filter-quality/evidence/fp16-logits-zero-screen-20261130-01/manifest.json). Each copy was checked byte-for-byte against its source. The numerical receipt SHA256 is `358a47cebd8f1b3b23f4a6132a163963a06f30ce379eea9455c86c2c445e2acd`.

This result rejects the minimal logits-only repair as a sufficient solution. It does not identify whether an earlier BatchNorm/QKV boundary, downsample/MLP path, another narrowing step, optimizer transformation or other numerical condition is responsible. No broader precision sweep or cause claim follows from an all-NaN final vector.

The original-FP32 Pangea18s and cold-gallery gates remain unresolved, and prior quality failures remain separate. No production deployment or release acceptance is justified by this failed experiment.
