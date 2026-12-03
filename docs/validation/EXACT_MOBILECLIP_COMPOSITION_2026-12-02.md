# Conditional exact MobileCLIP source composition — 2 December 2026

## Outcome

**The conditional source-preparation repair is ready for review; no new CI run is claimed.** Ten focused dummy controls, one production-pin negative CLI check, and one actual local composition/full native identity check passed. There were zero model conversions, inference calls, Apple builds, archive/export/upload operations or CI dispatches in this validation.

This follows the source-only assessment in `COREML_SMALL_FILE_RECOVERY_ASSESSMENT_2026-12-02.md`. The earlier failed CI package inventory remains unavailable; this repair does not assume that its weight file matched. The next authorized CI observation must show the actual guard result.

## Exact inputs and guard

Six unchanged small members from the independently verified ZIP are tracked in `scripts/qualified_mobileclip_source/`: the original model descriptor, package Manifest.json, model sidecar manifest, prompt bank, conversion report and model license. They total **403,858 bytes**. The336,826-byte descriptor contains the model graph/specification as well as metadata; it is retained as the exact original binary, not relabeled or semantically regenerated.

The **71,397,632-byte weight file is not in Git**. A fresh converted input can supply it only when both its size and SHA-256 exactly match:

```text
MobileCLIP2S2ImageEncoder.mlpackage/Data/com.apple.CoreML/weights/weight.bin
71397632 bytes
aeddb3adbdfe179261639817572e49d1d1c19213f84a3bd913a7736e075388a9
```

Every small-file size/hash is still pinned by the existing qualified importer; the model descriptor/package manifest/prompt identities also agree with the unchanged product source manifest. Full per-file hashes and Git blob IDs are in `exact-mobileclip-composition-20261202/qualified-small-files.json`. The source manifest SHA remains `5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db`.

The source ZIP remains **71,802,694 bytes**, SHA `250b0879d18f23813641244ec37d69ef69d3f4c408f4098eca192ef3ad4fa0bb`, independently retained on Mac and Google. Its original qualification receipts/license and recovery paths remain in `QUALIFIED_MOBILECLIP_ASSET_IMPORT_2026-12-02.md`. That complete artifact is the recovery path if fresh weights fail the strict identity guard.

## Preparation behavior

`scripts/compose_qualified_mobileclip_source.py` reads the fresh converted tree without modifying it. It rejects symlinks, special files, unsafe/unexpected file or directory paths and input resource-budget violations. It inventories the actual source and checks the weight first. A missing, different-size or different-hash weight returns a failed JSON receipt and exit1 before a temporary model composition or final model output is created.

Only after this guard passes does it verify the exact six tracked members and compose a new invocation-owned output from those originals plus the matching weight. It verifies the complete seven-file result, rechecks source/template inventories, and publishes the staged directory only after all identities match. An existing output is reused only if it is already exact; an unrecognized output is never replaced. Output inside an input tree is rejected. Every success/failure emits its actual receipt.

The common preparation script retains the original conversion and numerical verification steps. After those complete, it calls the conditional composer into a new cache workspace. It then uses the existing exact importer to stage the composed inputs, preserving existing exact destinations. Finally, it calls the existing unchanged supplemental/native stager, whose strict raw-source gate checks MobileCLIP, NudeNet, YOLOX and both product/original prompt identities. No model hash, acceptance threshold, dependency pin, Bundle ID, entitlement, signing asset or product runtime behavior is changed.

The diagnostic collector preserves `native-source-composition.*` receipts from the model cache, including a guard failure before Vendor model staging. The separately added `native-source-identity.json` records final expected/observed per-file identities across all source models. Existing workflow triggers and permissions are unchanged.

The explicit whole-package importer remains available. If an exact local package/archive or subsequently published numeric asset ID is explicitly supplied, that existing opt-in path still uses the unchanged qualified ZIP and full strict gate.

## Validation and evidence

| Check | Actual outcome |
|---|---|
| Focused dummy composition controls | 10/10 passed in0.230s. Wrong/missing weights, modified templates, unsafe/extra paths, foreign outputs, exact reuse, source changes during copy and output/input overlap are covered. |
| Production-pin negative CLI check | Exit1, weight guard false, no temporary composition attempted and no output created. Its JSON receipt remains available. |
| Actual weight composition | The known qualified71,397,632-byte weight was copied into a new test fixture; all six other fixture members were explicitly synthetic changed bytes. Composition restored the seven exact original members and left inputs/templates unchanged. |
| Exact destination reuse | The existing owned Google validation product accepted the new composition with `reusedAllInputs=true`; all seven existing mtimes remained unchanged. |
| Full native source gate | The existing stager passed with the pinned NudeNet source and independently SHA-verified existing YOLOX witness. Subsequent read-only inventory showed all3 model packages and prompt identities passing. |
| Source binding | Composer/common/collector/test hashes remained identical before and after the actual check. The original known weight SHA/size/mtime also remained identical. |
| Syntax/whitespace | Both changed shell scripts passed `bash -n`; the scoped diff check passed. |

The synthetic small-file fixture is a control for exact reconstruction, not evidence about the prior CI output and not a newly converted runnable model. Only the qualified final output was checked as product input; no model was loaded or executed.

Controls, exact command lines, before/after inventories, original input identities, negative receipt and full-native result are retained under `exact-mobileclip-composition-20261202/`. Raw local validation is at `/mnt/development/projects/pureline-native-source-composition-20261202-convcab85`. The unchanged source data and final composed outputs remain on their owned paths.

## Pending integration/CI decision

The integration owner must review this source/receipt commit and publish its exact tree. A single new-head CI run can then observe the actual weight guard and, only if it passes, continue through the unchanged full source gate and compiler. A weight mismatch is a real failure and must remain visible; no metadata or numerical-equivalence exception is permitted.

Build702 remains the previously verified internal TestFlight candidate. This repair did not rebuild, re-sign or upload it. Physical acceptance still waits for the unavailable iPad, and the historical signed-workflow criterion remains separate. No final product release or successful replacement CI is asserted.
