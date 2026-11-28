# Bounded native failure provenance diagnostic

This diagnostic is test-only. It does not change model configuration, product
telemetry, filtering policy, Vendor code, or the existing frozen 41-image
acceptance harness. It explains the eight remaining public-fixture failures
after source `5fa67b0944cb06df85b564d307abdc1f4f20a646`; it is not a new
accuracy sample or a replacement for the failed 90% class gates.

## Explicit selection and immutable inputs

The diagnostic includes failures challenge-14, challenge-15, challenge-30,
challenge-34, challenge-35, challenge-36, challenge-39 and postfix-08. Four
controls cover matching mechanisms: challenge-06 (detected people),
challenge-13 (nature), challenge-16 (object) and randomuser-men-03 (edge crop).
Selection is confined to this test; no product code recognizes fixture IDs,
paths or hashes.

Before loading any model, the test verifies the exact 41-row public manifest
SHA256 `8cd668879ea132a1a83a6500d5ef46df02971d6433e260bc8feff1a636c607d0`,
all 12 selected asset hashes, bounded relative paths, and the unchanged built-in
configuration SHA256
`846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f`.
It records hashes for every regular file in the compiled MobileCLIP and NudeNet
model resources, plus the prompt-embedding resource. The parent build receipt
attests the staged source commit; the test repeats that declared commit in its
report.

## Observed data and limits

The wrapper delegates to the actual live inference driver. It records detected
person/face boxes, original crop identity and geometry, prepared crop dimensions
and source, all four returned MobileCLIP scores, and recovered raw NudeNet
class scores and boxes. It preserves the actual early-positive return: a model
stage skipped by the product has no invented score in this report.

For NudeNet, a PNG attachment contains the actual immutable CGImage passed to
the stage. For MobileCLIP, an RGB256 attachment reproduces the pinned Vendor
Core Image center/resize operation on the actual prepared CGImage. This is a
diagnostic reproduction of the transform, not interception of the private
model pixel buffer and not a replacement of the model call. Its hash and the
input geometry support a later controlled preprocessing comparison; byte parity
with a different platform must still be demonstrated.

The scope is 12 preverified public images. Limits are 300 classifier calls,
128 metadata events per image, 8 MiB of RGB attachments, 4 MiB of PNG
attachments, 256 regular files per model resource and 2 GiB of total streamed
model bytes. Image attachments are deduplicated within a fixture; omitted
attachments are counted and every computed input hash remains in the metadata.
Model files are hashed in 64 KiB chunks. The test has a 120-second execution
allowance. The parent runner also owns the external job timeout. Any capture
error or reached model-call limit explicitly fails the diagnostic.

No private browsing content can enter this test: the manifest and all source
asset hashes are fixed before inference. The diagnostic attachments contain
public fixtures only and are not emitted by the app or its extension.

## Parent-owned opt-in run

The test is automatically discovered under the existing RuntimeTests source
directory. It skips unless the explicitly staged test resource folder
`iosapp/RuntimeFixtures/NativeCoverage20261128` contains this marker:

```json
{"schema":1,"enabled":true,"sourceCommit":"<actual 40-character lowercase integrated commit>"}
```

The marker filename is `trace-request.json`. The parent should add it only
after the shared Mac browser/testing window is released, regenerate the Xcode
project, and select this one method:

```text
-only-testing:HTTrailRuntimeTests/NativeFailureProvenanceTests/testFrozenPublicFailureProvenance
```

Use the existing arm64 simulator, model resources, signing-disabled test
configuration and parent-owned DerivedData. Keep the source staging/hash
receipt, test log and xcresult. The log emits `PURELINE_NATIVE_TRACE_ROW` and
`PURELINE_NATIVE_TRACE_SUMMARY`; xcresult keeps the JSON and bounded pixel
attachments. Remove the opt-in marker after extracting the evidence so later
regular suites do not repeat this diagnostic. This instruction does not remove
or skip the original 41-image quality test.

The source has not yet been compiled or executed when this diagnostic is
introduced. Compilation and runtime outcomes must be added from the actual Mac
receipt; source inspection is not a passing test.

## Separate original-240 native replay plan

After provenance analysis and an explicit parent CPU/simulator window, reuse
the exact original 240 asset bytes and frozen labels as a separate regression
set. Verify all asset checksums before any inference; copy only those public
fixtures into a separate optional test resource folder. Do not redownload,
resize, transcode, relabel, drop unsupported files or select favorable rows.

Use a separate opt-in harness and receipt, the same built-in configuration,
unchanged models, source attestation and device/runtime, with serial requests
and one image retained at a time. A bounded 15-minute external job and a
600-second test allowance are proposed; any timeout, decode error, incomplete
denial or unsupported-format result stays visible per row. Record model warmup
separately, both class success rates, actual policy-positive blocks separately
from incomplete denials, and per-image durations. Independently retain the 90%
allow and 90% block floors. The exact manifest/hash/root mapping must be frozen
before implementing or running this harness.

The existing canonical selection is 122 block and 118 allow images, derived
from the original holdout split and its already-frozen composition audit. Use
the exact IDs in `official-holdout-frozen-v1/results.jsonl` (SHA256
`b2fba60eed5e76f7d04f61872b93fa819199f636dafd6a0e67db33f3605c7369`) as
the membership receipt, cross-checked against the original manifest SHA256
`592dd80686141d54da26dd84eb66d2e60a5dbadc3f3da75733283026a443182b`.
The original source assets are under
`/mnt/development/projects/pureline-quality-20261127/experiments/pureline-quality-20261127/.data`,
with manifest-relative paths. These 240 are static raster inputs; the separate
animation/SVG matrix must not be silently merged into, or substituted for, them.
The exact mapping is still to be verified from the archived files after host
access resumes; this plan does not claim that verification is complete.

A read-only check of pushed commit
`5e1c5d440ba66315ae1597dff531e99b9817eafd` by the corpus owner confirmed the
original six composition exclusions, 230 JPEG and 10 PNG MIME declarations,
and composition of 137 Random User portraits plus 103 Wikipedia biographical
photos. Packaging must verify the actual file hashes and decoded frame counts;
a MIME declaration by itself does not prove that a PNG has one frame.

This replay is additional native evidence. It neither inherits the prior server
98.33% result nor cancels the failed 41-image challenge gate. No run is claimed
or scheduled by this plan; the parent owns resource coordination and execution.

## Executed native diagnostic

The opt-in source748a92a diagnostic passed on the owned iPad simulator from21:10:31.055 to21:10:53.804 UTC. The test itself took4.224 seconds, made38 classifier calls, and recorded zero diagnostic errors. All14 RGB inputs were retained;6 PNG attachments were omitted under the fixed4MiB attachment cap while their hashes remained. The opt-in marker was removed after the run. This is a diagnostic pass, not an accuracy pass.

The coffee false positive is whole-scene uncertainty(.958305) without detected humans, faces or NudeNet evidence. Nighthawks has no detected human/face/NudeNet and scene notPerson=.938498; Jatte scene woman=.415947 is below the existing.58 criterion. Three further missed blocks have actual-person/face woman scores.302454,.263048 and.202169. The male group is a real-person classifier false positive(woman=.875758); the bird has a calibrated NudeNet positive above the unchanged.30 threshold. The trace did not reveal an ignored full-image NudeNet face that would justify another geometry supplement. Thresholds remain unchanged.

Before staging this test, all70 existing tracked iOS blobs were checked against Git. Two differing build-workspace files were preserved under source-pretrace-drift-20261128 and restored to canonical source: generated Info.plist and an alternate validation scheme with old test-target omissions. XcodeGen then reproduced the previous generated Info.plist Git blob99c00a0d6185fcb47b85fc8a90b4e839e46e0908 exactly. The selected full runtime scheme does not use that alternate validation scheme.
