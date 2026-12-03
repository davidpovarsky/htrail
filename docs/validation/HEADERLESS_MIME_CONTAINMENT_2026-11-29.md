# Headerless and misleading-MIME response containment — 2026-11-29

## Why the previous controls were insufficient

The actual WKWebView WireGuard run02 displayed the6322-byte original fixture from a text/plain response; the controlled origin supplied a forged allow header. That phase recorded no image analysis, while the explicit image-destination CLI control had passed. Image request headers and origin Content-Type therefore cannot provide an inspection exemption. The raw failed browser receipt remains unchanged. The separately loaded inline fixture produced a1009-byte replacement, with decoder-specific pixels still being calibrated independently.

## Change

The pinned mitmproxy HTTP adapter now withholds an unclassified response head and bounded prefix before choosing the image or streaming path. It recognizes raster/container signatures and bounded SVG/XML prologs, including fragmented UTF16/32 BOMs. A recognized image returns to the existing payload admission, immutable acquisition/service clocks, full bounded decode and model inspection; recognizing a signature never permits an image. Synthetic/materialized responses use the same classifier before their hooks.

The gate retains at most64KiB encoded input per response,512 decoded classifier bytes and128 owners (at most8MiB retained wire prefixes), with an immutable18-second prefix deadline. Decoder work is retried only at doubling encoded sizes. Gzip, deflate and the pinned bounded Brotli API are supported, up to two encoding layers. Enabled requests advertise only supported codecs that the client accepts. Nonimage bytes and encoding are forwarded exactly. Unknown codec, exhausted ambiguous prefix, capacity or deadline produces a valid explicit safe replacement. Cancellation clears prefix storage and image admission; wakeups route weakly and do not retain completed streams. Native framing validation remains enabled before prefix admission.

No model, prompt, threshold, weight or inference precision changed. Arbitrary procedural canvas/video and preexisting browser state are not newly claimed as classified image coverage.

## Verification available at this commit

Attempt01 is retained as failed: the test fixture omitted native HTTP options and leaked its test Master logger across event loops, and its synthetic gzip setup encoded an already encoded representation. Attempt02 passed35 methods. Peer review found an additional fragmented UTF16BE BOM case, corrected before this source was qualified; UTF16/32 bytewise positive/negative controls now cover it.

Attempt03:44 methods/cases passed:11 bounded parser methods,14 real pinned HTTP state-machine methods (including eager task factory, no-before-verdict output, gzip/Brotli, exact nonimage streaming, malformed framing, cancellation,128-owner exhaustion/cleanup and UTF16BE),13 existing image-destination controls and6 immutable service-budget/native-event controls. The latter use synthetic child processes. All use zero real model calls and zero network requests. MainPID0/exit0 was verified after completion. Source snapshots, logs and receipts for all attempts are retained here.

Actual WireGuard and WebKit rechecks are still pending at this commit. This document is not production acceptance or a completed speed/quality/soak gate.
