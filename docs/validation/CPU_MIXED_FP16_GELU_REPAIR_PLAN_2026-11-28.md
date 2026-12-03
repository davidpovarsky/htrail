# Draft GELU compatibility repair: full FP32 activation regions

Status: **source-only repair prepared for review; v2 conversion and model
qualification not yet run**. After the separate Oracle control/access incident
recovered, a bounded source-only inspection matched every original activation
and read the installed converter. Twenty-six pure synthetic controls pass; they
do not prove that a converted real graph passes.

## Evidence defining this repair

The one fixed candidate in `CPU_MIXED_FP16_RESULT_2026-11-28.md` failed before
its first model forward. ONNX Runtime 1.27.0, with the unchanged ORT_ENABLE_ALL
setting, attempted to execute a generated `com.microsoft.Gelu` with FP16 input.
The installed CPU kernel supports FP32 input. Preparation receipt 02 counted
54 Erf operations and no Gelu operation; the existing converter's original-op
kernel scan therefore did not cover this optimizer-generated operation.

This repair preserves the **complete original GELU expression in FP32**. It
does not change model weights/checkpoint identity, activation coefficients,
image preprocessing, prompts, thresholds, labels, provider, or optimizer level.
It does not use any image's expected label to select an operator or precision.

## Source draft

The owned draft starts from the exact root converter `0dcbec8`, SHA256
`95b38524209b5df01ced853430174dcdc5fe959ba900f554f7eaf6fa67f5ea3c`, and adds an
explicit `--gelu-fp32-v2` mode with a separate output directory. Old v1 outputs
and both prior failures remain intact.

`gelu_fp32_groups.py` recognizes the exact original dataflow
`x / sqrt(2) → Erf → add 1 → multiply x → multiply 0.5`. Equivalent ordering
of the two multiplications and commuted Add/Mul inputs is accepted. Division
ordering is not commutative. Matching uses producers, consumers and the exact
float32 scalar bits, never substrings in model node names. Every original Erf
must belong to one complete five-arithmetic-node region. Branching internal
values, exported intermediates, overlapping regions, missing inputs, wrong
coefficients, unknown domains, duplicate writers, or an unexpected Erf count
stop preparation. Actual source inspection confirmed all 54 groups with this
exact five-operation layout, plus 162 scalar Constant nodes: 432 original nodes
in total. The original model SHA256 remains
`f1502d3980e31bbb99fdf1f81e23598a6f4267ca4fc451f1a889eb709444996f`.

Every matched arithmetic node, scalar constant, original edge and attribute
hash is recorded in `original-gelu-topology.json`. Shared scalar constants and
their external consumers are explicitly recorded. Scalar initializers are
identified without inventing node names.

The proposed narrow hook supplies the complete arithmetic/constant node set
to the existing converter's `node_block_list`. **That option is not by itself
proof of full FP32 preservation.** Some converter strategies can insert FP16
casts between adjacent individually blocked nodes. The installed helper was
read at exact SHA256
`db615887c7362c866c2ab7f02aa7e4beac0f28052487079dfe0efb7dd053798d`;
its final blocked-node loop creates precisely these independent input/output
casts. The repair visits only the seven original internal edges per group
(four arithmetic edges and three scalar inputs), verifies the exact generated
FP32→FP16→FP32 pair and connects the original FP32 producer directly. Original
Cast nodes, casts with changed attributes/domains/parents and different
arithmetic chains are ineligible. It removes a bypassed converter Cast only
when its output has no remaining consumer or graph-output use. External shared
uses retain their required casts. Unrelated dead casts and boundary casts are
also left alone.

After these planned edits, the code reinfers types and verifies the entire
original region. Each arithmetic input
and output must be FP32; each original internal edge must remain direct, and
scalar constants must retain their original FP32 bits and attribute identity.
There can be no internal half-precision round-trip. Boundary casts from the
surrounding mixed graph are allowed only with the same original tensor and
identical conversion sequence at all uses of `x`.

Any failed edge/type check rejects the graph before saving a candidate or
opening a model session. Existing exact Cast-alias deduplication and topological
ordering checks remain. The old v1 preparation removed four duplicates; new
blocked groups may create additional identical aliases, whose actual count must
be recorded rather than assumed to remain four.

## Twenty-six source-only controls

The controls exercise three algebraically identical layouts and commuted
operands, scalar initializers, shared constants, opaque node names and proof
identity. Rejection cases cover a wrong Erf count, booleans masquerading as a
count, inaccurate or half-precision coefficients, reversed division, a different
input tensor, internal fan-out, exported intermediates, duplicate writers/names,
nested graphs, changed domains/arity/attributes, missing or FP16 arithmetic
types, hidden FP16→FP32 internal casts, constant round-trips and differing source
precision paths. A matching FP16→FP32 source-boundary cast is accepted because
the surrounding convolutions remain part of the already specified mixed graph.

Seven added repair controls cover all seven internal edges, both retained
boundaries, external half-precision consumers, wrong cast targets/attributes/
domains, original casts, wrong producer chains, already complete groups and
unrelated dead casts. These are pure metadata/topology tests. They import no
ONNX Runtime session and run no image fixture. Actual converted-v2-graph checks
remain pending.

## Completed source inspection

The owned inspection ran 23:22:02.166–23:22:06.759 UTC with zero model sessions
and zero forwards under CPU100%/1GiB/OOM700 bounds. Peak process RSS was
488,524 KiB, and all captured memory event counters were zero. It checked the
original ONNX protobuf and matched every GELU. The topology fingerprint is
`ae71fab73dd5aa5053c1dc69c8d7c7fbf36066cfa7ee3a27c5fbe7e59108d14e`;
the complete 54-group JSON file SHA256 is
`8180a7a2525f2d0d7dbd47958cb53a9f04de5ec802673fc0453ebba380e1dfab`.
Both are pinned in the repair, not recomputed and silently accepted if changed.
The installed registry separately confirms that standard-domain Gelu has a
half kernel while `com.microsoft.Gelu`, the actual failing fused operator,
accepts FP32 only. Domain-aware operator identity matters here.

Source artifacts remain at
`/srv/pureline-poc/quality-20261128/gelu-source-inspection-20261128-01`.
That inspection slot was released before the separately authorized four-forward
FP32 cancellation probe; its success does not qualify this new graph.

## Proposed bounded preparation and qualification

Preparation should run in an owned transient UID/GID 1002 cgroup with CPU100%,
MemoryHigh768MiB/Max1GiB, OOMScore700/OOMPolicy stop, TasksMax128 and a 120-second
outer limit. It reuses the existing pinned local ONNX/converter dependencies;
there is no install, download or active environment mutation. The prospective
output root is
`/srv/pureline-poc/quality-20261128/cpu-fp16-gelu-v2-qualification-20261128`.

Before any actual model session, root must review the source, the exact original
topology manifest, the full FP32 audit and the new graph SHA256. The prospective
graph is `official-image-mixed-fp16-gelu-fp32-v2.onnx`; its hash is intentionally
not invented before conversion. A source-only graph check is not a numerical
result or proof that all optimizer-generated operations load successfully.

If preparation passes and root grants a new exclusive model slot, reuse the
frozen `qualify_mixed_fp16.py` harness and the same ten IDs, A/B/A order,
one zero warm-up plus two ten-input rounds per phase, original and experimental
bank numerical projections, and the same numerical/timing gates. The new plan
must pin the v2 graph and source hashes and use a new output/unit identity. The
existing failed-run artifacts must not be reused as a fresh stable FP32 phase.
The maximum remains three sequential sessions and 63 forwards under the same
CPU100%/1GiB/300-second qualification bounds.

The previous candidate remains rejected, the fresh fourth corpus remains
unseen, and production remains untouched. Only a complete numerical and timing
pass could justify subsequent full-pipeline quality/format/load work. No
acceptance or release gate is closed by this draft.
