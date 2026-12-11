# Exact qualified MobileCLIP source import — 2 December 2026

## Outcome and limits

**Source fix and exact artifact are ready for review. CI remains failed/blocked; publication has not occurred.** This work preserves the model bytes used by the verified build702 and all original strict native source hashes. It does not claim a successful replacement CI run, a new build, model qualification or physical acceptance.

The failed unsigned run46922112668 attempt2 recorded a generic model identity mismatch. Its diagnostics did not retain the actual per-file package inventory; the mismatching file remains **unknown**. Numerical parity on its10 fixtures did not establish frozen-byte equality. Commit `dec5f01879e09dd95c1e0361fc1aa50133f34246` independently repairs future file-level diagnostics.

## Unchanged qualified artifact

- Repository: `davidpovarsky/htrail`.
- Existing target release: `463435210`, tag `pureline-native-assets-20261130`.
- Proposed new unique asset: `pureline-mobileclip2-s2-source-qualified-v1.zip`.
- Exact ZIP length: **71,802,694 bytes**.
- Exact ZIP SHA-256: **`250b0879d18f23813641244ec37d69ef69d3f4c408f4098eca192ef3ad4fa0bb`**.
- ZIP_STORED, seven regular files, fixed1980-01-01 timestamps and mode100644, lexicographic order.
- The artifact is source CoreML float16 already qualified for the native product; it is not the separate remote FP32 exporter candidate.
- Source manifest remains `5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db`.

| Member | Bytes | SHA-256 |
|---|---:|---|
| `MobileCLIP2S2-MODEL-LICENSE.md` | 6,141 | `b939e6c51a3e6c4fd7ceb2d74e8a6e7dc4cb0a9cd995c08493031251914b0bef` |
| `MobileCLIP2S2ConversionReport.json` | 277 | `38db92db33e34a50b688e5b41369baf12e18e11ee9ab2f2edbae3ce55a0f90ce` |
| `MobileCLIP2S2ImageEncoder.mlpackage/Data/com.apple.CoreML/model.mlmodel` | 336,826 | `b664729faa99f8c8ecdaac2f729435ff11d370abb2b3ee469e78a439bc21a5ad` |
| `MobileCLIP2S2ImageEncoder.mlpackage/Data/com.apple.CoreML/weights/weight.bin` | 71,397,632 | `aeddb3adbdfe179261639817572e49d1d1c19213f84a3bd913a7736e075388a9` |
| `MobileCLIP2S2ImageEncoder.mlpackage/Manifest.json` | 617 | `e57ac590814c8ba5b6606e457b6171a4d1ec11dfaa04dd7f9860d44cb9179412` |
| `MobileCLIP2S2ModelManifest.json` | 943 | `ccdfeb440160c94a7c9e694011f1e4b3a4dd6d42f7141a1cb6b4ad6359c2a8ac` |
| `MobileCLIP2S2PromptEmbeddings.json` | 59,054 | `8f411353a134d8c32fd9d6e309bc228481fce5b8dd46e867a864c0f4d139aedf` |

The original license is included unchanged in the ZIP and retained as [MobileCLIP2S2-MODEL-LICENSE.md](qualified-mobileclip-20261202/MobileCLIP2S2-MODEL-LICENSE.md). Its title is “Apple Machine Learning Research Model License Agreement”; this repair makes no new license interpretation or change.

## Provenance and recovery

The retained Mac cache is `/Users/m1/caches/pureline-mobileclip2s2-72424e7`. Its original27November qualification receipt reports CPU_ONLY numerical verification of the same package on10 fixtures, converter SHA `8ca2cf1416655a5d1698fb5a9138f5850242a9b813120fa7d6c1a79f2b52e03d`, verifier SHA `e55600060d8aa63b8944b46fba24aa7f90064c582c90b6574bcb95c6a6703b09`, and checkpoint SHA `37c2d839a856491f2fcc82c40dc28672dbd0907235b4cd4c38dfff6457f0c09f`. All six retained converted files match the frozen product identity; the seventh license matches the pinned source tool license.

Original input, environment, conversion and later qualification receipts are retained byte-for-byte in `qualified-mobileclip-20261202/provenance/`. The historical initial verification failure remains in the conversion receipt; the later CPU_ONLY qualification is separate. The original conversion report still has `verificationSucceeded: null`; it was not rewritten into a fabricated pass.

Two independently hash-verified closed ZIP copies now exist outside Git:

- Mac: `/Users/m1/builds/_artifacts/pureline-ci-qualified-mobileclip-20261202-convcab85/pureline-mobileclip2-s2-source-qualified-v1.zip`.
- Google: `/mnt/development/projects/pureline-ci-qualified-mobileclip-20261202-convcab85/pureline-mobileclip2-s2-source-qualified-v1.zip`.

The package receipt records unchanged source bytes, SHA-256 and mtimes before/after ZIP creation. The Google mirror used the existing pinned SSH route and independently checked the full ZIP SHA/size. Recover from either exact copy to a new owned path, then verify the length and SHA above before use; never overwrite another artifact. The executed packaging recipe is retained for audit, with its original paths and exclusive output creation, not as a command to rerun over the existing folder.

No further Development Archive writes were attempted after the shared Drive403 quota failure. The late raw CI ZIP/log remain exact on Mac at `/Users/m1/builds/_artifacts/pureline-ci-attempt2-46922112668-convcab85`; the complete log is also preserved losslessly by commit `a92d2fb39fdf109fddb1eb13062128737b3c3373`. Earlier build702 and UI evidence offloads remain separately verified successes.

## Import behavior and validation

`scripts/prepare_qualified_mobileclip_assets.py` accepts one explicit qualified models directory, local ZIP or same-repository numeric release asset ID. It has **no default asset ID or guessed URL**. It checks the frozen manifest, whole ZIP size/SHA, exactly seven safe regular stored members, each file size/SHA, and every existing destination before creating model inputs. Existing unrecognized packages or sidecars fail without being replaced. Model directory staging and exclusive sidecar creation use only an invocation-owned temporary directory.

The existing bounded GitHub transport is reused with explicit size/deadline parameters. Its default YOLOX limits, release asset812873337 and archive/model hashes remain unchanged. Tokens are limited to the fixed API endpoint and removed on CDN redirects.

The common preparation script selects the importer only when one explicit input variable is present:

- `PURELINE_QUALIFIED_MOBILECLIP_MODELS`
- `PURELINE_QUALIFIED_MOBILECLIP_ARCHIVE`
- `PURELINE_NATIVE_MOBILECLIP_ASSET_ID`

After this import succeeds it calls the existing YOLOX/raw-product stager, retaining the strict gate across all three native models. Failure in either step exits before compilation. Current workflow defaults and permissions are unchanged; without an explicit selector, the prior conversion path remains active. Therefore merging this source alone does **not** fix clean CI.

Nine focused dummy import controls and all11 existing bounded transport/YOLOX controls passed with network sockets disabled. They cover exact input pins, missing/extra/duplicate/traversal members, wrong types/compression/bytes/hashes, unrecognized destination preservation, indirect destination rejection, partial/repeated exact reuse, no implicit download, and transport-bound forwarding. Shell syntax and diff checks passed.

One actual local import of the exact71,802,694-byte ZIP into a new owned Google validation tree passed. All seven resulting file hashes matched; archive and importer source remained unchanged. There were zero model inference/conversion calls, network calls in that staging run, Apple builds or CI executions. See `staging-validation.json` and `controls.json`.

## Concrete remaining publication action

The current GitHub connector has no release-asset upload method. Existing GH CLI auth checks failed on Mac, Google and the current authorized Oracle user; the documented Windows desktop is offline. No credentials, login state, repository permissions or workflow permissions were changed.

An already authorized publisher with permission to add assets to this repository release must perform this **pending** action:

1. Freshly read release463435210 and verify its tag and that the target filename is absent. If it already exists, compare its actual bytes/hash and reuse only an exact match; do not clobber.
2. Upload the unchanged verified ZIP as the new asset on that existing release. An equivalent CLI action, only from an existing authorized publishing session, is:

   ```bash
   gh release upload pureline-native-assets-20261130 \
     /absolute/verified/path/pureline-mobileclip2-s2-source-qualified-v1.zip \
     --repo davidpovarsky/htrail
   ```

3. Record the actual returned numeric asset ID, download that exact asset and independently verify full length/SHA and all seven members.
4. Only after reachability and root review, set `PURELINE_NATIVE_MOBILECLIP_ASSET_ID` to that actual ID in the applicable existing preparation step. This is a future explicit selector, not a placeholder currently installed.
5. The integration owner then decides whether to authorize the next CI execution. No additional retry/dispatch has occurred.

An exact small-metadata restoration alternative remains conditional on future per-file observations; this report does not assert that the failed CI weight bytes matched or that Manifest.json was the failure. The complete artifact is retained as a concrete recovery path.
