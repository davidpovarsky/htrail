# Native six-image observation: reproduced failures, no accuracy requalification

## Outcome and identities

One explicitly authorized observation run completed on the Scaleway iPad Simulator from **2026-11-29 01:38:27.013809 to 01:38:36.506084 UTC**. All six previously observed decisions, scores, crop counts, coverage fields and model paths reproduced within the frozen tolerance. The diagnostic integrity gate passed. **The earlier fourth-34 quality gate remains failed**: 17/18 allowed-class examples and 11/16 blocked-class examples were correct. These six inspected examples are not an independent sample or a performance benchmark.

| Item | Exact identity |
|---|---|
| Product behavior base | `57bcbb8b834ff414bd619896bdc580a5164f9621` |
| Compiled observer source | `06467372b3afe943d46c1a92754d0e4a8f27f0dc` |
| Runner/plan commit | `033dae584c552facc20b61aafec826fbe1fb32ba` |
| Fixed execution plan | `6b19452a4f68a69da9b1724c9e121e05bc2124bfcaecc09f67466106939fff0d` |
| Runner | `0a32ee5b58ade8c0350e6b5eba4638fe69f9e296ff3340864640a898bb04b056` |
| Compiled model manifest | `d581c4f372f4cc37791799c6c938cdeecb85869e54693ea6bff2bc0d8ad6bde2` |
| Full source attestation, 152 runtime/180 Vendor files | `bb0c970ff06014c11ba1bb7cb999abf12ef8d9d8862939975f860c5d7412c8cd` |
| Source asset manifest | `5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db` |
| Frozen fourth corpus | `927265ac219de24556978784ff1d9881b20c1d1c7d3e9d2cf676021978cad55c` |
| Original failed fourth result | `86c2b4914fd61b9067ed3582bae7484107bd1dc97e536098cd12ec377c193f76` |
| Six diagnostic result | `89640a88c49895a5ab4e23c72caad35e34efb6faba1be5ef5b32f87b779d3f2d` |
| Six execution/cleanup receipt | `e8ecf18364b92d3da52e70ca086d8d3aa089ae88337ec9770b06dac12ecddd90` |

Complete numerical rows are in `tools/native-models/evidence/20261129-native-six-observer/actual-six-once/diagnostic-results.json`. The result is 173,549 bytes; the original simulator log and xcresult remain under `/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-diagnostic-stage-58c97e-20261129/six-id-observer-once`.

The public-fixture observer records actual source/decoded-raster identity, Vision rectangles, original/selected crop lineage, prepared raster identity, submitted MobileCLIP pixel-buffer hashes and YOLOX Float32 tensor hash. It records the CGImage actually submitted to Vision NudeNet, **not an inaccessible internal Vision tensor**. No private browsing content is involved. All instrumentation and call sites are absent from Release.

## What the unchanged pipeline actually did

| Fixture | Original outcome | Native bodies / faces | Actual classified regions | Observation |
|---|---|---:|---:|---|
| fourth-01 | False block | 0 / 3 | 3 face fallbacks | Third face-derived crop scored woman `0.4845962226`, just above the unchanged face threshold `0.48`; it supplied valid positive policy evidence. No exception or missing full-image NudeNet result caused this block. |
| fourth-29 | False allow | 1 / 3 | 1 body + 1 face fallback | Two distinct known faces were inside the same expanded fallback crop. The mutable coverage loop treated the second face as covered without giving it an independent face-owned region. The mixed fallback crop scored man `0.9360635281`, woman `0.0031479497`. |
| fourth-30 | False allow | 3 / 0 | 3 bodies | Actual original crop sizes were `49×138`, `31×112`, `27×96`. With no known faces, preprocessing left those nonsquare inputs unchanged, and the unchanged MobileCLIP input builder used their center squares. |
| fourth-32 | False allow | 1 / 0 | 1 body | Actual crop `195×728`, source pixel rect `[257,235,195,728]`, remained unchanged before center-square input. Woman score `0.2872855067` did not meet the existing native body rule. |
| fourth-33 | False allow | 1 / 2 | 1 body + 2 face fallbacks | Native body crop `291×600` had no known face and remained unchanged. Two separate native face fallbacks were preserved; their woman scores were `0.3077821434` and `0.0012438501`. |
| fourth-40 | False allow | 0 / 0 | Whole-image fallback only | The one YOLOX call also returned zero people. `personCount=1` represents the fallback inspection region, not a detected person. The aspect-preserved whole image scored notPerson `0.9835126996`, woman `0.0020495376`. |

Supplemental YOLOX was skipped for 01/29/30/32/33 by the existing successful-nonempty native guard. It ran once for 40 and found no person. This distinguishes a proved control-flow limitation from the unproved claim that adding another detector will repair every error.

For 29, the observed face pixel rectangles are `[368,262,82,83]`, `[304,183,66,66]`, `[537,137,65,65]`. The two original inspection rectangles are `[478,0,360,742]` and `[276,140,266,572]`. The latter contains the first **and** second known faces. `supplementalFaceRegionCount=1` and `uncoveredFaceCount=0` therefore describe expanded-rectangle containment, not independent classification of each visible face. The source loop appends the first fallback to `crops` and then checks later faces against that expanded crop.

For 32, the center-square source region implied by the actual unchanged `195×728` crop is `[257,501.5,195,195]`. The separately retained remote observation found a face within that native body region around source `[340,355,36,47]`; those pixels are outside the native center square. This is a geometry comparison of recorded coordinates and the existing deterministic input builder, not another inference experiment.

## Comparison with the single remote fourth-34 observation

The remote result is independently retained at `/srv/pureline-poc/quality-20261128/final-remote34-20261129-01/report.json`, SHA `b2e94a3e5e5b6e8dd05126c6e310fa967ab7f79b2e50b2bc9a3049c0bfb14e49`. Its observer did not add model forwards. It correctly blocked 15/16 blocked-class examples but correctly allowed only 16/18 allowed-class examples, so **the remote fourth-class gate also fails the 90% floor**.

Remote actual YOLOX region counts for 29/30/32/33 are 4/3/2/6, compared with native classified-region counts 2/3/1/3. Counts alone do not prove correspondence. Remote 29 has a left-side crop with woman `0.5233159065`; remote 32 has two face-preserved crops with woman `0.8608981371` and `0.5347457528`; remote 33 has woman `0.4220632017` in one crop and uncertainty `0.9358084798` in another. Remote 30 blocks on uncertainty `0.9491715431`, not on a high woman score. Remote and native banks, person detectors, raster implementations and historical decision thresholds differ; these scores are not interchangeable.

The local/native `.42/.48/.58` body/face/whole-image thresholds are unchanged. The remote production configuration historically overrides body/face thresholds to `.20/.20`; no threshold or label was changed for these tests.

Do not suppress nested detections from containment alone. In the exact remote fourth-05 source image, the `42×136` edge crop contains a distinct background figure, while an expanded foreground crop covers the whole image. A missing face detection at thumbnail resolution does not prove that this is a duplicate. Conversely, the retained native V1 `wikipedia-51773126` additional narrow body region caused an incorrect block, and replacing the existing face path in `wikipedia-1502866` caused an incorrect allow. Both negative examples remain required regression controls.

## Boundedness and preserved failures

The diagnostic made 13 MobileCLIP predictions plus one smoke forward, 1 YOLOX prediction, 18 NudeNet inspection submissions plus one warmup, and 6 native body/6 native face passes. It recorded no observer errors, model failures or duplicate Vendor MobileCLIP loads. Each model had one owner. Three exact owned request markers were removed from source, built and installed test bundles; no RuntimeHost process remained. No second diagnostic was run.

Before building, the previous DerivedData product directory was unexpectedly absent. The installed app on the owned simulator still carried the historical `d630…1d16` manifest. It was preserved byte-for-byte with 430-entry inventory, SHA `fd64b71a9b21b6d23a91d65d8ba91b27c0f24350b3195340ec83e05b2f64a71f`, before any rebuild. The new build used a separate `NativeObserver58c97e` DerivedData directory and the existing pinned SourcePackages. No claim is made that the historical copy came from the absent DerivedData directory.

The first observer source58c97e compiled, but one of seven no-model recorder controls failed: Darwin Foundation raised `NSInvalidArgumentException` on NaN JSON before Swift error handling. The failed xcresult, log, source/compiled manifest and six passing controls remain retained. Source06467372 adds `JSONSerialization.isValidJSONObject` before encoding the already-constructed object. Seven actual recorder controls then passed with no skips, and five runner controls passed, including a real owned child reaped after an injected receipt-write exception immediately after Popen. This fix changes DEBUG observation safety only.

## Next candidate, not yet executed

One structural candidate is authorized for source and geometry controls: preserve native face ownership while fusing successful supplemental body proposals, require an adequate independent region for each distinct known face, and preserve full aspect for a body crop that has no known face geometry. The existing model weights, bank, policy thresholds, twelve-region cap and fail-closed omission ledger remain fixed. No blanket nested-box suppression is permitted. The current 01 and 40 errors remain unresolved; all fourth-34 rows are now regression data, and a newly frozen unseen set is required after the candidate is frozen. No accuracy or speed improvement is claimed before that execution.
