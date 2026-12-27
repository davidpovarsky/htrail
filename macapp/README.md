# Pureline for Mac

A small window and a menu bar item around the connection code shared with iPhone (`iosapp/WireGuardIntegration`).
Pictures are filtered on the server; the Mac only sends its traffic there.

- `../iosapp/WireGuardIntegration/App/Join/PurelineJoinService.swift`: joins with a one-time code through `server/pureline-devices/service.py`.
- `PurelineDevice.swift` beside it: membership, approval of the certificate, leaving.
- `Sources/MacStatus.swift`: the sentence on screen. "On" only when pictures are really checked.
- `Extension/`: the packet tunnel.

Build: `xcodegen generate`, then the `Pureline` scheme (Apple silicon, macOS 14 and later).
`PURELINE_JOIN_URL` is the public join address; when it is empty only a connection file works.
The tunnel needs a build signed with the Network Extension permission; an unsigned build shows the screens only.
Previews: launch arguments `-purelineConnectionPreview connected -purelinePreviewLevel high`.

The tests run on GitHub's Mac (`.github/workflows/pureline-mac.yml`), unsigned.
Tests against the real join service: start `Tests/join_service.py CERTIFICATE.pem` first, otherwise those are skipped.
On a Mac where nobody is signed in to the screen, `xcodebuild test` cannot start. Build for testing, then `Tests/run_direct.sh DERIVED_DATA`
runs the same tests, with the join service.

Signed test build: pass `CODE_SIGN_IDENTITY="Apple Development"` and the two profile names as `PURELINE_APP_PROFILE` and `PURELINE_TUNNEL_PROFILE`.
On a shared or remote Mac add `PURELINE_TEST_FLAGS=PURELINE_LIMITED_ROUTES` (Debug only): just Wikipedia goes through the tunnel,
because a full tunnel would cut off everyone else. That build does not filter the Mac and must never be given to anyone.

## Filtering lock

The lock belongs to this user's keychain on this device. A joined device needs its remote VPN running and its
certificate approved. The code is 4–64 UTF-16 units. A random salt and PBKDF2-SHA256 verifier are saved with
the wrong guess count and absolute deadline. Five mistakes cost a minute, then each costs twice as long, up to an hour.
The app refuses changes if the keychain cannot be read. It retries after five seconds.

While running, even with the Mac window closed, Pureline checks the saved VPN every five seconds and restores a stopped
connection or disabled on-demand rule. There can be gaps. Quitting or suspending the app stops this check.
It cannot prevent a Mac administrator from deleting the app or the system profile. See the [open proposal](../docs/DECISIONS.md).
A 401 for this membership opens the lock. When the peer stops carrying traffic, the app also asks the tunnel provider
to check the configured HTTPS device endpoint. Verify that route on a signed device. No answer leaves the lock closed.

On iPhone and iPad, reinstalling can leave both keychain items intact. Keep the lock and its wait in that case.
Discard an orphan only after confirming the membership is missing, because there is no account left to release it.
A missing VPN profile alone never proves removal from the account.

`PurelineLockView` asks for the code on Mac, iPad and iPhone. While locked the screens offer only the code, the Mac app has no
quit command and opens when the Mac starts (`LoginItem`). The parent is told on that screen what an administrator, or the settings of an iPad, still allow.
Previews: `-purelinePreviewLocked YES`.

### The permission to block deleting apps (iPhone and iPad, only with `PURELINE_SCREEN_TIME`)

[Named stores](https://developer.apple.com/videos/play/wwdc2022/110336/) isolate the shield and
[the deletion rule](https://developer.apple.com/documentation/managedsettings/applicationsettings/denyappremoval-swift.property).
[Authorization](https://developer.apple.com/documentation/familycontrols/authorizationcenter/requestauthorization(for:)) applies to the whole app.
Apple doesn't document simultaneous child and individual grants. Screen Check requests child access while locked and individual access otherwise.
Unlock and account removal clear only our deletion rule. Revoking authorization would also affect Screen Check.
Child authorization itself may still protect Pureline from deletion. Verify both authorization orders, the shield and removal
on a real Family Sharing device. The development-only target has no VPN extension and distribution permission is pending.
