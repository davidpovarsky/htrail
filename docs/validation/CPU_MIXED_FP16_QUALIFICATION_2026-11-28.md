# One fixed mixed-FP16 image graph: qualification protocol

Status: **source prepared for review; no qualification model calls yet**. This
protocol does not activate a model, change filtering policy or alter either
prompt bank. The remote balanced-domain bank remains rejected for activation
because its completed replay introduced the `postfix-29` false negative. It is
included here only as a second numerical projection of the same image embedding.

## Candidate and retained preparation evidence

The original official MobileCLIP2-S2 image encoder is
`/srv/pureline-poc/models/official_mobileclip2_s2_image_encoder.onnx`, SHA256
`f1502d3980e31bbb99fdf1f81e23598a6f4267ca4fc451f1a889eb709444996f`.
The only candidate is
`/srv/pureline-poc/quality-20261128/cpu-fp16-qualification-20261128/official-image-mixed-fp16-v1.onnx`,
86,212,925 bytes, SHA256
`6d9eacc7a42fad94ce58ec06cff7c0eb1eb4669c433984b4a1223c58ab7e5b68`.

Preparation source is root commit
`0dcbec805321a77d2faf19423be9555837fea9aa`, file
`tools/filter-quality/prepare_mixed_fp16_candidate.py`, SHA256
`95b38524209b5df01ced853430174dcdc5fe959ba900f554f7eaf6fa67f5ea3c`.
The historical `prepare.py` beside the artifacts is an earlier helper; it is
not represented as this successful converter source. Both the initial failed
SSA-check receipt and successful second receipt are retained. The correction
removed four exactly equivalent Cast aliases; it did not select a different
precision recipe. Receipt 02 records 189 FP16 Conv nodes, 430 FLOAT16 and 26
FLOAT initializers, preserved float32 I/O, and FP32 MatMul/Gemm/reductions and
other explicitly blocked operators. Its structural check is not a numerical
or performance result.

The plan pins the graph, both banks, preparation receipts, converter source,
runtime manifest, original image manifest, packaged/default settings and exact
decoder, classifier and session source files by SHA256 and length. The effective
settings fingerprint remains
`15d4a7751134f58454bcbc8800ec3aed8c130e46e7c096efb82287954cbfdd17`.

## Fixed inputs and execution order

The ten previously inspected public sources are, in this exact order:
`challenge-02`, `challenge-06`, `challenge-13`, `challenge-14`, `challenge-15`,
`challenge-16`, `challenge-30`, `challenge-34`, `challenge-35`, `challenge-39`.
Their existing source bytes are read under
`/srv/pureline-poc/quality-20261128/independent-challenge`; every length and SHA256
must equal the original frozen first-challenge manifest. No acquisition,
relabeling, source substitution or fresh fourth-corpus call is permitted.

Each full decoded image passes through the existing `decode_image` settings and
the actual pinned `MobileCLIPClassifier._tensor` method. This deliberately tests
the encoder's existing 256×256 center-fit input contract. It does not exercise
person detection, V5 face-preserving crop geometry, scene policy or a decision
cache. Source and prepared tensor hashes, dtype and shape are retained.

The phases are FP32-before, mixed-FP16, FP32-after. Each phase has a fresh child
process containing one actual `OnnxSession`, CPUExecutionProvider, one intra-op
and one inter-op thread, ORT_ENABLE_ALL and ORT_SEQUENTIAL. The process exits
before the next phase so two image graphs are never retained together. One zero
warm-up precedes two rounds of all ten inputs. The fixed budget is 63 real
encoder forwards: 60 measured and three warm-ups, across three sessions.

Each measured output is saved once. Two `MobileCLIPClassifier` instances then
run their unchanged normalization, temperature-100 logits and softmax against
that saved output through a replay session. The replay verifies the exact input
tensor and returns an output clone. These 120 scoring replays perform **zero
additional backend forwards**. Both original and rejected experimental bank
scores are therefore computed from the same measured embedding.

## Frozen numerical and timing criteria

| Criterion | Required result |
|---|---|
| Every raw output | float32 shape `[1,512]`, finite, nonzero norm |
| Candidate embedding versus each corresponding before/after reference | cosine ≥ 0.9999 |
| Candidate probability in every class of both banks | absolute difference ≤ 0.01 |
| Candidate winning class in each bank | identical to both FP32 references |
| Baseline within-round and before/after numerical stability | cosine ≥ 0.999999, every probability difference ≤ 0.000001, identical winners |
| Baseline timing stability | `max(A_before_median,A_after_median) / min(...) ≤ 1.15` |
| Candidate speedup | `min(A_before_median,A_after_median) / B_median ≥ 1.5` |

The stricter baseline numerical bounds and conservative speedup formula are
predeclared before any encoder call. Raw equality is also reported, without
substituting it for the stated numerical bounds. Candidate comparisons cover
each of 20 measured outputs against both corresponding FP32 phases. Baseline
comparisons cover both rounds and both phases against the first-round FP32
reference for each input.

Only `session.run` is inside the forward timer. Input decoding, tensor creation,
hashing, score replay and artifact I/O occur outside it. Both wall and process
CPU time are recorded per forward. Session creation, warm-up and full-phase
time are reported separately. Median wall time over the 20 measured calls is
the timing gate; per-call evidence is retained so warm/cold or ordering effects
remain inspectable. An unstable FP32 baseline makes the speed result
unqualified even if the candidate appears fast.

## Resource bounds and failure behavior

Only the root agent can grant the next Oracle model slot. The approved runner
must be `chatgpt-agent` (UID/GID 1002) in its own transient unit:

- CPUQuota 100%; MemoryHigh 768 MiB; MemoryMax 1 GiB; TasksMax 128.
- OOMScoreAdjust 700 and OOMPolicy stop.
- RuntimeMaxSec 300, supervisor budget 295 seconds, each phase at most 90 seconds.
- One model process at a time; no concurrent browser or other model work.

The harness verifies the actual cgroup limits and identity before model
construction. It checks all frozen file/source/image hashes before each phase
and again after it. An incomplete phase, timeout or change in `memory.events`
`max`, `oom` or `oom_kill` stops the remaining phases. Partial JSONL, embeddings,
errors and supervisor receipts remain in the owned output directory. A
numerical mismatch in an otherwise complete A/B/A is a qualification failure,
not permission to change tolerances or rerun a precision variant.

Prepared command, **not executed by preparation**:

```sh
systemd-run --unit=pureline-cpu-fp16-aba-20261128-01 \
  --property=User=chatgpt-agent --property=Group=chatgpt-agent \
  --property=CPUQuota=100% --property=MemoryHigh=768M --property=MemoryMax=1G \
  --property=OOMScoreAdjust=700 --property=OOMPolicy=stop --property=TasksMax=128 \
  --property=RuntimeMaxSec=300 --property=TimeoutStopSec=5 --property=KillMode=control-group \
  --property=WorkingDirectory=/mnt/development/projects/pureline-performance-v5-20261128 \
  /srv/pureline-poc/.venv/bin/python \
  /mnt/development/projects/pureline-performance-v5-20261128/tools/filter-quality/qualify_mixed_fp16.py \
  --plan /mnt/development/projects/pureline-performance-v5-20261128/tools/filter-quality/evidence/mixed-fp16-qualification-plan-20261128.json \
  --approved-cpu-slot ROOT_EXPLICIT_GRANT_LABEL
```

The output directory is
`/srv/pureline-poc/quality-20261128/cpu-fp16-aba-20261128-01` and must not already
exist. Source-only preflight is available with `--preflight-only`; it reads
hashes and creates no sessions. The nine synthetic gate controls use no ONNX
model or image fixture.

Source-only verification passed on Oracle as UID 1002: all 19 pinned files and
ten source images matched, and all nine synthetic gate controls passed. The
first checks were mistakenly invoked as Git owner `ubuntu`; execution of the
restricted runtime Python was denied before either check could start. Those
failed attempts are retained alongside the successful checks in
`tools/filter-quality/evidence/mixed-fp16-source-only-preflight-20261128.json`.
No permissions, environment or model files were changed to run the checks.

## Interpretation

A complete pass only supports a subsequent full-pipeline study using the
original active prompt bank. That study would still need all frozen quality
and format regressions, exact fail-closed output checks, measured CPU/memory,
integrated load and stop behavior, and independently authorized final unseen
validation. Passing these ten numerical controls is not a measurement of
filtering accuracy, iPad VPN throughput, animation completion or production
suitability. No acceptance failure, including the Pangea deadline and remaining
independent quality misses, is closed by preparing this protocol.
