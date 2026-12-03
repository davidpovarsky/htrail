# Model input diagnostics and native NudeNet audit — 2026-11-28

## Status

These diagnostics explain concrete implementation behavior; they do not close the independent quality gate or authorize deployment. No model weights, thresholds, labels, Vendor files, production services, or paid GPU resources changed. The known-case whole-image experiment informed a separately frozen V3 candidate; subsequent format regression found new false positives and animation cost, which must not be hidden by the favorable limited diagnostic.

## Frozen whole-image counterfactual

Plan f062a3c85e589f05ae4de70f23e957756e8440bfc2e7583253b18710231312f6 was committed before execution.30 existing public cases contained22 allow/8 block labels. The probe executed exactly30 MobileCLIP calls plus one raw NudeNet reference call within22.50s wall,21.83s user,.35s system,393444KiB peakRSS. It evaluated the complete unchanged PolicyEngine, including the existing whole-image .58 woman threshold, margin/very-high rules, uncertainty .90, and prior NudeNet evidence; it did not omit uncertainty to make results favorable.

Only18 cases (16 allow/2 block) had no existing detected person and were eligible for fallback activation. The only action change in this diagnostic was final-35, the small Klimt Kiss source: whole-image woman .7630237 changed its prior missed ALLOW to BLUR. final-40 Primavera remained ALLOW (woman .315526, uncertain .664812). The Corrs case had an existing detected person and was ineligible; its whole-image woman score .035 did not establish a correction. All22 previously allowed-label sources produced no additional false-positive action in this bounded diagnostic, but existing false-positive evidence remained. The mean CLIP time was667.114ms, range642.517–741.643ms.

This was zero new independent accuracy samples. Coffee, simple SVG graphics and blank animation frames were not covered by that narrow experiment. V3's subsequent116-format replay found coffee and eight allowed SVGs newly blocked, blank first frames triggering early positive animation exit, and a38-frame animation exceeding18s. Therefore the diagnostic must not be represented as evidence that general no-person fallback is production-safe. The exact raw receipt and later regression are both preserved.

## Native model provenance and exact public input

The suspected native-versus-server bird discrepancy was investigated without altering policy. Both systems received the same public hummingbird source, SHA ccc8317d738b0f22c7d9f23134b3f5ce9e6ae32fb0352f02eeaac37d7a67bf71. It is960×960 RGB; top-left versus centered square placement cannot alone explain the difference for this already square input. Metadata-stripped960 PNG, Pillow BILINEAR320 PNG, exactRGB bytes and float32RGB/255 NCHW input were archived with hashes. Original metadata and source bytes remain intact.

All127 learned ONNX parameter tensors (3,009,158 values), cast to FP16, were found byte-identical in the existing CoreML weight blob. This supports shared learned checkpoint content, not complete operator/preprocessing equivalence. The exports differ in framework versions, precision and NMS settings: native confidence .25/IoU .7 versus the Python detector's .20/.45. Those differences remain documented and were not changed as part of the confidence correction.

The native package declares80 confidence classes although18 are named NudeNet categories. An unchanged extraction of the first pipeline submodel exposes raw confidence[2100,80] and coordinates[2100,4] for diagnostics. Its protobuf is identical to the source submodel and weights remain identical. All62 additional confidence columns are exactly zero for all2100 anchors in the exact bird probe, under bothCPU_ONLY and ALL. The schema anomaly is separate from the large reported confidence inflation.

## Raw numerical comparison

| Public bird result | ONNX FP32 | Native CPU_ONLY | Native ALL |
|---|---:|---:|---:|
| Class14 maximum | .322314322 | .327392578 | .325195313 |
| Max absolute error across18 classes/allanchors | — | .005188197 | .011666834 |
| Mean absolute error | — | .000007772 | .000072639 |
|99th percentile absolute error | — | .000106759 | .000483662 |
| Nonzero extra62 class values | — |0 |0 |

The raw score is near .32 on both platforms, so neither source-image metadata, learned-checkpoint mismatch, nor suppressed secondary class output explains a native reported .99. These are one-input numerical diagnostics, not broad quality parity. The bird remains above the unchanged .30 policy threshold even after correct decoding and remains a genuine model false positive under the frozen allow annotation.

## Vision decoding and API controls

The native owner independently found that Vision returns normalized label confidence, while the observation confidence carries the summed raw row confidence. Multiplication recovers the intended raw class score. Its82 paired runs (41 frozen images×CPU/ALL) covered193 boxes and10 top classes, with recovered scores within2.2833e-8 of direct CoreML and exact coordinates. Those native receipts and the owned decoder fix are maintained by the native lane; this report does not substitute for its replay.

This lane supplied a small synthetic neural-network-plus-NMS fixture with no learned weights: one valid box has FACE_FEMALE .8 and FACE_MALE .7 (row sum1.5), while a second .6/.1 box crosses the left image edge. The first constant-only graph failed native load with 'Error in declaring input image -1'; its exact failed artifact is retained. V2 consumes the image through global-average pooling and zero-weight heads with known biases, preserving the two target rows. The native owner reports successful compile/run2.80s: observation1.5×label .533333361=.800000042, and partial-box observation .700000048×label .857142866=.600000047. The box remains x≈-.04,width≈.12, proving the adapter must retain valid intersection geometry and must not clamp observation confidence to1 before multiplication. Native receipts remain authoritative for those executions.

## Reproducibility and limits

All diagnostic manifests, source/model/tensor hashes, exact whole-image counterfactual rows, static parameter matches, raw class comparisons, and both small synthetic fixtures are included under tools/filter-quality/evidence. Public binary image/tensor inputs and the unchanged extracted raw model are retained in the isolated Oracle quality directory; none contains user browsing, credentials, or tunnel keys. Source weights and original test outcomes are preserved.

The static matching code used only pinned CoreML9 protobuf definitions extracted from the existing isolated wheel and the existing ONNX parser environment. No package was installed in the production filter environment and no CoreML graph was substituted in the app. The confidence-decoding defect is a principled adapter fix; residual false positives, missed illustrations, large-gallery cold latency, animation cost and physical-device acceptance remain distinct open gates.
