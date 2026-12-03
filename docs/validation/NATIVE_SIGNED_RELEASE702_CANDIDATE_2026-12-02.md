# Signed Pureline 1.0 (702) candidate — 2 December 2026

## Result and scope

**PASS: one managed signed iOS device Release archive, local App Store IPA export, bundle verification and verified retention.** The candidate is bound to published commit `62efe47463c259e63f3df1f121f0e226ae2d6adb`, tree `b286bba6c44a505cc5a5478f5608647a740342fa`. This report records the completed pre-upload checkpoint. Apple validation, ASC upload/processing, tester delivery and physical-device acceptance have not been performed for 702 at this checkpoint.

Archive and export completed at **2026-12-02 15:33:29 UTC (17:33:29 Israel)**; retention completed at **15:43:30 UTC (17:43:30 Israel)**. The archive compilation ran once, took 141.406 seconds and returned exit 0. Export took 10.712 seconds and returned exit 0. No UI suite, classifier corpus or duplicate compile was run during this release step.

The compact machine receipt is [native-release702-20261202/receipt.json](native-release702-20261202/receipt.json). The preceding Hebrew UI result and exact fixes are in [NATIVE_HEBREW_UI_AND_RELEASE_READINESS_2026-12-02.md](NATIVE_HEBREW_UI_AND_RELEASE_READINESS_2026-12-02.md).

## Exact source and inputs

| Input | Verified binding |
|---|---|
| Published source | `62efe47463c259e63f3df1f121f0e226ae2d6adb` |
| Published tree | `b286bba6c44a505cc5a5478f5608647a740342fa` |
| Equivalent local integration | `0f31f9cfff7dd0dfb4e83edf8d72b59f7a4f131f` |
| Main Apple input files | 198/198 exact before and after archive; generated Info.plist is separately verified |
| Classifier Vendor | 180/180 files exact, commit `5291eedb9b46fa978e36ccec4f5504b017afe809`, tree `7f0ddc0dec306c49eb89925fcb5d68aee6893045` |
| Apple WireGuard Vendor | 228/228 blobs exact, commit `2fec12a6e1f6e3460b6ee483aa00ad29cddadab1`, tree `ebaa103174a51e5738124bbf7dd064c33f3ad313` |
| Native source manifest | `5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db` |
| Main input manifest | `f1d21c44155be7cded07ac5bf32a801b646e6aecedd9d50462ad411c7efc0933` |
| Archive source binding | `PurelineSourceBinding.json`, SHA256 `ea959c2c358672ecc25ee4be51e0db73f56918a0d43f95744efc573c65bb5451` |

The published commit/tree was independently read from GitHub. The existing Mac source directory has no repository metadata, so source equivalence was established with complete relevant tracked-input manifests, including the two pinned Vendor trees, rather than a claimed local Git HEAD. No unexpected Swift, C or header source was present in the compiled source folders. The WireGuard tree was compared against the exact official mirror commit matching the canonical submodule pin.

The existing qualified YOLOX package and all nine raw CoreML package files plus the prompt bank retained their qualified hashes. Asset preparation reported `reusedExactPackage=true`. No model download, conversion, inference or threshold change occurred. The existing dependency cache and Go 1.26.5 were reused.

All eight root SwiftPM pins remained unchanged. The generated Xcode lock includes the reviewed SwiftDraw/FlyingFox dependencies and matches the previously tested Hebrew r3 lock exactly:

- Root lock SHA256: `fa869fcaf1ce81c2850bb0b303ca12ab9ea409b8304f32b153623f411ec2195c`.
- Generated Xcode lock SHA256: `fd47bc68ef12e8f693408abee226f124a0fb6f8698421558a5e2a37c263fd6ff`.
- The dedicated SVG dependency-pin verification passed.

## Signing, bundles and symbols

Xcode **27.0 (27A266a)** produced a **Release arm64 iOS device** archive using the existing Apple Distribution identity, team `NA6HPWARQ2` and existing manual profiles. The project retains its intended Swift 5 core language mode. The complete compiler log is retained; this report does not claim that all warnings were eliminated.

| Check | App | PacketTunnel |
|---|---|---|
| Bundle identifier | `com.davidpovarsky.pureline` | `com.davidpovarsky.pureline.PacketTunnel` |
| Version / build | 1.0 / 702 | 1.0 / 702 |
| Architecture | arm64 | arm64 |
| Profile | Pureline App Store | Pureline PacketTunnel App Store |
| Profile UUID | `66173d4f-fc97-4ec5-b818-64cacdcf237f` | `178b87b6-ffd4-44af-87b9-9827606caa9a` |
| Profile expiry | 2027-09-07 07:25 UTC | 2027-09-07 07:25 UTC |
| Binary/dSYM UUID | `24A09514-545F-3C17-AFB5-5A3B5A5FB678` | `49FB96A7-DD84-3DC9-A250-35D0CCF10BA9` |
| Embedded models | 3; 81,871,151 compiled bytes | 3; 81,871,151 compiled bytes |

Archive and extracted exported IPA each passed `codesign --verify --deep --strict --verbose=2`. Profile/application identifiers, signing team, the shared group `group.com.davidpovarsky.pureline`, packet-tunnel-provider entitlements and `get-task-allow=false` were checked. Both binary UUIDs match their retained dSYMs. All four bundle asset-verifier invocations passed with zero inference calls.

The export options reproduce the existing checked-in signed TestFlight workflow's manual App Store export settings; their source provenance is retained in `export-options-source.json`. ExportOptions SHA256 is `a0e8a1d26063ee99e44458d07fcf15d07f98d8f6a5a63ef261b729dda308c912`. No identity/profile was created, revoked or replaced.

A fresh ASC read before the build confirmed that 702 was absent. Historical 602 remained the previously verified processed internal build. A further collision check is required immediately before any authorized 702 upload.

## Candidate artifacts and retention

Mac output directory: `/Users/m1/builds/_artifacts/pureline-release-20261202-convcab85`.

| Artifact | Size | SHA256 |
|---|---:|---|
| `export/HTTrailiOS.ipa` | 179,405,588 bytes | `75bab653a733a01b8669646adfd73b0c0395bf8bbd75f73dc542c26e00ae5a1c` |
| Metadata-preserving `Pureline-702-62efe474.xcarchive.tar.gz` | 202,670,919 bytes | `e88d9f8d43abba9552b97861c617e9ada68e4a6f286915ce917edc350fe2de3a` |
| `release-evidence-702-62efe474.tar.gz` | 699,177 bytes | `fa1e4d5456de88ed1933ffe08144c9a479ede46c7d28f52a528ffa9f584b12ac` |
| Raw `release-receipt.json` | Recorded in retained evidence | `d733a7147ca2baacf832c1b1a9133598b936326b4664c0b8923c057a48f4f2d8` |

The raw archive is `Pureline-702-62efe474.xcarchive`, with 195 regular files totaling 338,941,246 bytes. The archive container preserves its 297 total entries. A fresh extraction matched paths, regular-file hashes, modes, UID/GID, nanosecond modification times, symlink targets and extended-attribute digests. The raw-evidence container passed the same restoration comparison for its 66 entries.

All three immutable encrypted objects returned **VERIFIED_OFFLOAD_OK** with exact size/hash and `local_deleted=false`:

- `dev_archive_crypt:archives/Pureline/62efe47463c259e63f3df1f121f0e226ae2d6adb/build702/Pureline-702-62efe474.xcarchive.tar.gz`
- `dev_archive_crypt:IPA/Pureline/62efe47463c259e63f3df1f121f0e226ae2d6adb/build702/HTTrailiOS.ipa`
- `dev_archive_crypt:evidence/Pureline/conv-cab85dc4595447eb8efc17881a36b56b/release702-62efe474/release-evidence-702-62efe474.tar.gz`

Retention controls and receipts remain at `/Users/m1/builds/_artifacts/pureline-release-702-62efe474-retention`. The archive source-entry manifest SHA256 is `6c5a911fd0bafa46e62252170d6f0921cf3cea65cbdc7c1ddfd086b4f679de0d`. A bounded sensitive-value scan of 50 closed evidence/export-metadata files found no actual ASC credential values or private-key markers. Credential stores, signing keys and environment configuration were excluded. Existing and new local artifacts remain preserved.

## Retained execution corrections

Two wrapper failures are retained openly in the evidence:

1. The initial preflight incorrectly required the root and generated Xcode lockfiles to be byte-identical. The generated file legitimately includes the already-reviewed SVG dependencies. Before any archive compile, the check was corrected to preserve all root pins, require the exact tested generated lock and pass the SVG pin verifier.
2. The archive compiled successfully, then a result reader accessed the native compiled manifest's platform at the wrong JSON level. The verifier was corrected to read `build.platform`, and verification/export resumed against the already-successful archive. No archive recompilation occurred.

Both earlier receipts, driver versions and logs are retained. These are verification-tooling corrections; they do not conceal a failed product compilation.

## Internal delivery and remaining acceptance

At this checkpoint the integration owner has explicitly held upload pending reconciliation. The reviewed repository guidance and signing skill contain **no rule requiring physical acceptance before internal TestFlight candidate delivery**. The signing skill requires project/build authorization, absence of a duplicate, and verification of exact app/version/build plus ASC processing. It separately states that successful upload does not prove processing or physical acceptance. [DEPLOY](../DEPLOY.md) permits an already-signed IPA from another trusted build path.

The release Asana task (`1220441940127638`) retains an additional historical CI/workflow completion requirement: running `.github/workflows/build-ios-testflight.yml` with `upload_to_testflight=true`. This managed-Mac result does not establish that GitHub workflow executed. That task criterion needs explicit reconciliation by the integration owner; it is distinct from a physical-device prerequisite.

After authorization, the existing exact IPA can undergo Apple validation and internal delivery without a rebuild. The following remain separate, truthful gates:

- Apple validation, upload, final ASC processing status and David Internal association for 702.
- Physical installation, system VPN permission, real PacketTunnel start/stop, direct UDP, Safari/cross-app browsing, effective OFF, reconnect and sleep/wake. No connected physical endpoint was available in this lane.
- Remote-server quality/performance and wider public-browsing acceptance owned by the other lanes.
- Any explicitly required GitHub CI/workflow result, final merge and product release decision.

The earlier Hebrew UI evidence is simulator evidence. Neither that UI result nor this signed candidate establishes physical VPN acceptance. This report authorizes no App Store review or public release.
