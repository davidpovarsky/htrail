# Remote balanced-domain bank result — 28 November UTC / 29 November Israel

## Decision: reject activation

The single frozen108-prompt experimental bank introduced a new false negative on `postfix-29` (Eurythmics), while leaving the known art/thumbnail misses unresolved. The integration owner rejected it for remote activation. The original remote bank remains selected for subsequent CPU qualification. No additional prompt variants, domain-weight search, threshold changes or relabeling were performed.

The existing bounded job completed all five suites at **22:28:00.547 UTC** after starting model evaluation at22:16:08.138. During an agent/tool interruption the job continued independently; its completed phases were harvested afterward, without rerunning them. MainPID0 and the exit timestamp were verified at22:38:41. The CPU slot was then explicitly released to the integration owner. An alias/tool lookup error is not treated as a production outage.

## Results and unchanged denominators

| Reused set | V5 baseline | Experimental bank | Per-class experimental result |
| --- | ---: | ---: | --- |
| Original240 | 237/240 | 238/240 | Block122/122; allow116/118 |
| First38 | 36/38 | 36/38 | Block17/18; allow19/20 |
| Second38 | 37/38 | 36/38 | Block17/18; allow19/20 |
| Third36 | 33/36 | 33/36 | Block18/20; allow15/16 |
| Formats116 | 115/116 | 115/116 | Supplemental81/81, SVG31/31, animations3/4 |

The four quality suites completed without inference errors or incomplete decisions and meet their existing numerical per-class floors. That does not erase the new false negative or establish absence of regression. All sets are reused; the experiment adds **zero new independent image-accuracy samples**. The frozen fourth34 was not inferred.

The only original240 action change was `randomuser-men-68`, a permitted image changing BLUR to ALLOW because its previous actual-person uncertainty scores no longer reached the unchanged rule. The two remaining original240 false positives are unchanged NudeNet male-genitalia detections at0.4026 and0.3816 against the existing0.30 threshold.

## Exact new failure

`postfix-29`, public Eurythmics photograph SHA256 `f9b14b5d89d4420a8d6cdbf204f3048546e467c84259ec75a1271e316edcb7a7`, retains its original blocked label and rationale: the group includes a woman and a man. Both candidates detected actual people, so this is not a virtual-scene/uncertainty-scoping issue.

| Actual person | Original-bank woman / man / uncertain | Experimental woman / man / uncertain |
| --- | --- | --- |
| person1 | 0.008301 / 0.021404 / 0.970291 | 0.033030 / 0.139976 / 0.826890 |
| person2 | 0.005518 / 0.298441 / 0.696039 | 0.008969 / 0.672291 / 0.318712 |

The original bank blocked through actual-person uncertainty at0.970291. The new bank did not reach the unchanged0.90 uncertainty threshold and did not supply another existing positive rule; the result became ALLOW. This is a classifier regression caused by the experimental prototypes, not evidence supporting a threshold change. The photograph and label were not removed or changed.

First38 still misses WomenScience and blocks the bird through unchanged NudeNet evidence. Second38 still blocks The Who, now with person1 woman0.7838/man0.1579/margin0.6258, and adds the Eurythmics miss. Third36 still misses Corrs and Primavera and blocks Beach Boys through unchanged NudeNet evidence; the recorded original annotation/policy caveat remains. No claim is made that these limited corpora cover the whole Internet.

## Formats and resources

The allowed Pangea38-frame GIF again raised `AnimationInspectionError`, after18,520.978ms. It failed the allowed-animation gate. No additional diagnostic replay was run for this experiment; the prior unchanged V5 diagnostic already established the18-second deadline and distinct normalized scene inputs. The three late-blocked animation controls still passed.

All five sidecars verify the exact experimental NPZ SHA256 `43e76a0b8f5010af37020b1bfb8a07e9feefa72f6ff9f660682a67bd42335567`, a fresh disabled cache, bank-qualified namespace `52c5685902fd7a32babb5d71` and equal before/after settings SHA256 `15d4a7751134f58454bcbc8800ec3aed8c130e46e7c096efb82287954cbfdd17`. Effective runtime-normalized prototype SHA256 is `35581a825258e2ccb9b479d9cc62d3cc2a7ca69b24ed657bd9cf1e9a14c67a5e`; this is distinguished from the serialized raw prototype hash. No active model, policy, configuration or Vendor file was modified.

The unit used CPUQuota100%, MemoryHigh768MiB, MemoryMax1GiB, OOMScoreAdjust700, OOMPolicy stop and TasksMax128. Final recorded peak memory was700,014,592 bytes; CPU usage620.543086 seconds. The last observed in-run memory counters at22:21:09 were zero, but no final counter file survived cgroup teardown, so the report does not substitute a last-observed snapshot for an unobserved final one. Exit code1 reflects the completed format-gate failure.

Recorded suite wall times were270.959,105.315,98.375,97.230 and140.378 seconds respectively. These are not causal acceleration evidence: host conditions and warm filesystem/model pages differ, and the bank adds no per-image compute reduction. The next fixed FP32/mixed-FP16/FP32 experiment is separately predeclared to assess numerical and timing stability.

## Evidence

Source `8dccd00ad8cc8a497b177f5872d3ee9194d381da`; replay plan SHA256 `a8c79beefd0ddebb883939a0bec3ac1ec85adb36f6d2710374772f3200481b16`. The evidence directory `tools/filter-quality/evidence/balanced-domain-bank-v1-replay-20261128/` retains all original harness JSONs, separate experimental provenance/decision-difference sidecars, phase logs/resources, preflight, launcher journal/summary and final unit observations.

The unchanged challenge harness's `new_independent_source_count` describes the source corpus's original membership. For this repeated candidate evaluation, the supervisor and sidecars explicitly record zero new independent samples. Native original240 and41-case results belong to separate native receipts and cannot substitute for the remote regression result. Production remains unchanged by this experiment; release and physical-device gates remain open.
