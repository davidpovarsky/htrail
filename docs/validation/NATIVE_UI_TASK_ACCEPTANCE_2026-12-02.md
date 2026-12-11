# Unified VPN UI — scoped task acceptance (2 December 2026)

**Recommendation: complete Asana UI task 1220968866517969.** The named interface, simulator screenshots and profile-decision criteria are supported by current source, the accepted Hebrew r3 results, explicitly reused transition evidence, and the two newly completed focused tests. Physical Network Extension acceptance remains a separate waiting-for-device gate.

The actual task asks for Local/Remote selection with an explanation, one primary connection control, separate tunnel/filter status, diagnostics, certificate/profile and IPv4/IPv6 information, Capture as an advanced tool, a documented one-profile-versus-two decision, and simulator screenshots of the states. It explicitly says simulator evidence does not prove physical Network Extension behavior.

## Criterion-to-evidence mapping

| Task criterion | Current implementation | Observed evidence |
|---|---|---|
| Clear Local/Remote choice and short explanation | `PurelineConnectionView` mode picker and `modeExplanation`; root connects the selected mode through the coordinator | Current r3 Hebrew remote/home and large-text local cases passed; the new connected/unverified screenshot visibly shows both mode options and the remote explanation |
| One primary connect/disconnect/retry control | `pureline.connection.toggle`, `primaryTitle`, `primaryDisabled`, `primaryAction` | Retained Nov28 transition test covers disconnected, connecting, disconnecting and reconnecting. Current r3 covers error/recovery. New Advanced test returns to the home and asserts exactly one hittable primary control |
| Tunnel and filtering status remain distinct | Separate `pureline.connection.phase` and `pureline.connection.filter` fields; filtering explanation does not infer verification from the tunnel | New `testConnectedTunnelAndUnavailableFilterRemainSeparate` passed and screenshot shows “VPN connected” alongside “Filtering could not be verified”; its Disconnect action then produces Disconnected |
| Diagnostics | `pureline.connection.diagnostics` opens `PurelineConnectionDiagnosticsView`, with separate local/remote statuses, refresh/server verification and traffic freshness | Current r3 Hebrew navigation/diagnostics case passed; retained Dec1 stale-statistics case and screenshot are supplementary, not rerun |
| Certificate/profile setup and IPv4/IPv6 | `pureline.connection.profiles`, separate local/remote setup instructions, local readiness sheet, explicit IPv4 route and unverified IPv6 wording | r3 local-setup iPad1/1 and Hebrew iPhone4/4 include prerequisite and large-text profile navigation. New screenshot visibly includes IPv4 default-route and IPv6 not-verified rows |
| Capture remains an advanced tool | Root `openAdvanced` presents `PurelineAdvancedToolsSheet` containing `AdvancedToolsTabView()` | New full-app Advanced test passed. Actual screenshot shows Capture and Compose tabs and Done in the sheet. The test closes it and returns to the sole main connection control |
| Consider one saved profile versus two, document decision | Existing lifecycle decision, “Why two saved profiles remain” | One profile was considered. Two existing saved profiles are retained because local proxy/CA setup and remote WireGuard settings/key references differ; one serialized coordinator owns transitions. No existing VPN profile, CA or key is deleted |
| Simulator and screenshots for the states | Explicit UI-preview fixtures display a simulation banner; production status paths remain separate | New two-case result, current r3 Hebrew results, retained Nov28 four transitions and supplementary Dec1 results are individually identified below. Their dates and denominators are not merged |

Source paths are `iosapp/WireGuardIntegration/App/PurelineConnectionView.swift`, `iosapp/Sources/PurelineRootConnectionView.swift`, `iosapp/WireGuardIntegration/App/PurelineVPNCoordinator.swift`, and `iosapp/WireGuardUITests/PurelineConnectionUITests.swift`. The decision is in [APP_VPN_LIFECYCLE_2026-11-28.md](APP_VPN_LIFECYCLE_2026-11-28.md).

## Two newly completed tests

On 2 December, exactly these two existing methods ran once with **test-without-building** against the retained r3 Debug products:

1. `PurelineConnectionUITests/testConnectedTunnelAndUnavailableFilterRemainSeparate()`
2. `PurelineFullAppConnectionUITests/testAdvancedCaptureRemainsSeparateFromPrimaryConnection()`

Result: **2 passed, 0 failed, 0 skipped**. The actual test bodies took 29.564 and 17.020 seconds; the complete managed invocation took 190.082 seconds including package-graph and simulator/test-host startup. It finished at **16:43:04 UTC / 18:43:04 Israel**, with terminal receipt and normal owned-simulator shutdown at 16:43:14 UTC.

The exact existing iPad simulator was `44906CD2-5060-4DBA-B692-4A2D1099645F`, iPad Pro 13-inch (M5), iOS27.0, arm64. It was verified shutdown before boot, used by this lane, and shut down normally after the test. No foreign simulator was changed.

Before and after the invocation, **168 source inputs** matched the r3 source manifest `670722813af9d98b16a8468820a97eaa791abf0013844aa9bdb9deab437ae15e`; the generated `iosapp/Info.plist` is explicitly excluded because the later Release packaging generated its build metadata. The application executable, actual Debug dylib, preview dylib and UI-test binary retained identical SHA256 values and mtimes. Both required method selectors were verified in the existing test binary before launch.

| Existing binary | SHA256 |
|---|---|
| Application executable | `5035df89390d20a38ccb70a915c01dbcc0ed6ceccbfad1441c915fe8a95bee5a` |
| Actual application Debug dylib | `69c6685f5cba8cb96eff6e0f99bc3e56279739daa89d0ceb1b89ebc0f6793916` |
| UI-test binary | `86224013d5234d9ae5dd6ac4482ff7b2a1860f902f354462048387684c7c04f1` |

No compile/link/sign actions appeared in the invocation log. No Xcode project generation, source edit, model inference suite, Release build, IPA export or upload was performed. The xcresult summary has no runtime warnings; raw simulator/UIKit/accessibility diagnostic notices remain in the unfiltered test log and are not erased.

## Actual screenshot review

Both exported screenshots were opened and visually inspected after test completion.

| Screenshot | SHA256 | Review |
|---|---|---|
| `144B4A78-7045-4800-BFCD-FAAD88F83494.png` | `c59ee95c2ffdaa876a2f37fcd60fc8fe1c31b495cb5820fdc254d8eef2317c56` | Simulation banner is visible. VPN connected, separate unverified-filter explanation, Disconnect, profiles/certificates, diagnostics, IPv4 default route and IPv6 not verified are readable |
| `A9FECA68-ABB7-4B65-9C80-1EF817762756.png` | `5896a1d6c175d122806f8a0a0ab037435f477d6b6840271c53be663e632e2d9a` | Advanced tools sheet contains Capture and Compose tabs and Done; the product home remains behind it. Capture traffic was not started or claimed as tested |

The source filenames, XCTest attachment identifiers and timestamps are in the compact receipt. The images and raw xcresult are preserved in the encrypted evidence object.

## Reused evidence and source boundaries

The current product source is `44843bf9c56437d553c3dbaa07cebc8438824f97`, included in published Release source `62efe47463c259e63f3df1f121f0e226ae2d6adb`. Seven relevant UI/localization/decision files were compared byte-for-byte against the root's integrated checkout at `cd79ef22cbdb977f316c804fe64abb7e9abbad2f`; all match. Each SHA256 is recorded in the receipt.

**Current r3, 2 December:** iPad local setup1/1 and Hebrew iPhone4/4 passed, with no skipped tests. The iPhone cases cover RTL/home/diagnostics, large text/local/profile access, error/recovery and local setup prerequisites. Actual r3 screenshots were inspected in the earlier [native UI report](NATIVE_HEBREW_UI_AND_RELEASE_READINESS_2026-12-02.md). Its raw receipt SHA256 is `944c529cac8bb4bc331cc84ec2e37ef27baf818710f6f95fe2f7165985c81106`. Its complete r1/r2/r3 evidence object is 33,394,390 bytes, SHA256 `ab0e743f4f59671bc641974d858d7ee9a9d7509c23bda86e18e775530fe01188`. The preceding failures remain recorded; they are not counted as passing tests.

**Retained Nov28 transition result:** source `ad70e8ed01ada17d0d39f12aaaebc24424933719`, `testTransitionStatesAreDistinctAndHaveOneCentralControl`, actual PASS and four screenshots for disconnected/connecting/disconnecting/reconnecting. This test was not rerun. The relevant `primaryDisabled`, `primaryAction` and `openAdvanced` blocks are byte-identical. `connectionSection`, `primaryTitle` and the Advanced sheet differ only by explicit literal localization wrappers after the recorded normalization. The existing English connection and full-app Advanced test classes are byte-identical. This is scoped behavioral/source reuse; the entire UI file is not claimed byte-identical to Nov28. The retained log, receipt and all four screenshots are included in the new evidence object.

**Supplementary Dec1 result:** source `7778ba3741ddfb1e1869cc771ddbe44bba6eb8a9`, iPad5/5 PASS, including English stale-statistics and retry plus three Hebrew methods. These are retained results, not new executions. A fresh source diff confirms no coordinator change since that source; the relevant view changes add the local setup identifier and navigation color-scheme handling, while the local setup payload/sheet has its separate current r3 coverage. The original Dec1 artifacts remain under `/Users/m1/builds/_artifacts/pureline-native-hebrew-20261201-conv2167`; they are not falsely described as members of the new object. The historical iPhone launch failure is not a passing result.

## Durable evidence

Compact receipt: [native-ui-criteria-20261202/receipt.json](native-ui-criteria-20261202/receipt.json).

New raw result:

`/Users/m1/builds/_artifacts/pureline-ui-criteria-20261202-convcab85`

Raw run receipt SHA256: `d3c730be77d6ee0f671a87c3327138483205ffe661b369d828a825821ef2b40f`.

Raw invocation log SHA256: `a08a43091fa2ff447f8ae6a54ca044039e2987cc173fbeacea0410d51eba475e`.

Durable object:

`dev_archive_crypt:evidence/Pureline/conv-cab85dc4595447eb8efc17881a36b56b/native-ui-criteria-44843bf/native-ui-criteria-44843bf-20261202.tar.gz`

The object is **4,020,899 bytes**, SHA256 **`2787ef570dfeaaaee8438cccb5b9e15b0b787a11d3e67f2ac0dbfb636f8d6eb5`**, with **VERIFIED_OFFLOAD_OK** at 16:48:31 UTC. A fresh extraction compared all **91 entries**, including file contents, modes, ownership, nanosecond mtimes, flags, symlink targets, xattrs and ACL entries. Local originals remain preserved.

## Remaining scope

This closes the named interface task only. The test fixtures explicitly state that no VPN is running in the preview. Physical PacketTunnel traffic, device installation, real network switching, IPv6 coverage, server quality/performance, landscape and VoiceOver are not inferred from these screenshots. The user reported the iPad unavailable; physical acceptance waits for the device. Root owns task completion and the broader release decision.
