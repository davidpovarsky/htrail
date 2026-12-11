# Native SVG composition result — 2026-11-30

The bounded adapter at source **06d8c5da3a892e803312c0a3d045d3111d51a3c0** passed all **32 new no-model controls** and all **15 independent WK pixel comparisons**. The known SVG inventory now rasterizes **31/31**. This is format/representation evidence; it does not establish classifier accuracy, physical-device acceptance or universal SVG support.

## Actual verification

The independent input protocol was committed first at e03501e5b32086739d1e79cc1afc58717f3a6b60. Its manifest is b4367af9022b44598bc64291e998bbb2742f6af64e0c843f888195038974e003. Independent WK references were complete and frozen at 12:41:18 UTC, before the candidate runtime started at 12:42:10 UTC.

The standalone Swift 6 Release build passed on its first candidate compilation in 10.64 seconds. Binary SHA256: eb710388b465c1643c26b9aa81afa44f0eaedac26ae661982846d0f52766a96a. The two actual runtime processes finished and were reaped by 12:42:13 UTC. Both had zero real model calls and zero public requests.

The new suite contains 15 complete render/classifier-delivery-identity controls, 16 explicit unsupported/complexity/resource rejection controls and one inclusive depth/boundary ceiling control. All 32 passed. The 15 reference comparisons comprise 14 independently authored semantics cases and the unchanged known SVG 00. The limits stayed mean absolute RGB error ≤3.0 and fraction of pixels with any RGB channel error >32 ≤0.02. All 15 passed; eleven synthetic controls were pixel-exact, and the other three synthetic means were 0.22235, 0.23049 and 0.16490 with zero pixels over32.

The existing 64-case representation suite also ran. It retained the same two failures against the original Cairo references (62/64 raw), while the new PNGs for exactly those two cases are byte-identical to the previously reviewed WK-qualified outputs. The prior versioned oracle therefore qualifies those same two outputs by exact identity. The former unsupported-multiply negative is now an unsupported-screen negative; multiply is positively covered by the new independent controls. Previous source, binary, raw results and oracle discrepancies are preserved. This yields 64 separately qualified existing controls plus32 new controls, without rewriting the original results.

## Exact previously unsupported SVG

Input: known-svg-00.svg, SHA256 095fb188212ac25419535feb7aee7a6a7b2d58270ae42a168abf9942d1b44315.

Its original source defines viewBox 0 0 100 100 with no explicit width/height. The browser reports an intrinsic150×150 image; the independently declared comparison viewport and actual native output are both **100×100**. The browser calibrator now has an explicit bounded SVG viewport mode for this case. No width/height attributes were inserted into the source.

The adapter used three ordinary SVG chunks, one multiply boundary and composition depth2. Generated chunk source totals142,816 bytes; conservative maximum live raster charge is60,000 pixels. It produced a13,825-byte PNG with SHA256 **87892cd7a17ad3a394680388543f8d5dfc1f76f21b440f44ff471b42e6386d21**. Independent repeated WK RGBA SHA256 is **1c916e539d7e4c02e039cb6f7c9e16a46f95a269ce200e27e86e400b29e64dab**.

Native versus WK: mean absolute RGB error **0.1596666667**, fraction over32 **0.0003**. The original 30/31 unsupported-format inventory remains retained in the previous evidence; the current31/31 result does not remove any case from any classifier denominator.

## Product behavior and bounds

The adapter uses the original strict preflight tree and pinned SwiftDraw public whole-SVG rendering. It composes bounded transparent groups with CoreGraphics normal/multiply operations, applies group opacity once, and preserves ordinary inherited presentation, global definitions, paint order and supported primitive clipping/transforms. Source-over-only isolation is consumed only under group invariance. Vendor source is unchanged.

Stylesheets, shadow-tree use, nested definitions, composition in definitions and transformed/clipped composition ancestors are explicit unsupported inputs in this adapter. The limits remain depth4 including the root,16 multiply boundaries,32 chunks,4MiB original/generated source, dimension1536 and8million conservatively charged live raster pixels. The two-second deadline is checked around synchronous parsing/drawing; it is **cooperative**, not a guarantee that a running CoreGraphics call can be interrupted. No detached render can outlive its owner.

Native80 was not rerun. Its tested binary and original result/receipt remain preserved. The current native80 source/built/installed request markers were re-audited absent before this no-model runtime.

## Retained evidence and failures

Evidence root: tools/native-models/evidence/20261130-svg-composition.

- comparison-v1.json SHA256 **3459b15cd73dd37e8e7bc2e0d14fa21f1b5ea30353fe4fe922e3ad288214d128**.
- Independent reference-complete-v1.json SHA256 **c7f3598978353ac3bc08423e8382ad677ddead15105cbd91af107f4b26ae8b61**.
- candidate-attempt05 includes exact source/build/runtime receipts, logs, all outputs and previous source snapshots.
- independent-reference and independent-viewport-reference preserve both raw RGBA/PNG repetitions, renderer sources, build/process/plan receipts and input hashes.
- The initial browser wrapper's pre-created-output rejection and the original strict-intrinsic-size rejection remain recorded.
- The first Python comparison script read a nonexistent prior-oracle key named passed and exited before publishing its comparison. The corrected lookup uses the actual synthetic64PassedUnderVersionedBrowserOracle schema field. Both script versions and the failure record remain retained; no candidate runtime, source, reference or tolerance changed.

Full app/PacketTunnel compilation is the next separate gate. Release remains subject to the parent release decision and all other required quality/network/device gates.
