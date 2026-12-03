# Cancellation process controls and unchanged recovery deadline

## Result and scope

The fixed cancellation lifecycle passed all 37 process controls on Oracle:
17 cancellation/ownership cases, 12 unchanged process-boundary cases and 8
unchanged recovery cases. The additional baseline / candidate / baseline
comparison passed the original 250 ms recovery request deadline in all three
phases. These tests use real child processes and deterministic fake providers;
they execute no models and add no filtering-accuracy samples.

Exact library source: `819300fd0b6a77d3970e96bbde372ba6f8d38dbb`.
The functional close-before-drain fix is in
`93d2d157bf3ebdf76ced3772c404795ddada4ae4`, on top of the initial ACK implementation
`8392a295e6d34c34af71fab0979ad43c06650b21`. The subsequent pool change corrects
only its shutdown comment; the final tested pool SHA-256 is
`03902b5c762b99c1daca6b58d48267f1332eb8b685b34cf2af9cc405b8e143a9`.

The dedicated Oracle unit ran from 23:20:46.381659 to 23:20:53.328728 UTC on
28 November 2026. It completed with exit 0, systemd Result=success and inactive /
dead state. Its fixed bounds were CPUQuota 100%, MemoryMax 512 MiB, no swap,
RuntimeMaxSec 90, OOMScoreAdjust 700 and KillMode control-group. Peak measured
unit memory was 37,969,920 bytes (36.21 MiB); all memory.events counters were
zero. No child PID remained in the unit after any phase. Total reported cgroup
CPU usage at final capture was 3,517,729 microseconds. These figures describe
this small unit, not total host or production-service usage.

## Original failure remains preserved

The earlier Oracle batch on `8392a2` failed at 22:54:11 UTC: the immediate
post-kill request in the existing process-bounds test exceeded its 250 ms
deadline. Its preceding 16 cancellation cases passed; the batch stopped and
did not run the subsequent recovery suite. Original logs and the failed receipt
remain unchanged in `evidence/cancellation-20261128/`. The separate forced
shutdown race was also reproduced before repair and its leak receipt retained.

No deadline was raised, no assertion removed and no original failure replaced
by a later success. The post-recovery comparison below did not reproduce a
persistent candidate cold-start regression. The first failure did not record
spawn/read timing or contemporaneous host resource pressure, so the evidence
does not establish its cause. A later host incident is not by itself proof of
the cause of that earlier request timeout.

## Exact recovery timing comparison

Each phase used a fresh Python interpreter, the same original fake worker
SHA-256 `b65e5b0561415fa8b5a44f6c334f00244b85854a33fc707da2210247f6fbfd5a`,
one worker, one queue position and an unchanged 250 ms request timeout. The
baseline pool/protocol were exported directly from commit
`168dfed8b72bce5a0d9b969759a9ea035a7f8627`; the candidate used the fixed source.
An artificial startup-delay override was forbidden. These are single controlled
observations, not a statistically established throughput improvement.

| Phase | Replacement spawn | Replacement ready read | Recovery request | 250 ms gate |
| --- | ---: | ---: | ---: | --- |
| Baseline before | 0.953 ms | 36.147 ms | 36.779 ms | Pass |
| Fixed candidate | 0.898 ms | 38.080 ms | 38.777 ms | Pass |
| Baseline after | 2.305 ms | 35.487 ms | 36.158 ms | Pass |

Ready-read duration begins after subprocess creation returns; the recovery
request also includes queue wait and response handling. Spawn may already be
in progress before that request begins, so the columns are not additive.
The original 30-second fixture sleep was terminated by the same 250 ms initial
request deadline, and the old worker was confirmed dead before recovery.

## Source and complete receipts

All raw phase logs, three structured process-suite reports, three detailed
recovery timelines, resource snapshots, the exact runner and transfer checks
are in `tools/filter-quality/evidence/cancellation-20261128/oracle-fixed-819300f-01/`.
The main receipt SHA-256 is
`2c391f8a928b0b050edba08df7258fcc50e4ccda668d32c41555cc78771eae0f`.
The actual runner SHA-256 is
`f3c526026e12f0751e33944d5bc1f7f1e42389b2db86253c36e0c65f69df9ae8`.
Its CPU work was explicitly released before another agent's graph inspection.

Real installed ORT interruption and subsequent session reuse remain the next
independent gate under the four-forward protocol. This process-only pass does
not prove actual-model cancellation latency, gallery throughput, animation
usability, browser compatibility or a physical iPad Network Extension lifecycle.
The existing 18-second Pangea animation failure is unchanged by this report.
