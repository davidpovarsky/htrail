# Native fixed protected output: independent WebKit decode — 30 November 2026

## Result and scope

The native lane's exact 527-byte SVG, encoded SHA256
`ef0817e2b50b8fef86b79c6617543c1ba92d8b4e5ac4d4c579bc53aa9ae2f1f9`,
decoded successfully twice at 640 × 400 on a white background. Both fresh
nonpersistent WKWebView renders produced RGBA8-sRGB SHA256
`89e57df91bbf5e29c9e2a746e9b03ef489c909ade9e118cb6745a062f2f392b2`.
The two PNG files also matched:
`c2ecc2e8ed5e804176392f41ecefb8b8f9f5c3aca361ed1487d03f684447cfe2`.

This receipt establishes exact output identity and independent browser decoding.
It does not establish any classifier decision, image label, protected-image
quality, or absence of an original in a live pipeline. The native acceptance
driver must separately bind the actual served output to these encoded bytes and
require its positive classifier evidence. A remote filtering error placeholder
does not become a correct positive blur result through this calibration.

## Fixed preparation and execution

The source input was copied without modification from
`/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-placeholder-v1-20261130/native-placeholder.svg`.
The separate attempt is retained at
`/Users/m1/builds/pureline-placeholder-calibration-20261130`.
The plan was fixed before launching the renderer, with exactly one input and
two repetitions.

| Evidence | SHA256 |
| --- | --- |
| Frozen input SVG | ef0817e2b50b8fef86b79c6617543c1ba92d8b4e5ac4d4c579bc53aa9ae2f1f9 |
| Plan | fbbf642dadceec8928bf0ae45189df9a0686160f699c5641a1ca92aea1f66938 |
| Renderer source | c29d45900e423a00027b05513a250247630d3edc5123c82874a57185d9b22566 |
| Compiled executable | 199d360e2eca36529f6c569c1bdd703c01a36752eb1bfc30ba4e633339501d57 |
| Both RGBA files | 89e57df91bbf5e29c9e2a746e9b03ef489c909ade9e118cb6745a062f2f392b2 |
| Both PNG files | c2ecc2e8ed5e804176392f41ecefb8b8f9f5c3aca361ed1487d03f684447cfe2 |

The existing offline calibrator admitted dimensions only through 512 pixels.
Its two dimension bounds were increased to 1024 so the independently fixed
640 × 400 request could be rendered. Input count, encoded-byte limit, allowed
MIME types, repeats, input SHA checks, CSP, navigation rejection, rendering
method and pixel-hash calculation remain unchanged. This source-only harness
change does not change the network acceptance app or any product code.

The original renderer source SHA256
`4edae5cb448a23e441b6dd5680b15acfcfa897425e6b579aabb42df0217f72e5`,
its original 512-pixel bounds, original binary and first calibration outputs
remain retained. The original source is also snapshotted beside this receipt.

The isolated native compile reused the existing network-harness module cache
and took 1.922 seconds. Compilation, ad-hoc signing and strict signature
verification all exited zero. Rendering took 1.281 seconds, exited zero, and
the owned process was reaped. Both renders reported zero resource entries;
no navigation was blocked and no model or network request was performed.
The calibration did not touch the product workspace or the native lane's
build cache.

## Retained evidence

`tools/wireguard-lab/evidence/20261130-native-placeholder-decoder/` contains
the exact SVG, new and original renderer sources, frozen plan, compile log,
build receipt, process start/exit receipts, render receipt and a manifest of the
four raw rendered files. Each RGBA file is 1,024,000 bytes; each PNG is 16,772
bytes. The two RGBA and two PNG files remain in the Mac attempt's
`render-attempt-01/` directory for the native lane's evidence archive.
`archive-manifest.json` binds the repository snapshots by size and SHA256.

The earlier JPEG decoder calibration and failed WK02 observations remain
unchanged. This is a separate offline input and attempt, with no new live
candidate or browser-quality conclusion.
