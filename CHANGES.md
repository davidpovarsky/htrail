# Changes

Every fix, addition or adjustment is written here in the same commit: what was, what changed, why, and what must not be
broken. Read the entries about an area before changing it. Nothing listed here is undone without the owner's approval.
Newest first. Bigger choices and rejected alternatives: `docs/DECISIONS.md`.

## 2026-12-27: The iPad check can run on an Intel Mac

Area: `scripts/build_tunnel_engine.sh`, `rust-toolchain.toml` of the tunnel engine, `pureline-ipad.yml`.

- **Was:** the iPad check waited hours for a free Mac with an Apple chip, and GitHub dropped it each time.
- **Changed:** it runs on GitHub's Intel Macs, and there the engine is also built for the Intel simulator. The simulator is slow there, so
  the test of the app list waits longer for a choice to show.
- **Must not break:** devices, Macs and Apple chip simulators get the same engine as before.
- **Tests:** the `Pureline iPad` workflow.

## 2026-12-27: The iPad lock screens have their own test, and the Windows check finds the network card again

Area: `App/Join/PurelineDevice.swift`, `PurelineConnectionUITests.swift`, `pureline-ipad.yml`, `windowsapp/Tests/common.ps1`.

- **Was:** the iPad check tested the lock's rules but never opened its screens. A preview used the device's real keychain. The Windows check
  stopped before the lock on machines where `Get-NetIPConfiguration` fails.
- **Changed:** `PurelineLockUITests` locks, tries a wrong code and opens, and keeps pictures. A preview remembers only in memory, the approval too. The Windows
  check finds the network card by its default route. Neither released app changes.
- **Must not break:** a preview, which exists only in debug builds, may not read or clear a real lock.
- **Tests:** `PurelineLockUITests`; `Tests/check_local.ps1`.

## 2026-12-27: Family choices for iPad and iPhone without MDM

The unreleased filtering code cannot lock the system VPN switch. [Parent setup and recovery](docs/MANAGED_IPAD.md)
now distinguish Screen Time from Mac supervision. The Hebrew guide for parents is `docs/PARENT_GUIDE_IPAD.he.md`, and the lock
screen names Screen Time. `iosapp/managed_profile.py` temporarily generates a
password-protected profile blocking app removal and Settings erase. Keep VPN repair, certificate installation,
Screen Time and updates available. `iosapp/test_managed_profile.py` checks the profile and password handling.

## 2026-12-27: The Mac tests can run on a Mac without a signed-in screen

Area: `macapp/Tests/run_direct.sh`, `DirectRunner.swift.txt`.

- **Was:** the tests ran only on GitHub's Macs, which dropped the run without a free machine. On the build Macs Xcode's test service is missing.
- **Changed:** a small program inside a copy of the built app loads the test bundle and runs all of it against the real join service.
- **Must not break:** the run fails without the summary line, because a run that finds no tests also ends with 0. `.txt` keeps the program out of
  the test target, where its top-level code would not compile.

## 2026-12-27: The Mac app fits TestFlight, and works on a 10.0.0.x home network (in TestFlight since 2026-12-27, Mac build 1)

Area: `macapp/project.yml`, `macapp/Resources/Assets.xcassets`, `MacHomeView.swift`, `App/Join/PurelineJoinService.swift`, `App/Join/PurelineDevice.swift`.

- **Was:** the app had no sandbox and no icon, so TestFlight would refuse it. The name server 10.0.0.53 had no route of its own, so on a home network
  of 10.0.0.x, common with Israeli routers, lookups could go to the home router. The row for apps that cannot be filtered led to an error, because
  the live server does not have that list yet.
- **Changed:** a sandbox with only network access and reading a file the person picks, the iPad's icon in the Mac's shape, a route for the name
  server (iPhone and iPad get it too when they join with a code), and a row that appears once the server gives the list.
- **Must not break:** a direct download needs a system extension: Apple allows a tunnel inside the app only through TestFlight and the App Store (TN3134).
  Approving the certificate works inside the sandbox by Apple's own sandbox rules; it was not yet tried on a real screen.
- **Tests:** `answerBecomesAFullProfile` and `joinReadLevelAndLeave` in `PurelineMacTests.swift`.

## 2026-12-27: The Mac app fits TestFlight, and works on a 10.0.0.x home network (NOT released)

Area: `macapp/project.yml`, `macapp/Resources/Assets.xcassets`, `MacHomeView.swift`, `App/Join/PurelineJoinService.swift`, `App/Join/PurelineDevice.swift`.

- **Was:** the app had no sandbox and no icon, so TestFlight would refuse it. The name server 10.0.0.53 had no route of its own, so on a home network
  of 10.0.0.x, common with Israeli routers, lookups could go to the home router. The row for apps that cannot be filtered led to an error, because
  the live server does not have that list yet.
- **Changed:** a sandbox with only network access and reading a file the person picks, the iPad's icon in the Mac's shape, a route for the name
  server (iPhone and iPad get it too when they join with a code), and a row that appears once the server gives the list.
- **Must not break:** a direct download needs a system extension: Apple allows a tunnel inside the app only through TestFlight and the App Store (TN3134).
  Approving the certificate works inside the sandbox by Apple's own sandbox rules; it was not yet tried on a real screen.
- **Tests:** `answerBecomesAFullProfile` and `joinReadLevelAndLeave` in `PurelineMacTests.swift`.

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

## 2026-12-27: Keep app choices effective through restores and temporary failures (NOT live)

Area: `server/pureline-devices/` and `server/pureline-smart-compat/`.

- **Was:** Gemini backends could learn exceptions despite a block. Replacing the registry left the proxy on
  the old file. Image outages refused app operations, and mail history overflow could deny unrelated providers indefinitely.
- **Changed:** blocked Gemini backends stay inspected. The reader checks the file device and inode and discards
  cached versions on replacement. The join service checks choice readiness on loopback independently of image
  health. Mail overflow remembers addresses, expires after a gap and moves back when space opens. The rollback
  instructions pause enrollment and list devices joined during v16 for owner review.
- **Why:** an acknowledged choice must take effect even during recovery. V16 silently gives new devices the
  `today` default, including those requesting `app_choices`.
- **Must not break:** shared Google services, sign-in, push, installs, updates, captive portals, per-device learning,
  the last readable snapshot, full release checks or blocks on shared mail addresses.
- **Tests:** `test_tls_catalog` covers cached and new exceptions, shared hosts and bounded mail history.
  `test_devices` covers replacement, read failure, recovery and all three app operations. `test_app_connections`
  checks the loopback probe and full release health during a simulated relay outage.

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

## 2026-12-27: Android managed setup and recovery of the filtering lock

Area: `androidapp/`.

- **Was:** managed setup required a developer command. A clock correction could stretch a wait for weeks,
  a broken membership looked like a new phone, and a failed write or restart could undo a release.
- **Changed:** added Android setup handlers and a local signed-APK QR payload tool. While locked, protect
  user switching, debugging and Settings reset along with the VPN and app. Retry individual policy failures.
  Use elapsed time and boot count. Recover the newest of two encrypted copies and remember account removal.
- **Unlocking a managed phone keeps filtering on.** Giving Android back the choice of VPN closed the tunnel and, from Android 12,
  its approval. That now happens only when the phone leaves the account; unlocking lifts just the block around the tunnel.
- **On screen:** before and after locking, the phone says whether it is ordinary (Settings can still end filtering) or managed,
  and what becoming managed costs. Unreadable settings show their own message, never the joining screen.
- **Must not break:** ordinary installation, joining with a separate code, calls, updates and recovery reset.
  Release by code after the bounded wait or by confirmed account removal even during it. Retry a failed save.
  Never turn a damaged record into a new membership or accept an old account's answer for a new one.
- **Tests:** `DeviceTest`, `FileVaultTest`, `ManagementTest`, `test_provisioning.py` and the managed phase of
  `check_screen.sh` with `ManagedTest`. Real first-boot enrollment still needs a new or reset phone.

## 2026-12-27: The Windows filtering lock covers both services

Area: `windowsapp/`.

- **Was:** an administrator could stop, disable or delete the services. Account removal opened the lock only until restart.
- **Changed:** while locked, Windows restricts both services and retries crashes after two seconds. The installed service
  checks signed manual upgrades as well as downloads. The code or confirmed account removal restores permissions and clears the saved lock.
- **Follow-up:** a damaged permissions file falls back to standard service access. New locks keep an encrypted membership
  copy, and an older lock without membership still offers unlock. Changing the clock cannot skip or prolong a running wait.
  A failed tunnel start no longer prevents the account check. Manual upgrades use a private staging folder per installer.
  Cleanup keeps versions still registered with Windows, and a download counts as tried only after its installer starts.
- **Must not break:** shutdown, a running tunnel during upgrades and rollback, and administrator repair or removal if the service cannot start.
- **Tests:** `Tests/PurelineTests.cs` covers the decisions and damaged data. `Tests/check_local.ps1` compares service access rules
  and reports both descriptors and installer failures on a throwaway GitHub runner.

## 2026-12-27: A Mac, iPad or iPhone removed from the account gets its internet back

Area: `iosapp/WireGuardIntegration/`, `macapp/`.

- **Was:** the server stops carrying a removed device, and the 401 never arrived through the dead tunnel. The app said "not confirmed" and the
  device had no internet until somebody turned filtering off. Reading the answer also hid a 401 that did arrive, because `try?` swallowed it.
- **Changed:** when the service does not answer, the app asks the tunnel's own process, whose requests go around the tunnel. After a 401 for this
  device the app says it was removed and disconnects. The certificate stays until the person removes the device there.
- **Must not break:** only a 401 from the configured HTTPS address counts. No answer, a redirect, a login page or an error never disconnects.
- **Tests:** `macapp/Tests/PurelineMacTests.swift` (`onlyAConfirmedRemovalGivesTheInternetBack`, `noAnswerIsNoRemoval`, `theServiceSaysThatADeviceWasRemoved`).

## 2026-12-27: A filtering code on Mac, iPad and iPhone (NOT released)

Area: `iosapp/WireGuardIntegration/`, `macapp/`.

- **Was:** profile changes and disconnects could bypass filtering. Decoding the account response hid a removal 401.
- **Changed:** the shared device and VPN coordinator enforce the code, save waits in the device keychain and restore
  the remote connection and on-demand rule while running. The tunnel provider can check removal when the peer stops answering.
  The optional child build has a separate app removal rule. `PurelineLockView` asks for the code. While locked, the screens offer only the code,
  and the Mac app has no quit command and opens when the Mac starts, because only the running app restores the connection.
- **Must not break:** a keychain error, offline service or server failure never opens the lock. Preserve waits across restarts.
  Only a correct code or a verified 401 for this membership opens it. A wait never lasts more than an hour, whatever the clock says. Discard a leftover lock only when membership is absent.
- **Tests:** `macapp/Tests/PurelineMacTests.swift` and `iosapp/WireGuardTests/PurelineVPNLifecycleTests.swift`.

## 2026-12-27: Keep app choices in force with the TestFlight and Gemini rules (NOT live)

- **Changed:** the proxy checks the app choice before counting refusals. It keeps the anonymous counters and
  the five-drop rule for eligible hosts. The catalog rejects system entries, including app installation.
- **Why:** repeated drops must never open a blocked app, and a blocked default must never disable system services.
- **Tests:** `AppChoices` in `server/pureline-smart-compat/test_tls_catalog.py` checks both defaults, explicit
  blocks, previously learned exceptions and system routes.

## 2026-12-27: The first pictures in Google Images were visible until the filtered ones arrived (NOT live)

Area: `server/pureline-video/image_guard.js`, `video_addon.py`.

- **Was:** Google writes its first 12 pictures into the page and then replaces each with a file. The hiding rule covers
  only pictures written into the page, so it ended at the replacement, while the browser still painted the old picture.
  Seen in Safari on an iPad simulator with a file that arrives late.
- **Changed:** a hidden picture that a file replaces keeps the grey (`data-pureline-waiting`) until the file is loaded,
  decoded, and still the one the page asks for.
- **Must not break:**
  - The mark is set by the page's observer, before the next paint. Setting it later shows the picture again.
  - A file that fails to load removes the mark, so nothing stays grey for ever.
- **Tests:** `handover` and `handover-missing` in `server/pureline-video/e2e_images.py`. Both look at the pixels.

## 2026-12-27: Apps that refuse our certificate were not recognised: TestFlight and Gemini (NOT live)

Area: `server/pureline-smart-compat/tls_compatibility.py`, `tls-compatibility.json`, `network_policy.py`.

- **Was:** an app that only drops the connection was ignored for a day if anything on the device, such as Safari, had
  opened the same address. TestFlight's addresses were not listed at all. In the minute TestFlight failed the server
  counted 37 dropped connections and opened none of them. The exact addresses are not known, because none are recorded.
- **Changed:** for one exactly named app address, 5 drops in a row within two minutes count, also after an earlier
  success. TestFlight and app installation pass unopened, and the rest of Apple's store passes after the app refuses.
  The anonymous counters now say why a refusal opened nothing, and whether it was Apple, Google or another company.
- **Why:** Apple's list for networks says that its services fail when inspected. Our owner saw both failures.
- **Must not break:**
  - A whole family of addresses, which may carry pictures, still never opens by drops after a success.
  - Store pictures, film previews and iCloud photos stay filtered.
  - The counters never hold a host name.
- **Tests:** `test_testflight_and_the_app_store_can_install`, `test_an_app_is_recognised_although_the_browser_opened_the_same_address`,
  `test_a_working_browser_that_drops_spare_connections_opens_nothing`, `test_refusals_are_counted_without_host_names`.

## 2026-12-27: Getting out of a Linux filtering lock after an interruption

Area: `linuxapp/`.

- **Was:** a damaged lock or missing connection could stop the guard before it answered. A full disk, an
  interrupted keyring transfer, a corrected clock or silent callers could keep a family waiting indefinitely.
- **Changed:** the guard checks two private copies, retries a missing profile and accepts the code from any
  login during a transfer. A full guard disk allows the receipt in memory and cannot veto a verified removal.
  Waits use time since boot. The socket reads ready callers together and limits how many silent ones it keeps.
- **Must not break:** keep the membership until the receiving keyring confirms it. Keep the wait across a
  restart, and protect startup and removal with either copy. Unreadable files require administrator repair.
- **Tests:** `linuxapp/tests/test_app.py` covers all five failures. `linuxapp/tests/run_system.sh` now upgrades
  the first lock from `6c54c88` with a wait in progress and checks recovery with only the second copy.

## 2026-12-27: One filtering lock for everyone on a Linux computer

Area: `linuxapp/`.

- **Was:** anyone signed in could stop the tunnel. Even with the first lock, a program could read the token in that
  user's keyring and remove the computer from the account.
- **Changed:** while locked, the guard holds the membership, checks the level and restores the approved certificate
  and WireGuard profile. The app drops its copy and cannot load the app list or save choices. RPM refuses removal.
  The locked service is a dependency of normal startup and refuses manual stop.
- **Must not break:** save the receiving copy before deleting the other. Only the user who supplied the code can
  confirm the return. Upgrades keep the lock and the wait. A verified account removal lets the original user clean up.
  A missing guard never counts as unlocked. Wi-Fi controls stay available.
- **Tests:** `linuxapp/tests/test_app.py` and `linuxapp/tests/run_system.sh` cover interrupted transfers, two users,
  a second process reading the keyring, administrator commands, upgrades and recovery over local HTTPS.
- **The window:** "Lock with a code" appears only once filtering is connected and approved. While locked, the window offers
  nothing but the code, also to another user of the computer, who has no other way to open the lock. A new code is typed twice.

## 2026-12-27: A screen for apps that cannot be filtered: block or open (NOT released)

Area: `linuxapp/`, `windowsapp/`, `androidapp/`, `macapp/`, `iosapp/WireGuardIntegration/App/Join/`; the service part has its own entry below.

- **Was:** apps such as WhatsApp opened without filtering and nobody was told which, or could choose.
- **Changed:** a row on the main screen opens the list from the server, with "to choose" and "chosen", and a menu of the system's own for each app.
  The apps join with `app_choices`, so on a new device these apps are blocked until somebody chooses. Android can also open an installed app with
  the screen check: the server then keeps blocking it, and the phone sends it around the tunnel only while the check runs.
  iPhone and iPad can now join with a code, which the list needs. The Mac's join code moved to `App/Join/` and serves all three. An imported connection
  file keeps working and is replaced only after a question. Leaving on Apple devices now also removes the VPN profile.
- **Why:** owner request, with one design and each system's own controls.
  The row appears only after the server gave the list, so an app may come out before its server. Each app asks at the first check after joining,
  and then every 30 seconds until it gets the list.
- **Must not break:** while locked, the choice is refused by the background service (Windows) and by `Device` (Android), not only hidden. After saving, the
  list is always read again, because saving closes the device's connections and the answer can get lost. Only an app that shows this list may send
  `app_choices`, or its person cannot open anything.
  iOS does not tell which certificates are trusted, so `probeCertificate` opens a real secure page through the filter; a missing answer says nothing.
  The VPN profile must go when leaving: when it stayed, the Mac showed a dead connection and had no place for a new code.
- **Tests:** `test_app.py` (Linux), `PurelineTests.cs` (Windows), `DeviceTest.kt` and `UnfilteredAppsTest.kt` (Android), `PurelineMacTests.swift` (Mac), against the real service; `PurelineUnfilteredAppsUITests` (iPad, sample data).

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

## 2026-12-27: Per-device and family choices for apps that cannot be filtered (NOT live)

Area: `server/pureline-devices/`, `server/pureline-smart-compat/` and `deploy/pureline-devices-join/`.

- **Was:** the same compatibility rules opened unreadable traffic for everyone, either immediately or after
  certificate failures.
- **Changed:** a bilingual catalog links apps to reviewed rules. The device token can list apps and set or clear
  that device's choice. Only enrollment with `"app_choices": true` starts unanswered apps blocked. Clearing a choice
  restores the stored device default. A person's choice through `manage.py` takes priority. The proxy ends affected connections
  and keeps the last complete settings if the registry cannot be read.
- **Installed apps:** the catalog now supplies verified Android packages and iOS bundle IDs through `GET /v1/apps`
  so Android can offer to open a matching installed app with the screen check. Omit unverified platforms and
  keep each identifier under one app per platform. These lists do not change traffic rules or choices.
- **Review fixes:** Caddy forwards only the two app operations with the existing body limit. The enrollment
  service checks proxy capability and release identity. A read-only check covers proxy, service and public routes.
  Marked databases refuse missing choice data. Unchanged choices skip writes and only changed owners' choices
  are reread. Shared sign-in hosts stay outside app control. Mail blocks survive DNS rotation and shared bindings.
- **Why:** households can refuse unfiltered traffic while older clients without a choice screen remain usable.
- **Must not break:** existing devices and imported WireGuard routing, level precedence, DNS binding, system services and
  explicit denials. A block must override cached exceptions while keeping adaptive websites filtered.
  V16 cannot enforce blocks. Restore the public routes and enrollment service before rolling the proxy back.
- **Tests:** `test_devices` covers migration, enrollment flags, read failures, isolation, HTTP status codes and
  both identifier lists in the apps response. `test_tls_catalog` covers identifier uniqueness, reviewed rules,
  system services, binding, cache and streams. `test_app_connections`
  checks two defaults in one family, manager precedence, resets, disconnects, mail and levels.
  `test_app_release` checks the public block, mismatched components and credential-free release probes.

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
