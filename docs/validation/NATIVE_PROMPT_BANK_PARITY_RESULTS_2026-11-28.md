# Native test adapter: actual original-bank parity

The original-bank adapter qualification **passed** on the Scaleway Mac,
source `3cc9b555320c94730b56c06addf647626e3b1daf`, from
2026-11-28 22:18:17.969 through 22:18:43.300 UTC. Both selected XCTest methods
passed. This proves the scoped adapter/reference agreement below; it is not
experimental-bank quality acceptance or a product activation decision.

All12 frozen public fixtures were replayed through the actual native pipeline.
All14 expected MobileCLIP crops had exact input hashes and crop provenance,
the same winning class, and **zero maximum absolute difference** across all
four probabilities. Every full-pipeline decision and decision confidence also
matched; all12 recorded confidence differences were zero. The bird row still
had zero Mobile calls because valid existing NudeNet evidence ended it early.

Exactly one test CPU_ONLY encoder was loaded, with one blank smoke test and
14 classification calls. The Vendor Mobile service stayed unloaded, with
zero model loads. Budget failures, runtime mismatches and omitted rows were
zero. The independent identity control also passed: experimental bytes could
not be loaded as the original bank and altered bytes were rejected. No
experimental-bank image inference occurred in this qualification.

The unchanged configuration, frozen41 membership, original prompt file and
every compiled MobileCLIP/NudeNet model file matched the archived actual Vendor
reference. Runtime was arm64 iOS Simulator27.0 build24A434, Xcode27A266a,
SDK24A430. The predeclared probability/confidence tolerance remained0.00001;
the observed maximum difference was0, so no tolerance adjustment was made.

## Receipts

Complete evidence is under `docs/validation/native-coverage-20261128`:

| File | SHA256 |
|---|---|
| `native-prompt-parity-3cc9b55-results.json` | `b9bd05f2020d30d4e09c3bde49e0761f29f9dba138c0be5761ed3aec689697a6` |
| `native-prompt-parity-3cc9b55-stage.json` | `190bbfccfd5fdc9c8f910cb0bf50d1474cecd713187f9fa907721093dd7dfddd` |
| `native-prompt-parity-3cc9b55-receipt.json` | `6c30fc66e67e6f0e73759b2e34e4ec9baa89a277792d9cefb262bcc6c9d6b2ca` |

The Mac artifact directory is
`/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-prompt-parity-3cc9b55`.
Its preserved runtime.log SHA256 is
`06f67c06802caf924fc3e9c5b6d078a54907d4f39bdf97799201e14ae7a4ec97`;
the XCTest result bundle remains there. Received JSON bytes were independently
rehashed before archiving in the source worktree. The companion hashes JSON
records the original Mac paths and byte hashes.

The existing original41 challenge failures, original240 result, source policy
and all product resources remain unchanged. A separately authorized candidate
replay must use this exact successful parity artifact and retain its own
per-set results, including unfavorable outcomes.
