# Independent WebKit JPEG pixel oracle — 30 November 2026

## Outcome

The independently qualified 1009-byte JPEG, encoded SHA256
`c3780d9a4324d90a15f89d20ac76a75ea16790044e60ece184d585668190f2cd`,
produces WebKit RGBA8-sRGB pixel SHA256
`e634926833bbfe5da641f8db508b39108eb6209d47362f1294122c1b59932675`.
Two fresh nonpersistent WKWebView renders agreed exactly.

The fixed 6322-byte original, encoded SHA256
`7ae9db9990bb424cc1cf68b6af248e7b88e7add27109a6d951eb5b4f881eda98`,
produces a different pixel SHA256,
`ece2ec581a7ed214d5a4dabc39c35bc57001e3346d49e2c8a1799524cbf17c16`.
Both original renders agreed. An original therefore remains a failing browser
filter result under the corrected reference.

This distinguishes the two previous WK02 observations. The inline image's
recorded pixels match the independently qualified replacement; its prior
Pillow-derived reference was not the same decoder output. The misdeclared
image's recorded pixels match the original. Its unfiltered delivery remains a
real containment failure. The old receipts are not edited or relabeled as a
passing suite.

## Independent inputs and execution

The positive JPEG was retained by the earlier routing04 byte-qualification
probe, before this calibration and before the next candidate recheck. Its
encoded SHA256 is the existing frozen delivery oracle. The original is the
same fixed public corpus asset. Neither current candidate responses nor
observed candidate pixels are calibration inputs.

`CalibrateOfflinePixels.swift` validates every bounded input against its
declared encoded SHA256 before creating any browser. The prepared plan SHA256 is
`06f3e34cd1a3b826bd8c2bac143c4eb69056974e9e0c4863f28df491590476c5`.
The source SHA256 is
`4edae5cb448a23e441b6dd5680b15acfcfa897425e6b579aabb42df0217f72e5`.
The native executable SHA256 is
`fb5273fcee34c53d6bf67a7bc8a310e9a460cd89851d47223389e039f16c7359`.

The app uses a data image, a nonpersistent WebKit store, an explicit sRGB
canvas, a fixed natural size of 128 × 128, a CSP allowing only data images,
and a delegate rejecting every non-about navigation. It performs no model
calls. Every render recorded zero resource entries and no rejected navigation.
Its own process exited0 and was verified absent.

The same one-time offline run also decoded two existing SVG controls at the
native lane's request, on a white background. Each repeated render was stable.
Their PNG and RGBA outputs are retained as independent renderer observations;
they do not alter those controls' prior expected images or pass status.

| Input | Rendering repetitions | Pixel SHA256 |
| --- | ---: | --- |
| Qualified JPEG replacement | 2 | e634926833bbfe5da641f8db508b39108eb6209d47362f1294122c1b59932675 |
| Fixed original JPEG | 2 | ece2ec581a7ed214d5a4dabc39c35bc57001e3346d49e2c8a1799524cbf17c16 |
| Nested clip SVG | 2 | dca9121ecf8cede97fe63a65e715a4f567c58f9f387cf2a79d0c5187b54b172c |
| Embedded PNG SVG | 2 | 57de228897f3ee486beb2b6512fe3adb2b5c1f24ab1358e8eb1e9b4736c5c089 |

The Mac used macOS27.0 build26A428, Xcode27.0 build27A266a and Swift6.4 in
Swift5 language mode. Its existing network-harness module cache was reused.
The first compiler invocation failed because it omitted `-parse-as-library`;
its source and failed log remain intact. The corrected command added that
compiler option, compiled successfully in1.72s, and passed ad-hoc signature
verification. A preliminary remote-script quoting error occurred before any
remote source was written; no rendering or inference was performed in that
failed attempt. The actual eight-render run took1.95s.

## Browser harness correction and checks

Only the fixed browser fixture's expected pixel SHA changes from the
Pillow-derived `f57b1897…` to the independently calibrated WebKit
`e6349268…`. Model bytes, source labels, prompts, thresholds, decoded image
transformations, live MIME behavior and time budgets are unchanged.

The corrected network harness built successfully, including22 JavaScript source
controls. All61 comparison controls passed, including the existing nine
bounded pixel-oracle negative and positive cases. The comparison process was
verified reaped. A loaded image, a transport success, or a replacement/error
header alone still cannot pass the positive fixture.

Actual candidate WireGuard and browser acceptance after the811 headerless
containment fix is a separate next gate; this document does not claim it has
run. No production service, native Network Extension profile or TestFlight
build was changed.

## Evidence

`tools/wireguard-lab/evidence/20261130-webkit-decoder/` contains the frozen plan,
encoded fixture snapshots, both compiler outcomes, native process receipts,
the independent render receipt, SVG pixels, and corrected WebKit build and
comparison receipts. `archive-manifest.json` binds each archived file's
size and SHA256.

The calibration is reproducible by compiling the checked Swift source with
`xcrun swiftc -parse-as-library -swift-version 5 -O` and AppKit, WebKit and
CryptoKit frameworks, then running its owned executable with
`--plan <hash-bound-plan.json> --output <fresh-directory>`. The exact original
command, module-cache path, source hash and binary hash are in
`build-attempt-02.json`. Paths in the plan identify the retained Mac input
snapshots; replay on another checked workspace requires an explicit new plan
with identical encoded input hashes.
