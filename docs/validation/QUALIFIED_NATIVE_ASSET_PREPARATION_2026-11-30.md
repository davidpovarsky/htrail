# Exact qualified native asset preparation — 2026-11-30

## Result and scope

The existing common model-preparation script now stages the already-qualified
supplemental source package before Xcode project generation. This closes the
identified missing-asset preparation path for a fresh checkout. No GitHub
workflow file, trigger, native source, model, prompt bank, threshold, entitlement
or signing identity changes.

Source/static checks and all 11 tiny dummy-file test methods passed. No full
preparation, model execution, conversion, Xcode build, application test suite, CI dispatch,
archive signing or TestFlight upload was performed for this change. The
successful Debug Simulator app/PacketTunnel build remains the separate
8c8daa8b5d61d2c02e61696ccb58a80303f0df94 receipt; this change does not establish
a fresh GitHub or device build.

## Why the hook is required

iosapp/project.yml requires
GeneratedNativeModels/PurelineYOLOXNanoDecoded416.mlpackage in the application,
PacketTunnel and runtime test host. That generated directory is intentionally
git-ignored. The existing scripts/prepare_image_filter_models.sh prepared
MobileCLIP/NudeNet but did not stage the supplemental package. The qualified Mac
workspace had the exact package already staged, explaining its successful build.

All three existing build workflows call that same preparation script. The
change appends one call to scripts/prepare_pureline_native_assets.py; their
MobileCLIP/NudeNet preparation is unchanged. No workflow environment mapping,
new secret, repository variable or workflow-scoped token is required.

## Qualified source identity

The unchanged native source manifest is
iosapp/ImageFilterIntegration/Resources/PurelineNativeSourceManifest.json,
SHA-256 5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db.

The source package was qualified at conversion source
905263d1e4c9aa6a5ae173668929bea03fb65608, using YOLOX source
419778480ab6ec0590e5d3831b3afb3b46ab2aa3 and checkpoint
cd28f55fbbc1829f99d9ac9b38a16d259a22889739c8728ea877610201feff7b.
The retained conversion receipt is
tools/native-models/evidence/20261128-yolox-native-v2/actual-ff3db5b/numeric/conversion-v2/receipt.json.
The existing converter performs model forwards and is not a byte-reproduction
contract. This preparation change does not rerun it.

| File within the package | Bytes | SHA-256 |
| --- | ---: | --- |
| Data/com.apple.CoreML/model.mlmodel | 167,247 | 530539728fa65ecf4b7a41b74536587e31a70cbb54e24eea5c216d24b44a794b |
| Data/com.apple.CoreML/weights/weight.bin | 3,674,688 | 9a3d7dc1dd225fdab8d953cc9f8c3350a6d29efa0a7dab708a6c82d85ef7b009 |
| Manifest.json | 617 | eda40b7827dfb6c3d551164374445e62c0a2254850da2da6b560b7cef41bd22e |

All three existing files were read from
/Users/m1/builds/pureline-yolox-coreml-20261128/conversion-v2/PurelineYOLOXNanoDecoded416.mlpackage.
Their complete inventory, lengths and hashes matched the pinned manifest before
and after packaging. No source file was modified.

## Published source resource

The bounded archive is
pureline-yolox-nano-decoded416-source-v2.zip, 3,843,206 bytes, SHA-256
8f467df5c62fa64633d4d11cc6b731c5bc7555a4879c798bc63968c1dcda58a0.
It contains exactly the three files above, rooted at
PurelineYOLOXNanoDecoded416.mlpackage/, with ZIP_STORED encoding, fixed
1980-01-01 timestamps and regular-file mode 100644. The archive is below the
authorized 5 MiB limit. Mac free space was 2,309,574,656 bytes immediately before
packaging and 2,305,724,416 afterward, above the unchanged 2 GiB reserve.

Root published the existing bytes as a build-resource prerelease:

- Release: 463435210, tag pureline-native-assets-20261130.
- Target: 8c8daa8b5d61d2c02e61696ccb58a80303f0df94.
- Prerelease: true; creation requested latest=false.
- Asset ID: 812873337.
- Official API: https://api.github.com/repos/davidpovarsky/htrail/releases/assets/812873337
- Public release: https://github.com/davidpovarsky/htrail/releases/tag/pureline-native-assets-20261130
- GitHub reports immutable=false. Integrity comes from the committed numeric
  asset ID, exact archive size/hash and exact source-file hashes, not a claim of
  immutable hosting.

The root's independent unauthenticated public download completed at
13:49:13 UTC with HTTP 200, final host
release-assets.githubusercontent.com, application/octet-stream and the same
3,843,206-byte archive hash. The signed redirect URL was not retained.
The preceding SCP attempt to a private /srv parent failed before copying any
file; root preserved that failure and used a new ubuntu-owned staging directory
without weakening permissions.

The original Mac archive and receipt remain at
/Users/m1/builds/_artifacts/pureline-fixes-20261128/qualified-yolox-ci-20261130.
Root's Oracle publication workspace is
/mnt/development/projects/pureline-resource-staging-20261130.
Only small metadata receipts, not the ZIP/model binary, are committed here.

## Admission, transfer and installation behavior

The helper uses the fixed davidpovarsky/htrail release-asset API and defaults to
asset 812873337. An explicitly supplied asset ID must be a positive numeric
value and use the same repository. It never accepts an arbitrary download URL.
Public access works without credentials. An existing GH_TOKEN may optionally
authenticate the fixed API request; authorization is removed from redirected
requests, including redirects to the allowed GitHub asset hosts.

The transfer accepts the official API's binary 200 or validated HTTPS redirect
path, bounds redirects and bytes, and enforces a 60-second cooperative deadline
around 15-second transport/read timeouts. This is not a preemptive 60-second
cancellation guarantee during a synchronous read. The helper has no retry,
conversion, model execution or signing path.

Before extracting anything, the helper verifies the exact archive length and
SHA-256. It then checks the exact three member names, regular-file types,
ZIP_STORED encoding, member lengths and each pinned source hash. Missing, extra,
duplicate, traversal, symlink, compressed or altered members are rejected.
All payloads pass before files are materialized in an invocation-owned temporary
directory. Existing pureline_native_assets.stage performs the final complete
raw-asset checks and atomic installation. An existing nonmatching destination
is rejected and preserved; a matching existing package is revalidated and reused.

For an existing verified local witness, no download is necessary:

    python scripts/prepare_pureline_native_assets.py \
      --yolox-package /absolute/path/to/PurelineYOLOXNanoDecoded416.mlpackage

The helper also accepts --archive for the exact pinned local ZIP. These
explicit local modes retain the same source-byte checks.

## Actual verification

Evidence is retained in
tools/native-models/evidence/20261130-ci-native-assets.

source-and-dummy-controls.json records Python AST parsing, shell syntax,
authored whitespace, unchanged workflow files, unchanged native product inputs
relative to 8c8daa8, and the unchanged native source manifest.

All 11 dummy test methods passed at 13:50:34 UTC (0.17 seconds process elapsed).
They cover archive pin/size and exact valid extraction; missing, extra,
duplicate and unsafe paths; symlink/type/compression/size/hash failures; fixed
repository/numeric IDs; redirect host checks and authorization removal;
mocked public and authenticated transfers; incomplete, oversized and expired
transfers; and the real existing atomic stager on tiny dummy files, including
preserving a damaged pre-existing destination.

Every unmocked socket creation was forbidden. Actual model and network calls
were zero. Invocation-owned temporary files were empty and removed at completion.
These dummy controls do not claim new model quality or platform acceptance.

The committed publication evidence comprises byte-preserved
archive-receipt.json, publication-readback.json and public-download-receipt.json.
Source hashes bind the helper, dummy controls and common preparation script.

## PR and release limits

The original PR3 head 2e5eeb99cc5a246fa7d65b2f2e7b78864396f377 and main
3080871a39489ce7f2c0ca4d6356991640788a90 are ancestors of the reviewed integration
217c00025ae2d97d4bde8c99f24cf7d794ad9fd2; subsequent 33e9bfe changes were
documentation/evidence only. Native product paths remained identical to the
qualified 8c8daa8 build. This later delta changes preparation scripts only.

No repository workflow declares release/published/prereleased events or tag-push
builds. Existing automatic push paths are restricted to main; TestFlight/App
Store distribution remain manual. The resource prerelease is not an app release.

PR3 remains a draft. A final [skip ci] head may prevent duplicate push/PR
workflows, but skipped checks do not satisfy required CI:
https://docs.github.com/en/actions/how-tos/manage-workflow-runs/skip-workflow-runs
Remote quality, performance, public browsing, physical-device acceptance and
shared-host/global OOM gates remain open. No signed archive or release claim
follows from this source-preparation repair.
