# Final remote public34 quality protocol — prepared, not executed

## Fixed question and scope

Run the existing fourth public challenge corpus once through the qualified original-bank FP32 V5 product runtime. Its manifest is `927265ac219de24556978784ff1d9881b20c1d1c7d3e9d2cf676021978cad55c`, frozen at 2026-11-28 20:31:24.852761 UTC, with all 34 retained sources, original bytes, labels and order. The corpus has 18 allow and 16 block cases, 32 JPEG and 2 PNG files totaling 7,611,279 bytes. No source is selected or omitted by model output. All images must prove static during the no-inference integrity preflight.

This is a direct quality check. It is not a WireGuard, Safari, iPad, throughput, long-duration stability or cold-animation acceptance test. Observation adds hashing/serialization overhead, so these per-case times must not substitute for the separately owned browser/load measurements. The native one-pass result on these same fixed sources is already known to fail its positive-block gate. That result changes neither this remote runtime nor the corpus, thresholds, inference order or instrumentation scope.

The source-independence and annotation limitations from the frozen manifest remain in the report: deliberately varied public challenge selection, assistant visual annotations rather than external blinded human labels, unknown training overlap, six unavailable article seeds recorded before model evaluation, and the documented stylized female annotation caveat on fourth-40. An observed pass cannot prove universal Internet coverage. After this first remote run this corpus becomes reused regression evidence.

## Runtime and data identities

| Item | Frozen identity |
| --- | --- |
| Product runtime content digest (not a Git commit) | `7dbb1d6c0f86bf8f37cd94c97ccf5970c0236af1314cc4d76bea648126d2db47` |
| Runtime source snapshot | `03050115a4730e51eed20892411cc8b66b26ea6e` |
| Immutable stage manifest SHA256 | `2dc0ea8756058efe8c5129d85a59c9f8d92656c14ea537508c018cb0295eb98a` |
| Staged config SHA256 | `a0326602967ac8035d5ce45b46c263565235b6783432075080c13db7b235ece7` |
| Original production v6 config SHA256 | `8198c25521d3064a636215cf399a000dd4dd6030b91f463221d8ba609bc6d4eb` |
| Pinned classifier source | `5291eedb9b46fa978e36ccec4f5504b017afe809` |
| Official model-manifest SHA256 | `afd305910f8952169e515cb18e25d9b550636eff1c8b222a2d6ed9aec355fd3b` |
| Official FP32 MobileCLIP image graph SHA256 | `f1502d3980e31bbb99fdf1f81e23598a6f4267ca4fc451f1a889eb709444996f` |
| Original four-class prompt NPZ SHA256 | `26307bbcd9b677b8f0a184882a9c9a7215a72d4f0274cc7ec9ed95faa008bf0b` |
| Official decoded YOLOX graph SHA256 | `72d105dbb8e6b4b2e8f8b37127c4fa330ada5b40c08e7270de96a3eb96ed290d` |
| NudeNet graph SHA256 | `c15d8273adad2d0a92f014cc69ab2d6c311a06777a55545f2c4eb46f51911f0f` |

The immutable runtime is `/mnt/development/projects/pureline-throughput-lab-20261128/phases/ack-0305011-01-controls/runtime`. Its manifest lists all 30 product files; the content identity is SHA256 of the sorted compact JSON file-to-digest mapping. The test checks that complete mapping, imports `downstream.runtime_factory` from the exact stage, and uses its unchanged `build_verified_runtime`. The pinned runtime contract verifies classifier dependencies and YuNet. The original runtime model loader verifies every model and auxiliary artifact hash/size before creating sessions.

The corpus is `/mnt/development/projects/pureline-performance-v5-20261128/tools/filter-quality/corpus/independent-challenge-fourth-20261128.json`; asset root is `/srv/pureline-poc/quality-20261128/independent-challenge-fourth`. Exact ordered row projections are also frozen in `tools/filter-quality/evidence/final-remote34-plan-20261129.json`.

The owned test config is derived from the immutable stage with exactly four changes: verdict cache enabled=false, product diagnostics enabled=false, and their two paths redirected into the new test output directory. All other effective configuration is compared for exact equality, including all model paths, policy, processing, merge settings, CPU providers, one intra/inter thread, 12-crop budget and existing 18-second product animation deadline. No active, staged, Vendor, model or production config is modified. The request-local exact NudeNet memo remains enabled and can reuse an identical real input within the original pipeline.

## Acceptance gates and preserved failures

Both class gates must pass independently: at least 17/18 allowed cases and at least 15/16 valid positive-block cases. A valid block is the original policy's `blur` action with complete decision proof and a decodable non-original protected output. A `replace` placeholder never counts as a correct block. An ALLOW must have no replacement. Any model error/incomplete decision, missing row, verdict-cache hit, invalid protected output, changed source/config, fatal harness failure or independent observation failure fails overall acceptance. The full 18/16 denominators remain even on interruption.

`modelEvidenceComplete` retains the product's documented meaning: sufficient proof for the chosen action; it does not claim that every known person was inspected. Explicit inputCoverage, omitted-person counts and sufficient positive evidence remain visible. A valid positive partial-coverage decision can be reported honestly; incomplete ALLOW remains unacceptable.

Each row is appended and fsynced immediately to `progress.jsonl`, including source ID/SHA, decision, semantic evidence, stage timings, protection hash, coverage and observations. Final report separates quality floors from the observation gate and fatal failures. No automatic retries, reruns, post-hoc relabeling, dropped cases or replacement samples are permitted.

## Observational metadata, with no additional forwards

`public_quality_observer.py` is imported only by this test harness. Its delegates call each original method exactly once using the same input objects, keyword arguments and returned objects. The observers do not run alternative crops, classifiers or tensor preparation.

- `OnnxSession.run` hashes its actual already-prepared input tensor (dtype, shape, byte count, C-order SHA256) and records original output selection, timing, call count and source/crop context. Original locks and raw-session cancellation wrappers remain in place.
- Primary YOLOX detections retain exact source/confidence/boxes. The real YuNet call retains its actual BGR input hash and raw bounded rows. The augmented detector retains chosen source/pixel rectangles, known face pixels and selected/omitted counts.
- Original and prepared MobileCLIP crop observations retain raster size/mode/hash, source identity, face coordinates, geometry counters and the actual returned four scores. Normalized tensor hashes come from the real model forward, not a repeated `_tensor` invocation.
- Every original NudeNet detect call, including early geometry and ordinary crop calls, keeps source/id_prefix/person/crop context and exact returned detections. Leaf and geometry classifier share the same observational wrapper around the original detector and exact memo.
- These are fixed public fixtures. No URLs, cookies, credentials, keys, private browsing content or image pixels are added to production telemetry. Public crop rasters are represented by hashes and geometry, not exported as image files by this run.

Instrumentation failures are recorded independently around observation code only. A real delegate exception is not mislabeled as an instrumentation failure. Product stage error handling may retain a sufficient positive decision, but it cannot hide an observer failure from the test's overall rejection gate. Observer metadata is bounded to 256 events per row, 1 MiB per event and 32 MiB retained event text across the run. Inputs are bounded to 8 MiB per observed tensor. A capacity violation fails the observation gate instead of silently omitting evidence.

## Model and resource budget

One sequential process builds the unchanged runtime once: three ORT sessions and one existing OpenCV YuNet detector, with one existing zero warmup per ORT session. There is exactly one `filter_bytes` call per public source. Fixed batch-one inputs and all existing model providers/optimization settings are retained.

| Model | Per source hard upper bound | Full run upper bound including warmups |
| --- | ---: | ---: |
| YOLOX | 1 | 35 |
| MobileCLIP | 12 (or one whole-scene probe when no detected people) | 409 |
| NudeNet | 1 full raster + up to 12 early geometry + up to 12 ordinary crops | 851 |
| All ORT forward attempts | 38 | 1,295 |
| YuNet | 1, with original small-input/overflow skip behavior | 34 |

These are conservative ceilings, not predicted call counts. The original exact memo can reduce actual NudeNet calls; no model stage is skipped to meet a budget. Original model/crop errors remain visible. Counters distinguish attempts from successful returned forwards. No inference occurs during plan validation or synthetic controls.

The proposed unit is `pureline-final-remote34-20261129-01.service`, runtime UID1002, CPUQuota100%, MemoryHigh768MiB, MemoryMax1GiB, OOMScoreAdjust700, OOMPolicy=stop, TasksMax128, RuntimeMaxSec900. The process attests its actual cgroup, UID, limits and model options before/at load. Live end-of-process memory.peak/events/cpu.stat plus outer systemd receipts must be retained. Root must verify guest memory margin and own the exclusive model slot before dispatch; the shared-host matrix memory guard is not a reason to launch automatically.

## Prepared invocation — NOT EXECUTED

Source is in `/mnt/development/projects/pureline-performance-v5-20261128/tools/filter-quality`. The reviewed plan initially has `prepared_for_review_only=true`; the program refuses actual execution. Only after root's explicit source/CPU grant may an owned approved copy change that one flag to false, with both plan hashes retained. No other plan field changes.

```sh
systemd-run --unit=pureline-final-remote34-20261129-01 \
  --property=User=chatgpt-agent --property=Group=chatgpt-agent \
  --property=CPUQuota=100% --property=MemoryHigh=768M --property=MemoryMax=1G \
  --property=OOMScoreAdjust=700 --property=OOMPolicy=stop --property=TasksMax=128 \
  --property=RuntimeMaxSec=900 --property=TimeoutStopSec=10 --property=KillMode=control-group \
  --property=WorkingDirectory=/mnt/development/projects/pureline-performance-v5-20261128 \
  --setenv=PYTHONDONTWRITEBYTECODE=1 --setenv=PYTHONNOUSERSITE=1 \
  /srv/pureline-poc/.venv/bin/python \
  /mnt/development/projects/pureline-performance-v5-20261128/tools/filter-quality/check_final_remote34.py \
  --plan /srv/pureline-poc/quality-20261128/final-remote34-plan-approved-20261129-01.json
```

Output is a new `/srv/pureline-poc/quality-20261128/final-remote34-20261129-01` directory. Existing directories/results are never overwritten. The staged control cache and diagnostics remain untouched. This protocol grants no production deployment, TestFlight archive/upload or physical-device completion.

## Source-only verification before review

22 synthetic no-model controls pass locally. They cover independent class floors, placeholder/incomplete rejection, retained unrun denominators, exact four-setting isolation, input/result identity, single delegate call and unchanged exceptions, before-call hard budgets, C-order hashing without mutation, original detector/YuNet/crop return identity, session-patch restoration, rejection before unknown-model load, persistent observer errors across a simulated product catch, separate observation acceptance and complete NudeNet source scopes. Plan-only validation passes with zero model sessions and forwards. Actual runtime integrity/resource preflight and actual quality remain unexecuted at this checkpoint.
