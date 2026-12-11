# Raw TCP coverage and isolated IPv6 audit — 2026-11-28

## Change and reason

`network_policy.py` now denies mitmproxy's selected `TCPLayer` before it can
forward payloads, in addition to its existing denial of unknown UDP and raw
QUIC. It also rejects `tcp_hosts` at startup and during option changes. Normal
HTTP, DNS, negotiated TLS and inspected HTTP/2 retain their own protocol layers.
The new privacy-safe counter is `unsupported_stream_denied`; telemetry records
only the constant transport/stage/category. TLS verification remains required.

The old policy rejected unknown UDP but permitted the generic TCP layer. The
first actual-WireGuard run delivered the synthetic raw TCP marker to both IPv4
and IPv6 echo origins with the supposedly strict policy. The fix closes that
coverage gap. Unknown application protocols now fail closed; their traffic is
outside the supported HTTP filtering contract. This may make unsupported
non-web applications unavailable. No arbitrary raw stream is an allowed
fallback for a required-filtering route.

## Isolation and reproducibility

The experiment uses a fresh Linux network namespace containing only loopback,
new per-phase WireGuard keys and a new CA, fixed documentation IP addresses,
local synthetic HTTP/DNS responses, and IPv4/IPv6 echo receivers. It has no
Internet interface, inference process, host fallback dialer or production key.
Its cgroup is capped at 20% CPU and 384 MiB with no swap and OOMScoreAdjust 700.
No host network, firewall, production service or user trust store changed.

Sources: `cmd/ip-family-probe/main.go`, `ip_family_fixture.py`,
`run_ip_family_audit.py`, and `check_ip_family_receipt.py` under
`tools/wireguard-lab`. Go uses the repository's pinned WireGuard dependency.
The Go HTTPS transport uses the scoped public CA, ordinary certificate-chain
and hostname validation, and no `InsecureSkipVerify` setting. Every phase
includes a deliberate unknown-CA rejection control.

The corrected runner waits for both the public CA and the namespace UDP
listener. Its fixture answers in `requestheaders` so synthetic H1 does not
wait for a nonexistent origin. The original runner had only waited for the CA
and answered in `request`; its first HTTP observations are diagnostic and not
treated as a valid H1/fallback measurement. Both runs are preserved.

## Results

Corrected run: 21:55:57–21:57:06 UTC. All 98 expected request/control observations
match their declared scenarios, with genuine handshakes and bidirectional
encrypted byte counters in each phase. All 25 focused policy, privacy and health
controls also pass. These are traffic results; clean shutdown did not pass.

| Scenario | Observed HTTP/DNS behavior | Raw origin payloads |
| --- | --- | --- |
| No policy, dual inner addresses/routes | H1 and CA-verified H2 work for both families; HTTPS/H1 works; unknown CA rejected | All four UDP/TCP echo controls received |
| Strict IPv4 interface and IPv4 route | H1, verified H2, HTTPS/H1 and dual-name IPv4 lookup work; IPv6-only destinations unavailable | Zero |
| Dual interface but IPv4 route only | Literal IPv4 works; advertised AAAA and dual-name selection time out in this Go client | Zero |
| Strict dual inner addresses/routes | H1, verified H2 and DNS work for both families | Zero |
| Strict IPv6 inner interface only | IPv6 H1, verified H2 and DNS work; IPv4 is unavailable | Zero |
| Strict dual with AAAA stripping | Dual-name requests use IPv4; IPv6-only names have no answer; IPv6 literals still work | Zero |
| Strict dual over IPv6 outer loopback | Same supported HTTP/DNS outcomes as dual inner over IPv4 outer | Zero |

The mixed-interface experiment does not prove browser Happy Eyeballs behavior;
it proves that adding an IPv6 interface while leaving its route absent can
produce real failures. The AAAA experiment proves DNS filtering alone cannot
contain literal IPv6 traffic. Do not deploy `::/0` or claim leak prevention from
these synthetic tests.

## Preserved shutdown failure

The first run had six native-process failures during intentional SIGINT stop.
The corrected run had five: one SIGSEGV and four SIGBUS; two phases exited 0.
The unprotected positive control also failed on stop. All client operations and
counter writes finished before these exits. This is an unresolved shutdown
risk, not a clean stability pass and not evidence that the TCP guard caused it.
The receipt checker separately reports `traffic_contract_pass:true`,
`clean_shutdown_pass:false`, and `full_acceptance_pass:false`. A follow-up will
compare disconnect/drain and ordinary SIGTERM service-stop ordering. No exit
status is masked, and no production stop/restart is performed for this audit.

## Evidence and limits

Receipts are under `tools/wireguard-lab/evidence/network-20261128/ip-family/`.
The run2 summary SHA256 is
`28381eb010f42bc21b3efd07ac895922ae43d906b0ad38ae81ca60336aadfbb7`.
The initial summary SHA256 is
`9f713453dedab8e8ca29606eda603c4965e12599feaa3bae7a1cf15b44008b41`.

The actual Oracle host has no public IPv6 address/default route; its existing
VCN and subnet have no IPv6 prefix. Native inner IPv6 proxying and outer
loopback IPv6 are demonstrated only within the namespace. Public egress,
IPv6-only WAN/NAT64, physical iPad containment, Network Extension routing and
independent image quality remain separate acceptance gates.

Upstream mitmproxy itself documents limited WireGuard IPv6 support:
https://docs.mitmproxy.org/stable/concepts/modes/#wireguard

## Follow-up

The shutdown defect was subsequently repaired and independently exercised with
active traffic. See [the native shutdown report](WIREGUARD_NATIVE_SHUTDOWN_2026-11-28.md).
The original failed receipts above remain unchanged.
