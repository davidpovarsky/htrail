# Pureline ordinary-browser QUIC and bounded TCP fallback — 2026-11-28

This supplements `NETWORK_PROTOCOLS_2026-11-28.md`. It distinguishes supported server protocols from the certificate policy of an ordinary browser, and provides a tested alternative to silent QUIC suppression. No production service, public port, firewall, global route or trust store was changed in this lane.

## Decision supported by the browser evidence

The candidate production setting should be explicit TCP compatibility mode (`pureline_http3_mode=tcp`, `pureline_quic_fast_reject=true`) for this CA-based filtering path. The default addon option remains `auto` so protocol labs can exercise inspected HTTP/3; deployment must choose the mode deliberately. H1/H2 certificate validation remains enabled. HTTP/3 stays available as an isolated interoperability test, not a claim of ordinary-browser CA compatibility.

The initial aioquic controls proved that mitmproxy can inspect QUIC-v1 HTTP/3 through WireGuard. Chromium 159.0.8154.6 also displayed the real example.com page over H3 with the explicitly forced origin and the isolated lab certificate SPKI. Both its CDP protocol and navigation `nextHopProtocol` were `h3`, the returned 577-byte HTML digest matched the direct response, and page JavaScript ran. That forced-origin test is not ordinary-browser certificate-trust acceptance.

Without the force-QUIC flag, the browser learned an H3 alternative, attempted QUIC, and reported a client-side QUIC certificate verification failure while continuing to load HTML and JavaScript over H2. Chromium's primary implementation requires a known public root unless a permitted origin override applies. The project's QUIC guide describes the custom-CA limitation. This is a plausible, source-supported explanation for the observed forced/ordinary difference. The server-visible reason did **not** include the exact `ERR_QUIC_CERT_ROOT_NOT_KNOWN` token, so persisted telemetry correctly remains `certificate_verification`; it does not assert that exact internal browser error or infer pinning.

This desktop Chromium finding does not establish Safari/WebKit behavior or the cause of the historical iPad errors. Chrome on the iPad uses WebKit. The physical iPad trust, cached alternative, and network-transition gate remains necessary.

## Fast, protocol-valid refusal

`pureline_quic_fallback.py` replaces the silent-drop path only when TCP mode is selected and the native selector has recognized QUIC. The reviewed mitmproxy selector wraps the client layer in a `ServerQuicLayer`, so both relevant forms are covered before either opens an upstream connection.

For a QUIC-v1 Initial datagram, the code checks the packet type/version/CID bounds and AEAD integrity using the version's Initial keys. These keys are publicly derived; this proves packet validity, not client identity. The outer tunnel remains authenticated WireGuard. It then sends a transport `CONNECTION_CLOSE` with `CONNECTION_REFUSED` (code 2), protected at the Initial level, and closes the local flow. RFC 9000 section 10.2.3 permits this early transport close. It does not establish a TLS session, emit an HTTP response, forward original content, disable certificate verification, or invent an application `H3_VERSION_FALLBACK` before HTTP/3 exists.

Only one small response is emitted per layer. The datagram size is bounded to 1,200–4,096 input bytes, the response is no larger than the input, malformed/tampered/unsupported packets receive no reflected data, and no origin connection is opened. QUIC v1 is the protocol supported by the installed mitmproxy deployment. Other protocol versions remain unsupported; this is not an assertion of H3 or fast-refusal support for every QUIC variant.

The addon pins aioquic 1.2.0 and the reviewed crypto/packet-builder source hashes, in addition to the existing mitmproxy 12.2.3 seam hashes. Source drift stops startup. The `pureline_quic_fast_reject=false` lab switch retains native silent suppression for controlled comparisons; deployment uses the tested default true.

### Actual WireGuard comparison

| Control | Observed H3-only behavior | TCP control |
| --- | --- | --- |
| Native suppression | Six outbound QUIC datagrams, no answer, approximately 8,007–8,033 ms until the test deadline | Eight H1/H2 requests succeeded |
| Fast Initial refusal | One outbound and one inbound datagram; aioquic accepted close code 2; approximately 617–622 ms total including the client's draining period | Eight H1/H2 requests succeeded |

The fast result is in `protocol-policy-tcp-fast-wrapper-fixed.json`. The total is an aioquic probe lifetime, not a claim that the network took 600 ms to return a packet. The tested server recorded two deliberate policy refusals and no TLS errors. The first fast-refusal attempt missed the native server-layer wrapper; `protocol-policy-tcp-fast.json` records that failure and is superseded.

## Ordinary browser with a pre-existing H3 alternative

The test uses fresh isolated Chromium profiles, a scoped lab certificate SPKI, real WireGuard, and a fixed HTTPS HTML/JavaScript fixture. No `--origin-to-force-quic-on`, blanket certificate-error bypass, HTTP body cache, or inference is used. The browser's QUIC datagrams travel over the private SSH carrier to the Oracle-local WireGuard client; this is not a public-WAN-UDP or iOS Network Extension test.

The fixture deliberately advertises H3 on its first HTML/JavaScript responses to model a stale alternative. The TCP policy then clears later advertisements normally. The successful seeded control recorded a real fast QUIC refusal while all four navigations and all four JavaScript loads completed as H2/200; the script's explicit DOM marker confirmed execution. The first FCP was 272 ms, then 80/84/88 ms; TTFB was 229 ms, then 71–73 ms. These are fixture measurements from `chromium-tcp-seeded-fixture-corrected.json`, not general Internet page-speed estimates.

The paired fresh-profile results are recorded by `run_browser_protocol_series.py` in `paired-protocol-02-summary.json`. All five profiles, 20 navigations and 20 JavaScript loads passed. The series alternated AUTO and TCP, with a separate seeded-alternative control. Samples are deliberately small and show compatibility/negotiation cost; the parent's large-gallery and sustained-load acceptance is separate.

| Ordinary browser control | AUTO | TCP compatibility |
| --- | --- | --- |
| Fresh profiles / navigations | 2 / 8 | 2 / 8 |
| Median first byte | 74.05 ms | 71.55 ms |
| Median first contentful paint | 86 ms | 84 ms |
| Median navigation load | 156.75 ms | 153.15 ms |
| Client QUIC attempts | 2 | 0 |
| Client QUIC certificate failures | 2 | 0 |
| HTML/JS response and execution checks | All passed | All passed |

The separate seeded TCP profile triggered one actual QUIC refusal and still completed four H2 navigations plus four script loads, after which the policy cleared advertisements. The modest timing difference does not establish QUIC as the principal cause of slow galleries. The demonstrated benefit is removal of unnecessary failed QUIC attempts with maintained browser compatibility. These counters belong only to these fresh controlled process epochs.

## Telemetry, configuration and evidence quality

V3 now records a duration bucket for failed handshakes. It has a separate `quic_untrusted_root` category **only** if the explicit browser error token is available. The generic certificate failure remains generic. No hostname, URL, cookie, key, credential, certificate or raw error text is persisted.

Transport mode and native `http3` can no longer silently disagree. Changing the mode sets the matching native option, and contradictory configuration is refused. The integrated candidate also exposed an existing `ignore_hosts=[localhost,127.0.0.1,::1]` configuration. The parent removed these bypasses in the candidate rather than weakening the new policy. `ssl_insecure=false`, empty `ignore_hosts`, empty `allow_hosts`, and empty `udp_hosts` are required.

The final focused checks passed 23 network/health/privacy cases and five packet-refusal cases (`unit-network-fast-final.json`). They cover accepted close code, packet tampering, size and version rejection, reflection bound, no origin open, native layer selection, mode coherence, and privacy. An earlier test fixture omitted the mock event loop; its failure and the corrected targeted result are retained rather than relabeled as a pass.

Several exploratory browser receipts are intentionally excluded from performance conclusions:

- The first example.com check expected an obsolete `<h1>`. Current HTML has a paragraph and JavaScript. The body digest and current DOM assertion corrected the harness. An error after waiting 30 seconds in that obsolete check is not attributed to production QUIC: the single-client lab bridge also limits reconnection tests.
- A resumed-profile attempt served HTTP disk-cache entries. Its apparent cached `h3` protocol was not new H3 traffic. Later checks require actual transfer bytes, no disk-cache response, and unique navigation URLs.
- The first synthetic-fixture series matched `request.host` as if it were an explicit proxy. In transparent mode it is the destination address; `request.pretty_host` gives the intended authority. The assertions correctly failed on real-origin 404s. Those timings are excluded, and the corrected fixture has explicit served-HTML/JS counters.
- The initial seeded-alternative attempt did not override the intended response. The final fixture writes the two lab-only advertisements after the policy's header hook and requires an observed QUIC refusal before claiming fallback acceptance.

The lab fixture and seeding addons are not deployment components. Deployment must include `network_policy.py`, its new `pureline_quic_fallback.py` dependency, `transport_diagnostics_v3.py`, and `pureline_health.py` in the frozen runtime manifest. No queue, worker, filtering threshold or approved-image policy was modified by this supplement.

## Remaining integration gates

Full-model H3 multiplex/reset testing is prepared in `h3_filter_multiplex.py` and waits for the shared inference slot. It uses the frozen public corpus's expected transformed-byte hashes, includes both allowed and blurred images, requires exact live runtime readiness, and exercises surviving streams plus reuse after reset. It is a protocol regression, not a new independent accuracy study.

Parent integration still owns production rollback/deployment, the final real-browser/gallery and 30–60 minute stability gate, the app lifecycle/UI, signing/TestFlight, and physical iPad IPv6/NAT64/trust checks. No simulator or desktop result substitutes for those device checks.

## Primary references

- [RFC 9000, immediate close during the handshake](https://www.rfc-editor.org/rfc/rfc9000.html#section-10.2.3) and its address-validation/amplification requirements.
- [Chromium proof verifier](https://chromium.googlesource.com/chromium/src/+/refs/heads/main/net/quic/crypto/proof_verifier_chromium.cc), consulted blob `712b6ea544f4709777bb04dfbc775d1234738068`: known-root requirement and host override.
- [Chromium QUIC guide](https://new.chromium.org/quic/playing-with-quic/): custom-CA restrictions and the distinction between ordinary interception and explicit test overrides.
- [mitmproxy protocol support](https://docs.mitmproxy.org/stable/concepts/protocols/): QUIC-v1 support and browser compatibility limits.
