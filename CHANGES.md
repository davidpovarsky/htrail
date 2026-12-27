# Changes

Every fix, addition or adjustment is written here in the same commit: what was, what changed, why, and what must not be
broken. Read the entries about an area before changing it. Nothing listed here is undone without the owner's approval.
Newest first. Bigger choices and rejected alternatives: `docs/DECISIONS.md`.

## 2026-12-27: Android managed setup and recovery of the filtering lock

Area: `androidapp/`.

- **Was:** managed setup required a developer command. A clock correction could stretch a wait for weeks,
  a broken membership looked like a new phone, and a failed write or restart could undo a release.
- **Changed:** added Android setup handlers and a local signed-APK QR payload tool. While locked, protect
  user switching, debugging and Settings reset along with the VPN and app. Retry individual policy failures.
  Use elapsed time and boot count. Recover the newest of two encrypted copies and remember account removal.
- **Must not break:** ordinary installation, joining with a separate code, calls, updates and recovery reset.
  Release by code after the bounded wait or by confirmed account removal even during it. Retry a failed save.
  Never turn a damaged record into a new membership or accept an old account's answer for a new one.
- **Tests:** `DeviceTest`, `FileVaultTest`, `ManagementTest`, `test_provisioning.py` and the managed phase of
  `check_screen.sh` with `ManagedTest`. Real first-boot enrollment still needs a new or reset phone.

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

Area: `server/pureline-devices/` and `server/pureline-smart-compat/`.

- **Was:** the same compatibility rules opened unreadable traffic for everyone, either immediately or after
  certificate failures.
- **Changed:** a bilingual catalog links apps to reviewed rules. The device token can list apps and set or clear
  that device's choice. Only enrollment with `"app_choices": true` starts unanswered apps blocked. Clearing a choice
  restores the stored device default. A person's choice through `manage.py` takes priority. The proxy ends affected connections
  and keeps the last complete settings if the registry cannot be read.
- **Why:** households can refuse unfiltered traffic while older clients without a choice screen remain usable.
- **Must not break:** existing devices and imported WireGuard routing, level precedence, DNS binding, system services and
  explicit denials. A block must override cached exceptions while keeping adaptive websites filtered.
- **Tests:** `test_devices` covers migration, enrollment flags, read failures, isolation and HTTP status codes.
  `test_tls_catalog` covers reviewed rules, system services, binding, cache and streams. `test_app_connections`
  checks two defaults in one family, manager precedence, resets, disconnects, mail and levels.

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
