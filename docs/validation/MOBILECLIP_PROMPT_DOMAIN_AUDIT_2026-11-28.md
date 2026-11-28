# MobileCLIP prompt and export contract audit — 28 November 2026

## Subsequent original-bank qualification

After this source-only audit, a separately authorized text-only test freshly verified the existing text graph, external weights and tokenizer and reproduced all four original category means against the exact native JSON and official remote NPZ. See `EXISTING_TEXT_ENCODER_QUALIFICATION_2026-11-28.md`. That later result qualifies reproduction of the existing27-prompt bank; it makes no new-domain or image-accuracy claim and changes no prompt or production asset. The earlier audit observations below retain their original scope.

## Finding

The pinned native and official remote pipelines use the same 27 English templates and four category prototypes. The bank is strongly oriented toward photographs of people. It has no explicit positive templates for paintings, drawings, cartoons or group scenes. This supports a **domain-coverage hypothesis** for residual art/small-face misses; source inspection alone does not prove that prompts caused a particular error or that adding templates would repair it.

This audit changed no prompts, weights, thresholds, expected labels or production files, and ran no model calls. A prompt change would change the classifier even if model weights and numerical thresholds stayed fixed. It requires a prospectively defined balanced validation plan, rather than choosing templates to rescue known failures.

## Exact source contract

All source comparisons below matched the pinned vendor revision `5291eedb9b46fa978e36ccec4f5504b017afe809`:

- [Native prompt configuration](https://github.com/davidpovarsky/AI-Image-Classifier/blob/5291eedb9b46fa978e36ccec4f5504b017afe809/AI-Image-Classifier/Configuration/MobileCLIPPromptConfiguration.swift).
- [Official Python prompt/export contract](https://github.com/davidpovarsky/AI-Image-Classifier/blob/5291eedb9b46fa978e36ccec4f5504b017afe809/CrossPlatformImageFilter/tools/model_export/mobileclip_contract.py) and [ONNX exporter](https://github.com/davidpovarsky/AI-Image-Classifier/blob/5291eedb9b46fa978e36ccec4f5504b017afe809/CrossPlatformImageFilter/tools/model_export/export_mobileclip2_onnx.py).
- [CoreML conversion recipe](https://github.com/davidpovarsky/AI-Image-Classifier/blob/5291eedb9b46fa978e36ccec4f5504b017afe809/tools/MobileCLIPConversion/convert_mobileclip2_s2.py) and [remote scoring code](https://github.com/davidpovarsky/AI-Image-Classifier/blob/5291eedb9b46fa978e36ccec4f5504b017afe809/CrossPlatformImageFilter/src/local_image_filter/inference/mobileclip.py).

| Category | Templates | Domain language |
| --- | ---: | --- |
| woman | 8 | Seven explicitly say photo; one describes appearance generally |
| man | 8 | Seven explicitly say photo; one describes appearance generally |
| uncertain | 5 | Photo/person ambiguity, partial visibility or obscured appearance |
| notPerson | 6 | Photo without a person plus objects, animals, landscape, building and vehicle |

Twenty of 27 templates explicitly use photographic language. The Python export derives its bank from the same conversion source via AST. Class order is woman, man, uncertain, notPerson. Each class prototype is the normalized mean of normalized text vectors. Runtime normalizes image/class vectors, multiplies similarity by 100 and applies a four-way softmax. These scores compete within this fixed bank; they are not four independently calibrated probabilities.

The uncertain templates concern a person whose classification is unclear. That observation is relevant to the V5 evidence-type design, but is not itself a dated product approval of a new policy. Native `.default` configuration in Vendor must also not be confused with the active app's separately configured built-in policy.

## Existing active assets

The native agent read the generated Mac metadata from the repository-root Vendor directory and cross-checked the compiled trace's resource identity. The similarly named generated JSONs were not present in the inspected canonical Oracle Vendor tree.

| Asset | Identity / status |
| --- | --- |
| Native prompt JSON | 59,054 bytes; SHA256 `8f411353a134d8c32fd9d6e309bc228481fce5b8dd46e867a864c0f4d139aedf` |
| Native model manifest | SHA256 `ccdfeb440160c94a7c9e694011f1e4b3a4dd6d42f7141a1cb6b4ad6359c2a8ac`; `textEncoderBundled=false` |
| Native conversion report | SHA256 `38db92db33e34a50b688e5b41369baf12e18e11ee9ab2f2edbae3ce55a0f90ce`; conversion succeeded, verification field null, static shapes, 71,735,075 bytes |
| Native compiled image weights | SHA256 `aeddb3adbdfe179261639817572e49d1d1c19213f84a3bd913a7736e075388a9` |
| Official remote image ONNX | 143,048,878 bytes; SHA256 `f1502d3980e31bbb99fdf1f81e23598a6f4267ca4fc451f1a889eb709444996f` |
| Official remote prompt NPZ | 8,864 bytes; SHA256 `26307bbcd9b677b8f0a184882a9c9a7215a72d4f0274cc7ec9ed95faa008bf0b`; float32 `[4,512]` prototypes |

Both official manifests identify `apple/MobileCLIP2-S2`, revision `72424e7025436db18f15c3eff6ee8c7c15ad4481`, checkpoint SHA256 `37c2d839a856491f2fcc82c40dc28672dbd0907235b4cd4c38dfff6457f0c09f`. Native conversion uses float16 and image input RGB256 scaled by 1/255, zero bias, with no additional normalization. Remote numerical/preprocessing parity remains an empirical question rather than being established by source provenance alone.

The native prompt JSON's field called `promptConfigurationHash` contains the literal newline-joined 27 templates; it is **not** a cryptographic digest. The byte SHA above is the actual file identity.

## Text-encoder availability and limits

An unused older text export already exists under `/srv/pureline-poc/models/mobileclip/`: `text.onnx` (1,517,435 bytes), `text.onnx.data` (253,755,392 bytes) and `tokenizer.json` (3,642,035 bytes). Its download manifest pins `RuteNL/MobileCLIP2-S2-OpenCLIP-ONNX` revision `5ee5cc157edb6159c20e8d72b14a1a59feea3310` and declares these SHA256 values:

- graph: `c7046e2a3c4078fd0b10865f3063bfa8e89c0808de3bd2fcaf89ba0d0a2fe90f`;
- external weights: `b0e6225b1a9e8b15b1abedcc430ebb369c9695831c9b0922acf9e83906e03e47`;
- tokenizer: `43d4281659ce30b6aca2c7485944b3d73925bb7f87c7234daf3b6b094a6d618c`.

Existence and size were read; these 253-MB external weights were not freshly rehashed during the running V5 timing window. Declared download hashes are not a new integrity verification. This legacy text export is not automatically qualified to regenerate the official bank.

The official exporter defines a text encoder but writes only the image ONNX and precomputed category embeddings. Reproducing official text vectors requires a paired checkpoint/tokenizer with actual input hash verification. Its hard-coded checkpoint hash in generated metadata cannot substitute for verifying the input file. No `.pt`, `.pth` or `.safetensors` checkpoint was found in the inspected `/srv/pureline-poc` scope; this is not a claim about every directory or host.

## Next evidence required

First separate exact-input conversion/scoring differences from crop/detector differences using the native agent's public stage-input hashes. Only after that causal work should a separately authorized experiment predeclare balanced photographic, illustration, group, nature/object and ambiguous-person coverage. Keep all existing failures, all actual-person uncertainty rules, and independently frozen follow-up labels. No such experiment, prompt generation, download, training or inference was performed by this audit.
