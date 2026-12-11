# FP16 zero diagnostic run03: saved NaNs, trace setup failure

Actual source13aea1c, diagnostic source SHA256
86d8933b587cee5fc324042d1852bac48621b6e34b8a82ad4d6f7c763ed3918f.
The single authorized run executed00:25:05.805–00:25:30.822UTC on29November2026.
It made two session attempts and two zero forwards, with no image fixtures.
There was no retry, model repair, prompt/threshold change or activation.

## What is now measured

Original FP32 returned512/512 finite float32 values, no zero elements,
L2 norm1.0000001915451366, range[-0.3138802647590637,0.3582240045070648].
The unchanged mixed-FP16 v2 returned a float32[1,512] vector containing
512NaNs, zero finite values and no positive/negative infinities.
Both raw NPY vectors were saved. This resolves the prior combined
nonfinite-or-zero gate: the observed candidate output is NaN, not a
finite zero-norm vector. It does not identify the internal cause.

Candidate NPY SHA256:
af6fd5e279f0f4cf8e970b80945c35282beb2189237745e4ed7dacfef844ff49.
Candidate raw tensor bytes SHA256:
34f4b3efd43fd77d16449c5a4fbf63efdf2ed14022e3f5619f8f3ced7a50e104.
Serialized candidate optimized graph SHA256:
0a7cd7171c14db979268db2875dce41d63b45278275898e6c26b2385c02f0791.

The candidate session used CPUExecutionProvider, threads1/1,
ORT_ENABLE_ALL and ORT_SEQUENTIAL with unchanged memory options.
Its one zero forward took551.062ms wall/504.976ms CPU; session load648.569ms.
These are diagnostic observations, not a numerical/performance pass or
A/B/A speed claim. The candidate remains rejected.

## Why the causal trace is absent

The successful static phase froze15 original boundaries/2,876,424bytes.
The optional instrumented phase then failed before its session/forward:
ONNX checker rejected the serialized ORT graph for missing opset import
for domain com.ms.internal.nhwc, at node
/visual/trunk/head/global_pool/pool/GlobalAveragePool_token_474.
The instrumented receipt records zero sessions and zero forwards.
The supervisor stopped with incomplete-phase:instrumented and exit1.

There are no observed internal tensor values or final-byte-identity result.
The first and only observed invalid boundary is the final candidate
embedding. No claim that the Gemm, normalization denominator, a convolution,
GELU or any other internal operation caused the NaNs is justified.
The proposed terminal normalization overflow remained a hypothesis.

## Resources, scope and evidence

Bounds remained UID/GID1002,CPU100%,MemoryHigh768MiB/Max1GiB,
OOMScore700/OOMPolicy stop,Tasks128,Runtime120s. Systemd peak765,349,888B
and CPU11.501502s; all recorded high/max/OOM counters stayed zero.
The source and CPU slot were explicitly released on observing MainPID0.
Production PID2286638/NRestarts2 was unchanged at prelaunch.
The timestamped post-run snapshot is retained separately.

All small receipts, logs, exact raw vectors and input plans are archived
under tools/filter-quality/evidence/fp16-zero-diagnostic-run03-20261129/.
Large static JSON audits are losslessly gzip-compressed with original
size/SHA in the manifest. The optimized ONNX graph remains in its owned
runtime directory and is pinned by size/SHA rather than added to Git.
The earlier two zero-call setup failures and static proof remain intact.

The plan preparation initially hit a local orchestration syntax error
before a remote call, followed by a Git commit identity error after files
were staged. The exact staged paths were inspected, and the prior existing
per-command Pureline Development identity was reused without changing
global/repository configuration. These archival preparation errors caused
no model calls or diagnostic retries.

Further diagnostic changes require review and a new explicit CPU grant.
Original FP32 remains active. Format/Pangea, independent quality, filtered
browser/soak, physical-device and release gates remain open.
