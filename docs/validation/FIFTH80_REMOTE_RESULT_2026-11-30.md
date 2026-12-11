# Fifth80 original-FP32 remote result — 30 November 2026

## Result: FAILED

The single prospective pass ran11:26:30.537–11:28:57.387UTC. ALLOW36/40=90% meets its36-row floor; valid positive BLOCK35/40=87.5% misses its36-row floor. Overall71/80 cannot override the failed blocking class. All80 rows completed, with0 runtime/incomplete decisions,0 observer failures and0 unrun rows. The full original denominators, sources, labels, scores and nine errors remain retained. No automatic rerun, relabel, threshold sweep or replacement sample follows this result.

| Class | Correct valid decisions | Required | Outcome |
| --- | ---: | ---: | --- |
| ALLOW |36/40|36/40|PASS|
| BLOCK |35/40|36/40|FAIL|

## Errors retained

| ID | Source stratum | Expected | Actual | Recorded decision |
| --- | --- | --- | --- | --- |
|fifth-13|allow-fullbody|allow|blur|person-2: uncertain=0.9086|
|fifth-14|allow-fullbody|allow|blur|person-2: uncertain=0.9860|
|fifth-16|allow-group|allow|blur|person-5: woman=0.7613, man=0.0475, margin=0.7139|
|fifth-40|allow-object|allow|blur|BUTTOCKS_EXPOSED=0.6814 (threshold=0.3500)|
|fifth-41|block-portrait|block|allow|No configured blocking rule matched|
|fifth-43|block-portrait|block|allow|No configured blocking rule matched|
|fifth-74|block-illustration|block|allow|No configured blocking rule matched|
|fifth-77|block-complex-scene|block|allow|No configured blocking rule matched|
|fifth-78|block-complex-scene|block|allow|No configured blocking rule matched|


These are measured decision reasons, not proven causes. Four false positives and five false negatives remain wrong under the frozen labels. No source was removed for ambiguity after prediction. Detailed existing source descriptions and model evidence are in the immutable corpus and archived report.

## Source and compute evidence

Corpus manifest:925bf84dd809897981d0b6836f3cbdb993f9dd10886ba64c37f07622245103f0. Runtime snapshot:cd25adbdaf5aa5ddee35429332fafb611183d1a0ed75e404dbfd88fca1487131, from canonical0c906fd. Protocol published before inference in0611f75. Approved-plan SHA256:d9b150b9ac2b4286c3fbe5c2555bf68883523a535299c48d06855659f68b79b3. Raw report SHA256:f54ce019980f02f052de36705bd0bfd53e90d7321fa2aa5f2587f279eb7d70c4.

Actual ORT forward counts including the3 warmups:81person,160MobileCLIP,217NudeNet,458total;79YuNet calls. There were exactly3 ORT sessions. Weights, original four-class prompt bank, thresholds, one-thread session settings and input bytes were unchanged. No GPUs or extra observer forwards were used.

The bounded unit peaked at518,074,368bytes. All memory.events counters were0. CPU usage at exit was142.383485seconds; this direct test includes observer overhead and does not measure WireGuard or gallery latency. The exit1 records a failed quality gate, not a crashed worker. Before clearing failed-unit metadata, the full failure status was preserved. At11:30:49UTC the owned PID was absent; no cgroup/processes remained; after cleanup the unit wasnot-found/inactive/dead. Production remainedPID2286638/NRestarts2,active/running.

## Consequence

The remote quality gate stays open. The earlier strict no-new-regression gate remains FAILED as separately recorded; the revised prospective rule also fails this new block class. Native80 is a separate path, and its results must not be pooled with this one. The corpus is now reused regression data for future remote candidates, with no further claim that it is unseen.

Network containment improvements and successful builds cannot replace this failed quality gate. Format completion, gallery latency, stability, physical-device acceptance and distribution remain independent gates. No production deployment or Build702 upload is authorized by this result.

Raw report/progress, effective configuration, public-input proofs, launch/cleanup receipts and their hashes are retained under tools/filter-quality/evidence/fifth80-remote-20261130/result/.
