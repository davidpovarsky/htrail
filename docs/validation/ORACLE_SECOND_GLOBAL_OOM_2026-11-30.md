# Oracle second global OOM — 2026-11-30

At **14:15:54 UTC (16:15:54 Israel time)**, the Oracle host recorded another global out-of-memory event. The kernel killed Python PID `229803`, charged to `/system.slice/pureline-poc.service`. Systemd subsequently restarted the service automatically; its restart counter reached `4`, and the later active process was PID `452564`.

This is a separate incident from the earlier **12:56 UTC** OOM preserved in commit [`edad3adf`](https://github.com/davidpovarsky/htrail/commit/edad3adf). The earlier evidence remains unchanged. The selected records for this second incident are retained in [selected-evidence.json](../../tools/wireguard-lab/evidence/20261130-second-global-oom/selected-evidence.json).

## Event sequence

Times below are UTC. Exact journal timestamps are Unix microseconds in the evidence JSON. Root compared the two kernel messages and four systemd event messages with the retrieved selected output; all are retained verbatim in the evidence JSON.

| Time | Observed event |
|---|---|
| 14:15:54.049464 | Kernel records `CONSTRAINT_NONE` and `global_oom`; victim task is Python PID `229803` in the production service cgroup. |
| 14:15:54.049480 | Kernel records the kill: total VM `657760 kB`, anonymous RSS `315792 kB`, file RSS `2528 kB`, shared-memory RSS `0 kB`, and `oom_score_adj=500`. |
| 14:15:54.133830 | Service unit records an OOM event. |
| 14:16:07.611642 | Systemd restart counter reaches `4`. |
| 14:16:07.611961 | Systemd records the stopped unit. |
| 14:16:07.782864 | Systemd records the started unit. |

The kernel's `cpuset` field names a Docker scope. That field is allocation context; it does **not** establish the sole cause of host pressure or attribute responsibility to a workload owner. The production cgroup identifies where the killed process was charged. The event is a **global OOM**, not evidence that the service exceeded its configured cgroup memory limit.

## Later readback: 14:28:09 UTC

| Observation | Value |
|---|---|
| Service state | `active` / `running` |
| Main PID | `452564` |
| Restart counter | `4` |
| Current cgroup memory / peak | `705597440 B` / `1003683840 B` |
| Configured memory maximum | `2147483648 B` (2 GiB) |
| Host `oom_kill` counter | `11` |
| Host `MemAvailable` | `2452960 kB` |
| Swap total / free | `4194300 kB` / `12 kB` |
| Development filesystem free | `181284864 B` |
| Root filesystem free | `279097344 B` |

A separate coordinator readback bound PID `452564` to start ticks `757523960`; its exact observation timestamp is not retained in this selected package. The cgroup current and peak measurements above belong to the **later active incarnation**. They are not measurements of the killed process at the incident and do not reconstruct pre-kill memory pressure.

A subsequent readback, for which the exact timestamp was not recorded, still showed PID `452564` and restart counter `4`. Development free space was `360206336 B`; root free space was `271917056 B`. No exact timestamp was supplied for that readback. This recovery did not establish durable disk headroom; the execution hold remained in force. At **14:39:59 UTC**, a further disk check found `266412032 B` free on root, below the `268435456 B` reserve, and `745598976 B` free on development. The proposed Heartbeat status write was refused before invoking the reporting CLI; no Heartbeat update occurred in that attempt.

## Actions and limits

At the coordinating agent's observation, Pureline model, public-request and Mac controls were inactive. The attempted PR checkpoint stopped at its exact production-identity assertion **before any write**. No manual production restart or deployment was performed, and the service retained its existing release path.

The incident hold covers Oracle writes, controls, model work and public-request work. No new test, build, inference, Mac operation or remote query was performed to prepare this report. This package is a local transcription of selected records from the coordinating agent's retained read-only observations, independently compared by the coordinating agent with the retrieved selected output before publication. It contains no claim of infrastructure recovery, runtime acceptance or release qualification.
