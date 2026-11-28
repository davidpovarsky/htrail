# Pureline network controls and protocol evidence — 2026-11-28

## Scope and conclusion

This change adds transport diagnostics, a strict datagram policy, a bounded synthetic readiness endpoint, and reproducible protocol probes. It does not change production keys, the production CA, routing, firewall rules, the live service, the model thresholds, or the queue implementation. The work started from `2e5eeb99cc5a246fa7d65b2f2e7b78864396f377` in `codex/pureline-network-20261128`. WireGuard's pinned upstream gitlink is `2fec12a6e1f6e3460b6ee483aa00ad29cddadab1`.

**Initial server-protocol evidence alone did not justify disabling HTTP/3.** Both native mitmproxy and the new strict policy passed all 15 requests across HTTP/1.1, HTTP/2 and HTTP/3 to example.com, Google and Cloudflare through fresh, real WireGuard encryption over direct loopback UDP. Later ordinary-browser controls demonstrated a CA compatibility issue and justified explicit TCP compatibility with fast QUIC refusal; see `NETWORK_BROWSER_FALLBACK_2026-11-28.md`. This is protocol evidence, not a physical iPad acceptance result, an inference benchmark, or proof of public UDP reachability.

The independently tested security issue was unknown UDP forwarding. Native mitmproxy forwarded a fixed test datagram to an isolated UDP origin; the policy prevented the origin receiving it. Unsupported UDP and non-HTTP QUIC are deliberately unavailable on this filtering route. This limitation must be presented honestly; allowing these protocols through uninspected could create a filtering bypass.

## Root causes established and limits of the historical evidence

1. `http3=false` in installed mitmproxy 12.2.3 suppresses recognized QUIC handshakes without an immediate protocol rejection. In the controlled TCP-only test, each H3-only probe retransmitted six datagrams and reached its eight-second deadline, while H1/H2 remained successful. Disabling H3 alone can add delays for stale alternatives or clients that insist on H3. The count of QUIC starts alone does not prove failed HTTP transactions or a lack of protocol support.
2. Native `NextLayer` selects `UDPLayer` for unrecognized datagrams and `RawQuicLayer` for unrecognized QUIC applications. These paths have no HTTP image-filter hook. The new policy denies them before any origin forwarding. DNS and supported HTTP/3 still work.
3. ScriptLoader runs before the native NextLayer addon in the installed build. The first policy attempt only inspected an already selected layer and consequently missed the raw UDP case. The real datagram negative control exposed this. The corrected hook invokes the reviewed native selector once, then replaces an unsupported datagram layer before event consumption. Source hashes and version pin this seam, and an ordering regression test exercises it.
4. The old diagnostics aggregated distinct TLS failures into `certificate_or_trust` and `other`. Numeric QUIC crypto alerts also need decoding. V3 separates client vs upstream, TCP vs QUIC, connection stage, protocol, address family, and a fixed error category. A client certificate rejection alone still cannot distinguish a missing CA from application pinning.
5. Oracle currently has no public IPv6 default route; observed IPv6 addresses were Tailscale ULA and link-local. Full IPv6 Internet egress has not been established. No `::/0` route or unverified claim of IPv6 filtering is added by this change.

The historical journal query for 2026-11-28 17:45–18:00 UTC returned no retained service messages. The older counters are process cumulative and cannot reconstruct which failures belonged to the user's 19:48–19:56 Israel-time iPad session. This report does not attribute those cumulative totals to that session or declare their exact cause retrospectively.

## Additive implementation

### `deploy/pureline-wireguard-20261128/network_policy.py`

The default `pureline_http3_mode=auto` preserves supported, intercepted HTTP/3. `tcp` is an explicit compatibility mode. It sets native `http3=false`, sends `Alt-Svc: clear` to invalidate cached alternatives, strips h3 from DNS HTTPS advertisements and drops unusable h3-only/no-default-alpn records. Changing DNS records clears the AD assertion. Existing H1/H2/TLS validation remains intact.

The policy refuses `ssl_insecure`, `ignore_hosts`, `allow_hosts`, and `udp_hosts` bypass configuration. Unknown UDP and raw non-HTTP QUIC are closed before origin forwarding. It does not open an alternate direct path. Installed mitmproxy 12.2.3 source hashes are checked at load; drift stops startup rather than silently weakening the filter.

`pureline_ipv6_dns=blocked` can remove AAAA responses only when client containment has been separately enforced. It is not itself an IPv6 leak prevention mechanism and remains `unchanged` by default. Literal addresses, other resolvers, and platform exceptions cannot be controlled by DNS suppression alone.

### `deploy/pureline-wireguard-20261128/transport_diagnostics_v3.py`

The persisted schema contains a random process epoch, process start/update times, process-lifetime counters, up to 60 minute buckets, and at most 64 recent categorical errors. The connection-reuse LRU is limited to 2,048 in-memory identifiers and never persisted. Atomic output has mode 0600, and an older process cannot overwrite a newer epoch.

No SNI, destination address, full URL, query, cookie, authorization, raw error string, packet data, page content, certificate, or key is persisted. Dimensions and categories are fixed strings. QUIC crypto alert codes are mapped to TLS categories; local capacity, deadline and cancellation are distinct from certificate rejection. Failed handshakes may legitimately have unknown negotiated protocol. The process scope is explicit to prevent cumulative totals being mislabeled as a test-window measurement.

Set `PURELINE_TRANSPORT_DIAGNOSTICS_PATH` to a release-specific diagnostics file. Do not run two unrelated services against one diagnostics path.

### `deploy/pureline-wireguard-20261128/pureline_health.py`

The only endpoint is `GET http://192.0.2.2/.well-known/pureline/health?nonce=<32 lowercase hex characters>`. It never forwards to an origin. Any other request to that reserved host receives a bounded 400 response. Requests must be bodyless, port 80, exact path, and either WireGuard mode or a regular proxy connection with both socket endpoints on loopback.

Readiness requires `PURELINE_RUNTIME_MANIFEST_ID` to be an exact 64-character lowercase SHA-256 string, plus the registered `purelineverifiedfilter` candidate with an open pool and nonempty workers that are warmed, alive, and not poisoned. The payload includes `schema:1`, echoed nonce, Boolean `ready`, manifest identity, timestamp, and `{ipv4:"filtered",ipv6:"unsupported"}`. Ready returns 200; not ready returns 503. All responses are bounded to 512 bytes and use no-store. The nonce is never persisted by the addon.

This endpoint establishes filter-server readiness at a moment in time, not universal filtering coverage or a cryptographic model attestation. The app must not infer readiness from the tunnel's connected state alone.

### Reusable lab

- `init_protocol_lab.py`: creates fresh keys and a compatible private client JSON in a dedicated 0700 directory; refuses to replace keys. Parent integration can use its own ports and runtime.
- `cmd/protocol-client/main.go`: existing pinned WireGuard-Go/netstack dependency; loopback TCP CONNECT/HTTP adapter plus optional UDP bridge to one fixed origin. No shared production profile. UDP binds the first local client, so restart between independent QUIC clients.
- `h3_probe.py`: aioquic H3/QUIC-v1 probe with required certificate verification; outputs only timings, status, body byte count and digest.
- `run_protocol_matrix.py`: direct vs real encrypted WG H1/H2/H3 comparison; records connection reuse and stops every owned process.
- `run_network_security_controls.py`: raw datagram, TLS rejection, deliberate pin mismatch, and synthetic-health negative controls.

Runtime: `/srv/pureline-poc/network-lab-20261128` (private and outside git). Ports: TCP 18620 adapter, UDP 18621 WG, TCP 18622 isolated regular listener, UDP 18643 fixed H3 bridge, UDP 18645 isolated echo origin. No public port or production routing change is required. The bridge is a test transport, not a product VPN implementation.

## Recorded acceptance evidence

Evidence is in `tools/wireguard-lab/evidence/network-20261128/`.

| Receipt | Result | Boundary |
| --- | --- | --- |
| `unit-network-controls.json` | 19/19 passed | Privacy, process epoch, bounded retention, policy ordering/source pin, DNS/Alt-Svc, unsafe-option rejection, and health validation/readiness |
| `protocol-baseline-built.json` | 15/15 WG HTTP requests 2xx; all direct comparison requests succeeded | Three public origins; no inference; actual loopback UDP WireGuard |
| `protocol-policy-auto.json` | 15/15 WG HTTP requests 2xx; no TLS/HTTP errors; nine DNS queries/answers | Strict UDP policy preserves H1/H2/H3; first and repeat H1/H2 requests |
| `protocol-policy-tcp.json` | 8/8 H1/H2 requests 2xx; both H3-only probes fail at bounded deadline as intended | H3 suppression is not an immediate fallback signal; not a browser fallback claim |
| `security-controls-selector-fixed.json` | 12/12 controls passed | Actual UDP-origin and certificate-rejection controls; no inference |
| `apple-ipv6-sdk.json` | Read-only SDK/source observations with hashes | iPhoneOS27.0 SDK and actual pinned WireGuardKit, not physical IPv6-only traffic |

The first runner attempt before the Go binary existed is retained as `protocol-baseline.json`. The first raw-datagram policy attempt is retained as `security-controls.json` and is superseded by the selector-fixed receipt. They are evidence of failures found and corrected, not passes. The temporary wrong executable path `/srv/pureline-poc/venv/bin/python` failed before launching a test; the successful command used `.venv/bin/python`.

### TLS controls

| Controlled condition | Observed result |
| --- | --- |
| Trusted lab CA, H2 | 200, verified certificate chain |
| Client does not trust lab CA | curl exit 60; client/TCP/handshake `unknown_ca` |
| Deliberately wrong public-key pin | curl exit 90; no verification relaxation |
| Self-signed upstream | 502; upstream/TCP/handshake `self_signed` |
| Expired upstream | 502; upstream/TCP/handshake `certificate_expired` |
| Wrong-host upstream | 502; upstream/TCP/handshake `hostname_mismatch` |
| Untrusted lab CA over QUIC | Rejected; client/QUIC/handshake `self_signed` |
| Trusted lab CA over QUIC after restart | 200, ALPN h3, QUIC v1 |
| Health without a filter pool/manifest | 503, ready false, matching nonce |
| Invalid health nonce | 400, no origin request |

BadSSL's fixed public negative-test origins were used for upstream cases. Production browsing logs were not saved or inspected to obtain these results. Pinning is only established in the deliberate client-side test; it is not inferred from an opaque server alert.

### Timing observations, not a performance claim

For example.com, the strict-policy WG first H1 request took 70.0 ms and the repeat 20.6 ms; H2 took 48.9 ms then 16.0 ms; H3 first byte took 70.3 ms. For Google, H2 took 573.5 ms then 437.3 ms and H3 first byte 311.7 ms. Cloudflare H3 first byte varied between 1.21 and 1.33 seconds in the two WG runs, substantially slower than its direct control. These small samples warrant a browser/full-page test, not a generalized claim that H3 is faster or slower. All repeats recorded zero new curl connections, consistent with server reuse telemetry.

## IPv6 containment and NAT64 integration guidance

The actual SDK confirms `NETunnelProviderProtocol.includeAllNetworks` (inherited from `NEVPNProtocol`) is available on iOS 14+. Set it to true for the remote filtering profile. Set `excludeLocalNetworks=false` explicitly because the iOS default is true. `enforceRoutes` is ignored when `includeAllNetworks` is true; setting it false makes intent clear. Keep the selected APNs/cellular exceptions explicit and disclose them alongside Apple's unavoidable control-plane, captive-network, cellular-only and companion-device exclusions. Re-save and reload system preferences before connection, and treat failure as a connection error.

Do not use `NEPacketTunnelNetworkSettings.includeAllNetworks`. Although current web documentation exposes its IP-family enum, the installed iPhoneOS27.0 SDK marks that property unavailable on iOS, macOS, tvOS and watchOS. The existing Boolean profile property is the usable API.

Leave the current functional IPv4 WG route intact; do not add `::/0` and claim an IPv6 egress path that the server does not have. The product state should describe IPv4 filtering and intended IPv6 containment with a physical dual-stack/IPv6-only leak and availability gate. Simulator or Mac proxy tests do not establish this gate.

Pinned WireGuardKit is not categorically incompatible with IPv6-only access networks: on iOS, `Endpoint.withReresolvedIP()` calls `getaddrinfo` with `AF_UNSPEC` and flags zero for DNS64 translation of numeric or named endpoints. The settings generator uses this during initial setup and endpoint updates; `NWPathMonitor` reruns endpoint resolution on changes. The macOS implementation returns the endpoint unchanged. Therefore a Mac lab cannot prove iPad NAT64 behavior, and IPv6-only/DNS64 connection, Wi-Fi/cellular transitions, and literal-IPv6 leak checks still require an actual device/network.

## Integration and remaining gates

Load the three additive addons alongside the queue/model candidate using `-s`, include the `pureline_quic_fallback.py` dependency from the browser supplement, set a dedicated v3 diagnostics path and the exact runtime-manifest digest, and retain upstream certificate verification. The browser supplement recommends explicit TCP compatibility with fast QUIC refusal for deployment; isolated H3 protocol tests use `auto`. No integration patch is needed in the queue candidate: its worker readiness contract is preserved. The queue owner separately verified real H2 multiplexing and reset/cancellation.

Real Chromium H3 and ordinary browser fallback controls are documented in the browser supplement. Pending separate evidence: full-filter H3 multiplexing/cancellation, integrated gallery timing and accuracy/soak tests, production deployment and rollback, iOS lifecycle integration, actual device IPv6 containment/NAT64, and TestFlight. Nothing in this report marks those remaining gates complete.

## Primary technical references

- [mitmproxy protocol support](https://docs.mitmproxy.org/stable/concepts/protocols/): HTTP/3 supported in WireGuard mode, QUIC v1, and browser-compatibility caveats.
- [mitmproxy modes](https://docs.mitmproxy.org/stable/concepts/modes/) and [options](https://docs.mitmproxy.org/stable/concepts/options/).
- [RFC 9114](https://www.rfc-editor.org/rfc/rfc9114.html): HTTP/3 and the HTTP-version fallback error; this implementation does not invent an unauthenticated QUIC close response.
- [RFC 7838](https://www.rfc-editor.org/rfc/rfc7838.html): `Alt-Svc: clear` cache invalidation.
- [Apple VPN routing](https://developer.apple.com/documentation/networkextension/routing-your-vpn-network-traffic.md) and [NEVPNProtocol.includeAllNetworks](https://developer.apple.com/documentation/networkextension/nevpnprotocol/includeallnetworks.md): containment semantics, network transitions and exclusions.
- [Apple NEPacketTunnelNetworkSettings.includeAllNetworks](https://developer.apple.com/documentation/networkextension/nepackettunnelnetworksettings/includeallnetworks.md): documentation visibility is not SDK availability; see hashed local SDK evidence.

Source-level findings come from the installed, hash-pinned mitmproxy and the actual pinned WireGuard source; they are not inferred from documentation alone.
