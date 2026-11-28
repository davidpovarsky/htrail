# Native supplemental person detection: preserve native face fallback

Date: 2026-11-28. This is a separate, test-only candidate revision. The optional
product injection point defaults to nil; production model construction and assets
remain unchanged. V1 source is preserved at
`b1ab1b87ca9e4d7e86cc52de13c0a4ee29b4d095` and its actual replay evidence is not
overwritten.

## Observed V1 regression and cause

The integration owner completed the 281-image V1 replay and nine contract tests
at 23:17:34 UTC. The challenge set returned 20/22 permitted images and 18/19 block
images correctly; the original 240 returned 117/118 permitted and 121/122 block
images correctly. Although these exceeded the minimum percentage gates, the
original set introduced one false positive and one false negative relative to
the preceding experimental prompt-bank-only 240/240 run. V1 was not activated.

The retained artifact directory is
`/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-yolox-candidate-local-v1`.
The source used at launch was independently attested as a local experiment and
later committed without byte changes; this report does not relabel it as a
committed build at launch. Complete V1 rows, execution receipt, source attestation
and staging receipt are preserved byte-for-byte under
`tools/native-models/evidence/20261128-yolox-native-v1/`. Their SHA-256 values are:

| File | SHA-256 |
| --- | --- |
| candidate-results.json | e3e7fdaa3128d165e3ed865f07a295918ce9841f53592124b5fa1965948b1960 |
| receipt.json | 726366408b5511e76a3cbc9196948d2f94387bebc5f40c9f069b9e9aa396c4e0 |
| source-attestation.json | f510ab8c2e8330e8f5fc968c281e448f479b711c7c7868b84450822a4c255b97 |
| stage.json | b761b5b510e35c49386983a3758320489eb824a98db5cf03e0160d00f7fc2635 |

The network owner independently verified these four hashes and the full report's
separate 41/240 summaries before committing them. V1 made 120 supplemental
predictions and recorded 120 attempts, with no detector errors; 161 native body
calls were nonempty. This accounting does not negate the two accuracy regressions.

V1's test adapter intercepted `detectPeople`. When native body detection returned
empty, it immediately substituted YOLOX bodies. The analyzer consequently saw
nonempty bodies before its existing face fallback. A supplemental body containing
a known face could also prevent that face from being added by the later uncovered
face check. This changed crop geometry and the source-specific policy category
despite unchanged classification thresholds.

In `wikipedia-1502866`, the preceding native face crop produced woman probability
0.52896 and a block; the supplemental wider body crop produced woman 0.21247 and
uncertain approximately 0.758, yielding allow. In `wikipedia-51773126`, a preceding
correct native male face was replaced by supplemental bodies including a
spurious region with uncertain approximately 0.92768, yielding a block. Both had
empty native body detection but nonempty native faces. These are the integration
owner's retained causal findings; the V2 replay is a separate gate.

## Correct integration order

`PurelineNativeInferenceDriver.detectSupplementalPeople` is an optional internal
closure with a nil default. `live()` supplies none. The analyzer invokes a supplied
closure only when native body detection succeeded empty, configured face fallback
succeeded empty, and their inspection evidence remains complete. The invocation
sits after native face fallback and before whole-image fallback.

Successful native body and face results retain their existing IDs, crop path and
policy source. A disabled face fallback does not authorize this experiment. Native
body/face failures, invalid face geometry or cancellation cannot be converted to
empty-success eligibility. A supplemental failure records incomplete person
detection; a later whole-image result cannot erase it. An empty successful
supplemental result continues through the existing whole-image path.

The analyzer reuses its existing per-inspection `loadFaceGeometry` state. It adds
no duplicate Vision face pass, cross-request memoization, image cache, detector
threshold or filter-policy change. The test adapter wraps the original body and
face closures only to record provenance, returning their results/errors unchanged.
It supplies the separate supplemental closure. The existing CoreML model,
preprocessor, decoder and prepared-tensor parity source are unchanged.

## Controls and replay contract

Eight added analyzer controls exercise nonempty native bodies, successful native
faces with the existing face-specific threshold, two consecutive empty native
inspections on one analyzer, empty supplemental results, failed native bodies,
failed/invalid faces, disabled face fallback and failed supplemental inference.
They assert call order, one face pass per image, retained policy source and
incomplete-evidence behavior. The adapter contract controls additionally preserve
face observations/errors and verify that the product driver has no supplemental
model. These controls use generated tiny images and injected closures, not model
inference. Their Mac compile/execution results remain pending until the integration
owner runs them.

The V2 replay selector is
`NativeYOLOXCandidateReplayTests/testSupplementalYOLOXAfterNativeFacesOnAllFrozen41AndOriginal240`.
Its explicit request phase is `candidate-yolox-native-empty-v2`. Its report includes
`supplementalActivationGuard=successful_empty_native_people_and_faces`, separate
native body/face counts, and each image's detector trace. Every actual supplemental
attempt must have exactly one preceding successful empty body event and one
successful empty face event in that order. Prediction counts remain bounded to
281 and matched to recorded attempts. V1 request files do not authorize V2.

The original 41 and 240 bytes, labels, source attestation, model hashes, prompt bank,
configuration and numeric parity gates remain enforced. No accuracy result for V2
is asserted here. Product activation still requires independent review of the
full V2 replay, regression cases and fresh held-out cases. Simulator Debug timings
do not establish Release or physical iPad performance. Actual server ONNX versus
CoreML tensor parity remains a separate outstanding comparison.
