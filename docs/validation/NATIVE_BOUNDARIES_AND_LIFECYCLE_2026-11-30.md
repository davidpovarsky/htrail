# Native boundary, representation and app lifecycle acceptance — 2026-11-30

## Result and scope

Product source **5b9fd56f5d7ff2e558a10bf4774b8d5b873a461b** passes the focused lifecycle and HTTP response boundary checks below. Synthetic representation controls qualify **64/64 under a separately versioned independent WebKit reference for exactly two SVG controls**. The original Cairo result remains **62/64, failed**; it is not edited or relabeled.

Known SVG format coverage is **30/31**, with the exact multiply/isolation example still safely rejected. These controls use no classifier model and make no recognition-accuracy claim. Native80, real app/extension compilation, physical Network Extension behavior and distribution remain separate gates. The Mac inventory found42 simulator entries and0 physical devices.

Evidence root: [20261130-native-boundaries-and-lifecycle](../../tools/native-models/evidence/20261130-native-boundaries-and-lifecycle/). Each transferred file has a byte count, SHA256 and original retained Mac path in [artifact-inventory.json](../../tools/native-models/evidence/20261130-native-boundaries-and-lifecycle/artifact-inventory.json). Executed Python runners, original logs, unsuccessful attempts and source inventories are retained.

## Changes and actual verification

| Change | Why it was needed | Retained result |
|---|---|---|
| Validate complete GIF, PNG/APNG and WebP container framing before classification | ImageIO could report a complete first frame while a later animation frame/trailer was truncated | End and middle truncations of all5 animated fixtures rejected; no classifier call before complete framing |
| Require complete allow evidence in the representation result | A true allow flag alone is insufficient to release a representation | Explicit incomplete-static control passes |
| Ignore whitespace-only CSS declaration fragments | A trailing semicolon plus whitespace incorrectly rejected ordinary safe declarations | Existing cascade reference now passes |
| Accept only the canonical unused \`xmlns:svg\` alias | A redundant correct namespace declaration was rejected; arbitrary namespace rebinding remains unsafe | Correct alias preserves pixels; wrong URI rejected; known SVG coverage29→30 |
| Keep an undecided capped decoded HTTP prefix withheld even when the encoded transport is final | A compressed final chunk with more than512 decoded whitespace bytes could be treated as a completed non-image prefix | Focused actual loopback/prefix suites37/37 pass, including the new whitespace+SVG regression |
| Inspect a bounded complete ISO \`ftyp\` box rather than only the first32 bytes | An image-compatible brand can occur later in a legal box | Late AVIF/HEIF compatible-brand regression passes |
| Reset local readiness on every connection epoch and recheck heartbeat age when republishing | A disconnected or suspended app could reuse a previously healthy local-filter indication | Actual iOS simulator lifecycle suite20/20,0 failures and0 skips |

The native format work was retained from the prior representation branch, then corrected in explicit follow-up commits. No Vendor source, prompt bank, model package, thresholds, labels or new-input selection was changed.

Relevant commits are:

- \`5b672216cb3d4cdac6c2f50a4773b62db1cc0774\`: container completion, complete allow evidence, CSS declaration whitespace and compile correction.
- \`a8013c15ed44224844f920f1894e195d36dc02ab\`: completed bounded-prefix safety and late ISO compatible brands.
- \`e4dc3f664ac99417e1248f3c3e1e97ca32808614\`: current-epoch local readiness and suspension age checks.
- \`5b9fd56f5d7ff2e558a10bf4774b8d5b873a461b\`: exact canonical SVG namespace alias.

### HTTP evidence reuse

The first compiled follow-up produced49 actual distinct tests:14 policy controls,26 response-safety loopback tests and9 prefix tests. One prefix test failed and revealed the real final-chunk completion bug. That failed log remains intact. A result-summary parser also failed after the tests; \`derived-test-summary.json\` parses the retained original log without rerunning it.

After the product fix,11 prefix tests and26 response-safety tests ran and passed: **37/37**. The14 policy controls are reused because their policy, configuration and test source bytes are unchanged; they are not counted as37 new executions. Thus51 distinct relevant controls are covered by the two documented executions.

### Lifecycle evidence

The focused iOS test was built from exact staged source5b9fd56 using Xcode27A266a, arm64 simulator iOS27.0 build24A434. \`lifecycle/test-summary.json\` records20 passed,0 failed,0 skipped. The two new cases exercise disconnect/reconnect and pause/resume evidence freshness. Existing UI evidence for the same root connection controls is retained separately; this suite does not claim a physical packet-tunnel reconnect.

## Correcting two faulty SVG reference images

The original frozen fixture manifest remains \`69ab8c49816d664ee4d44982a3e6403f2d0cbeffbe36a4bbd1206e4865cf3494\`. The original52/56 result, subsequent60/62 result and final62/64 Cairo result remain retained failures under their original oracle. No production render was changed to match a different reference.

A separate owner used a frozen offline WKWebView canvas renderer to decode each of the following unchanged SVG files twice at128×128, on white, as RGBA8-sRGB. The source and input hashes were checked before rendering; CSP permitted only inline data image decoding, with no remote request or model call.

- Nested clips source: \`8fc8fb279e1b6dbecfccae44acd40b653533ad5abc9a3899f361f94808dfd6be\`.
- Embedded PNG source: \`d8adf4bf6d86c768e06126da4b9eecdb33df71d2495d9a035f70beb62c9d0eba\`.
- Independent renderer source: \`4edae5cb448a23e441b6dd5680b15acfcfa897425e6b579aabb42df0217f72e5\`.
- Renderer plan: \`06f3e34cd1a3b826bd8c2bac143c4eb69056974e9e0c4863f28df491590476c5\`.
- Actual WK receipt: \`f5ae9035f907aba84d4e91f9baf32fb9413d224274ca3cda043ca7d3bd8c2102\`.
- Current native control binary: \`0c2a26cc10b4b79edc0d237ec7a04584f9d22be54e089440b3167c5cb7b80dfe\`.

The two independent repeats produce identical pixels. The unchanged tolerances are mean absolute RGB error≤3.0 and at most2% of pixels having any channel difference>32.

| Control | Native vs WK mean / fraction>32 | Cairo vs WK mean / fraction>32 | Result |
|---|---:|---:|---|
| Nested clips | 0.00048828125 / 0 | 18.7855224609375 / 0.2237548828125 | Native qualifies; original Cairo reference disagrees |
| Embedded PNG | 0.043782552083333336 / 0 | 12.1943359375 / 0.2080078125 | Native qualifies; original Cairo reference disagrees |

[svg-browser-reference-qualification-v1.json](../../tools/native-models/evidence/20261130-native-boundaries-and-lifecycle/svg-browser-reference-qualification-v1.json) binds all input, candidate output, original Cairo, renderer and pixel hashes. It also records the native-to-Cairo comparisons. The reproducible comparator imports Pillow only and cannot invoke a model. The64/64 statement is a new, explicitly versioned synthetic-control qualification, not a rewrite of an earlier result.

## Remaining SVG limit

\`wiki-svg-00\`, sourceSHA \`095fb188212ac25419535feb7aee7a6a7b2d58270ae42a168abf9942d1b44315\`, uses CSS \`isolation:isolate\` and \`mix-blend-mode:multiply\`. It remains rejected as \`unsupportedStyle\` and remains in the31-input denominator.

Pinned SwiftDraw0.30.0 revision \`184372f0b9ca3f2b416e51e869ca93cfaed5c8a9\` exposes whole-SVG CoreGraphics drawing. Its parsed group commands are internal; its ordinary layer blend enum has normal, copy, sourceIn and destinationIn, with no CSS multiply/isolation adapter. Applying multiply to the whole SVG would change unrelated groups. The current implementation therefore preserves rejection. A future small downstream compositor would require a separately reviewed strict grammar and independent fidelity controls; no style stripping or Vendor edit is acceptable.

## Resource ownership and retained limits

The focused jobs read live storage status and plans, used the retained compatible caches, bounded their process lifetimes and reaped their own processes. Native80's subsequent new build uses the managed storage wrapper and preserves the old315 compiled witness. No unrelated project, simulator, cache, production service or physical-device state was changed by these controls.

The previous315 quality result remains239/240 original,39/41 challenge and32/34 fourth inputs, with its original zero-new-regression failure retained. That result is reused only through source/model/bank attestation where equivalent. It does not substitute for the frozen new80 gate or the remaining format, physical-device and distribution gates.
