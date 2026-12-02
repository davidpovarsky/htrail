# Hebrew native UI qualification and release readiness — 2026-12-02

## Result and source identity

The missing Hebrew iPhone coverage now passes: **4/4 tests** on iPhone 17 / iOS 27.0. The repaired local-setup presentation passes its focused iPad regression: **1/1 test** on iPad Pro 13-inch (M5) / iOS 27.0. Both results use source `44843bf9c56437d553c3dbaa07cebc8438824f97`, completed at **2026-12-02 14:59:05 UTC (16:59 Israel)**, with zero failures, skips or runtime warnings in the result summaries.

This is simulator UI evidence. Physical PacketTunnel lifecycle, Wi-Fi/cellular transitions, sleep/resume and real image filtering acceptance remain separate open gates. No new signed archive, IPA export or TestFlight upload was performed as part of these UI runs.

Canonical writer: `/mnt/development/projects/agent-workspaces/pureline-native-20261202-convcab85`, branch `codex/pureline-native-20261202-convcab85`. The source base was `49e56577a2383630515aac8502c61a5805b8d8b2`; earlier native localization commit `7778ba3741ddfb1e1869cc771ddbe44bba6eb8a9` remains in its ancestry.

Raw receipts, hashes, observations and archive record are in [the machine-readable evidence](native-hebrew-20261202/receipt.json). Source identity refers to the tested code commit, not this later documentation commit.

## Defects fixed

1. **Atomic setup-sheet payload — `944f346fd4e6fc62b86c1df853e4c9f4c1e2eb1d`.** `PurelineRootConnectionView` previously held an optional readiness object separately from the selected sheet destination and conditionally emitted the setup view. In r1, the failure accessibility hierarchy exposed only the profiles navigation and none of the setup form. The destination now carries `CaptureStartReadiness` as its associated value, so selecting the sheet provides its content in one state update. The existing `.sheet(item:)` flow, native navigation and actual readiness checks are retained.

2. **Accurate localized assertion — `44843bf9c56437d553c3dbaa07cebc8438824f97`.** After the product fix, r2 showed the complete setup form and real title `הגדרת סינון במכשיר`. The test still expected `הגדרת הסינון המקומי`, which is a different existing button label. The assertion now matches the existing localized navigation title. The five-second wait and every other prerequisite, accessibility and safety assertion remain unchanged.

Only the root connection view and the test literal changed in this two-commit fix. No bundle identifier, app group, entitlement, model, classifier threshold, dependency lock or signing asset changed.

## Exact test accounting

| Run | Source | Device / scope | Actual result |
| --- | --- | --- | --- |
| Dec 1 original | `7778ba3` | iPad, five previously selected Hebrew/English UI cases | 5/5 PASS; historical source-specific evidence |
| Dec 1 original | `7778ba3` | iPhone attempt | Failed before tests: storage wrapper timed out querying Xcode; no iPhone pass |
| Dec 1 v2 | declared `49e5657`, source staging failed | Dependent test incorrectly launched after failed prerequisite | Invalid attempt, terminated; never accepted as `49e5657` qualification |
| Dec 2 r1 | `49e5657` | iPad: RTL/navigation, large text, local setup | 2 PASS, local setup FAIL; exit 65 retained |
| Dec 2 r2 | `944f346` | iPad: only local setup | Form renders; title assertion FAIL; exit 65 retained |
| Dec 2 r3 | `44843bf` | iPad: only local setup | 1/1 PASS |
| Dec 2 r3 | `44843bf` | iPhone: full Hebrew connection suite | 4/4 PASS |

The four final iPhone tests cover system RTL and native navigation, error clearing after retry without claiming universal coverage, large text with reachable safety details/profile navigation, and certificate/VPN prerequisites in local setup. The iPad and iPhone tests run sequentially against one compatible mutable cache. Earlier tests are not represented as rerun on the latest source.

The retained r1 failure hierarchy is `iPad-attachments/194C4A25-50CE-4F32-A11A-18C8AB97D77F.txt` (SHA-256 `63a8c5b81bce25fc2e61eed1675b9259628f356351815bc9a567ab16a21b2fec`). The r2 hierarchy `iPad-attachments/40352202-9564-4A6B-9541-8231182D2DC0.txt` (SHA-256 `f6d58d13b56a1f892e05bfc829a0bc6ab4be670dfc5a7a344bfadb209dff9c5a`) contains both the actual setup navigation title and certificate prerequisite.

Actual screenshots were reviewed for iPad setup, iPhone setup, iPhone RTL home and iPhone maximum accessibility text. The prerequisites wrap on the narrow screen; maximum accessibility size uses scrolling, and the test confirms that safety information and profiles remain reachable. This is not a landscape or VoiceOver qualification.

## Build and source fidelity

Mac workspace: `/Users/m1/builds/pureline-wireguard-app-20261127`. Toolchain: Xcode 27.0 (27A266a); simulator runtime iOS 27.0. The reused cache profile is `native-prospective80-7405261`, managed by `mac-storage`.

A 169-entry source/configuration manifest was compared with the canonical Google worktree. **168 files matched before and after the final run**. The sole excluded comparison is `iosapp/Info.plist`, intentionally generated by XcodeGen and checked as generated metadata. This attestation is scoped to the selected source/configuration files; it is not a claim that every model/vendor binary was rehashed during the UI run. Final Release preparation must check its own complete inputs.

The recorded command uses scheme `HTTrailUITests`, Debug, pinned package resolution, `CODE_SIGNING_ALLOWED=NO`, the exact simulator destination and explicit test selection. Both English and Hebrew strings passed `plutil -lint`; generation preserved the resolved dependency lock.

Owned devices `44906CD2-5060-4DBA-B692-4A2D1099645F` (iPad) and `1121CCCF-A6B0-47F4-88B1-E2C96F4D2CE9` (iPhone) were shut down normally after the terminal results, preserving device data. The two older simulator identifiers requested for release were already absent in the live census; no foreign device or job was stopped.

## Signing and App Store Connect observations

Read-only observations used the existing Mac identity, profiles and authorized API credentials. No key, profile, account or identity was created, revoked or replaced.

| Observation | Verified state |
| --- | --- |
| Distribution identity, 14:42:34 UTC | One valid Apple Distribution identity for David Povarsky, team `NA6HPWARQ2` |
| Main profile | Pureline App Store, UUID `66173d4f-fc97-4ec5-b818-64cacdcf237f` |
| Extension profile | Pureline PacketTunnel App Store, UUID `178b87b6-ffd4-44af-87b9-9827606caa9a` |
| Profile expiry | Both 2027-09-07 07:25:00; distribution profiles, `get-task-allow=false`, no device list |
| App identity | `com.davidpovarsky.pureline`, extension `.PacketTunnel`, group `group.com.davidpovarsky.pureline` |
| ASC, 14:44:28 UTC | HTTP 200; app `6809383144`; latest build **602**, VALID, unexpired, IN_BETA_TESTING |
| Internal group, 14:45:31 UTC | HTTP 200 for David Internal and its builds; includes 602 VALID |
| Candidate 702 | Reserved only; not present in the observed build listing |

An initial combined beta-group filter returned HTTP 400. The supported app-group query and group-build relationship then returned HTTP 200 and confirmed membership; the initial failure is retained.

Original observation SHA-256 values:

- `signing-preflight.json`: `07491992936bff262b24b005de913cddaf70e9c4f2411d87c97730801eed21b7`
- `asc-readonly.json`: `688dc483b80ecd9bf9913b2beb1ff0ee5b6283843eb060cd652bca9b5c5508a5`
- `asc-beta-groups.json`: `0d674a007efe3858531ef8e01e737183f0663f41ccfa112f0d11e5c5bd3b2adf`
- Final r3 `receipt.json`: `944c529cac8bb4bc331cc84ec2e37ef27baf818710f6f95fe2f7165985c81106`

The coordinator supplies the exact integrated published source before the final Release build/archive. Existing signing readiness does not prove a newly integrated binary has compiled, passed physical acceptance or been uploaded.

## Retained raw evidence and restore

All three Dec 2 raw run directories, including failed and successful xcresults, logs, attachments, manifests, runner receipts, non-secret signing/ASC observations, and the two source patches are stored in one immutable encrypted object.

- Logical remote: `dev_archive_crypt:evidence/Pureline/conv-cab85dc4595447eb8efc17881a36b56b/native-ui-44843bf/native-ui-44843bf-20261202.tar.gz`
- Size: **33,394,390 bytes**
- SHA-256: `ab0e743f4f59671bc641974d858d7ee9a9d7509c23bda86e18e775530fe01188`
- Helper result: **VERIFIED_OFFLOAD_OK**, 2026-12-02 15:06:31 UTC.
- A fresh extraction compared all **380 entries**, regular-file SHA/size, symlink targets, POSIX mode/owner and native xattr digests. BSD tar preserved ACLs/xattrs. No local evidence was deleted.
- The initial local packaging attempt stopped before creating/uploading an archive because this Python lacks `os.listxattr`; the corrected metadata check uses macOS `/usr/bin/xattr`. That failed tooling attempt is retained separately.

Restore the immutable object with the existing authorized archive helper and exact SHA into a **new path**, then extract with `/usr/bin/tar -x -p --acls --xattrs -z -f ARCHIVE -C NEW_EMPTY_DIRECTORY`. Credentials and signing key material are not included.

Mac free space after offload was 116,400,177,152 bytes. The archive remains available locally as well as in encrypted storage. A shared Google Drive OAuth-client retirement notice was observed during the successful transfer; no account/configuration change was made in this work.
