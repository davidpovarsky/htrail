# Unexecuted FP32 Modal diagnostic harness

This package prepares the exact current direct image pipeline for a bounded
performance diagnostic. It does not qualify the remote quality gate:
remote80 remains36/40 ALLOW and35/40 BLOCK; native80 is separate.
The user has authorized the overall work. Launch prerequisites remain unverified,
so this diagnostic has not been admitted for execution.

## What can run now without models or account access

```sh
/usr/bin/python3 -B launch.py --check
/usr/bin/python3 -B controls.py
```

These commands import no Modal, NumPy, OpenCV, Pillow or ONNX Runtime.
Controls send synthetic byte strings through the unchanged private worker
protocol and test bounded admission, cooperative cancellation, owned hard
termination/reaping, invalid identities and failure accounting. They create
no app/container and read no public image or model asset.

## Future execution boundary

`approval.example.json` is deliberately unapproved. Root must supply current
verified saved-cap/credit and physical-browsing receipts, the current production
unit/PID/start/restart identity, and exact executable-plan/file-lock hashes.
Only then may `launch.py --execute-with-approval ... --output ...` run.
Importing the module or using --check cannot import Modal.

The Oracle launcher must run as chatgpt-agent under CPUQuota25%, MemoryMax512M
and RuntimeMaxSec360. The code checks the actual cgroup limits,2GiB available
memory,256MiB disk floor, all source/model/input byte identities and current
production identity before constructing any Modal object. Use the existing
`/srv/pureline-poc/modal-client/.venv/bin/python` (Modal1.6.3); it needs no new
client package install.

The image uses the frozen linux/amd64 NVIDIA CUDA13.0.2/cuDNN base digest and
16 direct wheel URLs with hashes; pip cannot resolve substitutes/dependencies.
OpenCV is installed into the original vendor path using its authentic wheel;
its published METADATA matches the unchanged runtime contract exactly.
Cairo is pinned to the official Ubuntu noble package version. Modal adds its
documented reproducible CPython3.12 standalone series. The actual Python patch,
driver, cuDNN, library versions and constructed image are unobserved until an
authorized build/start and must remain explicit in the receipt. This is a
compatible metadata/ABI lock, not a claim that a container has been built.

The legacy T4 worker is not imported or reused. All29 runtime files and the
pinned classifier/model source are copied byte-identically. Within the product TOML, the only
configuration change is provider priority CUDA then CPU. Image graphs, prompt
bank, policy, thresholds and preprocessing remain unchanged. The existing
three warmups are observed; no warmup or image forward is added.

ORT automatic execution-provider recovery is disabled in the constructor with
enable_fallback=False, then the public disable_fallback() method and effective
1.27 flag are checked before any warmup. An EP failure propagates without hidden
session recreation or forward retry. CUDA then CPU per-node provider priority
is preserved; this is an accounting boundary, not a model or policy change.

## Exact bounded workflow

One ephemeral T4 class, CPU request/limit2 and memory request/limit4096MiB,
minimum/buffer0, maximum containers1, scaledown2seconds, configured retries0.
Modal can still replay inputs after preemption or a container crash; retries0
does not by itself enforce the model-construction ceiling.

Container enter does **not** load models. One anonymous ephemeral Dict is created
only inside the approved controller. The sole explicit ready call must atomically
insert one64-byte claim with skip_if_exists=True before starting the owned worker.
The claim binds the run UUID, executable plan, source lock and model/upload
manifest. A consumed claim, ambiguous store result, missing/expired store or
identity mismatch fails before model construction; no claim reset exists.
All inspect calls require the returned worker generation and cannot initialize
a replacement container. A replacement/replay after the claim cannot start a
second model worker. There is no second ready call or automatic reactivation.

The claim context remains open through owned app stop. Closing it stops the SDK
heartbeat; immediate remote deletion is not claimed. The Dict has no persistent
name. Its one claim is control metadata, not image content. The class is explicitly
serialized with automatic source inclusion disabled; only manifest-listed files
are copied. These are source/synthetic controls, not real preemption qualification.

The single ready input has a100-second platform limit and a90-second owned
worker deadline. The lightweight container startup limit is20seconds.
Each image still has the unchanged18-second server admission+inspection limit,
one-second cancellation grace, exact-owned-PID/start hard cleanup, and27-second
client RPC wait. The larger platform input ceiling exists for ready, not as a
larger image-product deadline. The image phase is at most180seconds; the app
controller is300seconds, followed by bounded stop/state-verification cleanup
and at most5seconds for the ephemeral claim context to close.
The outer Oracle unit is360seconds. These are workload bounds, not invoice caps.

One serial pipeline, at most six client inputs and five server waiters;
100 fixed unique public portrait/biographical inputs, then Pangea once with all38
frames. No fifth80, repeated image warmup, cache simulation, provider variant,
region retry, production change or permanent service.

Profiling is enabled externally only for the three existing zero warmups, then
stopped before image requests. No graph output is added. This observes actual
CUDA weighted-operation placement rather than trusting provider availability.
Its raw JSON is retained compressed, capped at16MiB uncompressed overall.
A16MiB per-file OS limit bounds the three temporary profile files to48MiB
before their aggregate retention check; excess aggregate output aborts.
The original FP32 zero reference is compared at cosine>=.9999 with finite/nonzero
norm and maxAbs/RMS reported. The total upper bound remains5247 ONNX forwards.

Every request is ledgered as complete/failed/unresolved/not-started; the first
timeout, evidence failure, CPU-action difference, protected-byte difference or
budget failure stops new submissions. Protected outputs must equal the already
decoded retained CPU protected bytes; ALLOW preserves the source bytes.
The unused native/remote threshold differences do not alter this benchmark.

Final acceptance requires no recorded run, stop, claim-context or production-check
error and explicit owned_app_stop_returned=True, as well as all existing row,
cleanup and production gates. Completed image rows cannot mask a later timeout.

The immutable 32MiB evidence budget includes original returned response bodies,
profiles, rows and cleanup. App stop and scoped app/container CLI reads verify
only the owned app. No billing/settings write exists in this harness.

## Remaining evidence and limits

Saved financial caps/credits and physical browsing are still required.
No image build, package install, GPU probe, model session or account call has
run during source preparation. The first authorized container must verify the
actual T4/driver/packages and model hashes, construct exactly three sessions,
pass the existing zero-screen gate and prove actual CUDA operations before
the100-image phase. An import/ABI/driver/provider failure is retained and aborts
without retry.

This diagnostic has no independent accuracy denominator and no full browser,
WireGuard, physical-iPad, SVG, warm-cache, cold-start SLA or release claim.
Historical negative FP16 evidence, all remote80 failures and prior bank
rejections remain unchanged.
