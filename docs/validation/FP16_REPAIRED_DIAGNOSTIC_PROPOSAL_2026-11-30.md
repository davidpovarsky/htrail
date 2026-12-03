# Repaired-graph diagnostic proposal — source only, 2026-11-30

## Question to resolve

The measured failed-v2 trace confirms its first FP32-logit downcast overflow. The four-chain repair removes that source edge in all four attention blocks but still returns an all-NaN embedding. Its single prior execution retained no intermediate tensors or optimized graph. The remaining failing region is therefore unknown.

This proposal observes that already-rejected repaired graph (SHA256 `51511518ea12ae94edc589d42b9ffad23478b3f79655939858ac46c193a76ab5`). It contains no new precision change, weight change, quality case or activation.

## Concrete output inventory

The inventory streams protobuf metadata and skips initializer payloads. It checked all1124 nodes and456 initializer headers with about40MiB peak RSS under a128MiB limit; it created no session, forward or rewritten graph. All four repaired Softmax inputs still directly consume FP32 logits.

The fixed proposal has65 unique outputs /12,460,040 raw tensor bytes, below the12,582,912-byte limit:

| Scope | Outputs | Bytes |
| --- | ---: | ---: |
| Four stage3 blocks: norm FP32/FP16, QKV FP32/FP16, logits FP32, Softmax FP32, projection FP32, first residual, MLP depthwise Conv, MLP fc1, FP32 GELU result, MLP fc2, final residual | 52 | 11,468,800 |
| Stage2 endpoint | 1 | 163,840 |
| Final convolution, SE product, GELU FP32/FP16 | 4 | 819,200 |
| Head Gemm FP32/FP16/FP32, ReduceL2 FP32/FP16, clipped norm, normalized FP16, embedding FP32 | 8 | 8,200 |

The inventory lists every exact tensor name, producer, input, type, shape, byte count and producer digest. Eight symbolic QKV descriptors are resolved with explicit source proofs: Shape([1,640,8,8]) → Slice([0:2])=[1,640] → Concat([-1])=[1,640,-1] → Reshape=[1,640,64] → Transpose([0,2,1])=[1,64,640] → MatMul with[640,1920]=[1,64,1920]. The following exact reshape[1,64,3,20,32] is an independent consistency check; the FP16 Cast preserves the proved dimensions. Every shape-program node and constant is digest bound.

The initial44-checkpoint inventory is retained as provisional preparation evidence. The final inventory adds the norm/QKV narrowing boundaries and final path, and explicitly evaluates the shape program rather than relying on the following reshape alone.

## Proposed preparation and execution

Preparation would change only graph output annotations. It must retain the original embedding declaration and prove all other graph fields, operators, attributes, initializer data and existing value-info byte-identical. No such graph rewrite has been performed by this proposal.

After the instrumented graph, runner and exact execution plan are frozen and reviewed, the proposed runtime budget is one session / one zero-input forward / no warmup, CPU100%, memory high768MiB / maximum1GiB, tasks64, OOM score700 / policy stop, timeout90s, MemAvailable at least2GiB before the session and forward, and no overlapping inference.

The same session would save its effective optimized graph, enabling source inspection of any precision-changing optimizer behavior without a second session. Incremental disk is approximately86MiB for instrumentation +86MiB for the optimized graph +12MiB outputs and receipts; a256MiB free-disk preparation floor is proposed. Exact prepared graph sizes must be recorded before execution.

The repaired embedding must match its retained512-NaN raw hash `34f4b3efd43fd77d16449c5a4fbf63efdf2ed14022e3f5619f8f3ced7a50e104`. The unchanged-prefix stage2 tensor can be compared against the separately observed v2 hash `a6f683c29d177eb6cf49299c940fc8eb84214fc940edd2a91b1ce3c5dbdb2fc3`; its role is explicitly a prefix control. The repaired block3 endpoint has never been captured, so its v2 hash must not be imposed as a repaired-graph acceptance criterion.

These are checkpoints with gaps, not every operator boundary. If the first nonfinite checkpoint has an unobserved input interval, the result may identify only that interval. If the effective optimized graph or intermediate-output instrumentation changes behavior, the result must be reported with that limit. No additional correction or automatic retry follows from this plan.

## Current status

Source inventory and plan only. Zero sessions, zero forwards and zero graph rewrites. Numerical candidates remain inactive; no quality or performance gate changes. Root owns preparation timing and the next Oracle model slot.
