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
