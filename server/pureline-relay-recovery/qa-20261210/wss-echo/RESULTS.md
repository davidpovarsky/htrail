# Pureline live WSS echo — 10 December 2026

## Outcome

One direct control and one request through the existing dedicated Mac WireGuard proxy both passed a TLS-verified WebSocket open, unique nonce send, exact echo, and normal close. This supplies public WSS transport evidence. **ChatGPT login, certificate pinning, Realtime, native app policy, and physical iPad acceptance remain unverified.**

The only remote endpoint was `wss://ws.postman-echo.com/raw`, documented by the [official Postman Echo API guide](https://learning.postman.com/latest-v-12/docs/reference/developer-resources/echo-api). The client follows the [official websockets synchronous client API](https://websockets.readthedocs.io/en/latest/reference/sync/client.html).

## Recorded results

| Field | Direct control | Dedicated WireGuard proxy |
|---|---|---|
| TLS | TLS 1.3, CERT_REQUIRED, hostname validation | TLS 1.3, CERT_REQUIRED, hostname validation |
| HTTP upgrade | 101 | 101 |
| Sent and echoed bytes | 44, exact match | 44, exact match |
| Open time | 0.468394 s | 1.094201 s |
| Open-to-echo interval | 0.091004 s | 0.231179 s |
| Close code | 1000 | 1000 |
| Total bounded operation | 2.611261 s | 1.393760 s |
| Result | PASS | PASS |

The receipt's `send_to_echo_seconds` clock starts immediately after successful connect, before certificate metadata collection and the send. The table names that boundary explicitly. Exact send/receive UTC timestamps are also retained: they differ by 90.787 ms for the direct control and 230.979 ms for the proxy. No general latency or throughput claim follows from one request per path.

- Direct sent at 15:42:23.599278 UTC; received at 15:42:23.690065 UTC. Message and echo SHA-256: `6e795594d350f30a63a7942290c768ffe1d32f2325bdd38288ab709db32acaee`.
- Proxy sent at 15:42:26.849067 UTC; received at 15:42:27.080046 UTC. Message and echo SHA-256: `b0389097548686c9fccee847f8298730b1629b1d0f6fca1748adcbdb909f137e`.

The messages were newly generated harmless nonces. No cookies, authorization tokens, account messages, image bodies, or model requests were sent. Keepalive and automatic reconnect were disabled. There were no retries and no alternative endpoints.

The proxy connection used `127.0.0.1:18520`, the existing dedicated WireGuard lab. Direct mode explicitly disabled proxy use. The direct client trusted its public certifi roots. The proxy client added the existing public lab CA only to that request's SSLContext; it retained hostname and certificate validation. No trust store, peer, route, policy, or production setting changed.

## Correlated server and tunnel evidence

The 15:42:21–15:42:28 UTC window remained in server epoch `23b93233b0134aeab3f3bf61568d0246`, PID 213705.

- WG RX increased by 4,869 bytes and TX by 3,344 bytes.
- Dedicated proxy connections and requests each increased by one.
- DNS queries and successful responses each increased by one.
- The server recorded one additional HTTP/1 request and one client/upstream TLS establishment pair.
- No new TLS failure or utun error appeared. The earlier unknown_ca negative-control event remains in the raw history.
- The aggregate HTTP response counter only covered existing 2xx categories and did not count this 101 upgrade. HTTP 101, exact echoed bytes, and close code are established by the client receipt.

This test used the explicit dedicated proxy, so it does not claim a new scoped-utun or physical iOS WebSocket observation.

## Reproduction and integrity

The existing isolated Python 3.12 environment was reused. The only added dependency was `websockets==17.4`, its 216,726-byte macOS arm64 wheel pinned by SHA-256 `bcad49104711f88b2b7c3ba166de172857d837248205e541b044a552558fecc3`. Installation was wheel-only, hash-required, without dependency upgrades or global installation. `pip check` passed.

`check_wss_echo.py` is fixed to the documented endpoint, bounded by open/receive/close timeouts, and refuses to overwrite an existing receipt. The filtered request only runs if the independent direct control passes. The process exited; no test process remains reserved.

| File | SHA-256 |
|---|---|
| wss-echo-receipt.json | 32f791d2d2eb412a708c7dd3d805f7ea17e84f5ed31cb9c4d9695f739967bf10 |
| check_wss_echo.py | fdf40263adb94feb2b8a4fde2940e3b6d972db7fc467bb45b2e8c2fe0eda7c5c |
| requirements.lock | db6e19f48c041e30293636c4d0d2d89710d61c4abee8778b6ea71c3a4dd221cd |

The raw receipt is retained unchanged. It includes the exact nonces, message hashes, timestamps, certificate hashes, counters, and error history.

Conversation: `conv-ce5c921f71c6439aab62fbabf44d3433`. Production deployment, current Modal billing verification, and encrypted-archive restore remain separate gates recorded in the preceding evidence.
