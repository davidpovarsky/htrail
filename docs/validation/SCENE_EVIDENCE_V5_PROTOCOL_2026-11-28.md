# Scoped scene evidence V5 — source freeze and acceptance protocol

## Explicit behavior change

The pinned PolicyEngine literally applies uncertainty>=.90 to every item in people, including wholeImageFallback. Native already emitted that source; remote V2 did not. V3 activated it and produced new generic-object/SVG/blank-frame uncertainty false positives. The existing integration document groups person/face/whole-image crops together. V5 is therefore explicitly an evidence-type scope correction relative to V3 and the old literal whole-source behavior. It is not described as identical policy behavior.

No model weights, prompts, configured thresholds, source labels, candidate.toml or original policy parameter values change. No image ID, hash, site, format or known expected label participates in the decision. Actual detected-person/face uncertainty remains .90, their woman rules remain, and all configured NudeNet thresholds delegate unchanged to the pinned policy.

## Typed decision evidence

A zero-person scene probe has no independently detected person. Processing stays bounded to one whole-raster crop and one MobileCLIP call after the configured full-image and detector stages. The legacy crop interface internally carries a virtual wholeImageFallback unit with zero detection confidence. It is a processing unit, not a confirmed human.

The owned SceneEvidencePolicy adapter moves that unit into separate sceneEvidence before ordinary policy evaluation and before the top-level response is cached/published. The people array, personCount, hasPersonDetections and per-person classification count describe actual detected people. Separate scene counts preserve the additional work. Raw scores remain verbatim: uncertainty is not zeroed, reweighted, relabeled or hidden. Raw NudeNet labels/confidences/boxes remain; virtual crop associations are labeled sceneId instead of actual person IDs. Legacy per-module crop traces still identify the original virtual processing unit by its explicit wholeImageFallback source.

Scene block proof uses only the existing positive-woman condition: woman>=.58 with the existing .10 margin over man, or the existing .70 no-margin rule. Scene ambiguity alone does not prove an independently detected ambiguous person. The actual person/face and NudeNet evidence continues through the original engine. Relative to remote V2's zero-person ALLOW path, this adds positive woman coverage while keeping every actual-person and NudeNet rule.

Ambiguous scenes without independent person detection or another configured positive may still be allowed. This is a measurable detection limitation, not universal coverage. Applying this scope correction to native local filtering would be a separate reviewed behavior change; this commit changes only the server lane.

## Proof and failure handling

The virtual source must be unique, full-frame, zero-confidence and unaccompanied by actual detected people. Scene/classifier/crop identities must correspond. Every named model score must be finite in[0,1], with finite embedding evidence. Before normalization, mismatched original person/classification counts or presence flags are recorded as provenance failure. Migration cannot erase an already inconsistent ledger.

A complete ALLOW requires successful configured stages plus valid scene evidence when no actual person was detected. Missing, malformed, failed, mismatched or duplicate scene evidence cannot ALLOW. Cache replay uses the same guard. A valid positive scene classification can protect the whole image even if another required stage failed: inputCoverage.complete remains false, blockEvidenceSufficient explicitly true, and the chosen action requires a non-original protected replacement. This is the established positive-block sufficiency rule, not a claim that missing inputs were inspected.

The coverage revision becomes face-preserving-input-and-scoped-scene-v5, invalidating prior cache namespaces. The geometry/source ledger remains scoped to a frame and bounded by the crop budget. No additional model calls beyond V4 are introduced.

## Geometry and performance limits

V4 aspect-fit RGB256/BICUBIC/centered-black preprocessing is retained only for nonsquare scene probes, preserving full context. Square scenes and actual person/face crops keep V3 geometry. Known contained face pixels cannot be discarded merely to keep the center square.

All-frame animation cost is unresolved. Each required frame still receives configured work: this candidate does not skip frames, increase18s, return uninspected originals or promise that Pangea38frames will finish. Cold gallery CPU capacity is also a separate open gate. No GPU/spend or production change occurs.

## Focused controls and review gate

39 existing synthetic geometry/coverage controls and28 scene-specific controls pass with mock classifiers/evidence only. Scene controls cover unchanged actual-person/face uncertainty; complete uncertain scene separation; existing positive scene threshold; retained NudeNet positive; missing/nonfinite/cross-ID/crop/embedding failures; wrong confidence/box/duplicate sources; repeated-policy/cache-proof idempotence; missing required scene in cached ALLOW; failed crop model; positive partial block; absent protected output; unexpected real-person+scene evidence; four original-ledger mismatch cases; and actual pipeline mock success/failure with full-aspect preprocessing.

These67 structural controls are zero independent accuracy samples. No real V5 inference has run at freeze. Parent reviews this exact source and explicit scope change before any model slot.

After review, replay original240 (TP>=121,TN>=115), three reused38/38/36 sets and116formats. Keep full reasons and separate scene evidence. Fix safety/format/performance issues without label changes or exemptions for known examples. The fourth34 sources (18allow/16block,8 publisher thumbnails) remain unseen by every candidate. Manifest SHA: 927265ac219de24556978784ff1d9881b20c1d1c7d3e9d2cf676021978cad55c. Run only once on the final approved candidate after source review, keeping all results. >=90% in each class remains necessary; it is not universal internet or physical-iPad coverage.

Quality receipt metadata explicitly distinguishes unchanged parameter values from the changed evidence scope; it no longer claims every policy behavior matches the original.

## Files

Runtime: downstream/scene_evidence.py, coverage_pipeline.py and runtime_factory.py. Controls: check_scene_evidence.py and final39/28 receipts. Quality harnesses retain scene scores and explicit policy-scope metadata. The immutable fourth-source manifest is byte-identical to bf5c36d9ffc83f4aea2789c22b5690423e982536.

Root source review approved the explicit scope correction before model inference. The review added an integer-only schema guard: boolean True cannot impersonate schema1; its focused control passes. The final scene-control receipt is scene-evidence-v5-reviewed-controls-20261128.json; the earlier27-case draft receipt remains for provenance. No real inference was run for this review fix.
