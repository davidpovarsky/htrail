# Frozen zero-input numerical diagnosis

Status: **the first setup attempt stopped before any session; a narrow bootstrap
correction is prepared for one authorized continuation**.
This follows the preserved v2 `nonfinite-or-zero-output` warm-up failure in
`CPU_MIXED_FP16_GELU_V2_RESULT_2026-11-28.md`. The goal is to establish the
failure category and an observed precision boundary. It is not a qualification
retry, a new precision candidate, an image accuracy test or a product change.

## Fixed graphs and source

Use only the original image encoder SHA256
`f1502d3980e31bbb99fdf1f81e23598a6f4267ca4fc451f1a889eb709444996f`
and the unchanged v2 candidate SHA256
`5ed93c72b5ea5a5dfb5dac52de68bb8a680b047a5223ad0ea4eefbde2b777a69`.
The executable is `tools/filter-quality/diagnose_fp16_zero.py`. Its plan pins
the script, runtime bootstrap, original OnnxSession constructor, runtime
manifest, and the completed 54-group FP32 GELU audit. No model download,
installation, prompt bank, policy setting, label or image fixture is involved.

The only tensor input is exact float32 zeros with shape `[1,3,256,256]`.
The original runtime constructor supplies CPUExecutionProvider, 1/1 threads,
ORT_SEQUENTIAL, ORT_ENABLE_ALL, enabled memory patterns and CPU arena. Every
session verifies those options. The original and candidate final embeddings
must have shape `[1,512]` and type float32; invalid numeric values are saved
and classified rather than discarded.

## Strict sequence and maximum budget

1. **Static audit, zero sessions/forwards.** Read the two pinned graphs one
   at a time. Record floating initializer/tensor-constant dtypes, finite/NaN/
   infinity/zero counts, ranges, norms and hashes; scalar metadata is retained.
   Record available types/shapes around Div, ReduceL2, Clip, Expand and related
   normalization operations. Missing original intermediate types remain
   unknown. Read ORT version/build/provider information without opening a
   session. Freeze selected stage boundaries before any zero-input forward.
2. **One original FP32 zero forward.** Load one pinned session and save its
   raw 512-vector and exact counts. If this reference is invalid, stop.
3. **One unchanged candidate zero forward.** Load one pinned session and save
   its raw 512-vector even if invalid. A process-local SessionOptions factory
   hook adds only `optimized_model_filepath` so the exact optimized graph is
   preserved; the original constructor sets all computation options. Restore
   the factory immediately after session construction. If the failure does
   not reproduce, stop without a retry or third forward.
4. **At most one instrumented zero forward, conditionally.** Add a bounded
   set of output declarations to the candidate's exact serialized optimized
   graph. A deterministic SHA256 of the complete model excluding only output
   declarations must remain identical. Nodes, weights, attributes, inputs,
   metadata and existing value information are unchanged. Verify the saved
   graph before opening one more session with the same computation options.
   Save the final raw 512-vector and stage numeric summaries.

The hard ceiling is **three session attempts and three forwards**, including
the optional trace. There is no warm-up before these diagnostic calls, image
forward, prompt projection, threshold evaluation or sweep. Each subprocess
has at most one session and one `session.run` call. The supervisor never
retries a failed, incomplete or missing phase.

## Frozen boundary selection and the unproved hypothesis

One possible cause is a final normalization precision boundary: a large FP32
Gemm output or ReduceL2/Clip/Expand denominator might become nonfinite when
narrowed to FP16. This is a **hypothesis**, not a result and not a repair.

Selection walks backward from `embedding` through every Cast, Div, ReduceL2,
Clip and Expand until reaching Gemm. Every floating output in this complete
terminal chain is mandatory, including both sides of narrowing casts. A
missing type/shape or unexpected terminal architecture rejects preparation.
Integer Shape helpers and constant scalars remain static metadata.

The last nonconstant, non-Cast floating output in each architecture scope
(stem, stages 0–3, final convolution) fills the remaining budget in topological
order. The fixed maximum is **16 exported tensors and 16 MiB aggregate output
bytes**. Every dimension must be a known positive integer; scalar outputs
have one element. The terminal chain has priority. Omitted scopes and tensors
eliminated by optimization are explicitly recorded; they are not silently
replaced after observing values.

Instrumentation can constrain later optimization. Therefore the final raw
embedding's byte hash must be compared with the uninstrumented candidate's
zero result. If it differs, the trace is retained but cannot establish the
same execution's causal boundary. The report identifies the first observed
nonfinite selected boundary, not an unobserved earliest node. A zero
intermediate activation can be valid and is not automatically called a bug.

## Resource and provenance limits

Use a new owned unit `pureline-fp16-zero-diagnostic-20261128-01`, UID/GID 1002,
CPU 100%, MemoryHigh 768 MiB, MemoryMax 1 GiB, OOMScore 700, OOMPolicy stop,
TasksMax 128, RuntimeMax 120 seconds. The supervisor has a 115-second total
deadline and each phase at most 35 seconds. A phase memory.max, OOM or
OOM-kill increment stops subsequent work. Soft-limit events remain recorded.
No concurrent Oracle model owner is allowed. The root agent must review and
grant the exact source/plan before launch.

Twenty local pure controls cover finite/zero/nonfinite distinctions,
JSON-safe summaries, strict shape/type/count/byte bounds, entire normalization
chain selection including casts, shared producers, terminal priority and
restoration of the graph's output declarations on hashing errors. These
controls also pin the dependency inventory scope and reject importable
symlinks. They contain no actual model or ONNX Runtime session. The real graph
audit and diagnostic calls remain pending.

Receipts retain input hashes, source hashes, model identities, optimized and
instrumented graph hashes, raw final arrays, option assertions, observed
resource limits, phase call counts and every failure. Diagnostic graphs stay
in a separate owned output directory. Both previously rejected candidates
and their qualification receipts remain unchanged. No follow-up precision
repair, qualification run, fresh34, full pipeline or activation is included
in this protocol.

## Preserved setup failure and narrow continuation

The first unit, from `1881ba1`, started on 29 November 2026 at 00:00:46.925 UTC
and stopped at 00:00:51.010 UTC with `ModuleNotFoundError: onnx`. It parsed no
graph, opened no session and attempted no forward. Peak cgroup memory was
85,630,976 bytes; all recorded memory events were zero. The diagnostic had
omitted the process-local package path used by the previously successful
converter. No numerical conclusion follows from this setup failure.

The correction reuses exactly
`/srv/pureline-poc/quality-20261128/cpu-fp16-qualification-20261128/deps`.
It installs nothing and changes no active runtime environment. The frozen
inventory SHA256 is
`18869d2e92c7c6e905ce9e1f25445f63b0c4d8d2928c00a5a3938bc2f0d301ca`:
1,061 importable Python/native files and distribution records, 13,436,462 bytes.
Bundled backend test-model data is excluded and is never read by this program.
The ONNX entry-point SHA256 is
`d2a331a929d3697ab293c03c6e12a5483703965cff6dcfb435fb89981b3e9850`;
the distribution METADATA SHA256 is
`b1a48597a3dad5c3e62a70a914a9ceb10020366af0e54ccc4c1c3a282b615f57`.
Both source and distribution must identify ONNX 1.17.0.

Before adding that path, the diagnostic loads the existing NumPy and ORT
modules and captures their entry paths, hashes and versions. The tooling root
must contain only `bin`, `onnx`, and `onnx-1.17.0.dist-info`; its full importable
inventory must still match. NumPy and ORT identities must remain unchanged
after the ONNX import. The child environment already disables bytecode writes.
All computation options, graphs, input tensor, boundary selection and budgets
remain the same. An approved opt-in copy and separate `...-02` unit/output
identity preserve the first attempt. The root grant permits this setup-only
continuation once; another failure must stop and retain its receipts.

## Static descriptor proof after the preserved second setup stop

Run 02 passed the bootstrap but rejected the missing bounded descriptor for
`/Expand_output_0`, before any session or forward. A separately authorized
static proof may now use ONNX 1.17 strict shape inference with `check_type`
and `data_prop` enabled. The complete model hash excluding only intermediate
`value_info` declarations must be identical before and after inference.
Inputs, output contracts, nodes, weights, attributes and other metadata remain
part of that identity check. The source candidate file is never rewritten.

The narrowly supported explicit proof accepts only the original standard
`Expand(data, Shape(tensor))` with no attributes, a full Shape operator, and
statically known positive dimensions for both data and the shaped tensor.
The registered Expand schema must preserve type parameter T. Exact
multidirectional broadcasting yields the output dimensions; incompatible,
symbolic, boolean, zero or negative dimensions are rejected. Any result from
ONNX data propagation must agree with this explicit proof. If ONNX leaves the
descriptor unknown, the exact operator proof is recorded as its source.

Only a missing Expand descriptor may be added to the diagnostic's local
descriptor map. Existing descriptors, boundary-selection code, source graphs,
caps and call budgets remain unchanged. The standalone static proof must
reproduce the old rejection, resolve exactly `/Expand_output_0`, and pass the
same boundary selector and 16-output/16MiB bounds, with zero ORT sessions.
Four added pure controls cover exact broadcast semantics and preservation of
every non-intermediate-metadata byte. An actual run 03 still requires root
review of this static receipt and a separate model-slot grant.
