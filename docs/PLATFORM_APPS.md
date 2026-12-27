# What every Pureline app does

One server filters for all systems. An app joins, connects, shows the truth, and leaves. The reference is `macapp/`.
Each system has its own folder (`macapp/`, `windowsapp/`, `androidapp/`, `linuxapp/`) and uses that system's own interface and VPN mechanism.

## Sign in and connect a device (NOT live)

Open `{public}/account/signin?for=device` in the system browser. The parent signs in there,
selects or adds a person and the page opens `pureline://join?code=ABCDEFGHJK`. The ten-minute
browser session ends when the page makes its one code. Apps never receive an account session,
an iTorah token or a provider callback. Use only the configured Pureline HTTPS origin.

For a child's device, sign in on the parent's own device. Give the child only a code or the
QR containing `{public}/join#ABCDEFGHJK`. The fragment stays in the browser. The page offers
the same app link. Never put the parent's session on the child's device. Ending the Pureline
session does not sign the browser out of iTorah.

Accept a single ten-character base32 code on the exact join link, prefill it and ask before
joining. Do not log the link, accept a server address from it or automatically enroll on open.
A typed code works too. Only the enrolled device token belongs in app storage.

## Joining

1. Use the prefilled or manually entered one-time code: 10 letters and digits, valid 15 minutes. Remove spaces and hyphens, make it upper case.
2. The app makes a WireGuard key pair. The private key never leaves the device.
3. `POST {join address}/v1/enroll` with JSON `code`, `public_key`, `name` (up to 60 characters), `platform` (`macos`, `windows`, `linux`, `android`, `ios`).
   Apps with a screen for choosing which apps to open send `"app_choices": true`. Older clients can omit it.
   If supplied, it must be a JSON boolean. Any other value returns 400 `bad_request` without spending the code.
   Only HTTPS. Current test address: `https://pureline-130-110-238-163.nip.io`; keep it in one build setting.
4. The answer: `address`, `token`, `dns`, `endpoint`, `server_public_key`, `allowed_ips`, `certificate` (PEM). 400 with `error: bad_code` means a wrong or old code.
5. Tunnel: address `/32`, MTU 1280, keepalive 25, all `allowed_ips`. IPv6 goes in too and stops there, so it cannot go around the filter.
6. If setup fails, try `DELETE /v1/device` because the code is spent. Follow the rules below.

Keep the private key and the token in the system's protected storage, never in a log, a command line or a plain file others can read.

## Staying joined

- `GET /v1/device` with `Authorization: Bearer TOKEN`, about every 30 seconds while the window is open: `name`, `person`, `level`
  (`high`, `none`, `blocked`). 401 means the device was removed from the account. Show an unknown level as unknown, not as another one.
- Pending server change (NOT live). GET adds `leave`. With `free`, offer to leave. With `approval`, the parent
  removes the device from the account. Older servers omit the field. Enrollment stays the same.
- Send `DELETE /v1/device` before leaving. Even with `approval`, a failed join can be undone before the first
  WireGuard handshake. On 403 `needs_approval`, keep the tunnel, certificate and saved membership.
- After 200 `{"removed":true}` or a 401 on GET or DELETE, disconnect, remove the certificate and forget the membership.
- The certificate is trusted only after the person's own approval, and only this one certificate is added or removed.

## Apps that cannot be filtered

Use the same HTTPS address and bearer token as for `/v1/device`. These choices apply to the signed-in device's
tunnel address. They cover the listed network services wherever they are used, including in a browser. The server
cannot identify the program that made a connection.

- `GET /v1/apps` returns an object with `undecided` (`"block"` or `"today"`) and an `apps` array.
  Each item has a stable `id`, `name` with `he` and `en`, `group`, optional `ios` and
  `android` arrays of verified identifiers, the effective `choice` (`"block"`, `"open"` or null) and `managed`.
- Show all entries, even without an identifier. List null choices under “needs a choice”. A managed row is read-only.
  For a null choice, apply the device's `undecided` setting. Only devices enrolled with `"app_choices": true` start
  with `block`. False, omission and existing enrollments keep `today` (the original compatibility rules).
  Updating an app after enrollment does not change the default. Imported WireGuard connections keep the original rules.
- `PUT /v1/apps/{id}` takes exactly `{"choice":"block"}`, `{"choice":"open"}` or `{"choice":null}` and returns the saved
  choice. Null restores this device's default. A person's setting wins on every device and leaves device settings
  intact. Refresh after 409 `managed` or 404 `unknown_app`. A bad choice returns 400. Handle 401 as for `/v1/device`.
- If the list itself returns 404, the server does not offer app choices. Stop showing cached settings as enforced.
  A proxy rollback to v16 removes all app blocking. A 503 during capable enrollment is temporary. Retry with the
  same capability rather than silently enrolling with the old default.
- At level `high`, an explicit or default block refuses unreadable connections and keeps adaptive
  destinations under inspection even after certificate failures. A browser that accepts the certificate still works.
  Open allows an adaptive destination through without waiting for failures. It still needs the reviewed name,
  port and current address binding. Other web pages stay filtered. Denied destinations stay denied.
- Raw chat and mail have no reliable app name. Their rules apply only to the listed addresses and ports. If two
  providers share one such address and port, blocking either stops that stream for both. A mail address stays
  associated for blocking for 24 hours after its last sighting and longer while a binding remains live. Only
  current bindings allow traffic.
  Gmail, Outlook and the other mail entries control mail protocols, not webmail. Telegram includes its listed networks.
- An effective change ends that device's existing connections. Level `none` still passes traffic without inspection
  and `blocked` still refuses it. App choices do not change the level or the health check.

**Always on** means the existing system policy still applies. Apple activation, push and system services, Windows
Update, shared sign-in (including Google, Microsoft, OpenAI and government login), shared Google backends,
Stripe, Sentry and other shared infrastructure have no switch. This includes Spotify accounts, Login with Amazon,
Facebook Login and shared token endpoints. Amazon, Asana, eBay, PayPal and X have no separate reviewed entries
left to control. This does not open denied services such as Private Relay. Gemini covers its own site only.
The Facebook API is also used by other Meta clients, the ChatGPT switch
includes the OpenAI API, and switching a bank domain affects all clients of that domain.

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
