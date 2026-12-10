# Initial local-filter observation epoch

## Problem and correction

The first preference load can adopt an already connected local tunnel after the extension has restarted while the app was absent. The coordinator previously left its minimum acceptable heartbeat unset on that initial `.invalid` transition. An on-disk heartbeat from before observation could therefore be accepted while still inside the six-second freshness window.

Every newly observed local status now establishes the heartbeat cutoff, including the initial load. The new regression verifies that the tunnel phase remains connected while filtering stays pending for an older heartbeat, that current evidence establishes readiness, and that an unchanged connected preference refresh preserves readiness without starting or rewriting a profile.

The existing system reconnect regression now seeds its first session with a current heartbeat. It still rejects that same heartbeat after the later system transition.

## Native validation

Validation ran on Mac 1 on 2026-12-10, from 15:08:10 UTC through 15:09:01 UTC. The original XCTest logs retain the Mac's local timestamps; the execution receipt records UTC. The original failure remains part of the evidence.

| Variant | Source | Result |
| --- | --- | --- |
| Baseline | `b5649e678fc92e127fafa8efa17b55d81ecd2624` coordinator with the new regression | FAIL as expected: one test, one assertion failure, exit 1 |
| Candidate | Same source plus the initial observation cutoff correction | PASS: 23 lifecycle tests, zero failures, exit 0; 4.313 seconds for the suite |

The baseline assertion is: "An initial connected load accepted a heartbeat from before observation".

The host fixture uses the actual coordinator, filter-health and localization files unchanged. State/protocol declarations and traffic statistics are exact excerpts from the production sources. It compiles against Apple's real Combine and NetworkExtension frameworks. The test backend is the existing injected `VPNFixture`; the omitted concrete profile backend has a fail-closed placeholder. No coordinator behavior is mocked.

This validates coordinator state logic. Physical iPad browsing, Network Extension execution, real Local/Remote transitions, model loading, Jetsam, simulator UI, signing and TestFlight remain separate acceptance gates. The correction preserves the existing wall-clock heartbeat scheme; it does not add an extension session identifier or prove behavior during clock changes. Initial adoption may remain pending until the next current engine heartbeat.

## Reproduction

Run on macOS with a Swift 6 toolchain (the generated package uses Swift language mode 5):

```sh
python3 scripts/prepare_local_readiness_host_validation.py --source-root . --output-root /new/owned/native-readiness-fixture
cd /new/owned/native-readiness-fixture/baseline
swift test --jobs 2 --filter PurelineVPNLifecycleTests.testInitialConnectedLocalLoadRequiresCurrentHeartbeat
cd ../candidate
swift test --jobs 2 --filter PurelineVPNLifecycleTests
```

The first test command must fail on the unchanged baseline; the second must pass. The generator refuses an existing output directory. The same lifecycle test source is used for both variants. The recorded manifest identifies all inputs and package files. The recorded `head` is the baseline checkout before the candidate changes were committed; source hashes distinguish the two variants.

## Original evidence and hashes

- [Baseline XCTest log](evidence/local-readiness-initial-load-20261210/baseline-swift-test.log): `8db419ead7b8ec8a52014ee96537d82afcc29e7945ab53322dd8601d7ee8d301`
- [Candidate XCTest log](evidence/local-readiness-initial-load-20261210/candidate-swift-test.log): `2ef05c26e950fdf352ab4a8a96b874397f21727ee29f7029de267f6c2160f4b1`
- [Execution receipt](evidence/local-readiness-initial-load-20261210/native-validation-receipt.json)
- [Fixture manifest](evidence/local-readiness-initial-load-20261210/fixture-manifest.json): `9363c4d318c7e04383a89a246d0fb24b591a4ed73f9a2f79143f6b49de6ca0ed`
- Baseline coordinator: `48c6fd863caf4061dfa3d53b4ab66f9059c77bcce8c31d6c8ae67642a191f053`
- Candidate coordinator: `a9bcf60e39032a7eec7305430806c087a37a1cabe3539f038eee7363f11e4b75`
- Lifecycle tests: `d7c619fc30649eecce81c0f14a01e3063372fca97555d55c5c5e618b1cc4bd29`
- Transferred fixture archive: 28,163 bytes; `3af8334981fd53eeaaaa27542b42d7077399e16bb6e68254a149538eb662168a`

Original execution directory: `/Users/m1/builds/pureline-final-ce5c921f-20261210/native-validation/`.

This advances the remaining readiness issue discussed in [PR #6](https://github.com/davidpovarsky/htrail/pull/6#discussion_r4783936762), which is already merged. It does not duplicate that merge or close the physical acceptance tasks.
