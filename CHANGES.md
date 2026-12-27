# Changes

Every fix, addition or adjustment is written here in the same commit: what was, what changed, why, and what must not be
broken. Read the entries about an area before changing it. Nothing listed here is undone without the owner's approval.
Newest first. Bigger choices and rejected alternatives: `docs/DECISIONS.md`.

## 2026-12-27: No choice of where pictures are checked

Area: `iosapp/WireGuardIntegration/App` (settings, help, device and home pages, `PurelineVPNCoordinator.leaveLocalMode`),
`iosapp/Sources/PurelineRootConnectionView.swift`.

- **Was:** the connection settings asked whether pictures are checked on the server or on the device, and on-device mode had its
  own setup sheet, messages and rows.
- **Changed:** all of it left the interface. Pureline always connects to the server. A device left in on-device mode moves
  to the server by itself; if it is still filtering and has no connection file, it keeps filtering until it is turned off.
- **Why:** the owner: everything runs on the server now and the on-device layer is not being worked on, so the choice only
  confuses. "For now", so the on-device engine and its code stay in the app.
- **To bring it back:** the settings, setup sheet and messages are in commit 0537146.
- **Must not break:** the screen check is a separate feature and stays. A device must never be stuck in on-device mode, and
  filtering that was off must not turn on by the move.
- **Tests:** `testDeviceLeftInLocalModeMovesToTheServer`, `testLocalFilteringIsNotEndedWhenThereIsNoServerToMoveTo`, and
  `PurelineConnectionUITests`.

## 2026-12-27: The last old pages on the iPad are gone

Area: `iosapp/WireGuardIntegration/App/PurelineConnectionView.swift`, `PurelineHelpView.swift` (new),
`iosapp/Sources/PurelineRootConnectionView.swift`, `iosapp/WireGuardValidation/ValidationApp.swift`,
`.github/workflows/build-ios-testflight.yml`.

- **Was:** "Connection settings" was still the old home screen, with a second connect button, IPv4 and IPv6 rows and links to
  developer tools. "Something not working?" was a page of figures. In on-device mode, "On-device filter settings" opened the
  inherited dark developer workspace, also in released builds.
- **Changed:** the settings hold only the connection file and the certificate, and are locked while filtering is on. The help page says what to try and what is not filtered; figures for support
  are one level deeper, under "Technical details". The inherited workspace opens only in development builds with `-htInitialTab`, and the
  filtering test browser is compiled only into development builds.
- **Why:** the owner asked why old screens still appear in a product that moved to a clean, new interface.
- **Release:** the TestFlight workflow uses the `xcode-27` machine, and stops an upload without the iOS 27 SDK or without
  ScreenCaptureKit in the app. Build 1301 lost the screen check that way.
- **Must not break:** one on/off button in the app, on the device page. Importing a connection file, the certificate steps
  and the screen check stay reachable. The file cannot change while filtering is on. Delayed figures are marked as such.
- **Tests:** `iosapp/WireGuardUITests/PurelineConnectionUITests.swift`.

## 2026-12-27: Shorter and clearer texts in all apps

Area: the texts of the iPad, Mac, Windows, Android and Linux apps, and the few views that show them.

- **Was:** almost every title had a description that repeated it or explained the technology ("This usually takes a few
  seconds", "Images on websites are checked before they appear"), and the iPad's connection settings spoke of policies,
  handshakes and engines.
- **Changed:** descriptions that add nothing are gone, the rest is one short everyday sentence, and all apps use the same
  words. An empty description is not drawn. The iPad's device page no longer lists "connection: connected" and
  "filter: answering" under a title that says the same. Texts on the iPad keep their old English keys; the words shown are
  in both `Pureline.strings` files.
- **Why:** the owner found the descriptions unnecessary and generic while testing build 1301.
- **Must not break:** the rules in `docs/PLATFORM_APPS.md`, section "Wording". The warnings stay: pictures in WhatsApp, Mail
  and some apps are not filtered; on-device mode leaves some apps out; a working connection does not prove that every
  picture was checked; Android may show a picture for a moment; the screen is not saved or sent.
- **Tests:** the interface tests in `iosapp/WireGuardUITests` and `PurelineVPNLifecycleTests` check the new words,
  including the warnings.

## 2026-12-27: Leaving on the Mac when the VPN's state cannot be read

Area: `macapp/Sources/MacDevice.swift` (`disconnectAndWait`), `macapp/Tests/PurelineMacTests.swift`.

- **Was:** a failed read of the VPN's state counted as disconnected, so the app could tell the server to remove the device
  through a tunnel that was still running, and the answer never arrived. The test's stand-in VPN did not report a start,
  so its reconnection could fail unnoticed.
- **Changed:** only a confirmed disconnection counts. The stand-in reports a start, and the test checks the reconnection.
- **Must not break:** the server is told only outside the tunnel; if it cannot be told, the device stays joined.
- **Test:** `theServerIsNotToldWhileTheTunnelCannotBeRead`.

## 2026-12-27: The Mac checks fit the new tunnel engine

Area: `.github/workflows/pureline-mac.yml`, `docs/PLATFORM_APPS.md`.

- **Was:** the workflow prepared Go, which the Mac app no longer uses, and did not run when only the engine changed.
- **Changed:** it installs the Rust version the engine names, and runs on changes to the engine and its build script. The
  platform document now says correctly which apps ask around the tunnel, add their own routes and remove the certificate.
- **Also:** the tests against the real join service were skipped without a word, because its file was not there when they
  started. The workflow now waits up to 90 seconds and fails if the service is still missing.
- **Must not break:** a change to `Packages/PurelineTunnelEngine` or `scripts/build_tunnel_engine.sh` runs the Mac checks.

## 2026-12-27: All systems on one branch

Area: the whole repository; branch `feature/pureline-unified-20261226`.

- **Was:** the server, iPad and Mac, Windows, Android and Linux work sat on separate branches.
- **Changed:** they are merged here, with the full history of each: `parts` (server v16 and the division between
  processes), `gotatun` (which already held the opening), `windows-complete`, `android-complete` and `linux`.
- **Why:** a change that touches every system needs one base.
- **Conflicts, documentation only:** `docs/DECISIONS.md` keeps every entry of all branches. `docs/PLATFORM_APPS.md` keeps
  the Windows notes, and Android's newer text about a removed device instead of the older "Known gap".
- **Must not break:** work done before this file existed has no entry here. Read `docs/DECISIONS.md` and the system's own
  README before changing it.

## 2026-12-26: Devices divided between several proxy processes (NOT live)

Area: `server/pureline-devices/tunnel.py`, `server/pureline-relay-recovery/modal_relay.py`,
`server/pureline-smart-compat/downstream/pureline_addon_v2.py`.

- **Was:** one proxy process on one processor core for all devices. It was full at 20-25 active readers.
- **Changed:** `tunnel.py --parts N` gives each device, by its address, to one of N processes. The relay's places grow
  with `PURELINE_PARTS`, and `PURELINE_PART` gives each process its own summary file.
- **Why:** more cores did not help as long as there was one process.
- **Must not break:**
  - With one part the network, the relay's limits and the file names are those that run live.
  - A device always stays with the same process. Its level and its closed connections are kept there.
  - Answers carry their part's mark. Without it the kernel drops all of them when `rp_filter` is on.
  - `tear_down` removes every possible part, also after N was changed.
- **Tests:** `PartsTest` in `server/pureline-devices/test_devices.py`; the whole path with `RIG_CHECK=1` in
  `server/pureline-load/rig.py`.

## 2026-12-26: Two proxies starting together kept different keys (NOT live)

Area: `server/pureline-verdict-cache/downstream/verdict_store.py`.

- **Was:** the key file got its name before its content. A second process read it empty, deleted it and made its own, so
  the two could not read each other's saved answers.
- **Changed:** the key is complete before it gets its name, and opening the store is tried again for up to two seconds.
- **Must not break:** a damaged store is still replaced, and a locked or full one still raises an error.
- **Test:** `test_two_proxy_processes_start_together` in `server/pureline-verdict-cache/test_verdict_store.py`. It fails
  on the old code.
