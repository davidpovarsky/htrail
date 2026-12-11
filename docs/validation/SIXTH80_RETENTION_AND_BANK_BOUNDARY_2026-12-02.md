# Sixth80 retention and runtime-bank boundary — 2026-12-02

## Source bundle ready for the root-owned archive

The complete acquisition/source bundle is `/mnt/development/projects/agent-workspaces/pureline-runtime-20261201/sixth80-frozen-20261202-02.tar`: **26,337,280 bytes**, SHA-256 **07dd25eb9b27e0e525f329ae355c7cdb0b73314b923a8f229af0bedf4f6605f1**. Its single root directory is **sixth80-frozen-20261202-01**. The suffix 02 belongs to the outer archive, not the frozen data directory.

The companion `tools/filter-quality/evidence/sixth80-source-bundle-inventory-20261202.json` records all 342 regular-file paths, lengths and SHA-256 values; the five directories; the complete tar identity; the original frozen data-root mapping; the 80-case manifest; eight freeze-evidence identities; and exact source/result/terminal retention objects. There are no symlinks, hard links, devices or other entry kinds. Uncompressed regular files total 25,712,714 bytes.

The source bundle includes the same 80 inputs (15,175,469 bytes), 140 metadata records, 80 selected asset receipts, source grounding and full-canvas notes, source-evidence JSON/scripts, and the 30 original unsupported-size HTTP 400 response bodies. The earlier outer bundle ending 01 remains retained but lacks the raw-error companion; use outer bundle 02 for the complete archive.

### Archive metadata and restore recipe

Record project Pureline, conversation `conv-cab85dc4595447eb8efc17881a36b56b`, artifact kind frozen-quality-source, original Google path, exact tar hash/length, inventory hash, current quality evidence commit, source-manifest hash, encrypted destination identity and verified readback receipt in the archive manifest. Preserve source ownership ubuntu:ubuntu; no source cleanup is authorized by this receipt. Root owns the external encrypted archive and its recovery verification.

1. Recover the encrypted archive through the existing approved archive helper to a **new empty owned restore directory**. Verify the tar length and SHA-256 above before extraction.
2. Open with Python `tarfile`; reject duplicate paths, absolute paths, any `..` path component, a different top-level root, or entries other than regular files/directories. Compare the complete entry set, file lengths and SHA-256 values against the companion inventory. Extract only after those checks, using Python's `filter="data"` into the new directory, never over a live runtime.
3. The resolved data root is `<restore-directory>/sixth80-frozen-20261202-01`. Check every extracted regular file against the inventory again. Hash frozen `manifest.json` to **62f2f1cba94671ca70bc66b603791827a25430c73242c80d13f95c599e36c8c6**. For each of its 80 cases, verify `asset_file`, `bytes`, `sha256`, and both relative `source_evidence` file hashes. Verify the eight top-level `evidence_sha256` entries.
4. Do not rewrite the frozen manifest's historical `data_root`. Save a separate restore receipt mapping its original `/mnt/development/projects/agent-workspaces/pureline-runtime-20261201/sixth80-frozen-20261202-01` to the new resolved root, with inventory/bundle identities, UTC time, tool version and all validation counts.
5. Restore the five exact evaluation records from the committed lossless gzip copies listed in `evidence/balanced-sixth80-20261202-01/retention-manifest.json`. Verify compressed and decompressed identities. These preserve the report, input proofs, progress, terminal process proof and terminal journal; no evaluation execution is required for restoration.

This recipe is a readback/retention operation, not an authorization to rerun the now-consumed 80 samples. The original acquisition's strict aggregate-bound failure remains in the manifest and deviation receipt.

## Runtime integration boundary before the new owned selector

The canonical-source read at integration HEAD `130651cfe070242688ddd7d57c5098463fd072bd` showed the qualified candidate present only in the evaluation helper. `experimental_prompt_runtime.py` explicitly described test-only injection; `downstream/runtime_factory.py` did not select this bank. Default configuration still referenced original prompt-bank SHA **26307bbcd9b677b8f0a184882a9c9a7215a72d4f0274cc7ec9ed95faa008bf0b**.

The newly qualified candidate is SHA **43e76a0b8f5010af37020b1bfb8a07e9feefa72f6ff9f660682a67bd42335567**, specification manifest SHA **228145ebd18dd243c245ff7a0d21634b99fc988baf34849480314e71b473f959**, class order `woman, man, uncertain, notPerson`, temperature 100.0, and exact normalized float32 4×512 matrix SHA **35581a825258e2ccb9b479d9cc62d3cc2a7ca69b24ed657bd9cf1e9a14c67a5e**. The extra normalization performed by the existing evaluation injection is part of this identity.

A production-ready owned loader therefore needs an explicit startup-only, default-off selection; verification of this fixed NPZ/specification/class/matrix identity; immutable runtime provenance; a prompt-bank-bound persistent cache namespace; and a fresh parent worker pool whenever selection changes. The pinned Vendor settings' raw prompt path alone does not meet that boundary: its persistent namespace binds model manifest, policy and processing, but not the prompt-bank bytes. The parent response cache is scoped to one pool and must not survive a selection change. Vendor source, model weights, thresholds and default configuration need no change.

Root authorized this minimal owned integration on 2026-12-02. Implementation will be isolated from the frozen evaluation source and based on network commit `0e6e92263c75a19fb4919036a34d1e14b2e8be5d`, preserving its CPU-session adapter. This document records the pre-integration boundary and does not claim activation.

## What can be verified offline

The retained result includes crop geometry, model-input hashes, class probabilities, and only embedding dimension/norm/finite metadata. It does **not** contain the individual 512-value image embeddings. Exact production-loader binding to the retained 4×512 bank matrix can be tested with fake sessions and the real NPZ normalization code. No assertion of an 80-sample embedding replay is possible from these records. No additional model inference, threshold tuning, sample replacement or production activation is part of the integration handoff.

The single completed evaluation remains 38/40 ALLOW and 38/40 BLOCK, with four retained errors and zero runtime errors. Its acceptance is specifically the disclosed-deviation, pre-prediction frozen continuation; it does not turn strict v3 acquisition conformance or the separate historical zero-new-regression gate into a pass.
