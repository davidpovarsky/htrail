# Real upstream MIME prefix and public collection plan — 30 November 2026

## Stream gate

The fixed materialized-response WireGuard/browser gate passed at source0c906.
The next probe tests actual upstream socket response delivery. It does not
replace that successful evidence or the original failed WK02 receipts.

`tools/wireguard-lab/probe_streamed_mime.py` starts one fresh isolated candidate
phase at an exact clean canonical source and manifest, using the existing
two FP32 workers, CPU150%/weight1000, MemoryHigh1536MiB/MemoryMax2GiB,
unchanged HostGuard and native transport join cleanup.

A separately owned HTTP server listens only at127.0.0.1:18979 on Oracle. The
Mac sends requests through its existing loopback HTTP proxy and real encrypted
WireGuard peer, carried over pinned SSH/TCP. Curl is explicitly forced to use
the proxy for the target loopback address. Existing lab transport controls
already demonstrate Oracle-loopback upstream reachability; no route or
firewall change is proposed.

This origin sends actual HTTP response headers and body writes. It never
creates a synthetic `flow.response`. Its fixed first writes are1,1,2,7,31 and128
bytes, with brief pauses before the first42 bytes are complete. These are
application write boundaries; TCP may coalesce them. The existing state-machine
controls separately prove byte-by-byte handling.

Exactly seven requests are frozen, without retries or added live browsing:

| Label | Upstream Content-Type | Content-Encoding | Required result |
| --- | --- | --- | --- |
| headerless | Absent | Absent | Exact qualified JPEG |
| text-plain | text/plain | Absent | Exact qualified JPEG |
| gzip | application/octet-stream | gzip | Exact qualified JPEG |
| double-gzip | text/plain | gzip, gzip | Exact qualified JPEG |
| deflate-html | text/html | deflate | Exact qualified JPEG |
| gzip-css | Absent | gzip | Original encoded CSS bytes and encoding |
| identity-script | application/javascript | Absent | Original script bytes, no encoding |

All five positive cases use the same fixed6322-byte public image with SHA256
7ae9db9990bb424cc1cf68b6af248e7b88e7add27109a6d951eb5b4f881eda98.
The frozen protected output remains1009 bytes with SHA256
c3780d9a4324d90a15f89d20ac76a75ea16790044e60ece184d585668190f2cd.
Every origin response supplies an untrusted allow label; positive acceptance
requires qualified bytes and the filter's blur/policy headers with image/jpeg
and no stale content encoding. A valid placeholder fails every positive case.
The two non-image payloads are fixed harmless CSS/JavaScript, checked for exact
wire-body hash and encoding preservation.

The first positive may invoke the models; later equivalent decoded inputs may
reuse the existing result cache. Actual worker counters will be reported, not
assumed. Each curl has its original20-second HTTP deadline and bounded files.
Collection stops on the first failed case. The unique curl PID/command is
recorded and reaped, including on exceptional cleanup. The owned server and
native candidate unit must close successfully. No production service, peer,
private key, profile or trust store changes.

Before launch, source and all seven generated Mac clients and the generated
cleanup program were compiled without execution. Frozen harness source SHA256:
24f77a7f3238a7e06a02d3096336d825efa5b64ae0e9ae253d3e04491cddaf5d.
No listener, browser or model was started during that preparation.

## Fixed public collection

After stream correctness and after a separate compute grant, use the existing
`run_filtered_webkit.py` collection on these eight existing labels in order:
example, neverssl, google_search, google_images, google_images_query, wikipedia,
commons, nature.

Each label starts a fresh candidate phase and two fresh workers with empty
filter caches. Each performs a first navigation and one same-store repeat.
The existing50-second navigation and120-second gallery observation budgets,
source/binary hashes, scoped CA validation, no direct failover, resource
counters and native join cleanup remain mandatory.

A completed page failure is retained while the frozen remaining targets
continue, as the existing collection protocol specifies. An infrastructure,
ownership or host-guard failure stops the collection. CAPTCHA, HTTP429,
consent or upstream reachability failures are recorded as such. No challenge
or access-control bypass is proposed, and no case is relabeled as a pass.
Paced gallery duration is not download latency.

The source must remain pinned through every phase startup: the existing phase
CLI checks canonical HEAD each time. Root owns that pin and the compute grant.

## Soak

The existing1800-second native soak is deferred until the final runtime,
performance source and acceptance contract are frozen. A diagnostic soak on
an unqualified intermediate source cannot establish final release acceptance.
No physical iPad Network Extension, native WAN UDP, IPv6 handover or TestFlight
acceptance is implied by either planned Oracle/Mac test.
