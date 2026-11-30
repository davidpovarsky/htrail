# Stage3 boundary trace — frozen preparation, 2026-11-30

## Purpose and limits

The smallest four-chain FP32-logit correction failed its one-zero numerical screen: the embedding still contained 512 NaNs. That negative result is retained separately. This diagnostic returns to the preserved failed-v2 graph and observes every typed boundary from the finite stage2 endpoint through the first stage3 attention block. It makes no numerical candidate change.

There is exactly one planned session and one all-zero float32 forward, without warmup, image loading, quality cases, prompt-bank access or fifth80 access. No retry or variant is authorized by this plan. This preparation contains zero sessions and zero forwards. Execution remains disabled by the review-only plan until the parent allocates the Oracle slot.

## Source and arithmetic identity

The retained compatible-schema trace graph has SHA256
\`eb6e21c9cb1e1c333f8d162b5d6127dea3254a1eacaf81aced3179a3dbb6c905\`.
The new instrumentation graph has SHA256
\`146bc73c80725dbaae9efc7a8c3556e8e98c38a9d8c3835a2fef9f9edf6a60c7\`
and occupies 86,167,051 bytes.

Only diagnostic output declarations and 14 previously absent value-info descriptors were added or replaced. The original embedding declaration is byte-identical. The core graph, including all operators, inputs, initializers, attributes, opsets, functions and all other metadata, is byte-identical after removing those expressly permitted annotations. Its comparison digest is
\`c26a0ee51fb24718edeb8e16728b5a456c3edf9b759ca9798ee86d9b47757f6e\`.
The preparation passed ONNX checking.

The complete retained-output budget is 76 outputs / 10,010,688 bytes:

| Scope | Outputs | Tensor bytes |
| --- | ---: | ---: |
| Stage2 endpoint through stage3 block0, every output of nodes527–598 | 74 | 9,926,720 |
| Prior stage3 block3 endpoint | 1 | 81,920 |
| Original embedding | 1 | 2,048 |

The frozen upper bound is 12 MiB (12,582,912 bytes), approved before execution. This replaces prior diagnostic output annotations instead of retaining all old outputs as well. Every arithmetic, precision-changing and view boundary in the selected interval remains observed.

## The 14 shape derivations

The preparation receipt records each tensor's type, shape, rule, operator digest and parent descriptors; initializer digests are included where relevant. No runtime output was used to infer a shape.

- Five missing layout/Conv values are recovered by forward or inverse bijective Transpose using an already declared concrete tensor shape.
- The remaining SE Conv uses the actual ONNX Runtime1.27 registered \`com.microsoft::NhwcFusedConv\` schema: input NHWC[1,1,1,640], FP16 filter[160,640,1,1], bias[160], zero pads, unit strides/dilations, group1 and Relu imply FP16[1,1,1,160].
- The MatMul input Cast preserves [1,640,64] and explicitly selects FP32.
- Three Split outputs use the exact axis2 and constant lengths[1,1,1], giving FP16[1,64,1,20,32].
- The Squeeze removes the exact singleton axis2, giving FP16[1,64,20,32].
- The remaining three MLP layout/Conv descriptors follow their adjacent typed Transpose boundaries.

The full machine-readable receipt is authoritative for the individual derivations. The earlier incomplete inventory is preserved separately; it documents why the initial 8 MiB proposal was insufficient and which SE Conv descriptor still needed a schema proof.

A separate topology manifest pins the producer/input relationships and stats/digests for all33 referenced static initializers. Every such initializer is finite. It also contains zero sessions/forwards.

## Fixed execution envelope and attribution

The runner enforces CPU100%, memory high768MiB / max1GiB, tasks64, OOM score700 / policy stop, 90seconds maximum, and host MemAvailable at least2GiB before session creation and again before the only forward. It checks at least64MiB free disk. The graph is already retained; raw NPY outputs and receipts require less than16MiB additional disk.

It uses CPUExecutionProvider, one intra-op and one inter-op thread, sequential execution, full graph optimization, CPU arena and memory pattern, matching the prior session options. All76 dtype/shape declarations are checked before and after the run.

Causal use requires byte identity for all three pinned anchors:

| Anchor | Expected raw SHA256 |
| --- | --- |
| Stage2 endpoint | \`a6f683c29d177eb6cf49299c940fc8eb84214fc940edd2a91b1ce3c5dbdb2fc3\` |
| Stage3 block3 endpoint | \`40a20bef8d5e7ae44df1c18f49e57d764d680a9fe43fb70bfb9f5653e47c37fd\` |
| Embedding | \`34f4b3efd43fd77d16449c5a4fbf63efdf2ed14022e3f5619f8f3ced7a50e104\` |

Every output is retained as a raw NPY file with a digest and finite/NaN/infinity/range counts. The first nonfinite observed output in the selected interval is reported together with its producer and the available parent/initializer statistics.

Matching anchors are necessary but do not prove that exposing outputs leaves every optimized kernel unchanged. If the first block stays finite, this trace only narrows the unresolved interval to blocks1–3. It does not claim to identify an unobserved first failure.

## Artifacts

- Preparation: \`tools/filter-quality/prepare_stage3_trace.py\`
- Static topology: \`tools/filter-quality/describe_stage3_trace.py\`
- One-zero runner: \`tools/filter-quality/trace_fp16_stage3_zero.py\`
- Review plan: \`tools/filter-quality/plans/fp16-stage3-zero-trace-20261130-01.json\`
- Preparation, topology, dispatch and source-unit cleanup receipts: \`tools/filter-quality/evidence/fp16-stage3-trace-20261130-01/\`
- Earlier incomplete source inventory: \`tools/filter-quality/evidence/fp16-stage3-boundary-shapes-20261130.json\`

Production remains PID2286638 / NRestarts2 / active-running. Source-only units have exited and their cgroups are absent.
