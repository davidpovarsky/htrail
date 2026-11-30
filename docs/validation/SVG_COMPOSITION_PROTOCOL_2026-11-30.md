# Bounded SVG composition protocol — 2026-11-30

Status: independent input freeze before candidate implementation or output inspection. No model calls; this is representation fidelity only.

## Independent oracle

Fourteen synthetic SVGs and the unchanged known SVG 00 are frozen by reference-inputs-v1/manifest.json (SHA256 b4367af9022b44598bc64291e998bbb2742f6af64e0c843f888195038974e003). The independent WK renderer renders every source twice on white, RGBA8 sRGB. Synthetic viewports are 128×128; known SVG 00 is 100×100. Acceptance stays mean absolute RGB error ≤3.0 and fraction of pixels with any RGB channel error >32 ≤0.02. No candidate render is an expected value. Earlier unsupported outcomes and Cairo comparisons remain retained.

## Supported adapter grammar

The downstream adapter consumes inline mix-blend-mode normal/multiply and isolation auto/isolate after the existing strict XML/resource/value/reference gate. Groups with opacity, explicit isolation or non-normal blending use a transparent group canvas, and opacity applies once. Normal non-isolated groups paint into their parent's backdrop. Whole ordinary subtrees are still rendered by pinned public SwiftDraw APIs. Fill/stroke inheritance, global definitions, order, primitive opacity and ordinary subtree clips/transforms remain intact. Normal-only isolation can be collapsed under source-over group invariance; no blend declaration is ignored.

Composition-containing inputs reject stylesheets, use shadow trees, nested definitions and composition in definitions. Only top-level shared definitions are copied into each bounded chunk. A group/root containing descendant multiply rejects transforms and clips; masks/filters/nested viewports remain rejected by the original gate. A multiplied primitive may retain its own transform/clip/opacity, rendered before its outer blend. The root SVG image is isolated; its group opacity is applied once. Non-normal root blending is outside this subset.

Maximum composition depth including the root is 4; multiply boundaries 16; rendered chunks 32; original and total generated SVG bytes each ≤4 MiB; dimension ≤1536 and live raster storage ≤8 million pixels, conservatively accounting for context/image snapshots. Existing renderer checks retain a two-second deadline between synchronous parsing/drawing operations; this is not a claim that CoreGraphics can be preempted. All references are revalidated for each generated whole-SVG chunk. No Vendor edits, system fonts, external resources or detached rendering jobs.

## Semantics basis

W3C Compositing and Blending Level 1: https://www.w3.org/TR/compositing-1/ (SVG isolation, blending and source-over group invariance).
W3C SVG 2 rendering model: https://www.w3.org/TR/2026/CR-SVG2-20261006/render.html (group backdrops and group opacity).

These sources guide the adapter; independent WK pixel controls determine this implementation's acceptance. The known SVG's format pass does not establish classifier accuracy.
