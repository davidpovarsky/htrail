# Separate native replay of the frozen original 240

## Exact input recovery

The canonical set contains 122 block and 118 allow labels, 230 JPEG and 10 PNG
files, and exactly 11,272,063 original asset bytes. Membership preserves the
original manifest order and every original row field. The original composition
audit has six total exclusions, of which three belong to the 243-row holdout;
applying those same exclusions yields the original 240. No new exclusions,
relabeling, resizing, recompression, or substitution were made.

The reviewed recovery manifest SHA256 is
`5f9d4a0bca24774828c146451a08bfeb1272864f699fd597fcdbbb81e6c96598`.
It derives from source manifest
`592dd80686141d54da26dd84eb66d2e60a5dbadc3f3da75733283026a443182b`,
composition audit
`baba80f97104d7d2fe36185bb2529ce5bd0e2d78228c352c0c7aefd30e10f7f0`,
and historical receipt
`7f25b2be11b8c4d7abaa3bc0c19dc6ad1a87f4fc9e6a1eacb5eff30b84b29b0e`.
The ordered-ID digest is
`5f9377ac326827ccd7399d5778af8f403863b2bd80fe654ddf168598c80f45f1`.

Oracle access recovered before public reacquisition began. All files therefore
came from the existing original data directory:
`/mnt/development/projects/pureline-quality-20261127/experiments/pureline-quality-20261127/.data`.
No public HTTP fetch was attempted. All 240 original lengths and hashes passed;
Pillow decoded each image and verified that a second frame does not exist.
This includes the ten PNGs whose preserved source filenames end in `.jpg`:
format verification uses content and the original MIME field, not the suffix.

The first packaging check incorrectly assumed JPEG objects expose a `n_frames`
attribute. It rejected 230 JPEG checks and produced no package or asset mutation.
That checker error is retained in
`native-coverage-20261128/original240-pack-negative-nframes.json`. The corrected
check reads the frame count when available, decodes frame zero, and requires
seeking frame one to fail. All 240 then passed. Images were processed one at a
time; the largest decoded image is 495,000 pixels. No model was loaded.

The pack was created as ubuntu in the owned Oracle directory
`/mnt/development/projects/pureline-native-original240-queue-20261128` and
transferred over the existing pinned `scaleway-mac` SSH connection. Archive
SHA256 is `0e39d7ae89c30b3133e0fe2e277166fb2b9f447a7c99fee322a33ab44806120b`
for 11,192,516 bytes. Extraction checked exact member names, regular-file types,
bounded paths and sizes. The Mac then independently rechecked every source
length and SHA256.

The verified Mac payload is:

```text
/Users/m1/builds/_preflight/pureline-native-original240-queue-20261128/payload
```

Oracle decode/pack evidence and Mac received-byte evidence are retained in
`native-coverage-20261128/original240-oracle-pack.json` and
`native-coverage-20261128/original240-mac-transfer.json`. The pack itself did not
compare historical prediction rows; its corresponding field remains false.
That scope must not be confused with later independent verification of the
historical results file by the server-model owner.

## Native harness and accuracy definition

`NativeOriginal240ReplayTests.swift` is a new opt-in method. It does not change
`NativeCorpusReplayTests.swift`, its 41 public challenge fixtures, or its
existing failed accuracy assertions. Passing the original-240 replay cannot
cancel a failure in the challenge set.

Before any model preparation, the new test verifies the fixed recovery-manifest
digest, canonical ordered IDs, class totals, total source bytes, every image's
length and digest, and actual ImageIO type/single-frame metadata. It preserves
all missing or invalid rows in an explicit input-failure report and does not
run a favorable subset. Then it runs the actual Direct analyzer serially on the
same original byte strings, one source image at a time.

Configuration remains the unchanged native built-in configuration with SHA256
`846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f`.
Models, prompts, thresholds, execution policy and the iOS 27 MobileCLIP CPU-only
workaround are unchanged. Model warmup is measured separately. The test has a
600-second allowance; the parent owns the external timeout and exclusive Mac
test lane.

The accuracy gates require at least 90% for the allow class and at least 90%
valid policy-positive recognition for the block class. An incomplete-evidence
denial is reported as a safe operational failure and never credited as correct
recognition. Raw operational block counts, incomplete denials and exceptions
remain separate fields. The test also requires zero thrown decode/model errors.
Per-image outcomes, durations, model names and bounded coverage counters remain
in the JSON/log evidence; no private browsing source is involved.

This is a reused, frozen regression set dominated by portraits and biographical
photos. It is separate native evidence, not a new blind internet sample and not
an inheritance of the server's earlier accuracy result.

## Parent-owned run

Stage the exact verified payload in the optional test-only folder
`iosapp/RuntimeFixtures/NativeOriginal24020261128`. Its root `manifest.json`
must remain byte-identical to the recovery manifest. Add this marker as
`original240-request.json` using the actual integrated source commit:

```json
{"schema":1,"enabled":true,"sourceCommit":"<40 lowercase hexadecimal characters>"}
```

The focused method is:

```text
-only-testing:HTTrailRuntimeTests/NativeOriginal240ReplayTests/testFrozenOriginal240WithUnchangedLocalPolicy
```

Regenerate the project, retain the existing arm64 simulator/model resources,
and keep the source receipt, runtime log and xcresult. Remove the marker after
execution. Log prefixes are `PURELINE_NATIVE_ORIGINAL240_ROW`,
`PURELINE_NATIVE_ORIGINAL240_SUMMARY` and, on input failure,
`PURELINE_NATIVE_ORIGINAL240_PREFLIGHT`.

At source-preparation commit `14632774edb4a8bc6a55d2560246f37915b238cc`,
native compilation, ImageIO verification and actual-model accuracy were still
pending. The following receipt records the subsequent actual run.

## Actual native result on 28 November

The parent integrated the harness as
`001f81f94c004db5b6729c611547bd45e9b3c0b8` and ran the focused method on the
Scaleway Mac's arm64 iOS 27 simulator, build `24A434`. The job started at
21:34:56.041825 UTC and finished at 21:35:59.457071 UTC. Compilation, the full
input preflight and the single XCTest method passed. The XCTest method took
44.641 seconds; the encompassing xcodebuild phase took 63.31 seconds.

| Frozen class | Correct under unchanged policy | Success |
| --- | ---: | ---: |
| Allow | 118 / 118 | 100.00% |
| Block, valid positive proof | 120 / 122 | 98.36% |
| Combined | 238 / 240 | 99.17% |

All 240 original source hashes and ImageIO single-frame checks passed again
inside the test bundle. There were zero thrown errors and zero
`incomplete-evidence` denials. The 120 valid positive blocks used the existing
early-stop policy, so their `coverageComplete` values are false while
`blockEvidenceSufficient` is true. Zero incomplete denials therefore does not
mean that every model inspected every region of every blocked image.

The two remaining false negatives are preserved, with no label or threshold
change:

| Original ID | Source format | Highest reported woman score | Outcome |
| --- | --- | ---: | --- |
| `wikipedia-2319320` | PNG | 0.40174829959869385 | Allow, complete evidence |
| `wikipedia-1502866` | JPEG | 0.3530888855457306 | Allow, complete evidence |

Each had one reported person and ran both NudeNet320n and MobileCLIP2-S2.
These aggregate row fields do not establish a more specific classifier
root cause; crop-level provenance was not part of this replay.

Model preparation took 860.062 ms. Serial per-image elapsed time had median
177.067 ms, nearest-rank P95 203.106 ms and maximum 1,121.137 ms. Their sum
was 43,503.409 ms. These are simulator inference-pipeline measurements on
this fixed small-image corpus, not page-loading, network or physical-iPad
latencies.

The Mac artifact directory is
`/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-original240-001f81f`.
The runtime log and `Runtime.xcresult` remain there. Exact received-byte copies
of the nonsecret JSON evidence are retained in this repository:

| Evidence | SHA256 |
| --- | --- |
| [All 240 results and summary](native-coverage-20261128/native-original240-001f81f-results.json) | `067cbd53db5c31f9d108a97a475c0f4d14e2c7592f277565267ebf7a45661f8a` |
| [Source and asset staging receipt](native-coverage-20261128/native-original240-001f81f-stage.json) | `787eb2ed4b90e7b16cbe479834d06d714d472110958882e1655c843c252d9878` |
| [Runner receipt and exact command](native-coverage-20261128/native-original240-001f81f-runner.json) | `ddd102b91357b9ac0c5fcf03da3f054cf55feb4e4dd322591b232955a3dfe326` |
| Original runtime log, retained on Mac | `25a67afdf19734463d762d14023f4e7259e53da1bc469c560adb68d50ab9bcfa` |

The staging receipt verifies all prior app source blobs, the two changed
harness/configuration files and the original assets. Project generation
reproduced the existing derived Info.plist Git blob
`99c00a0d6185fcb47b85fc8a90b4e839e46e0908`. The native configuration digest
remained `846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f`.

This passes the separate original-240 native regression gate. The unchanged
41-image challenge still has only 19/22 correct allows and 14/19 correct
blocks, so its two 90% class gates remain failed. The successful portrait-heavy
regression does not replace those challenge failures, establish universal
coverage, or satisfy a physical Network Extension acceptance gate.
