# Targeted full-runtime native shutdown — 29 November 2026

## Result and scope

The single authorized shutdown-only run **passed** at source `5e252f1f0ea6ab8eb2c1a97cd944171b69b64a45`, runtime identity `76d1a4f6ac07ac2aa67883e1a50b1883f1522d0c83dfda3a3962952e7bb90e07`. It ran from 02:13:46.965462 to 02:13:56.716198 UTC. The result summary SHA256 is `daf6fda47bb1994a7a6f4cbce1f2eb562c612076bf81d5eca7ec4f62030ab281`.

This is an actual encrypted WireGuard, verified-TLS HTTP/2, full-model worker lifecycle test in the isolated loopback lab. It is not a physical iPad, WAN, gallery-completion, filtering-accuracy or sustained-load result. Exactly ten image requests were scheduled, with the existing active-stop fixture range 20–29. The preceding 14-request ownership race was not repeated.

At the stop boundary both protocol-2 workers were live, ten image jobs were admitted, two exchanges were active, and the pool retained 185,543 charged request bytes. All ten interrupted requests returned a verified safe replacement, with zero unverified bytes, zero unsafe originals and no client transport errors. Their records explicitly say `correct: false` relative to the expected filtering output: these placeholders satisfy the shutdown-safety test, not gallery completion or a positive filtering-quality verdict.

## Native and worker closure evidence

| Observation | Actual result |
| --- | --- |
| Real native server joins | 1 requested, 1 completed |
| Native stream API waits | 3 requested, 3 completed; explicitly reported as no-ops |
| Native lifecycle duration | 8 ms |
| Close exceptions / unresolved close errors | 0 / 0 |
| Wait errors / state-observation errors | 0 / 0 |
| Handler tasks cancelled | 3 |
| Remaining native tasks / registered connections | 0 / 0 |
| Worker processes | Both reaped |
| Pool admitted, owned inspections, drains, exchanges, tasks, inflight, cache bytes | All zero |
| Active / retained-request-byte charges | Both zero |
| Header permits, waiters, reservations, inspections, release signals, requested releases | All zero |
| Final process-exit receipt | Parent PID 2785193, matching unit/runtime, success, exited 0 |
| Phase and supervisor after cleanup | Both inactive, MainPID 0, no owned PIDs |

The legacy aggregate `native_waits_completed: 4` means one server join plus three no-op API completions. It is not evidence of four independent native transport acknowledgements. The corrected ordering completed without using the narrowly qualified already-closed-channel exception resolution (`known_server_closed_streams: 0`).

The historical ownership run remains an overall failure with three unclassified close errors. Its raw receipt and the separate model-free native mechanism probe remain in `ownership-actual-20261129`; they have not been rewritten or relabelled by this successful follow-up.

## Frozen controls and resource observations

The review plan SHA256 was `23528d3ec3756ba5bbf224cac1569d8e379bfe568d180904f5eb86550154f994`; the approved copy SHA256 was `a9e541402811eaaff1805c225c6b71f3510070aa3b2f3c801f2dd6743caffa16`. Only its review flag changed. The selected runner mode was `shutdown`.

Limits stayed at two workers plus eight retained jobs, ten body permits, 256 payload-free waiters, 4 MiB per body, 18 seconds acquisition/inspection and 54 seconds header admission. The effective candidate cgroup retained CPUQuota 150%, relative CPUWeight 1000, MemoryHigh 1536 MiB and MemoryMax 2 GiB. CPUWeight is relative scheduling priority, not a reservation. The existing shared-host memory/pressure guard remained enabled.

The minimum sampled host memory available was 3,034,398,720 bytes. The last live cgroup `memory.peak` was 1,050,370,048 bytes; the sampler's maximum observed current memory was 1,036,972,032 bytes. All recorded memory limit/OOM events were zero and the host guard did not fire. Last live CPU accounting recorded 5,257,908 microseconds usage and 503,007 microseconds throttled over 18 of 81 periods. These are this short lifecycle run's observations, not a throughput benchmark.

The same qualified V5 delivery oracle remained selected: public manifest SHA256 `5b5c8d828db43eda0e256e06a5d314044d0e5e6269211c715de71d5d7b6406ce`, placeholder manifest SHA256 `d8c4a52894cc28173feeaf386c35179bbb31770d4b6638453437d505f12cde7e`. No model, prompt, threshold, queue size or deadline changed during the run. Full raw receipts, source manifest, plans, resource ledger, exit proof and client rows are archived under `tools/wireguard-lab/evidence/native-shutdown-targeted-20261129`, with per-file byte hashes in its manifest.

The earlier cold-gallery latency failures, 200-request completion gate, 30-minute soak and physical-device acceptance remain open. This result closes the targeted native shutdown correction only.
