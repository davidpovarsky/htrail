# Headerless and embedded image WireGuard recheck — 30 November 2026

## Result and exact scope

The bounded previously failing inline and misleading-MIME fixtures now pass
through the actual encrypted WireGuard test peer and native macOS WKWebView.
The browser displayed the independently qualified protected pixels in all
four navigations. The original and a successful-looking error placeholder
cannot satisfy the qualified byte/pixel oracle.

Source: `0c906fd843d6b858abfa4bcf712c54211164633a`.
Runtime identity:
`4383324bf27a3827af3f07cb95ccd7ecf40a082d2c0ef3bc30c5662cb81078e4`.
Started11:21:12UTC, finished11:22:16UTC. The full supervisor exited0.

These fixtures use the existing synthetic origin, which materializes an HTTP
response inside the actual proxy. They establish the materialized-response
path and actual browser outcome after the811 prefix-containment change. They
do not replace the pinned HTTP state-machine controls or prove a real
upstream streaming body, arbitrary public browsing, physical iPad Network
Extension behavior, native WAN UDP, image-quality acceptance or a soak.

The separate independent WebKit decoder reference is documented in
WEBKIT_DECODER_ORACLE_2026-11-30.md. No prior WK02 failure receipt was edited.

## Fixed routing05 checks

| Request | Observed outcome |
| --- | --- |
| Inline HTML |254 bytes, original data image removed, one contained HTTP capability, restrictive image CSP |
| First embedded image |1009-byte qualified JPEG, SHA256 c3780d9a…;1.020s observed |
| Same embedded capability repeat |Exact same1009-byte JPEG; explicit cache hit;0.162s |
| Unknown capability negative control |Valid1813-byte safe PNG with explicit embedded-image-unavailable reason |
| Separate external image |Exact qualified JPEG,0.159s |
| Misdeclared image with explicit image destination |Exact qualified JPEG,0.154s |

The unknown-capability replacement is the expected negative control. It is
not counted as correct image classification. All three positive image
routes returned the existing independent byte oracle
`c3780d9a4324d90a15f89d20ac76a75ea16790044e60ece184d585668190f2cd`.

## Actual browser WK03 checks

Each target starts a fresh candidate process, two fresh FP32 workers and empty
persistent/in-memory filtering caches. Within a target, the second navigation
uses the same nonpersistent browser store and server epoch. Repeat timing
therefore combines browser and server cache effects.

| Fixed page | Navigation | Native FCP ms | First visible image ms | Qualified displayed pixels |
| --- | --- | ---: | ---: | --- |
| inline_blocked | First |13|1026|Pass|
| inline_blocked | Same-store repeat |18|160|Pass|
| misdeclared_blocked | First |9|1007|Pass|
| misdeclared_blocked | Same-store repeat |12|155|Pass|

Each image was128×128, loaded from HTTP, had an observed request, and produced
RGBA8-sRGB SHA256
`e634926833bbfe5da641f8db508b39108eb6209d47362f1294122c1b59932675`.
This is the independent WebKit decode of the qualified replacement. The
misdeclared response no longer produced the original pixel digest
`ece2ec581a7ed214d5a4dabc39c35bc57001e3346d49e2c8a1799524cbf17c16`
recorded in WK02.

The fixed synthetic misdeclared origin still supplies text/plain and a forged
allow label. The actual browser does not add the routing probe's explicit
Sec-Fetch-Dest/Accept image workaround. The corrected path inspects the body
and the final result is independently checked from displayed pixels.

## Measured inference and resources

Each of the three phases records exactly one inspected and blurred image.
The worker summaries also record one entry each for MobileCLIP2, person
detection, full-image NudeNet and crop NudeNet in each phase. These are actual
image-inspection and module counters, not an assumption based on request
counts. They do not represent three total low-level model forwards.

The units used CPUQuota150%, relative CPUWeight1000,
MemoryHigh1,610,612,736bytes and MemoryMax2,147,483,648bytes. The maximum sampled
MemoryCurrent was986,238,976bytes. The minimum sampled host MemAvailable was
2,653,097,984bytes. Every recorded memory-event counter was zero. No host guard
fired. These short fixture observations are not a high-load capacity result.

## Cleanup

All three transient units are inactive/not-found with MainPID0 and successful
exit. Their cgroup paths and all recorded owned Oracle process IDs are absent.
Both owned WebKit processes were verified reaped. Each native transport
completed its one requested server join, with zero pending tasks, final
connections, close errors or wait errors.

Production remained active at PID2286638 and NRestarts2 throughout. Its
MemoryCurrent was690,909,184bytes in both supervisor snapshots. No production
service, peer, private key, CA trust store, firewall, route or profile changed.

## Retained evidence

`tools/wireguard-lab/evidence/20261130-headerless-wireguard/` contains68
hash-inventoried files: supervisor outcomes and cleanup, routing05 raw
receipts, WK03 raw receipts, per-phase source/runtime identities, worker
counters, browser source/binary preflight, native cleanup and resource ledgers.
Private keys, peer configuration, raw private stderr and duplicated staged
runtime files are excluded. Their absence does not alter the exact runtime
manifest or any failure outcome.

Next gates remain real upstream prefix streaming, the fixed public collection,
the final performance/quality source, and the sustained soak. Those are not
claimed by this bounded result.
