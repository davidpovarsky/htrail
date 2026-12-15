# Modal diagnostic source-review correction

Date: 2026-11-30 UTC

**The two source-review defects are corrected. Launch prerequisites remain
unverified, and execution has not been admitted. The user has already
authorized the overall work.**

This corrective change follows `6d084febad576aadb623b55ae415cac1e83e2dd7`.
It changes final-report acceptance and disables automatic ONNX Runtime recovery.
It does not change models, images, thresholds, prompt banks, policy, workload,
deadlines or resource ceilings. No model session, forward, GPU operation or
Modal account operation was performed.

## Current executable binding

| Artifact | SHA256 |
| --- | --- |
| Executable plan | `8214ff91ee0a097a1bcf57fd19440e37e4640e8d4afd8dc48cd02f8229098533` |
| Final source lock | `ff48b251258aec1f87d7a7742966ab5878384f20f524277049a07103a9de94eb` |
| Focused control receipt | `6c63732d1f613d3aa1054eb096a18ecf7e8d4dece3aad238c834d47b19ae6d40` |
| Final documentation-only binding receipt | `477ef3b5667fba405ed888fc2c1e33fc2e16c23f615733eaef15efd3f131df64` |
| ORT source/API proof | `555392e035c32a0a4aba1adc2bee32311cc31dd9d49d8bb22dbec36a339d9ca1` |

The package remains `tools/filter-quality/modal_diagnostic/`.
New evidence is under
`tools/filter-quality/evidence/modal-review-correction-20261130/`.

The focused controls ran against source lock
`c2738ed0dd8838294c2dfc644162ed41c65f813f001cacc7657ab483ff6a235e`.
The final lock differs only in README wording clarifying that provider priority
is the sole change **within product TOML**. Every executable/control file and
the plan are unchanged from that test. `final-binding.json` proves this exact
relationship and records a successful source-only `launch.py --check`.

## Completed rows cannot mask a later failure

The earlier `main()` could recompute `passed=True` from completed rows,
cleanup and production fields even when the controller had recorded a timeout.
For example, all 101 image responses could complete before a later controller
or cleanup exception.

The new pure `final_report_passed(report)` predicate requires:

- No recorded `error_type`, `stop_error_type`, `claim_context_error_type` or
  `production_check_error_type` field.
- `owned_app_stop_returned is True`.
- Every existing completed-row, remote cleanup, production identity,
  claim-context closure, child absence and controller-thread exit check.

An error field's presence rejects acceptance even if its value is null.
A truthy non-Boolean stop value also fails. `main()` assigns the final result
only through this predicate.

Nine pure report cases cover the valid result, each recorded post-completion
error, a missing or unsuccessful stop acknowledgement, a truthy non-Boolean
acknowledgement, and a null error value. Each case retains 101 completed rows
and the previous successful cleanup fields, making the original failure mode
explicit.

## Automatic EP recovery cannot bypass attempt accounting

The original accounting surrounds `OnnxSession.run` and the Python session
factory. ONNX Runtime's automatic execution-provider recovery can recreate the
native session during constructor failure, or reset providers and rerun after
an EP execution failure, inside those calls.

The [official Python source documentation](https://onnxruntime.ai/docs/api/python/modules/onnxruntime/capi/onnxruntime_inference_collection.html)
shows that the constructor reads `enable_fallback` before native construction,
and that both constructor and run recovery use the same internal flag.
The public `disable_fallback()` method sets that flag to false.

The exact installed **onnxruntime 1.27.0** Python source was inspected without
importing the package. Its source SHA256 is
`81646088212abab325ec003a2f04b0a6820f4ba0ec936194de69b6b13648627a`.
The evidence preserves its distribution METADATA hash and the relevant method
source and hashes. A guessed upstream `v1.27.0` raw GitHub URL returned 404;
the receipt records that failure rather than representing it as release-tag
verification. The GPU wheel has not been downloaded or imported.

The new `create_no_retry_session` helper:

1. Rejects an attempt to enable automatic fallback.
2. Calls the original factory exactly once with `enable_fallback=False`.
3. Calls the public `disable_fallback()` method.
4. Requires the effective exact-version `_enable_fallback` flag to be Boolean
   false before returning the session to the existing warmup path.

There is no catch-and-retry loop. Constructor and EP execution failures
propagate and terminate the diagnostic. The startup receipt explicitly records
that automatic EP recovery was disabled before warmups.

The provider list remains
`["CUDAExecutionProvider", "CPUExecutionProvider"]`. CPU assignment for nodes
that CUDA cannot execute remains available. The change forbids automatic
session recovery and reruns after failure; it does not change node priority,
precision, weights or classification policy.

Future execution must still verify the locked installed version and effective
flag. Source inspection and fake objects are not a successful GPU ABI/import
or runtime qualification.

## Focused validation and preserved evidence

The corrective controls passed **4/4 groups in 85.1 ms**:

| Group | Evidence |
| --- | --- |
| Final-report acceptance | Nine success/failure cases, including errors after all 101 rows completed |
| Fake constructor and run failure | One constructor call; one fake run attempt; zero recovery attempts; errors propagate |
| Recovery-state validation | Ineffective disable rejected before warmup; enable override rejected before factory |
| Source wiring and frozen plan | Real factory uses the helper once; attempt cap precedes it; final acceptance delegates to the pure predicate |

The control process imported no Modal, ONNX Runtime, NumPy, OpenCV or Pillow.
It launched no worker child and created no real model session or forward.
The unit was capped at 25% CPU, 128 MiB and 20 s; terminal checks observed MainPID 0,
empty cgroup, unit not-found and inactive state.

The original **14/7/9 receipts are unchanged**, as are their recorded hashes.
`preservation-proof.json` also verifies exact source equality for the original
OwnedWorker, SerialBroker, atomic claim, synthetic worker, Archive, app builder,
Diagnostic class and controller. The initial plan and source lock are retained
beside the correction. Prior controls remain evidence for their original
source bindings; they were not relabeled or rerun as new platform evidence.

The original [preparation report](MODAL_FP32_EXECUTABLE_PREPARATION_2026-11-30.md)
now labels its hashes and controls as the initial `6d084fe` qualification and
links to this correction.

## Execution and release status

The user authorization is already recorded. Remaining work before this
diagnostic can run is verification of the existing saved financial caps and
applicable credits, physical-browsing prerequisite, root source review and
current production/resource admission. The example receipt remains a refusal
to start until those prerequisites are evidenced.

Remote frozen 80 remains **36/40 ALLOW and 35/40 BLOCK**, with the BLOCK gate
failed. Native 37/40 per class does not qualify that remote implementation.
A future successful GPU performance diagnostic would not remove this failure.
