# Native whole-scene uncertainty: source and intent audit

## Finding

The native implementation has deliberately preserved the CrossPlatform
combined-policy formula, including its source-independent uncertainty branch,
since September 2026. Its whole-image fallback therefore really does block
when uncertainty is at least 0.90. That behavior predates Build 602 and all of
the current crop, coverage and confidence repairs.

The retrieved history does **not** establish a separate product requirement
that an image with no independently detected person must be blocked solely
because a photo/person classifier reports uncertainty. The formula treats the
virtual whole-image processing unit as another classified person. The original
tests verify uncertainty for an actual-person source and the woman threshold
for a whole-image source, but do not separately test uncertainty on a
zero-person scene.

These are different findings: an established implementation and documented
parity intent exist; a dedicated zero-person scene-safety rationale has not
been found. This audit does not call the established native behavior accidental
configuration drift. Removing its whole-source uncertainty branch would be an
explicit native behavior change, even if every numeric threshold stayed fixed.
No such product change is made or authorized by this audit.

## Dated native evidence

| Source | Observed behavior | What it establishes |
| --- | --- | --- |
| [Direct facade, 6 September](https://github.com/davidpovarsky/htrail/blob/d58f91677455ebae7e353d08e6907bfc9fb159de/iosapp/ImageFilterIntegration/Core/DirectImageSafetyAnalyzer.swift) | The initial facade ran the vendor pipeline but explicitly used its existing NudeNet policy for the block decision. It said that the integration did not invent a woman-score threshold. | Combined MobileCLIP blocking was not the original facade's decision rule. |
| [Runtime configuration, 7 September UTC](https://github.com/davidpovarsky/htrail/blob/03fa9206eb3140a83ca2b3c703cab1e9f3f69123/iosapp/ImageFilterIntegration/Core/PurelineFilterConfiguration.swift) | Built-in settings enable whole-image fallback and specify woman 0.42, face 0.48, whole-image 0.58, margin 0.10, uncertainty 0.90 and high-woman bypass 0.70. | Whole fallback and the uncertainty parameter were intentionally present together in the native configuration. Their coexistence alone does not explain the zero-person semantic boundary. |
| [Combined native policy, 7 September UTC](https://github.com/davidpovarsky/htrail/blob/1c172f5265ef2d1de8c9b6ad2b938bb15ffcea34/iosapp/ImageFilterIntegration/Core/DirectImageSafetyAnalyzer.swift) | `mobileCLIPBlocks` selects the woman threshold by source, then ORs the high-woman, margin-qualified woman and uncertainty conditions. The uncertainty condition has no source restriction. The same file creates a full-image, zero-confidence virtual detection after human/face detection returns empty. | This commit establishes the actual behavior. The whole source can trigger uncertainty exactly like an actual person. |
| [Contemporaneous test](https://github.com/davidpovarsky/htrail/blob/1c172f5265ef2d1de8c9b6ad2b938bb15ffcea34/iosapp/RuntimeTests/IntegratedRuntimeTests.swift) | `testCombinedPolicyMatchesCrossPlatformORSemantics` checks uncertainty 0.91 for `humanRectangle`; it checks woman 0.59 for `wholeImageFallback`. No assertion combines the whole source with high uncertainty. | It tests combined-policy parity, but provides no separate whole-scene uncertainty acceptance case. |
| [Integration contract, 7 September UTC](https://github.com/davidpovarsky/htrail/blob/dd872a8cbdb67c418d40a9459591fd6fc4626ad2/docs/PURELINE_DOWNSTREAM_INTEGRATION.md) | The document groups person/face/whole-image fallback crops, describes a MobileCLIP person-policy OR NudeNet rule, and explicitly sources the default values from CrossPlatform. It calls the choice deliberate, especially compared with the separate vendor iOS nudity UI policy. | The strongest documented intent is faithful adoption of that combined policy. The prose does not separately explain what uncertainty means when there is no detected person. |
| [Build 602](https://github.com/davidpovarsky/htrail/blob/d89d53106d5db87aaa4c9356c9114dbe76daa839/iosapp/ImageFilterIntegration/Core/DirectImageSafetyAnalyzer.swift) | The same source switch, global uncertainty OR and zero-confidence full-image fallback remain. | The native behavior is not introduced by the current fixes. |

The September configuration/policy commits are dated 8 September at 02:07
in their +03:00 repository timestamps, which is 7 September at 23:07 UTC.
Commit timestamps establish source chronology, not the time or existence of
a user approval.

## Pinned upstream semantics and limits

The submodule is pinned to
[`5291eedb9b46fa978e36ccec4f5504b017afe809`](https://github.com/davidpovarsky/AI-Image-Classifier/tree/5291eedb9b46fa978e36ccec4f5504b017afe809).
Its [CrossPlatform PolicyEngine](https://github.com/davidpovarsky/AI-Image-Classifier/blob/5291eedb9b46fa978e36ccec4f5504b017afe809/CrossPlatformImageFilter/src/local_image_filter/policy/engine.py)
iterates over `response.people`, chooses the woman threshold by detection
source, and then permits uncertainty to produce a block for any item in that
list. Its [unit-test response helper](https://github.com/davidpovarsky/AI-Image-Classifier/blob/5291eedb9b46fa978e36ccec4f5504b017afe809/CrossPlatformImageFilter/tests/unit/test_policy_complete.py)
uses `yoloPersonDetector` for the uncertainty test. A separate empty-people,
empty-nudity test allows the response. It does not provide an independent
whole-image uncertainty example.

The pinned Swift [PersonClassifierConfiguration](https://github.com/davidpovarsky/AI-Image-Classifier/blob/5291eedb9b46fa978e36ccec4f5504b017afe809/AI-Image-Classifier/Configuration/PersonClassifierConfiguration.swift)
actually defaults `useWholeImageFallback` to false. Its fallback-capable
pipeline creates a virtual unit only when that option is enabled. Native
Pureline's own built-in configuration explicitly enables it. Therefore the
generic vendor configuration cannot be cited as proof that all upstream iOS
users had a deliberately enabled whole-scene blocking policy.

The five uncertainty prompts in the pinned
[prompt configuration](https://github.com/davidpovarsky/AI-Image-Classifier/blob/5291eedb9b46fa978e36ccec4f5504b017afe809/AI-Image-Classifier/Configuration/MobileCLIPPromptConfiguration.swift)
refer to photos of people with ambiguous gender, partial visibility or an
obscured face. They do not explicitly define uncertainty as arbitrary-scene
safety or as proof that a person was independently detected. This is source
semantics, not an empirical assertion about model accuracy. A conservative
policy could still choose to block such ambiguous scenes; making that choice
explicit requires product intent and validation, not merely inspecting prompt
wording.

The local Vendor checkout is shallow. Its single visible historical boundary
cannot establish when or why the upstream policy was originally introduced.
Two read-only GitHub commit-keyword searches (`whole`, `uncertain`) returned
no commits; empty keyword results do not prove an absence of earlier design
discussion. Htrail's available repository history is not shallow. This audit
does not claim to have exhaustively searched every historical user conversation.

## Remote V5 is an explicit candidate scope change

The server's
[V5 protocol](https://github.com/davidpovarsky/htrail/blob/c5287d0fbc938d861b9b5a5ba1333607ba547a38/docs/validation/SCENE_EVIDENCE_V5_PROTOCOL_2026-11-28.md)
expressly describes a change from the old literal whole-source behavior.
Remote V2 did not emit the virtual whole-image unit. V3 enabled it and inherited
the generic person uncertainty branch, producing object/blank/SVG false
positives. Native had already emitted the unit before this server experiment.
Those histories must not be presented as identical.

V5's [SceneEvidencePolicy adapter](https://github.com/davidpovarsky/htrail/blob/c5287d0fbc938d861b9b5a5ba1333607ba547a38/tools/filter-quality/downstream/scene_evidence.py)
separates a full-frame, zero-confidence, unconfirmed scene probe from actual
person evidence. It preserves raw scores, uses the existing whole-source
positive-woman condition, and retains actual-person/face uncertainty and all
NudeNet thresholds. Incomplete or malformed required scene evidence cannot
be used to justify an ALLOW. This is a typed-evidence boundary with different
outcomes for ambiguous zero-person scenes, not numerical equivalence to the
old native rule.

The integration owner reviewed that explicit server-candidate change. The
server document itself says that a native port requires a separate reviewed
behavior change. Neither the server review nor this historical audit silently
authorizes such a port. The native rule remains unchanged.

## Evidence and current decision

The [pinned-source receipt](native-coverage-20261128/native-whole-uncertainty-history-20261128.json)
records exact repository names, commits, file Git blobs, SHA256 digests and
line-numbered excerpts. Receipt SHA256:
`21428345680efb4aca2132dcdd9dac54047637ecbba52a3aaf8d182973d6488e`.
No model invocation, prompt generation, source mutation or threshold change
was used for this audit.

The separate [18-fixture resolution diagnostic](NATIVE_SCENE_RESOLUTION_RESULTS_2026-11-28.md)
does not support generic tiling as a broad repair, and is not evidence of
permission to alter the uncertainty branch. Native original240 remains a
passing regression; the unchanged41 challenge remains failed. The integration
owner's current decision is to ship neither tiling nor an uncertainty-rule
change on the strength of these diagnostics.
