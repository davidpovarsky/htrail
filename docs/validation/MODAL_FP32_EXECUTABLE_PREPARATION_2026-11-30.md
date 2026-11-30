# FP32 Modal diagnostic: executable source preparation

Date: 2026-11-30 UTC

Status: **Prepared and source-checked; launch prerequisites unverified; execution not admitted.**

The user has authorized the overall work. This report preserves the initial
`6d084fe` source qualification. See [the subsequent review correction](MODAL_FP32_ACCEPTANCE_CORRECTION_2026-11-30.md)
for current executable hashes and strengthened acceptance/recovery controls.

The pinned original FP32 direct pipeline now has an executable bounded Modal
harness, exact wheel and base-image metadata locks, an immutable input list,
and controls for admission, cancellation, cleanup and one-time initialization.
This closes source preparation. It does not close the financial, physical
browsing, runtime or release gates.

The remote frozen 80 result remains **36/40 ALLOW and 35/40 BLOCK**, below the
36/40 minimum for BLOCK. Native 37/40 each is a different implementation and
policy and does not qualify the remote runtime. This benchmark is diagnostic
even if its performance and byte-parity checks eventually pass.
See [the parity assessment](REMOTE_NATIVE80_SOURCE_PARITY_REVIEW_2026-11-30.md)
and [the FP32/FP16 conclusion](CPU_FP16_PERFORMANCE_CONCLUSION_2026-11-30.md).

## Initial frozen identities (commit 6d084fe)

All package paths below are relative to
`tools/filter-quality/modal_diagnostic/`.

| Artifact | SHA256 |
| --- | --- |
| Executable plan | `8c8e105027e3661bbaa36ad3fd40531f805ee1074fbe729ee30ab5efcc4ecf8e` |
| Complete source lock | `51532e1c2ef9466ab9c128571a23cb33de9a0a44cd6ab3dcf3d76076abebcc07` |
| Dependency lock | `a814e0097cfafeadb2f4dfd15db5c564514609eda1130df98fd05d0e2ae5da44` |
| Fixed 100 plus Pangea input manifest | `576c59854ff7f7ccf092ad072822358375d2391dedb3982c012a781ccdd32f9e` |
| Original CPU configuration | `974267c490838d934a24628e2dcad802103b8e5d30f7b62307dede3bfafba92c` |
| GPU configuration | `a9da9b047eaab42016a682fecb5e60a6e5cb74d40858109ba58e713c6f0c0f50` |
| 75-file source/model upload manifest | `17dca4af4d412a18bebb70395715ea213a6092cee6885421138852f6cc65bcbc` |

The exact runtime bundle is
`cd25adbdaf5aa5ddee35429332fafb611183d1a0ed75e404dbfd88fca1487131`,
from source `0c906fd843d6b858abfa4bcf712c54211164633a`.
It is the frozen source used by the remote 80 diagnostic. Later canonical
transport work does not silently substitute files in this benchmark.

The 29 runtime files and pinned classifier/model files are uploaded by exact
manifest membership and byte hash. The approved launcher rehashes every
source, model and input before creating any Modal object. It never imports the
legacy Modal worker or relay. Parsed TOML equality confirms that only provider
priority changes from the original configuration to CUDA then CPU. No graph,
weight, prompt bank, threshold, preprocessing or policy change is included.

## Compatible dependency and ABI preparation

The base is NVIDIA's linux/amd64
`nvidia/cuda:13.0.2-cudnn-runtime-ubuntu24.04`, pinned to manifest
`sha256:4d242f206abc4b9588a6506cce2d88932cc879849395aae3785075179718cc49`.
The lock retains the public registry metadata digest and retrieval provenance.

Sixteen exact wheel URLs and SHA256 values cover ONNX Runtime GPU 1.27.0,
NumPy 2.3.5, Pillow 12.3.0, OpenCV headless 5.0.0.93, Pillow-HEIF 1.1.1, CairoSVG
and the complete selected dependency closure. Installation uses
`--require-hashes --no-deps --only-binary=:all:`; it cannot resolve substitute
versions. Future wheel bytes total 311,545,678. **Zero wheels or image layers
were downloaded in preparation.**

The selected binary tags support CPython 3.12 and linux/amd64 with glibc 2.28
or earlier requirements. Ubuntu 24.04 supplies the newer glibc baseline. The
image asks Modal for its documented reproducible standalone Python 3.12 series.
The exact Python patch remains a future observed property.

ORT 1.27's standard GPU wheel targets CUDA 13; cuDNN major compatibility matters.
The image supplies CUDA 13/cuDNN 9, and the worker requires a T4 and driver major 580
or later. It verifies all 16 installed distribution versions, the authentic
OpenCV METADATA contract, cuDNN major, and exact system
`libcairo2=1.18.0-3build1` before constructing sessions.

These are compatible metadata constraints, **not a successful container build,
binary import, driver or CUDA execution result**. The authorized startup must
record actual versions and prove CUDA Conv/MatMul/Gemm placement from the three
existing zero warmups before admitting images. No account's current driver is
assumed from general documentation.

Primary sources retained in the lock and reviewed on 2026-11-30:

- [NVIDIA image metadata](https://hub.docker.com/v2/repositories/nvidia/cuda/tags/13.0.2-cudnn-runtime-ubuntu24.04).
- [ORT CUDA execution provider requirements](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html).
- [NVIDIA CUDA 13.0.2 release notes](https://docs.nvidia.com/cuda/archive/13.0.2/cuda-toolkit-release-notes/).
- [Modal existing images and Python installation](https://modal.com/docs/guide/existing-images).
- [Modal CUDA environment](https://modal.com/docs/guide/cuda).
- [Ubuntu noble libcairo2](https://packages.ubuntu.com/noble/libcairo2).
- Each package's version-specific PyPI JSON and selected wheel URL appear in
  `dependencies.lock.json`. The OpenCV PEP658 METADATA hash
  `f8e9104b4dce58f708d4cc7af95ebd8a5d65a3e36209d42386eb61065ae50e1a`
  matches the existing runtime contract without spoofing or bypass.

## One-time model construction across replacement

Modal documents automatic replay after preemption and container crashes,
independent of configured application retries. Therefore `retries=0` alone
would not enforce one model initialization.

The approved controller creates **one anonymous ephemeral Dict**. The sole
explicit ready call first verifies source identities, then atomically inserts
one 64-byte claim using `put(skip_if_exists=True)`. The claim binds the run UUID,
plan hash, source-lock hash and model/upload-manifest hash. It must return
**exactly Boolean True** before the owned child can start.

An already consumed claim, lost acknowledgement, missing or expired store,
non-Boolean response, or identity mismatch fails the diagnostic before another
model worker. There is no claim reset, deletion or retry path. A later inspect
call also requires the original worker generation and cannot initialize a
replacement container. Container enter itself creates no model.

The claim context remains open through the owned app stop. The SDK stops the
ephemeral heartbeat when the context closes; immediate remote deletion is not
observed or claimed. No named Dict, permanent deployment or service is created.
The class uses explicit serialization and disables automatic source inclusion.

This design is supported by the
[preemption guide](https://modal.com/docs/guide/preemption),
[failure and retry guide](https://modal.com/docs/guide/retries),
[Dict API](https://modal.com/docs/sdk/py/latest/Dict), and
[Modal's atomic locking explanation](https://modal.com/blog/cache-dict-launch).
The installed SDK 1.6.3 `modal/dict.py` source hash is
`0fc9fc5bc7306ae4820271b7c3421b2e928eb5d1afdbfc7a31b717628daa2713`.
Its implementation passes the conditional insertion flag to the server and
returns the creation Boolean. **No real Modal preemption or distributed-store
experiment has run.**

## Bounded future workflow

| Boundary | Frozen value |
| --- | --- |
| Workload | 100 unique previously retained public JPEGs, once each; then Pangea once, all 38 frames |
| New/fifth80 samples | 0 |
| Models | Original FP32; at most 3 session construction attempts, 3 existing zero warmups |
| Hard ORT/YuNet ceilings | 5,247 ORT forwards including warmups; 138 YuNet calls |
| GPU and container | One active T4 container; minimum/buffer 0; scale-down 2s |
| CPU and RAM | Request and limit 2 CPU; request and limit 4,096MiB |
| Input concurrency | 6 admitted inputs; one active pipeline; at most 5 waiters |
| Per-image deadline | 18 s admission plus processing, 1 s cancellation grace; 27 s client RPC wait |
| Initialization | 90 s owned worker limit; 100 s platform input timeout; 20 s lightweight container startup |
| Controller | 180 s workload; 300 s app controller; bounded stop/verification; 5 s claim-context close; 360 s Oracle unit |
| Oracle client | CPUQuota 25%; MemoryMax 512 MiB; 2 GiB available-memory and 256 MiB free-disk floors |
| Evidence | 32 MiB archive, including 256 KiB report reserve |
| Profiling | Only existing zero warmups; 16 MiB total uncompressed retention; per-file OS cap 16 MiB, hence 48 MiB maximum transient profile files |

Explicit resource limits follow Modal's
[resource API](https://modal.com/docs/guide/resources); scalar requests alone
would not provide those limits. Time limits follow the
[timeout API](https://modal.com/docs/guide/timeouts). They are workload and
cleanup bounds, **not a guaranteed currency or invoice cap**.

Warmup profiling is stopped before images. It does not add graph outputs or
change precision. The original FP32 zero reference must remain finite and
nonzero with cosine at least 0.9999; maxAbs and RMS are recorded. Every request is
ledgered as complete, failed, unresolved or not started. The first timeout,
invalid evidence, CPU-action mismatch, protected-byte mismatch or budget
failure stops new submissions. Protected bytes must match already decoded
retained CPU output hashes; ALLOW retains the exact source body.

Cache is disabled. There is no claim about warm cache, full browser/HTTP,
WireGuard, physical iPad, SVG, the complete 10–200 gallery matrix, cold-start
SLA or release accuracy. Pipeline/model timings, server queue and RPC residual
are separate observations. No repeated workload or provider variant is allowed.

## Initial controls and preservation (commit 6d084fe)

Evidence lives under
`tools/filter-quality/evidence/modal-executable-preparation-20261130/`.

| Receipt | Result | Scope |
| --- | --- | --- |
| `controls-attempt01.json` | 14/14 pass in 2.070 s | Synthetic worker protocol, admission, cancellation, exact child cleanup, failures, identities and archive bounds |
| `guard-controls-attempt01.json` | 7/7 pass in 0.320 s | Fake atomic store, one winner, lost acknowledgement, replay, strict Boolean result, identity binding and source ordering |
| `final-static-check-receipt.json` | 9/9 pass | Final syntax/source lock, default approval refusal, unchanged tested code paths, configuration equality and exact dependency/resource gates |

The original 14 receipt SHA is
`c177243b5927560a55fa374d1f533f74e2af656ff3680eaf4ecec43146dfb6fc`.
The guard receipt SHA is
`2059463079157ba4fc086871fbf2ff9606870b45148ad8f19c3543513d4699ec`.
The final static receipt SHA is
`b98f0574da550d4850d3c7d9e35881b040411a5933ec462a70512a56f66f06d9`.

Original tested common/launch/worker source is preserved. Exact source-segment
comparisons prove OwnedWorker, SerialBroker, Archive and the synthetic worker
are unchanged in the final package. The guard-tested common, launch and guard
controls are byte-identical in the final package. No broad process test was
repeated merely because real-worker metadata checks were added.

Each control unit was limited to 25% CPU, 128 MiB and 20 s. Cleanup showed
MainPID 0, empty cgroup, LoadState not-found and inactive state. The 14 synthetic
controls reaped their owned children. All preparation used zero model sessions,
forwards, model/image asset reads during controls, account calls and binary
downloads. The package is 268,277 bytes; source, receipts and preserved tested
source remain below the parent's 1 MiB preparation allocation.

## Remaining launch decision

The package can be reviewed now. `launch.py --check` is source-only, and
`approval.example.json` deliberately fails before any Modal import or call.
The root must provide a separate permit bound to the exact final plan/source
hashes and evidence of:

1. Verified saved financial caps and applicable remaining credits.
2. The existing physical browsing prerequisite.
3. Review of this source and its controls.
4. Current production PID/start/restart identity, a reserved execution window
   and fresh memory/disk admission.

No positive result is substituted for those prerequisites. The current remote
quality failure remains visible in both plan and run report. Root owns account
authentication and the launch decision; this preparation performs neither.
