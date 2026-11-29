# Native animation and SVG candidate — source contract

This is an additive representation adapter. The qualified `DirectImageSafetyAnalyzer`, raster preprocessing, detection fusion, prompt bank, weights and policy thresholds are unchanged. Model qualification is a later, separately authorized phase.

## Animation

An ordinary one-frame raster follows the same analyzer call with the original bytes. A GIF, APNG or WebP sequence must have a complete ImageIO container and at most 64 frames. The adapter verifies dimensions before frame decode, caps each raster at 1536 pixels on its longest side and 2,359,296 pixels, and caps the sum at 16 million pixels. Smaller configured limits still apply. Input retains the configured byte bound; normalized output has a 4 MiB hard cap enforced by a `CGDataConsumer` that refuses bytes beyond it.

Each indexed, composited ImageIO frame is converted to a full-canvas opaque sRGB raster over white. That exact lossless PNG goes through the existing classifier. Completed identical-frame verdicts may be reused only inside this inspection and its unchanged configuration revision. ALLOW requires all frames and complete configured evidence. An early sufficient policy block may stop work and records visited/total frames; incomplete evidence is a safe denial, not recognized prohibited content.

Allowed animations are delivered as a canonical APNG, not the original container. Every output frame is decoded again and its pixel hash and timing compared with the inspected sequence. Opaque full-canvas frames remove dependence on later-cycle disposal/blend state. Existing timing is retained where nonzero; a source delay of zero is normalized explicitly to 100 ms. Loop count is carried through ImageIO's public properties. The response is no-store with a corrected MIME and representation headers.

Cancellation, configuration revision and a single 60-second monotonic deadline are checked at frame boundaries and after classifier calls. A memory predicate is checked before each frame. No detached render/model task is abandoned. These checks **do not forcibly interrupt** a synchronous ImageIO, CoreGraphics or Core ML call. Existing local image/inference admission ownership remains in force for the inspection; this change does not claim new inter-image fairness or animation latency improvement.

## SVG dependency and security boundary

The package is **SwiftDraw 0.30.0**, exact upstream commit `184372f0b9ca3f2b416e51e869ca93cfaed5c8a9`, under the unmodified permissive zlib license. Its Package.swift SHA-256 is `3305cba215aaedc531a1714530492fab28af9a4c27797109fd9a164a071072f1`; the reviewed source archive is `4670fc4193ff938e423d9307ae988ec77865707312b74bec6818121ba6c753aa` (4,421,672 bytes). It declares no external package dependencies. The iOS project pins the revision, and ImageFilterCore's pre-build guard checks the generated SwiftPM lock. The app, PacketTunnel and RuntimeHost link the same Core implementation and embed its license notice. Final build attestation must also bind the actual resolved checkout and framework.

Primary source:

- https://github.com/swhitty/SwiftDraw/blob/184372f0b9ca3f2b416e51e869ca93cfaed5c8a9/Package.swift
- https://github.com/swhitty/SwiftDraw/blob/184372f0b9ca3f2b416e51e869ca93cfaed5c8a9/SwiftDraw/Sources/SVG.swift
- https://github.com/swhitty/SwiftDraw/blob/184372f0b9ca3f2b416e51e869ca93cfaed5c8a9/SwiftDraw/Sources/LayerTree/LayerTree.Builder.Layer.swift
- https://github.com/swhitty/SwiftDraw/blob/184372f0b9ca3f2b416e51e869ca93cfaed5c8a9/DOM/Sources/DOM.SVG%2BParse.swift
- https://github.com/swhitty/SwiftDraw/blob/184372f0b9ca3f2b416e51e869ca93cfaed5c8a9/SwiftDraw/Sources/Log.swift

The selected API is `SVG(data:)` followed by drawing to our bounded CGContext. File/named constructors and AsyncSVGView are never used; the latter does contain URLSession code. The data rendering path accepts only embedded PNG/JPEG image data. Font code can use installed or embedded fonts, so this candidate rejects text/font-face rather than silently depending on ambient fonts. There is no JavaScript runtime in this path.

The upstream parser deliberately skips some invalid/unsupported content. Consequently its returned image is insufficient evidence of complete SVG coverage. Pureline first rejects unknown visual elements, attributes and CSS, foreign objects, scripts/events, DTD/entities, processing instructions, external/relative/file references, text/fonts, filters, masks, patterns, nested SVG viewports and unsupported styles. A fixed supported subset includes paths/shapes, ordinary groups, transforms, fill rules, opacity, nested clip paths, gradients/inheritance, simple CSS element/class/ID selectors and bounded embedded single-frame PNG/JPEG. Unsupported data is explicit failure, not a partially rendered ALLOW.

Preflight caps XML nodes (1024), depth (32), expanded graph depth (12), path segments (16384), numeric values (65536), references (256), reference depth (8), expanded graph visits (4096), embedded images (16), total embedded raster pixels (8 million), source bytes and output pixels. Missing references and cycles fail before rendering. Embedded image bytes must decode as the declared format, have one complete frame, meet bounds and use orientation 1. Editor metadata is accepted only in explicitly browser-inert metadata/namedview subtrees.

The renderer is serialized. A process-global diagnostic handler retains only a failure bit; it never logs source text or URLs. Any renderer warning/error rejects the result. The synchronous render has cancellation and two-second before/after deadline checks, with no claim of hard preemption inside a graphics call. Only the exact PNG passed to the classifier is eligible for delivery. White-background normalization and unsupported features remain compatibility limitations to report.

## Required no-model gates

The initial decoder evidence remains separate: 51 raster frames matched the independent Pillow references, while the prefrozen assumption that ImageIO would return nil for SVG failed (it returned a zero-frame invalid source). No SVG decode support was inferred from that object.

New controls use the exact candidate production files with a clearly synthetic verdict closure. They cover full frame/Pillow pixel equality, normalized output round-trip, late positive evidence, incomplete evidence, exact duplicate-frame reuse, malformed/truncated inputs, memory/byte/pixel/frame/aggregate/output limits, cancellation after the last verdict, configuration changes and immutable deadlines. Eleven independent CairoSVG renders cover coordinates, fill rules, group opacity, transforms, nested clips, gradients, CSS and an embedded raster. Their thresholds are frozen before the candidate is run: mean absolute RGB difference at most 3 and fraction of pixels with any channel error above 32 at most 0.02. Failed comparisons are retained, not redefined as passes.

All frozen 31 known SVG fixtures receive a no-model preflight/render inventory. Rejected rows remain visible in the later format-recognition denominator; no curated logo override or allowlist is imported from the server. The later actual formats116 and independent quality phases require the final compiled source and separate execution grants. No proxy, simulator or Mac-only control establishes physical iPad/Network Extension acceptance.

Apple's public ImageIO destination and APNG APIs document sequential frame writing and timing/loop properties:

- https://developer.apple.com/library/archive/documentation/GraphicsImaging/Conceptual/ImageIOGuide/ikpg_dest/ikpg_dest.html
- https://developer.apple.com/documentation/imageio/cgimagedestination
- https://developer.apple.com/documentation/imageio/png-image-properties
