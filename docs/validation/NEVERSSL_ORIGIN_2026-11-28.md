# NeverSSL direct-origin diagnosis — 2026-11-28

The direct controls show that the origin is reachable but its TCP connection
latency varies substantially from both Oracle and the Mac. Earlier timeouts
are not sufficient to blame the filtering path or to declare the origin
universally unavailable.

These were bounded direct curl requests with no VPN, proxy, inference or
browser. DNS returned one A and one AAAA address from both hosts. Receipts
retain counts and canonical answer-set hashes, not IP addresses, raw pages,
headers, cookies or private browsing data.

## Confirmatory run

The corrected second run used an 8-second connect deadline and 10-second total
deadline. Successful responses were HTTP 200, 3961 bytes, with identical body
SHA256 `3a85280212dfd59768f4653a0060063b19d979f9191e1746846df170b116533b`.

| Host / selected mode | TCP connect | Total | Outcome |
| --- | ---: | ---: | --- |
| Mac automatic, selected IPv6 |1.378s|1.606s|200 |
| Mac forced IPv4 |4.161s|4.330s|200 |
| Mac forced IPv6, subsequent request |8-second bound|8.05s|Connect timeout |
| Oracle automatic, selected IPv4 |5.339s|5.547s|200 |
| Oracle forced IPv4 |7.406s|8.336s|200 |
| Oracle forced IPv6 |Immediate|Immediate|No IPv6 route/connect failure |

Mac window: 21:43:03–21:43:17 UTC. Oracle window: 21:43:21–21:43:35 UTC.
The canonical DNS answer-set hash matched across hosts:
`9804f98d359d899c4092a3fe56970ce8e5c93288230121e7cc61cead823d81a2`.

## Earlier attempt and limitations

The first run used a 3-second connect bound. Oracle automatic/IPv4 attempts and
the Mac forced-IPv4 attempt timed out. The Mac automatic and forced-IPv6 calls
returned 200. That establishes failure within the short bound, not absence of
connectivity. Both first-run receipts remain preserved.

Two first-run metadata fields were flawed: the JavaScript redirect detector
was overescaped, and the DNS hash included platform-specific address-family
numbers. Those fields must not be used to compare hosts or to assert no
redirect. The confirmatory script corrected both. Successful documents contain
two script elements and a JavaScript location redirect. Browser navigation
restarts could therefore contribute to `ERR_ABORTED`, but these direct fetches
did not execute JavaScript, so that is a hypothesis rather than a proven
browser root cause.

No filtered before/after latency conclusion is drawn from this small direct
sample. Further browser work must preserve the original requested navigation,
handle actual redirects, and distinguish a new committed document from stale
DOM. Google CAPTCHA was neither visited nor bypassed by these controls.

Receipts: `tools/wireguard-lab/evidence/network-20261128/network-audit/neverssl-*.json`.
