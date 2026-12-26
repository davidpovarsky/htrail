# What every Pureline app does

One server filters for all systems. An app joins, connects, shows the truth, and leaves. The reference is `macapp/`.
Each system has its own folder (`macapp/`, `windowsapp/`, `androidapp/`, `linuxapp/`) and uses that system's own interface and VPN mechanism.

## Joining

1. The person types a one-time code: 10 letters and digits, valid 15 minutes. Remove spaces and hyphens, make it upper case.
2. The app makes a WireGuard key pair. The private key never leaves the device.
3. `POST {join address}/v1/enroll` with JSON `code`, `public_key`, `name` (up to 60 characters), `platform` (`macos`, `windows`, `linux`, `android`, `ios`).
   Only HTTPS. Current test address: `https://pureline-130-110-238-163.nip.io`; keep it in one build setting.
4. The answer: `address`, `token`, `dns`, `endpoint`, `server_public_key`, `allowed_ips`, `certificate` (PEM). 400 with `error: bad_code` means a wrong or old code.
5. Tunnel: address `/32`, MTU 1280, keepalive 25, all `allowed_ips`. Windows and Linux also give `dns` and `192.0.2.2` routes of their own (`/32`):
   on a home network of 10.0.0.x, common with Israeli routers, the nearer route would send name lookups to the home router. The Mac and Android
   apps do not add them; whether they need to was not checked. IPv6 goes in too and stops there, so it cannot go around the filter.
6. If any later step fails, call `DELETE /v1/device`, because the code is spent.

Keep the private key and the token in the system's protected storage, never in a log, a command line or a plain file others can read.

## Staying joined

- `GET /v1/device` with `Authorization: Bearer TOKEN`, about every 30 seconds while the window is open: `name`, `person`, `level`
  (`high`, `none`, `blocked`). 401 means the device was removed from the account. Show an unknown level as unknown, not as another one.
- Leaving: disconnect, `DELETE /v1/device` over the ordinary network, then remove the certificate and forget everything. Not through the
  tunnel: the server closes it while removing the device, so the answer never arrives. If the request fails, connect again and keep everything.
- A blocked device gets no answer through the tunnel either, so it does not hear that its level was raised. Windows, Android and Linux ask
  around the tunnel (`windowsapp/Pureline/Outside.cs`, `Outside` in `AndroidParts.kt`, `_read` in `linuxapp/pureline/device.py`); the Mac app does not yet.
- A device removed by someone else while connected cannot hear the 401 through the tunnel, for the same reason. Windows, Android and Linux ask
  around the tunnel; the Mac app shows "not confirmed" and has no internet until filtering is turned off there.
- The filter's certificates do not say where a list of revoked certificates is, and Windows' own curl and similar programs refuse such a
  page. Windows accepts a list it already holds, so the app installs the one the filter signs (`windowsapp/Pureline/Revocations.cs`).
  The filter signs it when it starts, for 7 days from two days earlier, so today it runs out when the filter runs longer than about 5 days.
- Programs with their own list of certificates (Node, for example) still refuse. Windows Update refuses any filter in between, so the
  server lets its names through (since v16; checked with a real search and download). Windows' push service and winget's Store source still fail.
- The certificate is trusted only after the person's own approval, and only this one certificate is added or removed. On an ordinary Android
  device the app cannot remove it: it remembers the certificate and the person removes it in the system's settings.

## Wording

The same words in every app; only the name of the device changes. Everyday spoken Hebrew, as people talk.

1. The title or the button says it. Add a description only if it tells something they do not: what to do now, what is not
   filtered, what a choice causes, or what happens to private data. Otherwise leave the description empty; the apps then show none.
2. One short sentence. No "how it works", no "this usually takes a moment", no repeating the title.
3. Never drop a warning: filtering may not be working, an app is not filtered, a picture may appear before it is covered.
4. "The filter is on" only when it is confirmed (next section). When it is not, say "לא בטוח שהסינון פועל".
5. An error says what happened and what to do next, without technical terms.
6. "בני המשפחה", not "בני הבית". "אי אפשר", "צריך", "לא"; not "לא ניתן", "יש ל...", "אינו". Neutral forms ("אפשר לנסות שוב"),
   not commands to a man ("נסה שוב").
7. "קובץ חיבור", "בדיקת החיבור", "הסינון במכשיר"; not profile, handshake, policy, tunnel or engine.

## The sentence on screen

"On" appears only when pictures are really checked: the tunnel is up, and
`GET http://192.0.2.2/.well-known/pureline/health?nonce=<32 hex digits>` through it returned the same `nonce`, `schema` 1, `ready` true,
a 64-digit `runtime_manifest`, `coverage.ipv4` "filtered" and a `timestamp` within 15 seconds.
Then, in this order: removed from the account, level `none` ("ללא סינון"), level `blocked` ("הגלישה חסומה"), certificate not approved yet, on.
See `macapp/Sources/MacStatus.swift`. The Hebrew and English texts are in `macapp/Resources` and
`iosapp/WireGuardIntegration/App/Localizations` (section "Household home screen"); change only the name of the device. Everyday Hebrew, right to left.
Turning filtering off asks for confirmation. Look: quiet, one accent colour, `#1F5C4A` on light and `#73C7A6` on dark.

## Testing

- Never run a full tunnel on a machine someone else uses or that you reach over the network: it cuts everyone off. Use a separate network
  namespace, a virtual machine, or limited routes in a debug-only build.
- Do not add the certificate to the trust store of a machine people use; check with a tool that takes the certificate as an argument.
- Unit tests run against the real join service on loopback, started by `macapp/Tests/join_service.py CERTIFICATE.pem`.
- A code for one real test comes from `manage.py` on the server (`server/pureline-devices`). Remove the person or device afterwards.
