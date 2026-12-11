# Stage3 zero trace — observed overflow, 2026-11-30

## Result

The preserved failed-v2 graph has a directly observed FP32-to-FP16 overflow in stage3 block0's attention logits. This is the first nonfinite value in the complete selected interval. The subsequent Softmax produces NaNs. The three historical byte-identity anchors match.

This result identifies a real numerical defect in v2. It does not make the earlier four-chain repair numerically valid: that distinct candidate still failed its single zero-input screen, and its remaining internal failure has not been observed.

## Fixed execution

The approved review plan was SHA256 `67da35b0252eb6963879ef5b9f0763b1757d7542585eca309bb101857481126e` at source commit `e51ae3194d5c377a63125bb75d0696c967c7a87d`. Only its review-only flag was changed for execution, yielding SHA256 `8b1a937cd3fc5d12c4cb882beb65dab025f94018c0db814ba78831dba645af3b`.

The run performed exactly one session and one zero-input forward, without warmup, image or quality calls. It returned all76 planned outputs, totaling10,010,688 tensor bytes /10,020,416 NPY-file bytes. It began at11:58:11.830640 UTC and completed its forward and output recording by11:58:12.990667 UTC. Final source verification and the end event completed at11:58:13.153322 UTC.

| Measure | Observed |
| --- | ---: |
| Session loading | 254.455ms |
| Single forward wall time | 522.924ms |
| Single forward CPU time | 506.122ms |
| Peak cgroup memory | 265,035,776 bytes |
| Memory pressure / OOM events | All counters0 |
| CPU / memory high / memory max / timeout | 100% /768MiB /1GiB /90s |

These timings describe an instrumented numerical diagnostic, not a throughput or product-performance qualification.

## First observed failure and propagation

All earlier captured values from the stage2 endpoint through the FP32 QK MatMul are finite. The first bad output is the generated Cast at graph index568:

`/visual/trunk/stages.3/blocks/blocks.0/token_mixer/MatMul_output_0_cast_to_fp16_node`.

| Boundary | Type | Finite / total | +Infinity | -Infinity | NaN | Finite range |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| QK MatMul, index567 | FP32 | 81,920 /81,920 | 0 | 0 | 0 | -498,508.5625 to132,507.25 |
| Generated narrowing Cast, index568 | FP16 | 72,518 /81,920 | 33 | 9,369 | 0 | -65,504 to65,504 |
| Generated widening Cast, index569 | FP32 | 72,518 /81,920 | 33 | 9,369 | 0 | -65,504 to65,504 |
| Softmax, index570 | FP32 | 81,536 /81,920 | 0 | 0 | 384 | 0 to1 |
| Attention/value MatMul, index576 | FP32 | 40,768 /40,960 | 0 | 0 | 192 | -800.5 to705.5 |
| Attention projection MatMul, index581 | FP32 | 38,400 /40,960 | 0 | 0 | 2,560 | -215.351 to212.809 |
| Block0 final residual Add, index598 | FP16 | 15,360 /40,960 | 0 | 0 | 25,600 | -29.53125 to66.375 |
| Prior block3 endpoint, index745 | FP16 | 0 /40,960 | 0 | 0 | 40,960 | None |
| Embedding, index774 | FP32 | 0 /512 | 0 | 0 | 512 | None |

Offline inspection of the retained tensors, with zero additional model sessions or forwards, reconstructed both dtype conversions byte-for-byte. Exactly six last-axis Softmax rows contain positive infinity; exactly the same six rows are entirely NaN afterward (6×64=384). No row consists entirely of negative infinity. All33 static inputs captured in the topology manifest are finite.

This analysis does not calculate an alternate Softmax or replay any part of the model. It compares the already recorded input/output bytes and their row masks. It confirms the observed overflow mechanism without claiming that removing the cast fixes every downstream arithmetic path.

## Why the four-chain repair still failed

The earlier repair's source proof removes this precise narrowing/widening pair in each of the four stage3 attention blocks. Its four Softmax inputs are wired directly to FP32 QK logits; all other operators, attributes and initializer data are preserved. The original-v2 failure is therefore relevant to that repair, and the earlier claim that its source exposes an overflow risk is now supported by measured tensors.

The repair changes only those eight generated casts. Other FP16 convolution, scaling, residual, QKV, projection and activation boundaries remain. Their values after a finite attention result can differ from the failed-v2 values that propagated NaNs. The available repaired run recorded only the final embedding; it did not retain intermediate values or the optimized graph. Consequently, source inspection cannot distinguish a later numerical defect from a change in the effective optimized path.

Equal all-NaN embedding bytes are not evidence of the same first failing operator. It would be incorrect to report the v2 trace as a trace of the repaired candidate, infer an exact later failing node, or make another precision edit on that basis.

The next useful diagnostic would observe the existing rejected repaired graph, retain the FP32 logits and Softmax outputs in all four blocks, add bounded normalization/QKV/projection/MLP/residual checkpoints and the final normalization path, and save the effective optimized graph from the same single session. The exact names, shapes, byte budget and one-zero plan must be frozen and reviewed before any execution. This proposal authorizes no new forward and no new numerical candidate.

## Identity, cleanup and preservation

All three required raw-byte anchors match exactly:

| Anchor | Raw SHA256 |
| --- | --- |
| Stage2 endpoint | `a6f683c29d177eb6cf49299c940fc8eb84214fc940edd2a91b1ce3c5dbdb2fc3` |
| Stage3 block3 endpoint | `40a20bef8d5e7ae44df1c18f49e57d764d680a9fe43fb70bfb9f5653e47c37fd` |
| Embedding | `34f4b3efd43fd77d16449c5a4fbf63efdf2ed14022e3f5619f8f3ced7a50e104` |

The run receipt is SHA256 `a424d9284fd83fc99535ca8b0e07b0e11e751bf3fc0eeb741081596c364c9b9a`. The retained-data analysis is SHA256 `e72500196fec689646470a278ae6dfa18ebcb889a20af3f9bd9b284b9272dd8e`.

Cleanup was verified at11:58:59.143312 UTC. Owned PID68640 / start tick756696345 is absent; the unit is not found, MainPID0, and the cgroup is absent. No owned trace processes remain. Production PID2286638 / start tick743462794 / NRestarts2 remains active and running. The CPU slot was released immediately after this verification.

All76 original NPY files remain on the runtime host and are archived in `tools/filter-quality/evidence/fp16-stage3-trace-20261130-01/raw-outputs.tar.gz`. The archive contains5,292,468 bytes with SHA256 `485f61c03d2eb859b5829ff7e29f1211ef8b28b4769cca9d755827ba78e90cba`; every member was reopened and verified against its original digest. The companion analysis contains the complete member-to-tensor map. Preparation, execution, event, cleanup and archive receipts are retained beside it.

No production model, policy threshold, prompt bank, label, quality gate, coverage deadline or deployment changed.
