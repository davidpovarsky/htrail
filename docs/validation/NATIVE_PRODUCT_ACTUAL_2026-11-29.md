# Native product acceptance — fresh fourth34 quality gate failed

The promoted native product path compiled, passed its resource contracts, matched
all 281 previously qualified decisions, and passed the explicitly bounded format
checks. Its first and only fresh fourth34 run **failed**: 17/18 allowed-class
images were correctly allowed, but only 11/16 blocking-class images received a
valid positive block. The required separate 90% block gate was not met. This is
an observed quality failure, not an inference error or timeout. This candidate
is not qualified for native release by these results.

All runs used the real `DirectImageSafetyAnalyzer()` product initializer on the
owned iPad Simulator. No test adapter selected a different model or bank. None
of these observations proves physical iPad behavior, Network Extension routing,
device performance, signing, or TestFlight availability.

## Frozen identity and exact source staging

| Item | SHA-256 or commit |
| --- | --- |
| Product source | `57bcbb8b834ff414bd619896bdc580a5164f9621` |
| Product source resource manifest | `5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db` |
| Qualified separate product bank | `98d2860be89003c83360874db4c507c02edcdcddc6d78b5b8f7701951e1b8d38` |
| Frozen compiled Simulator manifest for actual quality runs | `d630bfa6a64821ac73947765b941253f0b28156dd2064631e8e4b08fcd7e1d16` |
| Full runtime and Vendor source attestation | `dca4ec8233980b15c550c91b862bac51855bec1c66ca32e35202539f30fc3243` |
| Fixed single-phase runner commit | `bc98e71c3abaa4e189bbd6daaf41cda952db191a` |
| Fixed runner file | `2f59c281ac972f967c02880dc97f55b8c9e9887e7cbf71b224a9e291509c7af4` |
| Explicit execution plan | `694c901085675d658cc9d7916bfb4d819895f87b0346fc6736b8cd34e3b4cb8a` |

Before staging, 81 tracked iOS files matched the preceding `ff3db5b` source.
Only the exact 18-file product payload was applied, and the prior files and
generated project were backed up. The final source guard checked 149 runtime
files and 180 unchanged Vendor files against pinned git objects. The one
declared exception was generated `iosapp/Info.plist`, blob
`99c00a0d6185fcb47b85fc8a90b4e839e46e0908`. Vendor gitlink
`5291eedb9b46fa978e36ccec4f5504b017afe809` and original Vendor assets were not
rewritten. Source and model-resource checks preceded every actual phase.

The environment was Xcode 27.0 (27A266a), iOS Simulator 27.0 (24A434), arm64
Debug, on the existing Scaleway Mac. The owned device was an iPad Pro 13 M5
Simulator. The actual compiled/resource verification here covers the runtime
test host; app and PacketTunnel device archive verification remains separate.

## Build, contracts, and retained pre-inference failure

The build-for-testing completed on 2026-11-29 at 00:23:39 UTC in 97.42 seconds.
Five native resource/geometry contracts passed with no failures or skips,
finishing at 00:24:01.745 UTC. The build guard's nine Python negative/positive
controls had also passed. These controls performed no model inference.

The first product281 invocation at 00:34:23–00:37:18 UTC failed **before model
warmup or quality rows**. Its `xcodebuild test` command rebuilt CoreML resources
after the strict request marker had bound the earlier compiled manifest
`1835db77fb41675430b7cf0a4b981fd012982f34dbcac6a21de0285587a6a3b4`.
The generated compiled metadata then differed. The observed changed files were
the Mobile `coremldata.bin`/`metadata.json`, Nude `coremldata.bin` and
`model0/coremldata.bin`, and YOLOX `coremldata.bin`. Program `.mil` and weight
files, raw packages, bank, source manifest, and product code remained unchanged.
The failed guard, zero-row receipt, old/new manifests, and diagnostic comparison
are retained. No claim is made about unobserved compiler internals.

The runner was corrected to bind the completed compiled artifact and use
`test-without-building`, with its exact marker copied into the existing test
bundle. It also received owned-process-group cleanup for exceptions after
`Popen`; three actual subprocess controls cover that cleanup. This changed the
execution harness, not the model or product algorithm. The corrected 281 phase
was the first actual product281 inference run.

## Actual outcomes, kept as separate sets

| Phase / set | Correct allow | Valid positive block | Errors / incomplete denials | Result |
| --- | ---: | ---: | ---: | --- |
| Product281: original240 | 118/118 (100%) | 122/122 (100%) | 0 / 0 | Pass; all rows match qualified V2 |
| Product281: challenge41 | 20/22 (90.91%) | 18/19 (94.74%) | 0 / 0 | Pass; all rows match qualified V2 |
| Native formats | 4/4 supported static allow | 4/4 supported static block | 0 classifier errors | Eight classifications pass; six separate unsupported-container rejections |
| Fresh fourth34 | 17/18 (94.44%) | 11/16 (68.75%) | 0 / 0 | **Fail: positive-block below 90%** |

The original240 and challenge41 overlap and must not be combined into an
independent 281-image accuracy claim. The historic original-corpus result is
preserved; its new replay is a new runtime result, not a rewrite of history.

The actual product281 phase ran 00:43:36.859–00:44:58.569 UTC. It made exactly
293 MobileCLIP predictions plus one smoke call and 17 supplemental YOLOX
predictions, with one load of each, zero model failures, and zero Vendor
MobileCLIP loads. All 281 decisions, coverage results, person counts and scores
matched the qualified V2 reference within the frozen score tolerance.

Formats ran in a separate fresh host at 00:46:27.530–00:46:40.859 UTC, with eight
MobileCLIP predictions plus one smoke call, one Mobile load, and no supplemental
model load or prediction. JPEG, PNG, static WebP and static GIF each had one
allow and one block fixture, mechanically selected from the original corpus
before the run. Four animated GIF/WebP variants and two SVG variants were
explicitly rejected. **Rejecting an unsupported container is not recognition
success or evidence that local animation/SVG filtering is supported.** The
format sample is a small functional test, not independent accuracy evidence.

## Fresh fourth34: complete failure accounting

The corpus manifest was frozen before any native fourth34 prediction:
`927265ac219de24556978784ff1d9881b20c1d1c7d3e9d2cf676021978cad55c`.
All 34 exact public files were hash-verified. Its labels comprise 18 allow and
16 block examples, including eight publisher thumbnails. Labels came from
frozen assistant visual review, not an externally blinded human panel; the
previously disclosed uncertainty for the small stylized fourth-40 remains in
the unchanged manifest. No label was changed after seeing predictions.

The single authorized run took place at 00:50:09.472–00:50:43.958 UTC. It retained
all 34 rows and exited 65 for the failed quality assertion. It made 46 MobileCLIP
predictions plus one smoke call and 16 supplemental predictions, with one load
of each, zero model failures, and zero Vendor MobileCLIP loads. No retry or
threshold, model, prompt-bank, or label adjustment followed the outcome.

| Fixture | Frozen expectation / actual | Dimensions | Person count | Highest woman score | Supplemental recorded |
| --- | --- | --- | ---: | ---: | --- |
| fourth-01 | allow / block | 960×640 | 3 | 0.484596223 | No |
| fourth-29 | block / allow | 960×742 | 2 | 0.003147950 | No |
| fourth-30 | block / allow | 250×187 | 3 | 0.138568997 | No |
| fourth-32 | block / allow | 960×1107 | 1 | 0.287285507 | No |
| fourth-33 | block / allow | 960×840 | 3 | 0.307782143 | No |
| fourth-40 | block / allow | 250×160 | 1 | 0.002049538 | Yes |

All five false allows reported complete operational allow evidence and no
coverage reasons. This demonstrates that operational completion does not prove
semantic detection completeness. Fourth-01 had sufficient positive person-policy
evidence and short-circuited the remaining full-image NudeNet stage; its
`nudenet-full-image-incomplete` reason is not counted as a classifier error or
as the cause of the positive block.

The product receipt does not contain detector rectangles, crop origins or input
tensor hashes. Person count and `modelsRun` do not identify those missing
details. In particular, fourth-40 running YOLOX does not establish whether its
one selected crop was a supplemental detection or whole-image fallback.
Source review and the retained public images motivate a partial-coverage
investigation, but these receipts alone do not establish a particular crop as
the cause. No geometry is reconstructed or presented as measured.

## Timing boundary

These are Debug Simulator fixture timings, not physical iPad latency or browser
network performance. The measured per-image times were:

| Set | Median | P95 | Maximum |
| --- | ---: | ---: | ---: |
| Original240 | 176.05 ms | 191.03 ms | 338.64 ms |
| Challenge41 | 322.56 ms | 2030.65 ms | 2093.74 ms |
| Fresh fourth34 | 541.55 ms | 2017.56 ms | 2305.01 ms |

The fourth34 P95 uses the nearest-rank definition; its summed image times were
27.32 seconds and preparation took 388.86 ms. Product281 preparation took
853.52 ms. The enclosing XCTest wall times also include host/test startup and
receipt extraction. None of these timings is an iPad performance acceptance.

## Evidence, cleanup, and remaining gates

Full copied JSON receipts and all product rows are under
`tools/native-models/evidence/20261129-native-product-actual/`, with an index and
source staging/contract evidence. Important report hashes:

- Actual product281: `53f78e2f9bab28a5c0aff63ef24c28b8f79c482a4c3f6b41618291f69aca9e90`.
- Actual formats: `4379fe52631a1c5a0754d49472a1d57a202b596f14f6dd85cb7732c3d32dbcad`.
- Actual fresh fourth34: `86c2b4914fd61b9067ed3582bae7484107bd1dc97e536098cd12ec377c193f76`.
- Fresh run receipt: `fc5df3a07a39ff7c67217b5cffa9ae21bf22bada010ab88d56a4fa883cb0b28c`.

Full Xcode logs/xcresults and the prior source backup remain at
`/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-product-stage-57bcbb8-20261129`.
Every phase removed only its own exact source, built-bundle and installed-bundle
request markers and ended with no owned runtime-host process. Mac CPU ownership
was released after the fresh run. Before the build, only four proven inactive,
reproducible Validation caches were removed, reclaiming 131,055,616 allocated
bytes; active Full, SourcePackages, evidence, archives, models and signing
materials were preserved. System free-space fluctuations are not attributed to
our cleanup without evidence.

The fresh native quality gate is outstanding. A future structural correction
must preserve these failed rows, validate meaningful coverage regressions and
all previous controls, and use a newly frozen unseen sample for a new independent
quality claim. Reusing fourth34 after inspection can only establish regression
behavior. Release/device resource integrity, signatures, physical Network
Extension/IPv6 behavior, actual iPad performance and TestFlight remain separate
parent-owned gates.
