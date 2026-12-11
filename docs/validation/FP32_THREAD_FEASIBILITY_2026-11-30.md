# Original-FP32 thread feasibility — 30 November 2026

## Decision

The single authorized probe completed all 12 fixed forwards. Two intra-operation threads reduced median paired MobileCLIP wall time by a factor of **1.496**, and all six paired FP32 embeddings were **bitwise identical**. This is a useful per-session latency observation. It does not qualify a new runtime configuration or close the Pangea, gallery, quality or device gates.

Two threads consumed **8.578% more CPU time** per forward. The production design already has two one-thread workers sharing a 150% CPU quota. Giving both workers two threads could increase contention and reduce aggregate gallery throughput. The experiment therefore changes no runtime setting, model, weight, bank, threshold, source label or production service. No full Pangea replay is justified at the unchanged 150% envelope by this result.

## Frozen experiment and actual scope

- Product source base: `811fd1bbded19b8e7637e4a97b372b5e804a33dd`.
- Clean probe source commit: `19ce07ac576da1ab514c3709e15108c644aec16b`.
- Frozen plan: [fp32-thread-feasibility-20261130-01.json](../../tools/filter-quality/plans/fp32-thread-feasibility-20261130-01.json), SHA256 `965d422902f909222168a38cd506159d1925f15d5dc928b4d8b57e7d5490538c`.
- Harness: [probe_fp32_threads.py](../../tools/filter-quality/probe_fp32_threads.py), SHA256 `4870a9113a933506849efe45087fc5cfe9630bf983c2be1c41b67a6170868b06`.
- Actual receipt: [receipt.json](../../tools/filter-quality/evidence/fp32-thread-feasibility-20261130-01/receipt.json), SHA256 `3b8de47c13c7ef411708b3cc5ab2edf17654de57ce71d17b65ff784d5a5d8e4c`.
- Actual model phase: 2026-11-30 **11:16:23.866–11:16:34.439 UTC**. Dispatch, events, exact outputs by hash and cleanup are preserved in the [evidence manifest](../../tools/filter-quality/evidence/fp32-thread-feasibility-20261130-01/manifest.json).

The input set was fixed to Pangea displayed frames 0–5, whose pixels and normalized whole-scene tensor hashes were already observed in the retained V5 diagnostic. Their six PNG and six tensor hashes were verified before creating a model session. There was no quality-based selection, no fifth80 access and zero new independent accuracy samples.

The graph was the original Apple MobileCLIP2-S2 FP32 ONNX file, SHA256 `f1502d3980e31bbb99fdf1f81e23598a6f4267ca4fc451f1a889eb709444996f`. The original prompt bank, SHA256 `26307bbcd9b677b8f0a184882a9c9a7215a72d4f0274cc7ec9ed95faa008bf0b`, and pinned preprocessing were unchanged. Exactly two sessions were constructed and each executed six source forwards. There were **zero warmup forwards**, zero YOLOX or NudeNet sessions and no full-pipeline evaluation.

Both sessions used CPUExecutionProvider, inter-operation threads 1, ORT_SEQUENTIAL, ORT_ENABLE_ALL, CPU arena and memory patterns. Only intra-operation threads differed, 1 versus 2. Each fixed source tensor ran once per mode. Pair order alternated: one-thread first on frames 0/2/4 and two-thread first on frames 1/3/5.

Default ORT idle thread spinning can distort an alternating comparison by consuming the other session's CPU allocation. Each session therefore lived in its own owned child process. The inactive child, including its ORT threads, was SIGSTOPped between calls. The parent checked PID/start ticks and used a pidfd for every signal. Only one child executed a forward at a time. This is deliberately **per-session feasibility**, not a measurement of two deployed workers contending simultaneously. No service implements this diagnostic stop/resume mechanism.

## Measured result

| Observation | Intra-operation 1 | Intra-operation 2 |
| --- | ---: | ---: |
| Fixed source forwards | 6 | 6 |
| Mean wall time | 652.064 ms | 446.924 ms |
| Median wall time | 651.221 ms | 439.566 ms |
| Mean process CPU time, including model threads | 641.298 ms | 696.312 ms |
| Median process CPU time | 641.110 ms | 690.716 ms |
| Output shape / dtype | 1 × 512 / float32 | 1 × 512 / float32 |
| Finite outputs | 6/6 | 6/6 |

The median of the six paired wall-time ratios is **1.4958678155**. Every pair has maximum absolute embedding delta **0**, with identical output SHA256. This establishes exact numerical parity only for these six already-observed scene inputs. It does not establish complete-pipeline or corpus parity for a different execution configuration.

Startup was 2816.909 ms for the first session and 414.613 ms for the second. The order and shared filesystem/model page cache make that startup difference unsuitable as a causal thread-count comparison. Startup is excluded from all forward timings.

## Resource and ownership evidence

The host exposes two Neoverse-N1 ARM cores, one hardware thread per core; the probe affinity was CPUs 0–1. The owned transient unit had:

| Control | Observed value |
| --- | --- |
| CPU quota | `150000 100000` (150%) |
| CPU weight | 1000 |
| Parent system.slice quota | `max 100000` |
| Effective CPU set | 0–1 at unit, parent and root |
| MemoryHigh / MemoryMax | 805,306,368 / 1,073,741,824 bytes |
| TasksMax | 64 |
| OOMScoreAdjust / OOMPolicy | 700 / stop |
| RuntimeMax / stop timeout | 90 / 5 seconds |
| BLAS / OpenMP / MKL environment threads | 1 / 1 / 1 |

Pre-dispatch host MemAvailable was 3,558,187,008 bytes. The harness checked the fixed 2 GiB host floor before model creation and before every source call. The journal records the exact inherited quota/CPU-set chain and per-call memory and CPU counters.

Peak cgroup memory was **776,400,896 bytes**; low/high/max/oom/oom_kill/oom_group_kill counters were all zero. The final forward counter showed 26 throttled periods and 880,199 microseconds throttled, so the fixed 150% quota was a real limiting factor. Those counters cover the entire unit up to that point, not solely one mode.

Both children exited 0 and were reaped. At **11:17:22.843 UTC**, independent cleanup proved the unit unloaded, inactive/dead with MainPID 0; its cgroup and both PID paths were absent, and no process matched the owned probe script. The [cleanup receipt](../../tools/filter-quality/evidence/fp32-thread-feasibility-20261130-01/cleanup.json) retains these observations.

Production remained active/running with PID **2286638**, NRestarts **2** and MemoryCurrent **690,909,184 bytes** before and after. The real-model slot was released to the integration owner after cleanup. No listener, production restart, GPU, paid resource or new persistent service was created.

## What this means for Pangea and galleries

The original Pangea acceptance still requires every displayed frame within **18 seconds**. All 38 scene tensors are distinct, so exact memoization does not remove the 38 CLIP forwards. Extending this six-frame mean to the remaining frames is an engineering projection, not an observed suffix result.

At the measured 150% envelope, 38 two-thread CLIP forwards project to **16.983 seconds**, leaving only **1.017 seconds** for every YOLOX, YuNet, NudeNet, decode, geometry, policy and output step. Historical non-CLIP Pangea work was approximately **6.823 seconds**. That retained observation makes an 18-second full-pipeline pass at this configuration implausible; it does not prove a universal lower bound because the measurements differ in scope and time.

The measured CPU-work projection for CLIP alone is 24.369 CPU-seconds using one thread or 26.460 CPU-seconds using two threads. If the older 6.823-second non-CLIP observation approximates serial CPU work, completing the entire animation in 18 seconds would require approximately **1.733–1.849 effective cores**, before additional scheduling overhead. This assumption is explicit: the old non-CLIP measure was wall time, not a newly measured CPU total.

Consequently, **two effective cores available to the whole bounded pipeline** are the first useful unchanged-FP32 capacity target to investigate. This is a conditional capacity estimate, not permission to increase the frozen 150% acceptance envelope or a guarantee that two cores suffice. The current host physically has two shared cores; a useful next design must account for other requests, critical HTML/CSS/JS latency, other projects and the complete pipeline's memory.

The existing cold gallery targets remain 5.5/12/25/50/100 seconds for 10/25/50/100/200 images. Their retained failures are not changed. The single-call thread gain cannot be applied to a two-worker gallery as if it were extra total CPU capacity. A whole-pipeline frame scheduler could use both workers for a single animation and improve fairness, but it requires an owned compositor, bounded canvases, exact coverage, parent-owned absolute deadlines, cancellation of every child and protected publication. None of those guarantees is established by this probe.

## Source-only alternatives rejected as insufficient

The retained V6 240-image report contains 257 CLIP forwards: only 17 calls exceed one per image, with at most 16 such calls on blocked images. Only five rows have any NudeNet threshold reason. Even an ideal early positive shortcut has limited opportunity in this corpus and none in the all-allow Pangea frames. An early-positive patch was not introduced to imply the cold-gallery failure was solved.

The earlier exact NudeNet memo remains qualified and unchanged. FP16 and dynamic INT8 rejection evidence remains intact. No label, score, policy, deadline, coverage requirement or accepted result was weakened.

## Verification and next decision

The script parsed successfully, pinned-input preflight passed as the runtime owner with zero models, and the new worktree was clean at launch. The initial commit attempt stopped because ubuntu had no Git author configuration; the successful commit used the existing Pureline Development identity through per-command options, with no global trust or identity change.

All six evidence files were copied byte-for-byte and checked against their source hashes. This experiment closes only the narrow question of per-session original-FP32 intra-operation thread feasibility. It supports preserving one-thread workers for current shared-gallery operation until an integrated resource design is qualified. The Pangea18s, cold galleries, independent quality, actual device and release gates remain separately open.
