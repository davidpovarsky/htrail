# Cancellation rejection and release packaging audit — 2026-11-28

## Scope and outcome

The cancellation implementation and its exact four-forward ORT qualification are documented separately in `REAL_ORT_CANCELLATION_RESULTS_2026-11-28.md`. This follow-up changes only the classification of one ambiguous worker failure, records six synthetic service controls, and checks how the reviewed runtime enters a lab release. It performs no new model inference, deployment, policy change or timeout change.

Source fix: `be048ee3e8e329de35fab7f80b84c826e9c62f5c` on `codex/pureline-cancellation-20261128`.

## Ambiguous decode failures remain fatal

`AnimationInspectingPipeline` catches `ValueError`, `IndexError` and `OSError` over a scope which includes the inner model/filter call. Its generic `animation-decode-failed` wrapper therefore does not prove that the failure was a harmless bounded-input rejection. Treating that wrapper as reusable could retain a worker after a model or postprocessing failure.

The fix removes only `animation-decode-failed` from `pipeline_worker.bounded_rejection`'s reusable whitelist. Explicit byte, frame and decoded-pixel limit codes remain reusable. Pool ownership, cancellation token matching, ORT wrapping, filtering decisions, the 18-second inspection deadline and the cancellation drain deadline are unchanged.

`check_cancellation_rejections.py` uses the actual animation wrapper, worker service, framed protocol and private control pipe. The inner filter is synthetic and no model session is created. The controls establish:

| Case | Terminal result | Following request |
| --- | --- | --- |
| Inner `ValueError` wrapped as decode failure | `failure` | Not executed |
| Inner `IndexError` wrapped as decode failure | `failure` | Not executed |
| Inner `OSError` wrapped as decode failure | `failure` | Not executed |
| Explicit animation byte limit | `rejected` | Executed |
| Explicit animation frame limit | `rejected` | Executed |
| Explicit decoded-pixel limit | `rejected` | Executed |

All six controls passed on Oracle at **23:35:20 UTC**. The report pins the five relevant source hashes. The model-call count is zero; these are not real-model or subprocess controls.

The first service invocation, under `ubuntu`, failed before Python started because that account could not execute the existing restricted virtual environment. Its `203/EXEC` receipt is retained. The second invocation used the authorized runtime account, UID 1002, and completed successfully. This did not change source/model permissions. The unit was subsequently garbage-collected, so default properties returned by a later `systemctl show` are not presented as measured resource limits or usage. The launch limits and the owned unit's successful-deactivation journal are recorded separately; no peak-memory measurement is claimed for this short control.

Evidence: `tools/filter-quality/evidence/cancellation-20261128/rejection-controls-01/` and `rejection-controls-02/`.

## Release staging and source identity

The audit read canonical source at `ff3db5b7eba834561c8d8fda633e21d957701ce8`, then verified the integrated source at **`95be8f775ddbaa5e8d4491cacfead2859beecde7`** after the root agent imported the cancellation chain. The pre-integration absence of the new modules is retained in its own receipt; it was an integration precondition, not a defect in the copy mechanism.

`tools/wireguard-lab/lab_phase.py` has SHA-256 `aec3a356c463e74c02ad08baa95962f2a8b51347b89bf9e5e76cf2a5bfb55093`. Its `stage_candidate` copies the full `downstream` directory, excluding only Python bytecode/cache files. It also copies the runtime-contract files, the relevant network/health/lifecycle addons and the approved raster metadata. It computes the release identity from hashes of every regular staged file. New `cancellation.py` and `worker_service.py` files are therefore copied and hashed automatically. No extra copy allowlist or packaging-code change is required.

The upstream runtime contract pins the vendor sources and external model provenance. It is intentionally distinct from the staged downstream release manifest. No model bytes, prompt bank, precision or upstream policy were changed by this cancellation work.

The staged addon resolves `PACKAGE` from its own location, imports `downstream.process_pool.BoundedProcessPool` from that package, and starts `PACKAGE/downstream/pipeline_worker.py`. The worker imports its cancellation and service modules from the same staged package. The source path does not intentionally fall back to an older installed worker pool.

The post-integration receipt verifies all seven runtime module hashes plus both contract files. In particular:

| File | SHA-256 |
| --- | --- |
| `downstream/process_pool.py` | `03902b5c762b99c1daca6b58d48267f1332eb8b685b34cf2af9cc405b8e143a9` |
| `downstream/cancellation.py` | `209275d84310ce5740c4db04b9a4a54a82de985bf579f455e882d24849958d78` |
| `downstream/worker_service.py` | `b52efcd4c79560f4725fa76893b12c961be45a0a7c2acd6849c980c46f2d3fae` |
| `downstream/pipeline_worker.py` | `72ad53c24dc6505086339051de67363e5f47e76e09a9de64c43307e7e6261421` |

This is source/packaging verification. It is not a claim that a final integrated live addon has passed acceptance. That next gate must attest the expected staged manifest, actual warmed worker `protocol: 2` and `cancel_ack: true`, a matching cancellation terminal ACK, full-model shutdown and the complete load/soak receipts. Health readiness alone is not that proof.

Evidence: `tools/filter-quality/evidence/cancellation-20261128/packaging-audit/`.

## Bounded host-incident attribution check

The root agent reported a host-wide OOM involving WPE process PID 2284802. A read-only search of owned Pureline acceptance/throughput receipt metadata scanned 34 eligible files, 380,708 bytes, with a one-megabyte per-file and twenty-megabyte aggregate cap. It found no occurrence of that PID or `WPEWebProcess`. CA material, connection profiles, keys and fixture contents were excluded.

This bounded search does not establish ownership of that process and does not prove it was unrelated to Pureline. No process was killed, no global service was changed, and no attribution to another project is made. The planned final acceptance supervisor must monitor host memory pressure and stop only its owned lab work if the agreed host-memory guard is crossed; a lab cgroup limit alone cannot prove shared-host stability.
