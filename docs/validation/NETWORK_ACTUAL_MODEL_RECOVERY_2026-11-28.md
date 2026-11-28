# Actual model cancellation recovery — 28 November 2026

## Result

**Both actual-model recovery controls passed through CA-verified HTTP/2 over real WireGuard.** After cancellation, readiness remained false until replacement workers completed their actual model startup acknowledgement. It then returned without another uncached image request. A cache hit during recovery did not cause a false ready state.

This verifies the previously observed quiet-period failure with the real deployed pipeline in an isolated phase. It is not a physical iPad, IPv6 coverage, native-UDP WAN latency or model-quality sample.

## Frozen identity

| Item | Value |
|---|---|
| Phase / service | tcp-v2-recovery-browser / pureline-acceptance-tcp-v2-recovery-browser.service |
| Runtime source recorded at staging | 54070a8b68aae0ff709d0cc74414c9f93d55cafb |
| Runtime manifest | 9168f129e951fba2c6068478b347b3f089f61f574e8eb962bff2f40d90dc7120 |
| Configuration SHA-256 | 5cb553a4c5844cf0f33026c65a66b4bd7cabb41947abc0a93004fa7a9cf4e22d |
| Recovery source SHA-256 | 56adab819c7f506797d774e1d6b8946358d589b1ae26a08c1132e312ca846141 |
| Protocol policy | TCP with bounded valid QUIC v1 refusal |
| Route | Mac HTTP CONNECT proxy to the isolated netstack; real encrypted WireGuard frames over the existing pinned SSH/TCP carrier |
| Limits | Two model workers, 150% CPU quota, 2 GiB memory ceiling |
| Start / finish | 20:48:22.678–20:48:40.428 UTC |

The staging source advanced only through integration documentation before the runtime copy. Its process_pool.py was checked against the exact recovery commit content before staging. Production was untouched. The old active service with zero worker children was captured separately before its orderly stop, in tcp-v2-pre-recovery-live-state.json.

## Observations

| Control | Requests canceled | Image bytes delivered by canceled streams | Observed false-to-true readiness | Outcome |
|---|---:|---:|---:|---|
| Cancel active work, then send only fixed health probes | 12 | 0 | 9,452 ms from client cancellation to first valid ready response | Passed |
| Cancel active work, then request only a previously verified cached allow image and fixed health probes | 12 | 0 | 4,327 ms | Passed |

Both bursts used uncached, frozen public corpus images whose reference decision was blur. The warm cache seed was a separate allowed image. The canceled streams were deliberately reset after 450 ms; their absence of output is observed client evidence for these specific requests, not a universal claim about every cancellation.

The cache-only response returned its exact expected SHA-256 and parent-hit metadata. The immediately following unique-nonce health response was still HTTP 503 with ready=false. Subsequent health responses became HTTP 200 with ready=true, valid schema, exact runtime manifest and fresh timestamp. Health requests themselves cannot start a model worker.

A final non-canceled blurred image matched the frozen replacement hash. The initial allowed cache seed also matched its original expected hash. These two output checks establish that the pipeline remained functional across recovery; they add no new independent quality denominator.

Process sampling at 250 ms observed no more than two worker children. Three successive worker pairs existed across the run, confirming actual process replacement rather than a UI-only readiness change. Sampling cannot independently prove every sub-millisecond exclusion invariant; the separate real-process recovery test uses OS file locks and checks that each prior PID was reaped before the slot's next process starts.

## Receipts and remaining performance question

- [Client control](../../tools/wireguard-lab/evidence/network-20261128/h2-worker-recovery-v2.json)
- [Process timeline and privacy transport snapshots](../../tools/wireguard-lab/evidence/network-20261128/h2-worker-recovery-v2-processes.json)
- [Derived bounded summary](../../tools/wireguard-lab/evidence/network-20261128/h2-worker-recovery-v2-summary.json)
- [Preserved previous live failure](../../tools/wireguard-lab/evidence/network-20261128/tcp-v2-pre-recovery-live-state.json)
- Reusable harness: tools/wireguard-lab/h2_worker_recovery.cjs.

The measured reload delay remains a performance cost. A possible future optimization is to drain only an already-written active inference for a strict short deadline, while canceling queued work immediately. That would require explicit ownership phases, release of flow/payload references, one bounded drain per worker, and unconditional kill/reap on deadline, timeout, protocol failure or shutdown. It must not become unbounded background inference or consume extra process slots. No drain behavior was added to this frozen runtime.
