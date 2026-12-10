# Pureline transport follow-up — 10 December 2026

## Result and scope

The existing dedicated Mac WireGuard peer delivered the same 403,442-byte text payload as the direct TLS control at its unchanged 1280-byte utun MTU. A real HTTP/3 control also established the distinction between origin availability and the current filtering policy: direct HTTP/3 succeeded, while the scoped WireGuard request received a fast QUIC refusal that the Oracle server recorded. An explicit HTTP/2 control then succeeded. **Automatic Safari/WebKit fallback and physical iPad browsing have not been demonstrated by these command-line tests.**

Source recovery PR [#9](https://github.com/davidpovarsky/htrail/pull/9) was merged by the integration owner as `a8035c3fb410bbcbb22664ba9f06b5770687ab0b`. Its candidate `ee8e63b3c191cd16781508c49bf38774a96ef523` remains **not deployed**. These follow-up files add evidence only.

## New observations

| Check | Result | Evidence and limit |
|---|---|---|
| Direct HTTP/3 to example.com | PASS | TLS CERT_REQUIRED, ALPN h3, HTTP 200, 577 expected bytes, 0.132291 s |
| Same IPv4 through dedicated scoped utun, HTTP/3 | FAIL to serve HTTP/3; expected policy refusal observed | ConnectionTerminated code 2 in 0.690741 s; no handshake completion; exactly one correlated server `quic_connection_refused` event |
| Explicit scoped HTTP/2 control | PASS | HTTP 200, certificate verification 0, 0.513975 s; body identical to direct H3 |
| Automatic browser fallback | NOT_RUN | H2 was a separate explicit request, not a browser fallback measurement |
| Direct 403,442-byte RFC text, H2 | PASS transport | 0.205083 s, verified TLS |
| Dedicated WG proxy, same text, H2 | PASS transport | 1.449173 s, verified TLS |
| Scoped utun, same text, H2 | PASS transport | 1.097681 s, verified TLS |
| Original RFC title assertion | FAIL, preserved | The initial harness searched for `RFC 9000` in the first 4,000 bytes; the actual title is `Request for Comments: 9000`. A separate content diagnosis confirms the actual marker; the original false verdict is unchanged |
| Complete PMTUD/fragmentation acceptance | NOT_RUN | A successful large TCP response does not prove all MTU or fragmentation cases |
| Filtered IPv6 | BLOCKED | Active service health explicitly declares IPv6 unsupported |
| Physical iPad Safari and logged-in native app flow | BLOCKED | No physical device/account acceptance was run here |
| Image inference, quality, throughput and paid provider calls | NOT_RUN | All requests were fixed HTML/text, with no images or model calls |

All three full RFC text responses have SHA-256 `f88aae47f8b18e102024916e975e919201d8dde689cba79b01079eaedd402e22`. The direct content diagnosis returned the same entire object despite the requested byte range. All example.com controls have SHA-256 `25ddf2c883e0d1958ea971d279a7e4f0fd446724ee3db7db19dadabd4a62e484`.

The large transfer window was 15:23:18–15:23:23 UTC. Dedicated WG counters increased RX by 863,783 bytes and TX by 43,264 bytes; utun errors stayed zero. Oracle recorded exactly two additional H2 requests and successful responses, plus one DNS query/response. The direct control is outside that WireGuard path.

The H3 window was 15:27:06–15:27:10 UTC. Both H3 attempts used IPv4 `104.20.23.154` with the original HTTPS hostname retained for TLS validation. The dedicated utun UDP count increased by one, the server counted one QUIC refusal, and the following H2 request was recorded in the same server epoch. These are scoped diagnostic observations, not a throughput benchmark or proof of physical iOS behavior.

## Reproducible isolated client

The system curl supports H2 but not H3. A separate Python 3.12 virtual environment was created only under:

`/Users/m1/builds/pureline-network-ce5c921f-20261210/http3-client-1.9.3`

The official [aioquic 1.9.3 HTTP/3 example](https://github.com/aiortc/aioquic/blob/1.9.3/examples/http3_client.py) was downloaded and inspected. Its SHA-256 is `d89b27c072b0f80bcfccd33041a2010a1e9513f63daa154cc0bdedbcd578e69c`. `bounded_http3.py` imports its HttpClient class, enforces that source digest, retains certificate and hostname validation, constrains each request, and emits a public-content receipt. The script is fixed to example.com, with no scanning or arbitrary target list.

`requirements.lock` pins all 12 wheel dependencies with SHA-256. Installation used wheel-only, hash-required resolution against public PyPI, and `pip check` passed. No source compilation, global package change, Homebrew change, keychain change, route change, peer change, or production restart was made. The script and isolated client processes exited.

To reconstruct the client, create an isolated Python 3.12 venv, install the exact lock with `--require-hashes --only-binary=:all:`, retrieve the official example at the URL above as `http3_client.py`, verify its digest, and run the bounded script. The existing least-privilege lab launcher is required for scoped utun mode. Do not interpret the single request timings as general performance guarantees.

## Evidence integrity

| File | SHA-256 |
|---|---|
| bulk-transport.json | 77c73571004e469ca1acad9211526ae305cfdd63c6b003ee688fb9b273ac5cc2 |
| bulk-content-adjudication.json | eb66f6a0b28175ac86913bd060886751c9ac228331ead12e342cdf4834fbf416 |
| http3-transport.json | fb382b23d5620a1f9fff7031296713ee0584cefea1302a85d9403186d798fe37 |
| requirements.lock | 07d24316ecb8444e71e1b3fd0fa2bf26a939e4a62f59ac15605fcaca71571b9f |

Raw receipts are preserved byte for byte. The earlier bulk receipt's NOT_RUN H3 note describes its time of creation; the later H3 receipt adds a new observation without altering history.

## Deployment and archive gates

Current Oracle privileged execution was explicitly rejected: `Error: Command not allowed: sudo -n python3`, error code `INVALID_ARGUMENT`. The attached access record preserves the exact error prefix and states that it is not a full copy of the rejected multiline command. No bypass was attempted. Current Modal billing caps and credit were not verified; the available unprivileged profile list was empty. The staged restart policy therefore remains undeployed.

The closed original source/evidence archive is 22,027 bytes, SHA-256 `7c83be9a59f66348343d1cad47733941bad562324cda0dc3387f8f43b1636b9f`. GCP and Mac1 copies match. Two immutable upload attempts, separated by more than a minute, both failed with Google Drive HTTP 403 `RATE_LIMIT_EXCEEDED` for the shared rclone project's request quota. Both tool receipts are retained. No successful remote upload or restore is claimed; no local source was removed.

Intended archive object:
`dev_archive_crypt:evidence/Pureline/conv-ce5c921f71c6439aab62fbabf44d3433-server-ee8e63b3/pureline-relay-network-ee8e63b3-evidence.tar.gz`

The above closed archive predates this follow-up; this follow-up is retained in Git and its separate evidence bundle. Existing 38/40 quality results and all historical failures are unchanged.

Conversation: `conv-ce5c921f71c6439aab62fbabf44d3433`.
