# Public fourth34 geometry: exact input reconstruction, no new inference

## Result and scope

The seven displayed fixtures are the union of the three remote failures (fourth-01, fourth-05, fourth-40) and the six native failures (fourth-01, fourth-29, fourth-30, fourth-32, fourth-33, fourth-40). This display deduplication does not alter the frozen 34-image corpus or either denominator. Remote remains **16/18 correct allows, 15/16 valid positive blocks**; native remains **17/18 correct allows, 11/16 valid positive blocks**. Both independent gates failed.

The renderer uses only Pillow/NumPy and five AST-extracted pure functions from hash-pinned source. It does not import ONNX Runtime/Torch, load a learned graph, create a session, score an image or change a product file. Every source asset is checked against frozen SHA-256; all seven decoded rasters, all **22 original crops**, all **22 prepared rasters**, and all **22 actual MobileCLIP float32 tensor hashes** match the observations saved in the one remote pass. Display resizing happens only after these comparisons. Scores and rules are copied from that pass.

The original labels remain frozen. This is visual/geometry evidence, not a second inference pass or independent quality sample. Native detector rectangles and prepared inputs were not retained in the original native quality receipt; the sheet does not invent them.

## Artifacts and provenance

- `tools/filter-quality/evidence/remote34-geometry-20261129/contact-sheet.png`: 1800 × 3094 scientific QA sheet, lossless; SHA-256 `2a7d620fb84c6aef58a40b3693eb580308e98f17a545ef35dfe4cc4b80a5b91f`.
- `contact-sheet.jpg`: review preview; SHA-256 `ceb237dea3b0441adb2358f6d44747588cea1f5f058ffd3d122685234c77b037`.
- `geometry-manifest.json`: complete original source URLs, titles, authors, licenses, frozen labels/rationales, detector and face geometry, crop identities, exact raster/tensor hashes, transformation type and original scores; SHA-256 `c378df4a28b58bc5caa544db6ee8fe4c58afd7bc2614976a69e0b5ab4fa11cfb`.
- `cleanup-receipt.json`: exact observed exit and cleanup; SHA-256 `e66ce0cf55caa38f6da6a227af38a700766dd8f5b3166094d79d595db6ded43a`.
- Reproducible renderer: `tools/filter-quality/render_remote34_geometry.py`, source commit `52f593113a6411b59691279cb49fa712a1019802`, file SHA-256 `388e371453a535537c13a6dc8ba85cb36851a237afe1accff267d5d212805f5e`.

Remote source report SHA-256 `b2e94a3e5e5b6e8dd05126c6e310fa967ab7f79b2e50b2bc9a3049c0bfb14e49`; frozen corpus `927265ac219de24556978784ff1d9881b20c1d1c7d3e9d2cf676021978cad55c`; qualified runtime content identity `7dbb1d6c0f86bf8f37cd94c97ccf5970c0236af1314cc4d76bea648126d2db47`. Native result SHA-256 `86c2b4914fd61b9067ed3582bae7484107bd1dc97e536098cd12ec377c193f76`.

## What the retained geometry does and does not establish

| Fixture | Recorded remote processing | Interpretation and limit |
| --- | --- | --- |
| fourth-01 | Three person crops. Blocking person-1 is 482 × 640; its recorded face rectangle remains inside the centered 482 × 482 square. Its unchanged score is uncertain 0.943707. The third crop was shifted to preserve its known face. | The current false block is not explained by removal of that known face. The crop contains overlapping/partial neighboring content, but this observation does not prove that such context caused the score. The uncertainty evidence is retained. |
| fourth-05 | Main 250 × 333 crop scores man 0.988835. A 42 × 136 left-edge crop scores woman 0.271248 and triggers the existing policy; a 42 × 64 third crop is also inspected. Neither small crop has a detected face witness. | **The exact sheet visibly contains separate small background figures. The left-edge region is not established as a duplicate fragment of the foreground subject.** Its center-square input omits portions of the original small body region, including upper content, but no changed-input prediction was run. Expanded main crop fills the whole image; expanded containment alone cannot justify dropping background detections. |
| fourth-29 | Four remote person crops; one known-face shift produces woman 0.523316 on person-4. Other positive uncertainty/NudeNet evidence also appears in the saved decision. | Remote has explicit additional crop evidence. Native had only two recorded people, but lacks rectangles; this does not establish exact cross-path identity or prove a particular native crop omission. |
| fourth-30 | Three small remote crops; no face witnesses. The positive decision comes from person-2 uncertainty 0.949172. | A correct image-level block does not prove that the intended performer was identified. Several square inputs discard upper body context because no face was independently detected. The existing output remains as measured; no success claim for each person is added. |
| fourth-32 | Two person crops, both shifted to retain detected faces; scores woman 0.860898 and 0.534746. | These inputs carry explicit detected-face context. Native reported one person without rectangles. This supports a coverage investigation, not a proven exact missing-box account. |
| fourth-33 | Six remote crops, two shifts. Positive rules include person-1 uncertainty 0.935808 and person-3 woman 0.422063. | Several partially overlapping body regions and painted faces are visible. It is unsafe to equate spatial overlap with duplicate identity. Native reported three people without geometry. |
| fourth-40 | Zero independent person detections; whole-image scene fallback uses full-aspect black padding. Its exact tensor scores notPerson 0.974522, woman 0.001432. | The entire 250 × 160 source is retained. The earlier whole-scene center-square bug does not explain this residual miss. Stylized small-subject annotation uncertainty was disclosed before inference and remains unchanged. |

### Label-validity limitation discovered during QA

The frozen fourth-05 allow rationale describes the foreground portrait. The expanded inspection now makes additional small background figures apparent. No sensitive identity or gender is inferred from those figures here. Their presence means that the validity of an image-wide allow annotation needs independent review; the current model prediction is not used as ground truth. **The original label, failure, denominator and gate remain unchanged.** No post-result exclusion/relabeling is allowed to turn this run into a pass. Any later independent sample needs defensible source-level labels, including background content.

### Containment is not identity

Pinned YOLOX uses class-aware confidence-ordered IoU suppression at the existing 0.50 threshold, then the person adapter orders by area. A completely contained small box has IoU equal to its area divided by the larger box's area. It can therefore correctly survive NMS. Expanded crop containment is even less informative because padding can include unrelated people. Absence of a detected face at thumbnail resolution is not proof that a secondary person detection is false.

This evidence rejects blanket nested-box/low-area suppression. Any future evidence-preserving consolidation proposal must protect distinct faces and small overlapping/background people, retain all existing policy evidence, and pass meaningful geometry controls plus all original/reused corpora before new unseen validation. No new NMS threshold, consolidation rule, label change or model call is introduced here.

## Exact cache opportunity audit

The separately retained `final-remote34-20261129/tensor-reuse-audit.json` covers all 239 original ORT attempts, including three warmups. It finds **92 image CLIP calls and 92 distinct exact input identities**, with zero repeated identities within a request and zero cross-request groups. Added exact tensor memoization has no demonstrated reuse on this pass. Pangea likewise had distinct normalized inputs; no performance gain is claimed from hypothetical duplication.

## Resources and cleanup

The owned render ran under UID 1002, CPU quota 50%, MemoryHigh 256 MiB, MemoryMax 384 MiB, TasksMax 32, OOMScoreAdjust 700 and a 60-second bound. It exited successfully with MainPID 0 and recorded 1.148498 CPU-seconds and process ru_maxrss 86,188 KiB. The transient cgroup was already removed when polled, so cgroup peak/event counters are **unavailable**, not inferred zero. The unit was explicitly stopped to inactive/dead at 01:34:45.963306 UTC on 29 November 2026.

All artifacts are public-fixture QA derivatives. Original attribution/license records are retained per panel: public domain/CC0 for fourth-01/05/32/33/40; Chris Woodrich, CC BY-SA 4.0 for fourth-29; Ron Baker, CC BY-SA 2.0 for fourth-30. The manifest includes original license and source links; annotation/layout do not assert ownership of the source works. No private browsing content, production diagnostics, keys or credentials are included.
