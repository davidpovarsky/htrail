# Whole-image context preservation V4 — frozen protocol (2026-11-28)

## Scope and causal defect

V3 correctly activates the existing wholeImageFallback source when neither primary persons nor recovered faces exist. Its default MobileCLIP center-square preprocessing can discard edge content despite that source representing the entire raster. A known face cannot guide the square in this path precisely because detection returned no person or face. The native source audit identified the same coverage mismatch.

V4 changes only this source's input geometry: a nonsquare wholeImageFallback raster is aspect-fit into a centered black RGB256 square with Pillow BICUBIC sampling before the unchanged MobileCLIP transform. Square fallback rasters preserve the original preprocessing. Actual detected persons, including faceless edge crops, retain V3's exact existing geometry: move the center square minimally to retain all known fully contained face pixels, padding only if no such square fits. Source provenance comes from bounded per-frame detector metadata; a fallback-like person ID does not activate the branch.

## Bounds, evidence, and policy

There is still at most one fallback crop, one MobileCLIP call for it, and the existing total12-crop bound. V4 needs no early crop NudeNet call for this source; existing full-image/crop NudeNet work and all decision rules remain. No model weights, prompts, policy thresholds, source labels, candidate settings, or model provenance changed. Existing whole-image woman .58, margin .10, very-high .70, uncertainty .90, and NudeNet rules remain exact. Missing/failed configured evidence cannot produce ALLOW. Valid positive policy proof may still protect a partially inspected image, with explicit partial coverage.

The additive wholeImageAspectPaddedCrops counter reports full-context padding separately from face-driven padding/translation. Per-frame source coordinates/IDs are bounded by the crop budget and cleared in finally. The V4 revision changes cache namespacing to avoid reuse of V3 decisions.

## Validation predeclared before real V4 inference

39 synthetic controls passed, including all34 V3 controls, four-corner retention in tall/wide fallback rasters, unchanged square fallback, unchanged faceless actual person despite fallback-like ID, source-scope cleanup, and counter propagation through a complete proof. These are structural controls, zero independent accuracy samples. No real V4 inference has run at code freeze.

Replay the immutable original240 and all three earlier expanded sets (38,38,36), retaining all previous errors and denominators. Original holdout floors remain TP>=121 and TN>=115. Re-evaluate116 format cases separately from independent accuracy. The fourth public source set was declared/acquired while V3 regression ran, without model outputs; labels and source hashes must be frozen before its first inference. Parent holds first inference until source-contract review. Its gate is >=90% in each class, with no relabeling/removal after prediction. Preserve all false positives/negatives regardless of aggregate outcome.

## Limitations and performance

Aspect preservation cannot recover detail lost at source thumbnail resolution, detect every actual person, or prove universal internet coverage. It also changes the contextual input distribution and can cause new false positives or negatives; report rather than waive them. V3's added no-person fallback costs about .67s mean in a30-case known-source diagnostic; that was not an independent accuracy test. V4 adds no extra model call beyond V3 but needs new measured latency and memory evidence. The two-core Oracle cold-gallery capacity remains a separate acceptance gate.

V3 regression continues in the untouched ad694cd worktree. This candidate is prepared in a separate worktree so later V3 subprocesses cannot import changed runtime files. Production, Vendor, and the user's connection keys are untouched.
