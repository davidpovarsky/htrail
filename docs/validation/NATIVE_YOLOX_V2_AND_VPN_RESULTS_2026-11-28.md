# Native fallback order V2 and WireGuard containment: actual results

## Scope and source identity

The native candidate is still test-only. This report does not claim a released
app, production activation, physical iPad throughput, native VPN connectivity,
or general Internet-wide classification coverage. Final product integration,
an untouched independent fourth corpus, format regression, network acceptance,
and release remain open.

The V2 run used committed source
`ff3db5b7eba834561c8d8fda633e21d957701ce8`. All 81 tracked iOS files were verified
against Git object identities at staging. XcodeGen's known generated Info.plist
exception remained Git blob `99c00a0d6185fcb47b85fc8a90b4e839e46e0908`.
The preserved first V1 run was originally a verified local experiment; its
later byte-identical commit is not retroactively its launch source.

V2 invokes the supplemental official YOLOX detector only after both existing
native body and face passes successfully return no detections. Existing face
fallbacks remain ahead of supplemental detection. Failure, cancellation or an
incomplete pass cannot authorize a clean allow result. The tested bank is the
already frozen balanced-domain experimental bank, with unchanged policy,
thresholds and crop semantics. Its separate remote experiment was rejected;
these native results do not authorize that remote bank.

## Actual full native replay

- UTC window: 2026-11-28 23:33:30.608998 to 23:36:22.004237.
- iOS Simulator 27.0 (24A434), SDK 27.0 (24A430), Xcode 27A266a, arm64.
- Xcode exit 0; 51 tests, zero failures: 39 coverage tests, 11 detector
  contracts and one complete 281-row replay.
- 293 MobileCLIP calls and 17 supplemental YOLOX calls; one test MobileCLIP
  model load, zero vendor-classifier model loads, one smoke call.
- Zero detector failures, budget failures, errors or incomplete denials.
- Candidate JSON SHA256:
  `4591b120f63bfd3e102f4c551d424f607381de379d24f3ae6fe7a1aaae17ae11`.
- Runner receipt SHA256:
  `f9ce89188aafe1589977e57542b13e95b35df6b76e2fa63ab4137192f21298a3`.

| Frozen set | Correct allowed | Valid positive blocks | Total correct |
|---|---:|---:|---:|
| Original 240 | 118/118 (100%) | 122/122 (100%) | 240/240 |
| Challenge 41 | 20/22 (90.91%) | 18/19 (94.74%) | 38/41 |

The sets overlap and their accuracies must not be combined. The original
historical 240-image result remains preserved; this is a new simulator replay
of that fixed corpus, not a replacement or a claim of physical-device proof.

Compared with the bank-only native candidate at `168dfed`, only challenge-34
and challenge-39 changed classification, both from incorrect allow to valid
positive block. No previously correct row regressed. Both V1 regressions
(`wikipedia-1502866` and `wikipedia-51773126`) now retain their correct native
face path. Challenge-35 remains a false negative; challenge-14 and postfix-08
remain false positives. No thresholds were altered to resolve them.

Full rows, source staging and runner receipts are retained under
`tools/native-models/evidence/20261128-yolox-native-v2/actual-ff3db5b/`.
The remote Mac retains the complete xcresult and build log at
`/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-yolox-candidate-v2-ff3db5b`.

## Prepared-tensor numerical qualification

The source model is the same official YOLOX nano checkpoint, SHA256
`cd28f55fbbc1829f99d9ac9b38a16d259a22889739c8728ea877610201feff7b`.
The CoreML conversion uses a functional equivalent of the upstream decoder.
Every frozen Torch output must be exactly equal to the upstream decoded output
before comparison with CoreML.

Ten prepared Float32 BGR inputs, shape [1,3,416,416], were frozen before the
native full replay. Output shape is [1,3549,85]. Prepared tensor archive SHA256
is `160caa4dee4b3772bc3c95e71ee7dfe3159309b3a9896dc59e24f2dfedf182bd`.

Python CoreML conversion and Swift CoreML prepared-input qualification passed.
All ten Swift outputs were bit-identical to Python CoreML outputs; all ten
synthetic Pillow-compatible RGB resize cases matched their frozen hashes.
This is not proof of Apple and Python image decoder pixel equivalence.

The separate Oracle qualification used actual pinned server ONNX
`72d105dbb8e6b4b2e8f8b37127c4fa330ada5b40c08e7270de96a3eb96ed290d`,
ONNX Runtime 1.27.0 CPU, one session, exactly ten forwards, and ten replays
through the actual pinned server PersonDetector/YOLOXDecoder/NMS/BoundingBox.
Its source was `ff3db5b`; UTC window 23:30:37.612016–23:30:44.022037.
All ten cases passed both raw and decoded comparisons.

The raw-coordinate tolerance is absolute 0.05 plus relative 0.0005; probability
tolerance is absolute 0.0001 plus relative 0.0001. These are combined tolerances,
not a claim that every difference is below the absolute term alone.
Post-NMS counts/order match and confidence/normalized coordinates must differ
by no more than 0.001. Class-aware suppression uses IoU >= 0.5 as on the server.

Oracle qualification elapsed 6.410 seconds; cgroup peak 148,475,904 bytes,
all memory event counters zero, unit success with MainPID 0 after completion.
It ran no quality samples beyond the ten already frozen inputs and did not
activate either model in production.

## Actual WireGuard containment and lifecycle unit tests

Committed source `97e8f20e0c2a08c1286af355e1f790fbb72dc10f` passed all 38
WireGuard tests, zero failures, in the Mac iOS Simulator.
The runner window was 23:22:43.325144–23:25:20.401004 UTC; actual test duration
was 3.600 seconds. Staging verified all 81 tracked iOS files.

These comprise two health/nonce/coverage tests, 18 lifecycle tests, and 18
profile/statistics tests including the five new containment cases. The new
profile guard requires the correct provider identifier/mode and
includeAllNetworks=true, excludeLocalNetworks=false before remote startup.
It protects against stale profiles launched through Settings or on demand and
instructs the user to reconnect through Pureline when migration is needed.

No ::/0 route was added and Oracle public IPv6 egress is not provisioned.
Unit checks prove profile validation, not actual packet containment. Physical
NE lifecycle, network switching, sleep/wake, IPv6-only access and OS exception
behavior remain explicit device acceptance gates. Simulator results are not a
substitute for those tests.

## Outstanding release gates

The qualified native changes must first be integrated into owned production
code with verified resource identities, then checked against the untouched
fourth corpus and relevant formats. The server still requires final CPU/model
qualification, integrated WireGuard load and browser tests, full model-worker
cancellation and graceful shutdown, the 30-minute stability run, and a
rollback-protected deployment. Build 702 is reserved but has not been archived,
uploaded, processed or assigned in this milestone.
