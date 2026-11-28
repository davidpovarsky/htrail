# Native local evidence completeness and face-preserving preprocessing

## Baseline checkpoint

The first checkpoint adds only `NativeCorpusReplayTests.swift`, the optional
public-fixture resource declaration, and the frozen manifest. It changes no
production native inference source. Run this checkpoint against the unchanged
Direct analyzer before staging the later native correction.

The corpus is frozen at 41 inputs: all 38 rows from the existing independent
challenge, `postfix-08` and `postfix-36` as previously identified server regression
controls, and the unchanged `randomuser-men-03` original holdout control. Labels,
bytes, source URLs and attribution are copied unchanged. There are 22 allow and
19 block labels. This is a targeted challenge/regression set, not a random sample
of the internet or a blinded external annotation exercise. Server outcomes were
known for the three regression controls; native candidate outcomes were not used
to select or relabel any input.

- Frozen manifest: `native-coverage-20261128/frozen-corpus.json`
- Manifest SHA-256: `8cd668879ea132a1a83a6500d5ef46df02971d6433e260bc8feff1a636c607d0`
- Prepared Oracle directory: `/mnt/development/projects/pureline-native-corpus-20261128`
- Total source image bytes: 8,670,041. Source images are not duplicated into Git.
- Baseline Direct analyzer SHA-256:
  `fec595744ae640af1997c70b0809811a0c3f59cc3fa0c82a6eb2e40126cd9cd2`.

## Mac owner replay

The parent agent owns all Mac staging, build and test operations. Copy the exact
prepared directory to `iosapp/RuntimeFixtures/NativeCoverage20261128` in the owned
Mac source tree **before** regenerating `project.yml` with XcodeGen. The optional
folder resource is included in `HTTrailRuntimeTests`; normal builds without this
public corpus remain valid. Alternatively the test runner may explicitly supply
`PURELINE_NATIVE_CORPUS_ROOT` pointing to an accessible prepared directory.

Run scheme `HTTrailRuntimeTests` with:

```text
-only-testing:HTTrailRuntimeTests/NativeCorpusReplayTests/testFrozenPublicCorpusWithUnchangedLocalPolicy
```

Preserve separate baseline and corrected xcresult bundles and source manifests.
The same harness and input hashes must be used for both runs. The test verifies
every file before model loading, applies the unchanged built-in policy, and
records model preparation time plus every input's decision, duration, model list,
and source hash. It emits `PURELINE_NATIVE_CORPUS_ROW` and
`PURELINE_NATIVE_CORPUS_SUMMARY` and retains a complete JSON attachment.

The old decision type has no coverage counters. The identical harness reads only
an explicit allow-list of aggregate counters when the corrected decision exposes
them; no source bytes, crop data, model embeddings, URLs, or arbitrary reflected
objects are printed. Policy-positive blocks and incomplete-evidence denials are
reported separately. Errors are not counted as successful classifications.

The replay asserts at least 90 percent independently for the allow and block
classes. A failing baseline remains valid negative evidence; neither labels nor
thresholds should change to satisfy that assertion. An absent optional corpus
produces an explicit skip, which is **not** native quality acceptance.

## Current acceptance status

The harness has not yet run on the Mac. The preserved ten-fixture CPU_ONLY
qualification is numerical conversion parity, not native filtering accuracy.
The server's 240-image result is not a substitute for this native replay. Physical
PacketTunnel memory, device networking and local Safari filtering remain separate
acceptance gates owned by the parent integration task.
