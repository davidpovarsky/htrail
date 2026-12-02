# Conditional small-file recovery assessment — 2 December 2026

This is a read-only source review requested after the exact MobileCLIP importer/package handoff (`51e4f25d1375d0173c40ff7168332e278dec7789`). No converter, model library, inference, CI workflow or candidate build was executed.

## Concrete source findings

The retained converter matches the pinned hash `8ca2cf1416655a5d1698fb5a9138f5850242a9b813120fa7d6c1a79f2b52e03d`. Its `metadata()` function inserts the current UTC timestamp using `datetime.now(...).isoformat()`, along with coremltools/torch versions. It applies those values to `image_model.user_defined_metadata` and then calls `image_model.save()`. Thus this conversion recipe intentionally puts time-varying metadata into the model descriptor.

The retained coremltools9.0 `MLModel.save()` copies the model package and calls `_save_spec(self._spec, saved_spec_path)`, so the modified descriptor is serialized to `Data/com.apple.CoreML/model.mlmodel`. The package-creation utility serializes the protobuf spec and creates model/weight entries. The retained package Manifest.json contains UUID identifiers. This review did not establish how its compiled ModelPackage library generates those identifiers, and does not infer an actual failed-CI UUID value.

After saving, the converter computes a digest over relative paths plus the bytes of the complete package and writes it into `MobileCLIP2S2ModelManifest.json`. Changing the descriptor or package manifest therefore also changes that sidecar's package identity. The observed requirements pin torch2.8.0 and coremltools9.0; matching versions alone does not prove bitwise weight stability.

Relevant source paths, hashes and excerpts are retained in `qualified-mobileclip-20261202/metadata-source-review.json`. The known package manifest hash remains `e57ac590814c8ba5b6606e457b6171a4d1ec11dfaa04dd7f9860d44cb9179412`.

## What remains unknown

The failed CI attempt2 did not retain its package inventory or descriptor. Its generic error cannot distinguish a changed descriptor, package manifest, weight file or other source-model file. Source-level nondeterminism is evidence about the recipe, not a measurement of that run's file hashes. The71,397,632-byte MobileCLIP weight file must actually be compared to `aeddb3adbdfe179261639817572e49d1d1c19213f84a3bd913a7736e075388a9` before considering a smaller restoration.

The potential difference is broader than just the617-byte package Manifest.json. The336,826-byte `model.mlmodel` contains the graph/specification as well as metadata, and the943-byte sidecar binds the whole package. Calling the entire descriptor “metadata” would hide that distinction. All six non-weight members together occupy403,858 bytes, but their smaller size does not establish that replacing them is the appropriate repair.

## Conditional next decision

| Later actual observation | Appropriate conclusion |
|---|---|
| MobileCLIP weights differ from the original hash | Do not attempt metadata-only repair. Use the complete exact qualified artifact or investigate a separately qualified conversion. |
| Weight bytes match, and other differing files are identified | Compare the actual descriptor/manifest contents before choosing a narrowly bounded restoration; retain the original failed output. |
| Only known metadata values differ in a parsed descriptor | A reviewed metadata restoration may be possible, but it must produce the original whole-file hash. Semantic equivalence or numeric fixture parity is insufficient. |
| Exact original descriptor/manifest members are proposed for restoration | Keep their true role and provenance explicit, preserve the original license, and review the delivery/storage mechanism. Do not bypass an asset-publication or repository policy by relabeling model graph bytes as metadata. |
| Every final source-model and prompt hash passes unchanged | Only then continue the existing build gate; CI/build success still requires an actual completed build. |

The diagnostic commit `dec5f01879e09dd95c1e0361fc1aa50133f34246` can supply the next observation: complete bounded per-file expected/actual path, length and SHA for all three source models plus prompt metadata, even when preparation fails. Root may authorize one new-head CI observation for this purpose after review; **no such execution is claimed here**.

The71,802,694-byte exact ZIP remains independently verified on Mac and Google as the concrete recovery path. Current importer defaults do not reference any missing asset.
