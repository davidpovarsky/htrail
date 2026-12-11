# Exact FP16 boundary metadata proof and run03 plan, 29 November 2026

The static proof passed at 00:18:55.789 UTC after 6.743 seconds. It opened
zero ONNX Runtime sessions and performed zero forwards. The candidate's
numerical failure remains unresolved; this is not model, quality,
performance or release acceptance.

Source836a6c6 first reproduced the prior rejection
unknown-terminal-shape-or-type:/Expand_output_0. The exact graph expresses
Expand(Clip, Shape(Gemm)). Raw metadata proves FP16 Clip[1,1] and Gemm[1,512].
Standard Expand preserves typeT, and exact multidirectional broadcasting
proves FP16[1,512]. Pinned ONNX1.17.0 strict inference independently returned
the same descriptor. Only this missing metadata entry was added to the
diagnostic lookup. Existing descriptors, names, computation and limits
were unchanged.

The complete model hash excluding only intermediate value_info remained
0813e7e512d80f3a37340ecd62ccb346fb311e14d19d1e99704174abd8f85e73.
The candidate file SHA256 remained
5ed93c72b5ea5a5dfb5dac52de68bb8a680b047a5223ad0ea4eefbde2b777a69.
The unchanged selector produced15 outputs totalling2,876,424 bytes,
including the full Gemm/casts/ReduceL2/Clip/Expand/Div/final-embedding chain
and selected earlier stages. Caps remain16 outputs/16MiB.

In-process cgroup peak was605,671,424 bytes; peak process RSS488,388KiB.
All memory.events were zero. Post-exit systemd retained MemoryPeak10,940,416B
and CPU2.133630s; these different accounting observations are both retained,
not substituted for each other. Bounds: UID/GID1002,CPU100%,High768MiB/Max1GiB,
OOMScore700/OOMPolicy stop,Tasks128,Runtime60s. CPU was explicitly released
after MainPID0/success. The empty unit was stopped00:22:37UTC. A prior
control-plane internal error was followed by a read-only snapshot proving
stop/resource-write had not executed; the proof was never rerun.

Exact receipts and source-path/size/hash manifest:
tools/filter-quality/evidence/fp16-boundary-shape-proof-20261129/.
Static receipt SHA256:
22a7185983994e5d27607b81848d34bebcf12c5ef331800d2f7d2424bfdbb021.

## Frozen continuation

fp16-zero-diagnosis-plan-03-20261129.json retains the two original model
hashes, exact zero float32[1,3,256,256],CPU1/1 sequential ORT_ENABLE_ALL,
all dependency/file proofs, three-session/three-forward maximum and
120-second/1GiB bounds. It updates source pin and owned run path/unit,
and adds successful static proof plus preserved setup failures.
A self-check proves unchanged models/input/options/budget/scope.
The exact15 boundaries and2,876,424-byte total are frozen in the plan.

Run03 was not executed by this preparation commit. Root conditionally
authorized one execution after self-check and explicit CPU handoff.
The optional third instrumented zero requires valid original and
reproduced candidate failure; final raw bytes must match for causal
interpretation. Any further failure stops. No image fixtures, fresh34,
prompt/policy evaluation, precision repair or activation are included.
