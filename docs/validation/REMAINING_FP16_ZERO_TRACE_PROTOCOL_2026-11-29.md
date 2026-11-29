# One remaining FP16 zero trace, 29 November 2026

The two completed run03 zero calls are preserved and must not be repeated.
This continuation permits exactly one remaining instrumented zero forward
and one session attempt, using the same runtime constructor and CPU1/1,
ORT_ENABLE_ALL, ORT_SEQUENTIAL, CPUExecutionProvider and memory options.

## Metadata scope

The pinned optimized graph is modified only by appending compatible
schema import (com.ms.internal.nhwc,1) and the exact predeclared trace
output declarations. The version identifies the unique relevant
registered schema, not the unknown original omitted import version.
The code rechecks the pinned native binary and the actual schema/kernel
registrations. A generic kernel interval or absent/ambiguous schema is
rejected. The missing-domain scope must be exactly the recorded single
GlobalAveragePool node; no precision, node, attribute or weight is edited.

A SHA256 comparison of all model bytes excluding only imports and output
declarations protects every other model field. Existing imports are also
compared as exact serialized bytes in their original order; the sole
append must equal the exact compatible import. The original embedding
output declaration is preserved byte-for-byte. Every one of the same
15 tensors must retain its optimized producer and exact dtype/shape;
total output bytes remain2,876,424. ONNX checker must pass before saving.

## One-forward execution and causal gate

Preparation and trace use separate bounded subprocesses in the same
owned unit. No model session is created by preparation. The trace uses
the original instrumented contract with production metadata=None,
because the expanded15-output contract is explicitly checked instead.
The preparation proof and actual trace-model SHA are checked before
loading. There is one load_session call site and one session.run call.
An fsynced journal records attempts before the constructor and forward,
so a hard stop cannot silently erase consumed budget.

The exact zero float32[1,3,256,256] bytes remain pinned. All15 actual raw
outputs and numeric summaries are saved. The final tensor raw-byte hash
must equal the saved candidate hash before the earliest observed frozen
boundary is interpreted. This remains a selected-boundary observation,
not proof of the first failing operator across the full graph.
A changed final output, metadata discrepancy, exception or resource
failure stops without retry. No FP32 or candidate replay, image fixture,
fresh34, threshold, prompt, precision variant or production activation
is included.

## Validation and resources

12 new adversarial registry/metadata/budget controls plus20 existing
diagnostic controls passed locally. They test missing/ambiguous schemas,
boolean versions, incompatible kernels, changed imports/output/core,
restoration on serialization exceptions and the single call sites.
This local executor has no ONNX or ORT; synthetic protobuf stand-ins
test preservation logic, not the actual graph. The real graph checker,
core identity and model compatibility remain actual run gates.

Bounds: UID/GID1002, CPU100%, High768MiB/Max1GiB, OOMScore700/stop,
Tasks128, Runtime60s, supervisor55s, each stage25s. Root conditional
approval and queue CPU handoff are required before the review-only plan
is copied with only its opt-in flag changed. The source/plan commit
does not execute the continuation.
