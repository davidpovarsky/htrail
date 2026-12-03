# Native prompt-bank experiment: predeclared qualification

## Scope and authorization boundary

This is a test-only prototype. Product Swift, Vendor sources, model weights,
runtime thresholds, the native whole-scene uncertainty rule and the active
prompt resource are unchanged. The existing 41-image challenge still fails
its class-specific 90% gates. The separate original240 result remains
118/118 allowed and 120/122 valid-positive blocks. Neither result is replaced
by this experiment or by the baseline-adapter qualification.

The first checkpoint adds two RuntimeTests files and one optional test resource
folder. It can execute only original-bank numerical parity; the experimental
bank is parsed solely by a no-inference identity control. Experimental image
replay is held until parity passes and the integration owner reviews it.
No product tiling or prompt activation is included.

## Fixed artifacts and method

The existing actual Vendor reference is the complete 12-fixture provenance
replay from source `748a92a4259ed07b246f2be8a9a541abb097245f`:
`docs/validation/native-coverage-20261128/native-provenance-748a92a-results.json`,
SHA256 `4cde2ddd1e8e1a72d88682ed2a7841a61f50e493a737de567b0b831f70d77ec1`.
It contains 14 MobileCLIP results, all reported CPU_ONLY; the bird fixture has
zero Mobile calls because existing NudeNet evidence ends its pipeline early.
Reusing this reference was reviewed before adapter execution, avoiding a
duplicate original-model run.

The fixed IDs are challenge-06, 13, 14, 15, 16, 30, 34, 35, 36, 39,
postfix-08 and randomuser-men-03, in lexical order. Every original image hash,
length and label is checked against the frozen41 manifest before any model
load. Manifest SHA256 is
`8cd668879ea132a1a83a6500d5ef46df02971d6433e260bc8feff1a636c607d0`;
native built-in configuration SHA256 is
`846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f`.

The adapter uses the same compiled MobileCLIP image encoder and the original
four vectors. It reproduces the pinned Vendor CI center-square/256 resize,
BGRA pixel buffer and device-RGB render. The actual buffer sent to CoreML is
hashed as interleaved RGB, allowing comparison with the reference's recorded
preprocessing reproduction. The adapter calls the actual internal Vendor
`EmbeddingMath` normalization, cosine and float32 softmax helpers and the
unchanged logit scale 100. It does not invent a second scoring formula.

`PurelineNativeInferenceDriver.live()` supplies the real person detector,
face detector, cropper and NudeNet stages. Only `prepareMobile` and
`classifyMobile` are replaced, before analyzer construction and preparation.
The actual Direct analyzer still owns decoding, geometry, bounded coverage,
policy and early positive decisions.

One test actor owns exactly one CPU_ONLY MLModel and one blank smoke call.
The Vendor Mobile service must remain `.notLoaded`, with zero loads, before
and after the run. There is no GPU fallback, resource substitution, duplicate
production Mobile model or Vendor prompt-hash bypass. Run this test class in
a fresh simulator test process, separately from tests that prepare Vendor
MobileCLIP.

## Parity gates, frozen before results

- All 12 fixed fixtures and all 14 expected Mobile crops must be present.
  The zero-Mobile bird row is also compared; it cannot silently disappear.
- Crop sequence, detection source/confidence, source and expanded geometry,
  pixel rectangle, prepared dimensions and RGB256 SHA256 must match exactly.
  Per-run random UUIDs are excluded; live driver/output identity linkage is
  still checked by the unchanged product coverage ledger.
- All four probabilities must be finite, within absolute **0.00001** of the
  original Vendor scores, with the same winning class. The tolerance is fixed
  here before the first adapter model run; failure cannot be cured by widening
  it without a separate causal review and preserved negative evidence.
- The full-pipeline allowed/risk/triggered-class/person-count/coverage outcome
  must match the reference; finite decision confidence must also be within
  absolute 0.00001. Every runtime error or omitted result fails parity.
- Exactly one adapter load, one smoke test, 14 classification calls, zero
  Vendor Mobile loads and zero budget failures are required. Classification
  capacity is bounded at 14 calls; retained per-image samples at 24; the
  XCTest execution allowance is 120 seconds.

Runtime context must be arm64 iOS Simulator27.0 build24A434, Xcode27A266a and
SDK24A430. The original provenance runtime.log directly contains
`--xcode-version 27A266a` and the SDK24A430 cache key; its xcresult summary
attests architecture and simulator OS. These are compared with the current
host's compiled bundle keys and runtime OS, not merely inferred from a path.

Every regular file in both compiled model bundles, plus the original prompt
JSON, is hashed in bounded 64 KiB reads and compared with the pinned reference
resource list. The current compiled Mobile weight SHA256 must therefore remain
`aeddb3adbdfe179261639817572e49d1d1c19213f84a3bd913a7736e075388a9`.
The resource read budget is 256 MiB; no full weight copy is retained.

## Prompt identities

Original JSON is 59,054 bytes, SHA256
`8f411353a134d8c32fd9d6e309bc228481fce5b8dd46e867a864c0f4d139aedf`.
Its identity must equal the actual Vendor literal prompt configuration.

Experimental JSON is 59,448 bytes, SHA256
`98d2860be89003c83360874db4c507c02edcdcddc6d78b5b8f7701951e1b8d38`.
Its identity is explicitly
`experimental-balanced-domain-bank-v1:sha256:228145ebd18dd243c245ff7a0d21634b99fc988baf34849480314e71b473f959:equal-domain-mean-v1`.
The four named 512-float vectors must be finite, and the JSON must declare
`experimental: true`. Passing these bytes as the original bank, changing any
byte, or using the original identity for the experimental bank is rejected.

The candidate derives from the frozen108-prompt definition at
`02ec373e7e08f6601fd39b190f2d3a9a16bc08e4`; equal domain averaging and text-only
encoding provenance are archived separately. Text-encoder parity is not image
accuracy evidence. The test does not rewrite the Vendor loader or put the
candidate JSON at the active product resource path.

## Exact staging and first invocation

The integration owner creates only the optional test resource directory
`iosapp/RuntimeFixtures/NativePromptExperiment20261128` with:

1. `vendor-reference.json`: byte-identical archived reference above.
2. `ExperimentalBalancedDomainPromptEmbeddings.json`: exact reviewed candidate
   bytes, used only for the identity control during this phase.
3. `request.json`: `{"schema":1,"enabled":true,"phase":"baseline-parity","sourceCommit":"<exact integrated commit>"}`.

The existing `NativeCoverage20261128` fixture folder supplies unchanged images.
After XcodeGen, the focused target selector is
`-only-testing:HTTrailRuntimeTests/NativePromptBankParityTests`.
An absent/mismatched phase skips opt-in tests and makes no qualification claim;
an invalid marker, hash or runtime context throws and fails. Logs use
`PURELINE_NATIVE_PROMPT_PARITY_ROW` and
`PURELINE_NATIVE_PROMPT_PARITY_SUMMARY`; the complete JSON is retained as an
XCTest attachment named `Pureline native original-bank adapter parity`.

After successful parity and explicit integration-owner review, a separate
test-only checkpoint may replay all unchanged41 and original240 with the
experimental bank. It must retain every row and report valid positive-block
accuracy separately from incomplete-evidence denials, plus errors, latency,
input/bank/model/configuration hashes and all new false positives/negatives.
No candidate execution or production activation follows automatically from a
successful identity/parity test.

## Separate candidate source checkpoint, held for parity review

`NativePromptBankCandidateReplayTests` is an additive test-only entrypoint.
It does not run with the baseline marker. Its source preparation may precede
the first parity result; execution remains held until that result passes and
the integration owner separately stages/reviews the candidate phase.

The owner stages the complete successful parity attachment, byte-for-byte, as
`parity-pass.json`. A new marker has `phase: "candidate-replay"` and an added
`parityReportSHA256` field containing the SHA256 of those exact bytes. The test
requires not only the hash but all recorded pass conditions: original bank,
fixed reference/configuration/manifest, tolerance, 12 fixtures/14 crops,
one adapter model, zero Vendor Mobile models, zero budget failures and the
same current model resources and runtime context. The qualification source
commit is retained. Root source attestation must confirm the helper remains
the exact adapter that passed parity.

The only candidate selector is
`-only-testing:HTTrailRuntimeTests/NativePromptBankCandidateReplayTests/testExperimentalBankOnAllFrozen41AndOriginal240`.
It runs in a fresh test process with no prior Vendor Mobile preparation. Both
full input sets are hash/length/label/membership checked before any model load.
The41 preserve lexical replay order; original240 preserve the original
manifest order and ordered-ID hash. All original240 bytes still sum to
11,272,063. No fresh34 or other holdout enters this native experiment.

One experimental CPU_ONLY encoder serves both sets serially. The source
detector/crop/face/NudeNet, complete Direct pipeline, configuration and policy
remain unchanged. At most 3,500 Mobile calls are allowed (the complete281
entries have at most12 selected crops each), with at most24 retained sample
records per image; the XCTest allowance is600 seconds. The per-row evidence
contains every computed four-score vector, input hash, crop provenance,
decision and coverage. Early valid-positive blocks retain their explicit
partial-coverage fields and do not claim that remaining people were inferred.

Each set independently requires at least90% correct allowed images and90%
valid policy-positive block recognition, with zero runtime errors or
incomplete-evidence denials. An incomplete safe denial is reported separately
and cannot become a true-positive recognition. All rows and failures are
attached before the final assertion. The two sets overlap and are never
combined into a single purported independent accuracy figure. These gates
qualify the experiment; passing them does not itself authorize activation.

Logs use `PURELINE_NATIVE_PROMPT_CANDIDATE_ROW` and
`PURELINE_NATIVE_PROMPT_CANDIDATE_SUMMARY`. The complete attachment is named
`Pureline native experimental-bank full replay`. Timing includes test input
hashing and is explicitly distinct from a product browsing benchmark.
