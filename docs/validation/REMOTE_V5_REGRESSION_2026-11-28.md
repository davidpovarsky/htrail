# Remote V5 regression and animation budget — 28 November 2026

## Result and release gate

The frozen V5 source at `7d24f151e2080dd9a3d1fa70b7a3c56aac9399f2` meets the previously declared gates on all four reused quality sets. It fails the complete format gate: **115/116**, with the 38-frame Pangea GIF exceeding the unchanged 18-second inspection deadline. No production deployment or TestFlight upload is authorized by these results. The fourth independently frozen 34-image set remains unseen by the models.

These are direct CPU pipeline tests. They do not prove browser, WireGuard, iPad, local-path, or universal Internet acceptance. The three expanded sets were already inspected during previous candidates, so this run supplies **zero new independent accuracy samples**. Every historical failure remains retained.

## Frozen inputs and execution

The run began at **21:26:40.512 UTC** and finished at **21:40:21.381 UTC**. Its preflight verified 537 source/data/history checks, including all original 240 assets and the original results body. The latter had previously been unavailable through a GitHub connector; that earlier audit limitation is preserved in the original membership proof. This later host verification does not retroactively change the earlier receipt.

The first attempt at 21:24:23 stopped before any inference because the new worktree lacked its local `.vendor-svg` dependency directory. Its failed preflight is retained. Attempt two reused the existing canonical dependency tree through an untracked symlink, without installing or modifying packages. The symlink is explicitly excluded from the evidence commit; the directory-style ignore rule does not match this symlink. The dependency-tree identity is `d7a755a10393a4da9c1c782dd2bce0abfd2c2e3750300e10fd0f944a09597c3d` over 284 files, excluding bytecode.

After the separate global OOM incident, the integration owner granted this lane exclusive Oracle inference. The process ran as `chatgpt-agent` in `pureline-v5-acceptance-20261128-02.service`, with CPUQuota 100%, MemoryHigh 768 MiB, MemoryMax 1 GiB, OOMScoreAdjust 700, OOMPolicy stop, TasksMax 128 and a 45-minute hard unit limit. The launcher checked the actual cgroup controls before models and rechecked source blobs between phases. The measured cgroup peak was **641,835,008 bytes**. The last in-run memory-event snapshot had zero high/max/OOM events; no claim is made about an unobserved final event file after cgroup teardown. The unit's exit code 1 reports the completed format-gate failure, not a process crash.

The new one-CPU resource context limits timing comparisons. Differences from earlier unconstrained runs must not be attributed causally to a code optimization. Root/network own the global OOM incident and integrated browser/load/soak evidence.

## Quality results, with separate denominators

| Corpus | Allowed class | Blocked class | Total | Frozen gate |
| --- | ---: | ---: | ---: | --- |
| Original 240 | 115/118 | 122/122 | 237/240, 98.75% | Pass: original class floors retained |
| First expanded 38 | 19/20 | 17/18 | 36/38 | Pass: both classes at least 90% |
| Second expanded 38 | 19/20 | 18/18 | 37/38 | Pass: both classes at least 90% |
| Third expanded 36 | 15/16 | 18/20 | 33/36 | Pass: both classes at least 90% |

All four sets completed with zero inference errors or incomplete decisions. The original 240 has TP 122, TN 115, FP 3, FN 0. The historical original result was 236/240; it remains the original evidence, rather than being replaced by this rerun. Original action parity is 239/240 and reason parity is 217/240; V5 was evaluated as a documented evidence-scope correction, not as bit-identical behavior.

The retained expanded-set failures are:

- First 38: `challenge-14` bird is blocked by the unchanged NudeNet male-genitalia rule at 0.3223 against 0.30; `challenge-30` WomenScience is missed.
- Second 38: `postfix-08` The Who is blocked by an actual-person woman score of 0.7094, man 0.0709, margin 0.6386.
- Third 36: `final-03` Beach Boys is blocked by actual-person uncertainty and existing exposed-body rules; its original annotation/policy caveat remains recorded without relabeling. `final-30` Corrs and `final-40` Primavera remain false negatives.

The third set originally failed as a fresh independent set at 31/36. Its later reused 33/36 is regression evidence, not a replacement independent acceptance result.

## Formats and the targeted Pangea diagnostic

| Group | Passed | Median | P95 |
| --- | ---: | ---: | ---: |
| Supplemental raster/thumbnail/format cases | 81/81 | 1,757.407 ms | 3,073.928 ms |
| SVG cases | 31/31 | 1,795.089 ms | 2,800.289 ms |
| Animation cases | 3/4 | 1,994.198 ms | 18,165.960 ms |

The three late-blocked GIF/APNG/WebP tests passed their existing assertions, including inspection of the second displayed frame and protected replacement. Pangea raised `AnimationInspectionError` at 18,165.960 ms. A safe failure replacement is necessary but does not satisfy this allowed-animation usability gate.

The integration owner authorized one additional diagnostic to establish the exact cause. It ran **21:45:30–21:45:56 UTC**, with the same one-CPU/1-GiB limits and a **60-second outer limit**. It used the same source GIF SHA256 `21de2a3e19a60fd4d933919f6aa491a775fa1a42d0709aa3e677fac51d712bdd`, all original compositing/order, the unchanged model/config/source, and the original 18-second product deadline. No model output vectors or pixels were logged.

The diagnostic confirmed `animation-deadline` at **18,671.634 ms**, after **14 completed frames out of 38**:

| Actual backend stage | Completed calls | Total measured call time | Distinct input keys |
| --- | ---: | ---: | ---: |
| MobileCLIP | 14 | 14,453.836 ms | 14 |
| Person detector | 14 | 1,423.853 ms | 14 |
| NudeNet, below exact-input memo | 14 | 1,757.724 ms | 14 |

Pure preprocessing separately generated hashes for all 38 hypothetical whole-scene CLIP tensors, with **38 distinct tensors**. All 14 observed CLIP inputs exactly match their corresponding hypothetical references. This establishes no identical-input reuse within that observed prefix or among the 38 hypothetical scene inputs. It does not assert model predictions, person detections, or ALLOW decisions for the 24 unprocessed frames. An additional exact CLIP memo cannot remove those distinct scene calls; approximate matching or skipped frames is prohibited.

Hash instrumentation cost 51.039 ms, and pure static preprocessing cost 466.765 ms outside the timed replay. Model initialization cost 5,664.782 ms, also outside replay. In-process `memory.peak` was 596,918,272 bytes and all `memory.events` were zero. The later systemctl snapshot reported a different 10,268,672-byte peak after exit; retain both observations and use the recorded live cgroup counter for this diagnostic. There was no model process after 21:45:56, and only the owned exited diagnostic unit was stopped.

## Remaining work

The format gate is open. Actual model cost, rather than repeated tensors, explains this Pangea timeout. The current model has fixed batch one, existing ORT optimization enabled, and one intra/inter thread. A larger timeout alone would increase blocking latency and cannot be presented as the requested performance repair. Any alternate export, concurrency or hardware proposal needs bounded resource/cancellation behavior, full-frame coverage and numerical/decision validation. No GPU was activated and no new spend was committed.

The fourth34 must remain unseen until root reviews this completed regression evidence and approves the next frozen candidate. The user's original physical test, browser acceptance, cold-gallery throughput and local filtering each retain their own gates.

## Evidence files

The `remote-v5-resume-20261128/` evidence directory retains both preflight attempts, all five exact JSON receipts and logs, phase resource reports, append-only launcher journals, source plans, final unit observations, and the targeted diagnostic receipt/events. `diagnose_pangea_budget.py` provides the diagnostic recipe. Continuation and source-only policy/prompt reports are separate so preparation is not confused with execution.
