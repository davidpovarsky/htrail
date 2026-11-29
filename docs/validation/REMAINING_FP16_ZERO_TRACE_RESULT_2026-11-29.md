# Remaining FP16 zero trace: diagnostic completed, candidate still invalid

The single remaining trace completed from 00:40:44.283 to 00:41:15.696 UTC
on 29 November 2026, source20ef65b708b4ac2ed3360c8429214d0a55a0c0ab.
It used exactly one model session and one zero forward. Together with
the two completed run03 calls, the declared diagnosis used three sessions
and three forwards. Neither prior reference was replayed; no image
fixtures, prompts, thresholds, weights or precision variants were changed.

## Observed boundary and its limits

The trace final raw bytes exactly match the saved candidate vector:
SHA25634f4b3efd43fd77d16449c5a4fbf63efdf2ed14022e3f5619f8f3ced7a50e104.
The output remains512 NaNs. The stem and selected stage0, stage1 and
stage2 endpoints are finite. The stage2 endpoint ranges from-44.0625
to57.625. The first observed nonfinite frozen endpoint is
/visual/trunk/stages.3/blocks/blocks.3/Add_1_output_0:
all40,960 elements are NaN. The later final convolution and Gemm outputs
already contain NaNs before the terminal L2 normalization.

This narrows the observed transition to the segment between the selected
stage2 and stage3 endpoints. It does not identify the first failing
operator within that segment. The terminal denominator-overflow
hypothesis cannot by itself explain the already-invalid earlier stage.
No additional causal model claim or precision repair follows from this
receipt.

| Frozen index | Tensor | Type | Finite elements | Finite range |
| ---: | --- | --- | ---: | --- |
| 00 | /visual/trunk/stem/stem.2/act/Mul_1_output_0_cast_to_fp16 | float32 | 327680/327680 | [-0.169968173, 0.615420401] |
| 01 | /visual/trunk/stages.0/blocks/blocks.3/Add_output_0 | float16 | 327680/327680 | [-0.299560547, 0.213989258] |
| 02 | /visual/trunk/stages.1/blocks/blocks.11/Add_output_0 | float16 | 163840/163840 | [-4.1640625, 4.49609375] |
| 03 | /visual/trunk/stages.2/blocks/blocks.23/Add_output_0 | float16 | 81920/81920 | [-44.0625, 57.625] |
| 04 | /visual/trunk/stages.3/blocks/blocks.3/Add_1_output_0 | float16 | 0/40960 | NaN only |
| 05 | /visual/trunk/final_conv/act/Mul_1_output_0_cast_to_fp16 | float32 | 0/81920 | NaN only |
| 06 | /visual/trunk/head/fc/Gemm_output_0_cast_to_fp16 | float32 | 0/512 | NaN only |
| 07 | /visual/trunk/head/fc/Gemm_output_0 | float16 | 0/512 | NaN only |
| 08 | /visual/trunk/head/fc/Gemm_output_0_cast_to_fp32 | float32 | 0/512 | NaN only |
| 09 | /ReduceL2_output_0_cast_to_fp16 | float32 | 0/1 | NaN only |
| 10 | /ReduceL2_output_0 | float16 | 0/1 | NaN only |
| 11 | /Clip_output_0 | float16 | 0/1 | NaN only |
| 12 | /Expand_output_0 | float16 | 0/512 | NaN only |
| 13 | graph_output_cast_0 | float16 | 0/512 | NaN only |
| 14 | embedding | float32 | 0/512 | NaN only |

## Compatible metadata proof

Only (com.ms.internal.nhwc,1), the uniquely registered compatible
GlobalAveragePool schema, was appended to the optimized graph's imports.
This is not a claim to recover the original missing import version.
Every existing import remained byte-identical and in the same order.
The original embedding declaration was byte-identical; exactly the
14 additional predeclared outputs were added.

All other serialized model fields, including every node, attribute,
initializer, input and value_info, matched through the normalized
SHA2563357c2585290fe92127fc68ca55307dfc2df4c8712cb2c9d838202636ad21b6a.
ONNX checker passed. All15 outputs retained the exact types/shapes,
totalling2,876,424 bytes. The trace graph SHA256 is
eb6e21c9cb1e1c333f8d162b5d6127dea3254a1eacaf81aced3179a3dbb6c905.
Its source optimized graph remains unchanged.

The actual session retained CPUExecutionProvider, intra/inter1/1,
ORT_ENABLE_ALL, ORT_SEQUENTIAL, memory pattern and arena enabled.
The one diagnostic forward took1126.502ms wall/528.541ms CPU.
Tracing, exported intermediates and this single zero input are not
an A/B/A benchmark or a speedup claim.

## Resources and retained evidence

UID/GID1002, CPU100%, MemoryHigh768MiB/Max1GiB, OOMScore700/stop,
Tasks128 and Runtime60s remained enforced. Peak cgroup and systemd
memory was508,887,040 bytes; unit CPU5.660393s. All memory.events
remained zero. The slot was explicitly released on MainPID0/success;
the empty exited unit was subsequently stopped. A separate timestamped
post-run host/production snapshot is retained.

All15 raw outputs, exact receipts, journal, proof, plans and launch/
resource evidence are under
tools/filter-quality/evidence/remaining-fp16-zero-trace-20261129/.
Large raw NPY files are losslessly gzip-compressed with original byte
length and SHA256 in the manifest. The trace graph stays in the owned
runtime directory with its exact source path/size/SHA pinned.

Trace receipt SHA256:
52b29222d5f818478001f8b8bd7be242fd1418556479f528d7e99925a4c5a229.
Diagnostic completion is distinct from candidate numerical acceptance:
the mixed-FP16 candidate remains rejected. Original FP32 remains active;
no production deployment or TestFlight upload occurred. Any further
source or execution proposal needs explicit scope and CPU coordination.
