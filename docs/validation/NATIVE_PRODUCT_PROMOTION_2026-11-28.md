# Native product promotion candidate — frozen source preparation

**Actual follow-up, 2026-11-29:** compilation/resource contracts, product281
parity and bounded format controls passed; the fresh fourth34 positive-block
gate failed (11/16 versus the required 90%). This source-preparation record is
retained. See `NATIVE_PRODUCT_ACTUAL_2026-11-29.md` and the complete raw receipts;
the candidate is not qualified for native release by those results.

This change promotes the exact qualified V2 prompt-bank and supplemental-person
adapter into the real `DirectImageSafetyAnalyzer()` construction path. It is a
candidate until the separate product gates below have actual receipts. The source
controls in this commit made **zero model inference calls**.

## Prior evidence and boundary

The retained V2 experiment at source `ff3db5b` used the original native body and
face paths first. Its exact 281-row JSON is archived at
`tools/native-models/evidence/20261128-yolox-native-v2/actual-ff3db5b/native-yolox-candidate-v2-ff3db5b/candidate-results.json`,
SHA-256 `4591b120f63bfd3e102f4c551d424f607381de379d24f3ae6fe7a1aaae17ae11`.
It recorded 293 MobileCLIP predictions and 17 supplemental YOLOX predictions.
The original 240 retained all 118 allow and 122 positive-block successes; the
challenge41 retained 20/22 allow and 18/19 positive-block successes. Those are
experiment results, not a claim that this newly promoted construction has been
run, or that an iPad/device or the entire Internet has been qualified.

## Exact product behavior

- `PurelineMobileCLIPService` owns one actor-serialized CPU-only image encoder and
  the separately named, byte-identical qualified bank. Its centering, CIContext
  rendering, vector normalization, cosine/softmax scoring, class order and logit
  scale are the V2 operations. No crop or policy threshold changes are included.
- The original Vendor source, model packages, prompt JSON and literal prompt
  identity remain unchanged for the independently embedded original UI.
- `PurelineSupplementalPersonService` lazily owns one CPU-only YOLOX model. Its
  lock includes preprocessing, bounding transient raster/tensor memory. The
  existing analyzer calls it only after successful empty native body **and face**
  passes. Native detections, face fallbacks and failures retain precedence.
- The promoted YOLOX math equals the qualified test helper after its type rename.
  Top-left letterbox114, RGB-to-BGR, exact qualified Pillow-style resize, decoded
  tensor interpretation, clipping, confidence0.30, NMS0.50 and stable ordering
  are preserved. `.humanRectangle` remains the decision-policy category;
  `modelsRun` and the resource identity explicitly identify backend `YOLOX-Nano`.
- NudeNet's qualified `.all` compute policy, Vision preprocessing and decoder
  remain unchanged. The resource identity reports Mobile and supplemental
  `cpuOnly`, and NudeNet `all`, separately.
- Model/load failure is thrown into the existing incomplete-evidence denial
  path. It is never converted to an empty successful detection. Readiness remains
  attached to the real preparation closures. The production services retain
  counters only, with no crop/input hash/image or private browser content.

## Resource integrity and build/signing seam

Source manifest SHA-256:
`5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db`.
Product bank SHA-256:
`98d2860be89003c83360874db4c507c02edcdcddc6d78b5b8f7701951e1b8d38`.

`scripts/pureline_native_assets.py` pins the full raw three-file package inventories
for the existing Mobile/Nude packages and the qualified supplemental package.
It separately verifies the original Vendor bank/manifest identities. `stage`
copies only the exact supplemental source package into the ignored build-local
`iosapp/GeneratedNativeModels` folder, refusing an existing nonmatching target.
It performs no inference, download, dependency install or signing operation.

All three `Bundle.main` consumers — app, PacketTunnel, runtime test host — embed
the product bank, source manifest and raw supplemental package. Xcode compiles
the package for that target/platform. Their explicit post-resource build phase
validates the source packages and copied resources, then writes
`PurelineNativeCompiledAssets.json` for that build before signing. Runtime verifies
the source identity and bank, exact compiled model file sets, bounded sizes and
SHA-256 values once per process. It rejects missing/extra/mutated resources and
symlinks. App code signing authenticates the generated compiled manifest; this
is not claimed to resist an attacker capable of replacing and re-signing the
entire executable. Simulator compiled hashes are never assumed to be device
compiled hashes.

On the existing Mac, before `xcodegen`/the product build:

```sh
/usr/bin/python3 scripts/pureline_native_assets.py stage \
  --yolox-package /Users/m1/builds/pureline-yolox-coreml-20261128/conversion-v2/PurelineYOLOXNanoDecoded416.mlpackage
```

After archive/export, independently verify the actual `.app` and its
`PlugIns/PacketTunnel.appex` resources, then retain the ordinary code-signature and
entitlement checks:

```sh
/usr/bin/python3 scripts/pureline_native_assets.py verify-bundle --bundle /absolute/path/Pureline.app
/usr/bin/python3 scripts/pureline_native_assets.py verify-bundle --bundle /absolute/path/Pureline.app/PlugIns/PacketTunnel.appex
```

The actual wrapper names are taken from the archive. The resource script makes
no Bundle ID, App Group, entitlement or signing-identity changes.

## Product acceptance selectors — each in a fresh host process

The test-only folder `iosapp/RuntimeFixtures/NativeProductAcceptance20261128`
contains a bounded explicit `request.json`; absence skips model execution.
Every phase requires schema1, enabledtrue, an exact40hex `sourceCommit`, the
source manifest hash above, and `compiledManifestSHA256` from that built host's
`PurelineNativeCompiledAssets.json`. Phase names are strict. Do not select all
three phases together or reuse an already loaded host process.

1. `PurelineNativeProductReplayTests/testLiveProductParityOnFrozen41AndOriginal240`
   uses phase `product-parity-281`. Stage the unchanged reference JSON above as
   `qualified-v2-reference.json`, and preserve existing `NativeCoverage20261128`
   and `NativeOriginal24020261128` fixture folders. Every source byte and corpus
   identity is verified before loading models. All281 output decisions, coverage,
   person counts and confidence/maximum-woman scores are compared to qualified
   V2 (absolute score tolerance0.00001), plus the exact293/17 prediction counts.
   Each set also keeps its own ≥90% allow and valid-positive-block gates.
2. `PurelineNativeProductReplayTests/testLiveProductFreshFourth34AfterFrozenParity`
   uses phase `product-fresh-fourth34`. Stage the successful prior full product
   report as `product-parity-pass.json` and put its hash in
   `productParityReportSHA256`. Source commit and compiled manifest must equal the
   prior product report. Stage frozen corpus manifest
   `tools/filter-quality/corpus/independent-challenge-fourth-20261128.json`
   (SHA-256 `927265ac219de24556978784ff1d9881b20c1d1c7d3e9d2cf676021978cad55c`)
   plus its exact public image bytes into `NativeFourth3420261128`. Its34rows,
   18allow/16block labels and separate ≥90% gates remain intact. Labels were
   frozen by assistant visual review, not external blinded human review. No
   fourth34 inference was performed while implementing this promotion.
3. `PurelineNativeProductReplayTests/testLiveProductNativeFormatsWithExplicitUnsupportedBoundaries`
   uses phase `product-formats` and exact `formatManifestSHA256`. Stage8–32 frozen
   public format fixtures in `NativeFormats20261128`, including JPEG, PNG, WebP,
   GIF and SVG. Manifest schema1 has `frozenBeforeProductInference:true` and rows
   `{id,path,sha256,bytes,mime,expected,sourceFixtureSHA256}`. Paths are
   `images/<filename>`; expected is `allow`, `block`, or `reject`. Freeze labels
   and source hashes before inference. Animated containers and unsupported SVG
   rejection are reported as container/coverage boundaries, never recognition
   success. Actual classifier errors are failures, even for an expected reject.

All three selectors use `DirectImageSafetyAnalyzer()` directly, not the
experimental driver. The unchanged Vendor singleton must remain unloaded.
Rows and aggregate receipts become retained XCTest JSON attachments and bounded
public-fixture logs; source tests alone cannot mark the above gates passed.

Historical bank-only parity/candidate and original scene diagnostics explicitly
retain their old model selection so a later rerun cannot silently become the new
product comparison. Their original committed evidence is untouched.

## Source verification performed

`tools/native-models/evidence/20261128-native-product-source/source-controls.json`
records nine successful no-model build-guard controls: exact valid inventory,
bank/source/compiled mutation, missing/extra assets, symlink, duplicate/wrong
model membership, stale source identity, duplicate/traversal entries. A literal
source check confirms promoted YOLOX math has no operation changes after rename.
Five added native contract controls exercise real bundle identity and bank
normalization, mutation/missing/extra/symlink/traversal rejection, original-bank
rejection, and promoted geometry parity without running model predictions.

**Status update:** full Simulator runtime-host compilation/native contracts,
actual product281 replay and format replay completed; the single fresh fourth34
run completed with a failed quality gate. The actual report preserves every
outcome. Native quality remediation and Release/device resource/signature
validation, physical iPad performance and Network Extension acceptance remain
open. Parent integration owns final promotion/distribution.
