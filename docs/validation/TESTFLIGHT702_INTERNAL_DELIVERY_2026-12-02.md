# Build 702 — internal TestFlight delivery (2 December 2026)

**Result: PASS for internal candidate delivery.** App Store Connect accepted version **1.0 (702)** as **VALID / IN_BETA_TESTING** and the existing **David Internal** group explicitly contains the build. The existing signed IPA was validated and uploaded once. No second archive, export or upload was performed.

This report advances the earlier [signed-candidate checkpoint](NATIVE_SIGNED_RELEASE702_CANDIDATE_2026-12-02.md), whose no-upload statement remains an accurate historical snapshot. It does not claim physical Network Extension acceptance or execution of the separate GitHub signed workflow.

## Exact candidate

| Item | Verified value |
|---|---|
| Published source | `62efe47463c259e63f3df1f121f0e226ae2d6adb` |
| Source tree | `b286bba6c44a505cc5a5478f5608647a740342fa` |
| App / extension | `com.davidpovarsky.pureline` / `com.davidpovarsky.pureline.PacketTunnel` |
| ASC app | `6809383144` |
| Version / build | 1.0 / 702 |
| IPA bytes | 179,405,588 |
| IPA SHA256, before and after | `75bab653a733a01b8669646adfd73b0c0395bf8bbd75f73dc542c26e00ae5a1c` |
| ASC build and delivery UUID | `431972fa-be9a-46b1-8a88-93b6b61c4dbf` |
| Existing beta group | David Internal, `e40e239d-da2c-4fdb-b330-9a62085930ca` |

The local candidate's archive, arm64 architecture, strict signatures, entitlements, embedded profiles, dSYM UUIDs, and original model resources were already qualified in the linked signed-candidate report. The delivery used those unchanged bytes and the existing trusted-Mac signing configuration.

## Delivery evidence

All timestamps below are UTC; add two hours for Israel on this date.

| Operation | Observed result |
|---|---|
| Fresh prevalidation check, 15:55:35 | Exact app/version/IPA; 702 absent; existing 602/601/501/401 list and internal group verified |
| Apple validation, 15:57:01 | altool 27.0.5 (2.1), exit 0, `VERIFY SUCCEEDED with no errors`, 84.970 seconds |
| Fresh preupload check, 15:57:58 | 702 still absent; same exact candidate and existing group |
| One upload, 16:01:31 | exit 0, `UPLOAD SUCCEEDED with no errors`; full invocation 212.991 seconds; Apple reported 179,405,588 bytes transferred |
| Bounded processing watcher | One watcher, 1,200-second deadline; read-only ASC polls 30 seconds apart |
| Final ASC read, 16:19:52 | Poll 36: VALID, expired=false, version 1.0, IOS, internalBuildState=IN_BETA_TESTING |
| Existing group readback | HTTP 200, exact 702 candidate associated with David Internal |
| Terminal delivery, 16:19:55 | PASS; upload and watcher processes terminal |
| Evidence retention, 16:21:47 | VERIFIED_OFFLOAD_OK and exact metadata/content restore check |

A durable exclusive-created upload claim limited the uploader to one invocation. The first 35 ASC reads did not show the candidate; this delay was preserved rather than treated as an error or a reason to upload again. The existing group has `hasAccessToAllBuilds=true`, so no group mutation or invitation was necessary.

One supplementary read-only altool delivery-status request reached its 90-second timeout. Its sanitized receipt remains part of the retained evidence. It did not trigger an upload retry or alter the successful ASC conclusion. Protected arguments were omitted from the retained diagnostic; the evidence-sensitive-value scan passed.

## Retention and audit

The compact machine-readable receipt is [testflight702-20261202/receipt.json](testflight702-20261202/receipt.json). Full raw receipts, redacted Apple logs, the complete ASC snapshots, and the group readback remain under:

`/Users/m1/builds/_artifacts/pureline-testflight-702-62efe474`

| Artifact | SHA256 |
|---|---|
| Terminal delivery receipt | `d132338cee851b8370ca90f8a07bd5dc666e5147d451797ad87032271ddb2476` |
| Validation receipt | `f705064a839fbf8c9c1f8c753601f945c9dfb2281770533ee7264cd00be6fb93` |
| Validation log | `fb441d531669013f229a32e3785cff2b87d9687d9e7a4633a1ea1711963ec9cb` |
| Upload log | `c694d5d9714505899ee42c7f9141a05cc6c96bea7cc52a57c82139b382b1db9a` |
| Retained delivery evidence, 32,702 bytes | `0ef9440b6190ff539eaf32bddbd3e55ff445bd4f3fd23f69aac9bdc77faf3abc` |

Durable object:

`dev_archive_crypt:evidence/Pureline/conv-cab85dc4595447eb8efc17881a36b56b/testflight702-62efe474/testflight-evidence-702-62efe474.tar.gz`

The retention receipt records 59 source files and 61 restored entries, exact content and metadata equality, `restore_verified=true`, and `local_deleted=false`. The original signed archive, IPA and prior evidence remain preserved under their earlier separately verified objects.

## Applicable unsigned CI checkpoint

The genuine PR workflow is [run 46922112668](https://github.com/davidpovarsky/htrail/actions/runs/46922112668), `build-ios-unsigned.yml`, event `pull_request`, source `60521c1ed99c6d2314ba475d8c5a5fe6757f8f47`. Its source is distinguished from the signed candidate source above.

Attempt1 ended at 16:19:47 UTC with run conclusion failure and job143606308190 cancelled. The job had runner_id=0, an empty runner name and zero steps. The public GitHub check annotations say the hosted job was not acquired after multiple attempts and identify macOS arm64 capacity constraints. This is a runner acquisition failure, with no checkout or compile executed.

Root verified the unchanged PR/run source and terminal state, then issued one targeted job retry at 16:36:43 UTC. As observed at **16:52:30 UTC**, the workflow remained queued; the API still returned `run_attempt=1` and latest jobs `[]`. A new attempt/job identity and a build result were therefore not claimed. The native lane only observed it and issued no retry, cancellation or dispatch.

See [CI checkpoint](testflight702-20261202/ci-checkpoint.json) and the exact [public annotation receipt](testflight702-20261202/ci-check-annotations.json). This dated snapshot does not satisfy the CI gate; any later outcome requires its own receipt.

## Acceptance boundaries

Internal TestFlight delivery is complete. The user reported that the iPad is currently unavailable; physical VPN/PacketTunnel acceptance therefore waits for the device. No simulator or ASC result substitutes for that test.

The historical Asana task additionally requests the GitHub signed workflow `build-ios-testflight.yml` with `upload_to_testflight=true`. That workflow was not executed by this trusted-Mac delivery; the composite task remains open. Applicable unsigned CI is recorded separately with its exact source and actual outcome. Neither a queued job nor a hosted-runner acquisition failure counts as a compile.

The server performance, quality and stability lanes remain separate, root-owned acceptance gates. No external beta review, App Store submission or public release was made here.

Asana task `1220441940127638` received the terminal evidence comment `1221101423227785` at 16:40:55 UTC.
