# Integrated browser and MIME diagnostic failures — 29 November 2026

## Current outcome

This evidence preserves completed diagnostics, including failures. It is not
release acceptance. Production, its certificate and the user's peers were not
modified. No iPad or native Network Extension traffic is represented.

The actual routing probe at source ffd5b702bca34bd5594d4d579c24952fbf8f55be,
runtime 8c2c1e3d733278fc5739803ba02ccc137974d12cfabf5b215e9198c78c88a28c,
failed: external, embedded and misdeclared image requests all received a safe
inspection-timeout PNG in about 0.16 seconds after readiness. They did not
receive the previously qualified blur. The uninspected original was withheld.
This is a real integration regression, not load saturation or a successful
classification. The full load matrix was stopped before launch while the
service-budget owner investigates. Prior passing probe02 remains immutable.

## Browser collection01

From 03:00:29 to 03:03:05 UTC, source
47ff4b9f3fa5f998e7ffacb82256e056cd4c2719 and runtime
d8888cd1b3ad339f5a1a37ece850bebc6f3d826bead152804be1c9264a7a93f3 ran three
isolated full-filter phases in native macOS WKWebView over real encrypted
WireGuard carried by pinned SSH/TCP. Each phase had fresh workers and empty
filter cache; two navigations shared one nonpersistent browser store.

| Fixed page | First navigation | Same-store repeat | Interpretation |
| --- | --- | --- | --- |
| Embedded positive fixture | HTTP image rendered; native FCP9ms, first image169ms | FCP30ms, first image179ms | Rendering only; not qualified-blur acceptance |
| example.com | PASS, native FCP549ms, load512ms, h2 | PASS, FCP161ms, load158ms | HTML/styles/script checks passed |
| neverssl.com | FAIL navigation_not_committed after50.010s | Same failure after50.011s | Kept as a failed live-site result |

The fixture's then-current browser checks verified one HTTP image loaded, not
the pixels of the previously qualified replacement. A valid error placeholder
also satisfies that check. Subsequent probe03 demonstrated the immediate
timeout regression in the integrated service-budget runtime. Therefore the
fixture's raw browser passed=true is expressly **not** evidence of a correct
filter decision or useful first-image latency. Raw receipts are not rewritten.
The browser fixture oracle must be strengthened before using it for acceptance.

The whole observed page durations include intentional audit/scroll pacing;
they are not FCP or network download durations. Repeat timing combines browser
and server cache effects. No cold/warm recognition improvement is inferred from
the fixture or cache-row counts.

All three phases performed a real native listener join and ended with no
pending owned handlers, no connections, no close errors and no host-guard
failure. Every memory event counter was zero in these phases. Those cleanup
results do not override any page or classification failure.

## NeverSSL reachability controls

At03:08 UTC, two bounded direct HTTP requests were made from each host, with
neither VPN nor models. Oracle's root and one fixed online subdomain both
timed out before TCP connect at5s. Mac fetched the root successfully over IPv6
in0.406s (HTTP200), but the fixed online subdomain also timed out before TCP
connect. The fixed subdomain is not claimed to be the exact dynamic one used
by every browser navigation.

The filtered phase recorded6DNS queries/6answers,6HTTP requests,3responses2xx,
1response3xx and2upstream IPv4 connect failures. Its TLS failure counts were
zero. These are counters for this isolated process epoch, not the user's
physical-session totals. The evidence points to an upstream reachability
problem for these attempts, without proving a global outage or excusing the
failed browser gate. No redirect, TLS or protocol policy was weakened.

## Pure controls retained

Integrated embedded controls attempt07 passed53 checks with zero model
constructors in0.868s; they ran the new service-budget candidate but did not
prove its live mitm hook lifecycle. The fresh mime29a WK harness build completed
at03:26:27UTC, with52comparison controls and22JavaScript controls passing.
Those are harness checks, not real classification tests.

## Evidence

- tools/wireguard-lab/evidence/20261129-filtered-webkit/attempt-01
- tools/wireguard-lab/evidence/20261129-embedded-routing/attempt-03
- tools/wireguard-lab/evidence/20261129-mime-browser-controls/attempt-01
- tools/filter-quality/evidence/embedded-images-20261129/attempt-07-integrated

The archive manifest records source paths, sizes and SHA256 for every copied
file. Public CA copies and staged runtimes are omitted; they are identified in
the original receipts. Sensitive peer configuration and keys were never copied.
