# Pureline for Mac

A small window and a menu bar item around the connection code shared with iPhone (`iosapp/WireGuardIntegration`).
Pictures are filtered on the server; the Mac only sends its traffic there.

- `Sources/PurelineJoin.swift`: joins with a one-time code through `server/pureline-devices/service.py`.
- `Sources/MacDevice.swift`: membership, approval of the certificate, leaving.
- `Sources/MacStatus.swift`: the sentence on screen. "On" only when pictures are really checked.
- `Extension/`: the packet tunnel.

Build: `xcodegen generate`, then the `Pureline` scheme (Apple silicon, macOS 14 and later).
`PURELINE_JOIN_URL` is empty until the join service is opened; until then only a connection file works.
The tunnel needs a build signed with the Network Extension permission; an unsigned build shows the screens only.
Previews: launch arguments `-purelineConnectionPreview connected -purelinePreviewLevel high`.

Tests against the real join service: start `Tests/join_service.py CERTIFICATE.pem` first, otherwise those are skipped.
