# Unsigned CI attempt2 — model identity preparation failure

**Result: FAILURE before the unsigned build.** The single targeted retry acquired a hosted Mac runner and completed setup, but the verified-model preparation step exited1 with **“Qualified native asset staging failed: Model file identity mismatch”**. No unsigned application or IPA was compiled in this attempt.

This report supersedes the *pending retry status* in the dated [internal-delivery checkpoint](TESTFLIGHT702_INTERNAL_DELIVERY_2026-12-02.md). The first attempt's hosted-capacity failure and the16:52:30 queued observation remain preserved as historical facts.

## Exact run and source

| Item | Observed value |
|---|---|
| Workflow | [Build Unsigned iOS IPA, run46922112668](https://github.com/davidpovarsky/htrail/actions/runs/46922112668), pull_request |
| Attempt / job | 2 / 143634060152 |
| Reported head | `60521c1ed99c6d2314ba475d8c5a5fe6757f8f47` |
| Actual checkout | PR merge `593012dca315a3bba5d92c1f69410564f7af2e47` |
| Actual checkout tree | `857830920a4229ad3d7ad174af883167d460a613`, identical to the reported head tree |
| Runner | GitHub Actions1000028396, label macos-latest, macOS26.7.2 arm64 |
| Xcode | 26.6, build17F113; Swift6.3.3 |
| Job start / end | 16:53:35–16:56:52 UTC on2December2026 |
| Run terminal | completed / failure,16:56:53UTC |

The checkout merge's two parents are the current PR base `09dfa21d5b27557e77d181d7aa31888d749aa91c` and reported head60521c1. A direct GitHub Git-commit read verified the exact shared tree. This failure is therefore not attributed to a different merge tree.

Root issued one targeted retry after verifying the first attempt terminal and the unchanged head. The native lane performed read-only observation, log retrieval and artifact retention. No additional retry, cancellation or dispatch was issued.

## What ran

Checkout, pinned classifier verification, pinned Go1.26.5 setup/exposure, Xcode selection, XcodeGen setup, Python preparation, cache setup and build-script preparation succeeded.

The model-preparation script downloaded the expected MobileCLIP2-S2 checkpoint, SHA256 `37c2d839a856491f2fcc82c40dc28672dbd0907235b4cd4c38dfff6457f0c09f`, and ran the repository's existing conversion/verifier. The10-fixture CPU-only conversion check passed: minimum image-embedding cosine0.9998938020,10/10 same top categories, finite outputs, normalization and softmax checks true. That numerical check did not establish identity with the frozen native source package.

At16:56:27UTC the subsequent strict asset stage failed. **Build unsigned IPA**, embedded-product verification, IPA-existence verification and product upload steps were **skipped**. Diagnostics collection/upload succeeded. The diagnostics commands report that the generated Xcode project does not exist; project generation is downstream of the failed preparation and this is not a separate compiler result.

## Read-only diagnosis and its limit

`scripts/prepare_image_filter_models.sh` converts MobileCLIP on a cold cache, copies the generated package, original prompt file and generated manifest into the Vendor model location, and then calls `scripts/prepare_pureline_native_assets.py`.

The latter calls `pureline_native_assets.stage()`, whose `verify_raw()` checks every frozen model inventory before accepting the supplemental package: MobileCLIP first, then NudeNet, then YOLOX, followed by the original bank and original manifest hashes. `verify_tree()` compares the complete path/size/SHA256 inventory and emits the generic error observed above.

The retained diagnostics do **not** contain the converted package or its file hashes. The exact mismatching file cannot be named from this run's evidence. A fresh CoreML conversion producing different serialized source bytes is a plausible explanation from the source path, not a proven file-level diagnosis. The10-fixture numerical pass does not justify weakening the byte-identity gate.

The appropriate repair direction is to make a clean CI checkout obtain the **already-qualified exact** MobileCLIP package and original bank/manifest through an immutable pinned artifact, while retaining the current model identity checks. No such repair, artifact publication, model replacement or further run is claimed in this report.

## Evidence

The [terminal receipt](ci-unsigned-attempt2-20261202/receipt.json) records all actual steps, runner identity, source binding, conversion result and diagnostic artifact metadata.

GitHub diagnostics artifact:

- ID15632827463, `HTTrail-ios-diagnostics-20`
- 7,652bytes
- SHA256 `aecc1e6de7533a04f3eae7b2b23acaba72900c50b9e23d2b080fd4358b3f20c1`
- Downloaded once; exact size and digest verified.
- Contains eight files: toolchain/build-setting/destination/project-list/file-inventory/lockfile diagnostics, a nested diagnostics ZIP, and conversion-verification.json. It contains no model package.

The full masked public job log and exact ZIP are retained separately; the final retention locator will be recorded alongside this receipt.

## Acceptance boundary

The applicable unsigned CI gate remains failed. The existing signed702 IPA and its successful internal TestFlight delivery are unaffected: no candidate source/model bytes were changed and no archive/export/upload was repeated. The UI task's scoped acceptance is also independent. Physical PacketTunnel acceptance still waits for the user's unavailable iPad.
