# V3 input-coverage candidate protocol — frozen before real-model evaluation

This candidate combines two source-level corrections authorized after the bounded diagnostics. No model weight, prompt embedding, policy threshold, source label, inspection deadline, person-crop limit or memory budget changes.

## Frozen algorithm

1. Preserve the original MobileCLIP input for square, faceless and already-covered-face crops. For a nonsquare crop that would lose an actually detected, fully contained face, choose the square closest to the original center square that retains every fully contained known face. Pad the entire crop only when no such square exists. At most one CLIP call per person remains. Existing YuNet/crop-NudeNet geometry is used; FACE_MALE/FACE_FEMALE labels have identical geometric treatment. Geometry is bounded and fails closed on overflow.
2. When primary detection and bounded face recovery both return no people, create exactly one source-tagged `wholeImageFallback` inspection unit, matching the already-existing native routing and remote PolicyEngine branch. Existing-source thresholds apply unchanged: woman0.58 with margin0.10, unconditional woman0.70 and uncertainty0.90. Existing NudeNet evidence remains authoritative under its existing rules; no second opinion suppresses a block.
3. Fallback is omitted when a primary or recovered person exists. Decoder/model failure still fails closed. The new unit is explicitly tagged as a whole-image fallback rather than a claimed detected human; `inputCoverage.wholeImageFallbackCount` records that distinction.
4. Cache revision changes to `face-preserving-input-and-whole-image-v3`, invalidating earlier processed semantics. Existing request memo remains2MiB/16entries with exact cloned-output behavior and cleanup. Newly added `facePreservingShiftedCrops` is an aggregate counter.

The source routing is derived from demonstrated face truncation and the existing whole-image policy path. Known diagnostic outcomes are development evidence, not acceptance. The third36source set is now a reused regression and cannot serve as fresh confirmation of V3.

## Focused controls

All34 geometry/coverage controls passed with no real-model inference before code freeze. They preserve the earlier tests for incomplete allow, valid-positive partial block, failed configured stages, mismatched identities and context cleanup, and add:

- All known face pixels survive the minimum shift.
- One clipped face retains square-scale resolution with one CLIP call.
- Distant faces that cannot fit one square force aspect-preserving padding.
- Geometry overflow cannot silently discard a known face.
- Empty detectors create one bounded whole-image unit, including small images.
- Existing people/faces prevent a redundant whole-image unit; legacy defaults remain explicit.
- Whole-image policy retains its existing distinct woman threshold, margin, uncertainty and NudeNet rules.
- Whole-image classifier failure cannot result in allow.

The prior V2 control receipt remains unchanged. V3 controls are `tools/filter-quality/evidence/input-coverage-v3-controls-20261128.json`.

## Required real-model acceptance after freeze

Run the original240 with frozen per-class floors TP≥121/TN≥115, then unchanged first38, second38 and third36 challenge sets, all116 format regressions, and a new public-source challenge whose labels are frozen after this code and before inference. The fresh set must retain every available predeclared source, exact hashes/source/license records, before-inference labels and all failures. Both allowed and blocked classes require at least90% successful decisions. Generic placeholders are not successful classifier decisions. Partial valid-positive blocks must retain honest inspection metadata.

All prior outcomes remain available, including the failed third36V2 result (allow87.5%,block85%). Beach Boys remains frozen as allow with its exposed-belly policy-annotation caveat; no denominator or label is changed.

The whole-image diagnostic recovered the Kiss image under existing rules and left Primavera/Corrs unresolved. Minimum shift showed a useful Simon & Garfunkel input change, but there is no claim these observations prove V3 corpus or new-set success.

## Performance scope

A new whole-image CLIP call cost roughly643–742ms in the diagnostic. No-person galleries may therefore become slower. Accuracy cannot be traded for speed; worker deadlines, cancellation and protected placeholders remain in force. Real CPU/RSS, actual model executions/memo reuse, whole-image unit counts, transformed crops and crowded-image maxima must be reported for V3. There is no GPU activation or new spending.

The parent owns integrated WireGuard/browser/load/stability acceptance. This protocol and isolated direct-worker tests do not establish production, TestFlight or physical-device acceptance.
