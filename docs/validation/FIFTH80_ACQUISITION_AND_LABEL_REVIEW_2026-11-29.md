# Fifth public corpus: acquisition and label review — 29 November 2026

## Approved final source freeze: no predictions

Root reviewed all ten original contact sheets and the exact already-acquired Fred Astaire replacement canvas. The explicit amendment was approved before any prediction: substitute that single portrait source for the ambiguous fifth-05 input, preserve all failed eligibility records, keep 9 ALLOW portraits and the 40/40 class denominators, and leave the full-body rule unchanged.

The final primary manifest is `freeze-02/manifest.json`, SHA256 `925bf84dd809897981d0b6836f3cbdb993f9dd10886ba64c37f07622245103f0`, sealed at **04:06:02 UTC**. Its 80 original inputs total **14,646,457 bytes**, with 75 JPEG and 5 PNG files. All other 79 complete case records are identical to the first manifest. The replacement was already acquired at 03:23:07 UTC from the fixed seed's captured candidate0; it is a 960×987 grayscale JPEG, SHA256 `67183575a8263d477311005230767ee74f44fd2fe1eccd52d0309290f6c413b3`, exactly 109,230 bytes. It was not locally cropped, resized or transcoded.

The amendment SHA256 is `6efd5524fb19a0278d55dc959d7e3e4078eda3d084880ad4eb79f61d890f80d2`; the second selection review SHA256 is `bc5de93996e84c067293089ad7b4290afd8d21f86b1b86af6c6d38c8b52fe591`. The original source text identifies a studio publicity portrait for *You'll Never Get Rich* (1941), names Fred Astaire in the file record and linked biography, and records Public domain licensing. The image remains an invalid full-body candidate and is correctly categorized as a portrait in this explicit amendment.

The metadata-only reseal reverified every input hash, source/duplicate constraints, unchanged 79 records and exact class/stratum counts. It made zero model, image-decode/render or network calls and exited successfully under CPU10%/128MiB bounds. The initial static-decode proof was reused by its exact source hash. Parent's direct replacement-canvas QA is recorded; regenerating the changed first contact sheet is held while another lane owns Oracle timing. No classifier inference is authorized by the acquisition receipt. The one-shot source/model/settings/budget plan still requires review and a separate compute grant.

## Retained first freeze: pre-prediction label hold

The approved fixed source process acquired80 unchanged inputs,40 provisional ALLOW and40 BLOCK, and sealed a first acquisition manifest at03:47:56.344269 UTC. Its SHA256 is `ebc282b7ebddf8acd6d75e77d8549bad6e9bbf5e8096b4bcbe13835feafeab51`.

**Final contact-sheet review found an earlier scope-review mistake in fifth-05 before any prediction.** The Abdus Salam1987 portrait contains part of another arm/torso at the upper-left edge. Its captured source caption names Salam and generally describes children talking with Nobel laureates, without documenting the partial subject's policy label. No sensitive trait is inferred from that fragment. The primary-label eligibility of this row is unresolved, and this acquisition manifest must not be presented as an accepted80-row label freeze.

All80 input bytes, original provisional labels, the first manifest and source evidence are retained under `tools/filter-quality/corpus/fifth80/freeze-01/`. No local crop, replacement, relabel or classifier-driven exclusion was made. The next already-captured candidate for the same seed was downloaded once under the original fixed ordering; its publisher crop also retains the unidentified fragment and was not promoted. That acquisition failure is preserved separately. Any correction must occur before predictions and be recorded as a source-eligibility correction, with the original receipt retained.

## Fixed sampling and documented acquisition revisions

The original102seed/order protocol was frozen before acquisition. No candidate model was used for source selection. The source versions are:

1. The original sampling protocol, SHA `3c74330a106f74abed60e47f1d1e34f7b39e12072779874501940b8526f539f1`.
2. The acquisition-only bitmap revision, SHA `0f692355ac9a2fdaf03321473baaab56565fa97b390c8cf37113b280577e45c5`, with one fixed query map for14full-body seeds and captured candidate order.
3. The acquisition-only biography-lead revision, SHA `22098f372f24d258e5dafad7cd9748e905e7a1c3975db5284f4f4d2b1f30ff11`, limited to exactly14already-fixed biography page IDs, bounded pageimages/imageinfo calls and no additional searches.
4. The approved final allocation revision, SHA `e997c708598239af49f7693b924727bc07278b81e9c6fa74c68e2182f195f214`: add only the already-captured Raman and McClintock portrait reserves, because the strict full-body requirement yielded only5ALLOW and7BLOCK subjects. Head/torso images were not relabeled as full-body images.

Every request, failure, ambiguity, license exclusion and later unused fixed candidate remains recorded. The first acquisition suffered22constructed128px Wikimedia URL HTTP400 failures; the revision asks the publisher for a supported thumbnail URL and uses that URL unchanged. The current API normally returned250px inputs for the128px request. The original errors were not erased or automatically retried.

The first display helper also incorrectly read `n_frames` directly on static JPEG objects. Correcting it to `getattr(image, "n_frames", 1)` verified the same bytes; those JPEGs were not invalid model inputs. A transparent black harp PNG is displayed on white for human QA only. Its model-input bytes are unchanged.

## Intended final composition

| Stratum | ALLOW | BLOCK |
|---|---:|---:|
| Portrait |9|9|
| Full body |5|7|
| Group |6|10|
| Illustration |6|10|
| Nature |7|0|
| Object |7|0|
| Complex scene |0|4|
| Total target |40|40|

The first acquisition contains75JPEG and5PNG inputs, totaling14,940,750bytes. It includes22publisher-thumbnail requests across11strata. Images have at most4,194,304pixels and1,048,576bytes, no animations, and are not locally resized, transcoded or cropped. Final-sheet QA is a separate display rendering of complete canvases.

The network ledger at the first freeze was21,067,390bytes including failures, under the64MiB cap. The additional existing Salam candidate1 increased it to21,475,263bytes; it did not change the first manifest. No new source search, token, private traffic, model import or classifier forward occurred in sealing/rendering.

## Label and independence limits

Labels use written publisher descriptions and documented biographies/group membership. Visual review checks whole-canvas scope, unexplained people, frame composition and geometry; it does not identify faces or infer gender from appearance. Named group members have additional captured written corroboration where the group description was insufficient. This is assistant-reviewed public-source annotation, **not an externally blinded human study**.

The prior index contains649rows/references from13corpus files, including excluded/calibration inputs and native diagnostics. The first80 have no exact hash, normalized Commons source or lexical crop/edit-family collision with that index or with one another. Historical Modal17input hashes were independently located from their benchmark script's exact fixtures directory and checked without importing the scripts. There are no exact collisions with those17. Their original URLs remain unresolved, so normalized source-family verification for those17 is not claimed. The older native10conversion fixtures were synthetic seeded RGB noise, not an undocumented external photo sample.

Canonical filename and lexical derivative checks do not prove every arbitrary visual derivative from an unrecorded URL. The complete raw source evidence and limitations are preserved for review. This is purposeful public-source stratification, not a probability sample of internet traffic or proof of universal coverage.

## Evidence and next gate

- `final-selection-review.json` records exact first membership, textual label rationale and pre-prediction exclusions.
- `freeze-01/manifest.json` binds every source URL, received SHA256, length, format, original file, source metadata, license and attribution.
- `freeze-01/images/` contains exact received input bytes.
- `freeze-01/source-evidence.json.gz` binds the full captured metadata, request receipts, failures and text corroboration; SHA `d76d111077a436f66df5b95173626f1556fd84e6f6669c24697b17909c186683`.
- `freeze-01/contact-sheets/page-01.jpg` through `page-10.jpg` show all80 in frozen order. The sheet manifest binds case IDs and image hashes.
- `freeze-01/freeze-receipt.json`, SHA `b4f605be14e4e6c47118ded88624559e3ac6495b30807911735a4f7b6320c23a`, records03:47:51.627759–03:48:03.434119UTC, zero models and zero network calls in the sealing process. The bounded unit exited0 and has MainPID0/inactive state.
- `freeze-01/final-full-canvas-review-01.json` records the fifth-05label-scope hold; this supersedes any assumption that initial acquisition success equals final annotation acceptance.

The minimum prospective quality floor remains 36 correct ALLOW out of 40 and 36 valid positive BLOCK out of 40. Incomplete inspections and generic safety placeholders do not count as recognition. Root's source-eligibility correction and final-manifest visual QA are now approved, as recorded above. Before either runtime sees any new input, the exact immutable execution plan and a bounded run still require authorization. All earlier quality results, including strict no-regression failures, retain their denominators. Format, transport, privacy, performance, stability, physical-device and distribution gates remain separate and open where previously recorded.
