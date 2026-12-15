# Final native app and PacketTunnel compilation — 2026-11-30

**The single authorized complete app build passed** on canonical source **8c8daa8b5d61d2c02e61696ccb58a80303f0df94**. The HTTrailiOS scheme built the app, EmbeddedImageFilter, ImageFilterCore and PacketTunnel for Debug arm64 iOS Simulator. Both shipping-bundle asset verifiers passed. This was an unsigned compilation gate; no simulator runtime test, model inference, signed archive, upload or new CI build occurred.

## Build and product identity

Xcode27.0 (27A266a), iOS Simulator SDK27.0. The generated project's package lock was preserved byte-for-byte, with automatic resolution and package updates disabled. HTTrailCore retained its required Swift5 mode. The actual retained app and PacketTunnel Mach-O binaries both report arm64.

| Artifact | SHA256 |
|---|---|
| App executable | 5035df89390d20a38ccb70a915c01dbcc0ed6ceccbfad1441c915fe8a95bee5a |
| PacketTunnel executable | 77972bfa19b7fc200e188ff6ad67f02087ba143df9487fdcfcc67321d23a8ed7 |
| Complete build receipt | 9bf16ff38b31bb716d3aa52d39c73ebac856fd07bb9d53c6c3035855b8e85a9d |
| Full source attestation | c62c3bfa701bb4e890b7b53b14b6a958107d05973392c5c4da96291109306376 |
| App bundle inventory | cff11ee0f0e6935c8df4d769aa1cb7588dfaf0d54bb3c9d7b1656dca63216b75 |

Execution started12:53:45 UTC and completed12:55:18 UTC. Xcode's result reports succeeded, zero errors and48 warnings. The warnings remain in HTTrailCore/WireGuard code and concern Sendable/async-lock/deprecation or ordinary compiler diagnostics; none references the new SVG adapter. No warning cleanup or language-mode migration was included in this frozen build. The full warnings and result are retained.

The source plan (SHA256228e0a5a31eeb318094d8ad133ce6b067e175982b913ba2c4054fd7acda95dec) binds223 runtime source/configuration files,180 Vendor files and existing symlink targets. Only the SVG compositor/preflight/rasterizer, project.yml and generated Info.plist differed from the prior staged app source. XcodeGen's generated Info.plist has a separately recorded actual hash and the unchanged Git-source hash; all other source and Vendor bytes matched before and after.

## Managed storage and ownership

The build used the existing managed native80 cache/profile, pinned package cache and existing WireGuard bridge. The declared incremental estimate remained0.75GiB and the OS reserve remained2GiB.

A prior live reading was below that admission requirement. One shared mac-storage quick maintenance pass completed with zero actions and no reclamation. Before the actual build, measured free space had independently recovered to **4,190,535,680 bytes**, and the managed wrapper admitted the build. No smaller estimate/reserve or manual/unowned deletion was used.

The lowest observed free space across the retained build/verification phases was **3,706,990,592 bytes**, above the2GiB reserve. Final build-receipt free space was3,707,375,616 bytes. These are shared-filesystem observations, not a measurement of isolated allocation or a guaranteed peak. The wrapper, compiler and verifier processes finished and were reaped; the final ownership check found no owned build process or native quality host remaining.

## Model and earlier quality evidence

Both app and PacketTunnel report the unchanged native source manifest SHA256 **5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db**, platform iphonesimulator and SDK270000. Fifteen classifier/source-asset files are byte-identical to the qualified native80 source. The static representation source remains51c3ef7f4923b538f7be9bc5fe63d3372e50d7ce2c811c6edfe431c63e9cba8c. No model, prompt bank, policy or threshold was changed.

Raw compiled-model manifests are distinct and retained:

| Bundle | Compiled manifest SHA256 |
|---|---|
| Qualified native80 host | 135c68eefcdc3015c97006b2849c6a08d7823a59e0f261d5300892fc14fe8dc7 |
| Complete app | 559a8ffd3850a276e765a21fa82237cd937f7bb7e69ff0d39564f30c2e6dee8a |
| PacketTunnel | 1a5728a6adabb8a549a2cd7cd3df780e0421036aa3a8631dccf01c547ff554d3 |

Static comparison verified all18 model-package files in each new bundle against the retained native80 binary. The app has13 byte-identical files and5 serialization-order-only differences. PacketTunnel has12 byte-identical files and6 serialization-order-only differences. All MIL and weight bytes match.

The retained comparator proves equality of JSON objects or exact unique field100 key/value records, with every byte outside those runs unchanged. Apple documents Metadata.userDefined as a string map at field100: https://apple.github.io/coremltools/mlmodel/Format/Model.html#metadata.

The first PacketTunnel comparison stopped because its earlier metadata selector required a coremltools-prefixed key. The NudeNet pipeline wrapper instead contains two metadata records named Confidence threshold and IoU threshold. The version2 proof is scoped to that exact resource/path and those two unique keys, validates their enclosing metadata framing, and proves both complete records and all surrounding bytes equal. No value or binary was modified. The failed original script/diagnostic and successful version2 report remain retained.

Equivalence reports: app **8acf3541e8d8109da8303dc2276b5d5446041690caccc28893472eec50fa3a48**; PacketTunnel version2 **4c8fac0a3dbbdf6224381de77029b53f75806771eb7d4ba442b26244eb85b4db**.

Native80 was never rerun. Its preserved483-file binary inventory matched every hash before and after this build, and its original result receipt and request-marker cleanup evidence stayed unchanged. The older native315 compiled manifest was also verified unchanged.

## Existing signing identity

The initial unscoped SentinelX identity query reported zero matching/valid identities even after the established unlock helper succeeded. The existing public distribution certificate was present, valid7September2026–7September2027, for teamNA6HPWARQ2.

The release602 report already documented this access-context behavior. Reusing its pinned SSH login, invoking the existing unlock helper in that same security session, and querying the explicit shared keychain returned **one valid existing identity**:644940FCF25D1730DBD1BF7596AEBA7229E2B8FD (Apple Distribution, David Povarsky, teamNA6HPWARQ2).

The safe future signing path is that same documented SSH security session plus explicit existing keychain selection (the prior workflow uses OTHER_CODE_SIGN_FLAGS and CODE_SIGN_KEYCHAIN). No identity/key/certificate/team/profile replacement is needed on the present evidence. Both the failed unscoped query and successful scoped query are retained with public metadata only. This readiness check did not sign an app or establish a new archive/upload/Apple-processing result.

## Retained artifacts and scope

Git evidence: tools/native-models/evidence/20261130-final-app-compile.

Mac protected artifact root:
 /Users/m1/builds/_artifacts/pureline-fixes-20261128/app-compile-8c8daa8b-20261130

The successful app, including PacketTunnel, is retained under retained-product-8c8daa8b/HTTrailiOS.app using an APFS clone. All121 entries match the complete build inventory. The xcresult remains under attempt01/Build.xcresult. Only bounded metadata/source/log evidence was transferred to Oracle:325,190 compressed bytes,5,427,183 expanded bytes, with a verified archive manifest.

This completes the requested native compilation/integration gate. It does not close failed remote quality, physical-device Network Extension, endurance or other parent release gates. No signed release or new TestFlight build is claimed.
