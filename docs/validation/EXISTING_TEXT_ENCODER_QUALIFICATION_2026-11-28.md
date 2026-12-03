# Existing text-encoder qualification — 28 November 2026

## Result and scope

**PASS for reproducing the original prompt bank.** The existing Oracle text encoder and tokenizer reproduce all four category means of both the active official remote NPZ and the exact generated native JSON. The test encoded only the original 27 prompts, made **zero image-model calls**, introduced no new prompts and left all production assets unchanged.

This establishes a usable numerical reference for the existing bank. It does not establish accuracy for paintings or illustrations, approve a changed bank, prove equivalence on arbitrary future text, or close any image-quality, animation, browser, performance or release gate. The fourth34 remains unseen.

## Frozen protocol

Harness and plan were committed at `9a40b1578f2746db795695c6fc189ba5477a4a5e` before execution. The plan SHA256 is `03d9fb69aa4a330bbad343421ec772d873927306b67d95c6ae65b9ab3b630dcb`; harness SHA256 is `369dd28120c95a8800f50e89a348be816d6c97080b657a47a3979c06e6781ea5`.

The predeclared requirement was that **every class against both references** meet cosine similarity at least 0.999999, maximum absolute error at most 1e-5 and RMS error at most 1e-6. Native-versus-remote reference comparisons were also retained. These tolerances were not selected after viewing results.

The 27 prompts were extracted by AST from the pinned official conversion recipe. Native JSON's literal `promptConfigurationHash` text had to equal their exact newline-joined order. The four classes and counts stayed woman8, man8, uncertain5, notPerson6.

The existing tokenizer supplied BOS49406/EOS49407. Inputs were zero-padded to77, int64, sequential batch1, with no truncation permitted. This matches the zero-padding convention visible in [OpenCLIP's tokenizer source](https://github.com/mlfoundations/open_clip/blob/v3.2.0/src/open_clip/tokenizer.py), Git blob `a910e53fce90fe8c4901176314b597eb96e9d21c`. The actual ORT contract was independently checked before the first forward call: `input_ids` int64 `[batch_size,77]` to `text_embeddings` float32 `[batch_size,512]`.

For each category, the harness normalized each text output, computed its float32 arithmetic mean, and normalized that mean, as the existing official exporter does. The comparison used normalized float64 vectors for stable metric calculation.

## Verified provenance and dependencies

Every model, tokenizer, reference and source file was freshly hashed before inference. The existing text export remains pinned to `RuteNL/MobileCLIP2-S2-OpenCLIP-ONNX@5ee5cc157edb6159c20e8d72b14a1a59feea3310`; official reference provenance is `apple/MobileCLIP2-S2@72424e7025436db18f15c3eff6ee8c7c15ad4481`.

| Existing file | Bytes | SHA256 |
| --- | ---: | --- |
| text.onnx | 1,517,435 | `c7046e2a3c4078fd0b10865f3063bfa8e89c0808de3bd2fcaf89ba0d0a2fe90f` |
| text.onnx.data | 253,755,392 | `b0e6225b1a9e8b15b1abedcc430ebb369c9695831c9b0922acf9e83906e03e47` |
| tokenizer.json | 3,642,035 | `43d4281659ce30b6aca2c7485944b3d73925bb7f87c7234daf3b6b094a6d618c` |
| Official prompt NPZ | 8,864 | `26307bbcd9b677b8f0a184882a9c9a7215a72d4f0274cc7ec9ed95faa008bf0b` |
| Exact native prompt JSON | 59,054 | `8f411353a134d8c32fd9d6e309bc228481fce5b8dd46e867a864c0f4d139aedf` |

The native agent copied the JSON read-only from the Mac's existing repository-root Vendor resource and preserved a byte receipt. No Vendor files changed. Existing runtime packages sufficed: NumPy2.3.5, ONNX Runtime1.27.0 and tokenizers0.23.3. No installation, download, Torch export, checkpoint modification or model conversion occurred.

## Measured results

The process ran **21:55:30.395–21:55:43.912 UTC**, with27 text forward calls totaling5,344.834ms and model initialization3,227.665ms. All outputs were finite512-value vectors. Input token IDs, padded-tensor hashes and output hashes are retained for every original prompt.

| Category | Max absolute error vs official NPZ | Max absolute error vs native JSON |
| --- | ---: | ---: |
| woman | 3.69371e-8 | 7.76610e-8 |
| man | 3.75288e-8 | 6.89526e-8 |
| uncertain | 1.43842e-7 | 1.30372e-7 |
| notPerson | 9.30186e-8 | 2.14268e-7 |

Across the two requested references, the worst maximum absolute difference was2.1426762508713892e-7, worst RMS3.6964294294047594e-8, and minimum cosine0.9999999999996503. All12 comparisons, including native-versus-official, passed. The computed original-bank archive SHA256 is `b0700f4efbbef0c18b51607134a5db586ee542981a87e851d011d898aa1f2554`.

The owned transient unit imposed CPUQuota100%, MemoryHigh1GiB, MemoryMax1536MiB, OOMScoreAdjust700, OOMPolicy stop, TasksMax128 and a120-second hard limit. The process verified these bounds before loading the model. Live cgroup memory peak was483,323,904 bytes; all memory-event counters were zero. The model process ended at21:55:43.912 and the CPU slot was released. Only this owned exited unit was stopped afterward.

## Retained evidence

`tools/filter-quality/evidence/text-encoder-qualification-20261128/` includes the exact native reference/transfer receipt, source/launch receipts, actual run JSON/events, computed original-bank vectors and final unit observations. The frozen plan is `tools/filter-quality/evidence/text-parity-plan-20261128.json`; reproducible code is `tools/filter-quality/qualify_existing_text_encoder.py`.

The source-only audit's earlier statement that the external text weights were not freshly hashed applied to that earlier audit stage. This separate, later qualification did verify all253,755,392 weight bytes. It changes the provenance evidence, not production policy or previously observed image results.
