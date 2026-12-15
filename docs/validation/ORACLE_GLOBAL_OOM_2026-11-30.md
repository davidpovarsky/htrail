# Oracle global OOM and automatic recovery — 30 November 2026

## Verified incident

A new **host-wide out-of-memory event** killed one Pureline production worker at **12:56:21 UTC (14:56:21 Asia/Hebron)**. The service's existing OOMPolicy stopped the unit, and its existing restart policy started it again at **12:56:26 UTC**. This was not a manual restart, new classifier deployment or host reboot performed by this task.

The last pre-incident Wikipedia cleanup receipt at 12:35:11 UTC recorded production PID 2286638, start_ticks 743462794 and NRestarts 2. Root's readback at 13:00:41 UTC found active/running PID 229474, start_ticks 757045842 and NRestarts 3. A further archived read at 13:06:15 UTC confirmed that new identity. Earlier statements that production stayed unchanged apply only to their recorded intervals.

## What the kernel and service manager establish

The kernel explicitly reports `constraint=CONSTRAINT_NONE` and `global_oom`. The victim was production worker PID 2286897, UID 1002, with 311,568 KiB anonymous RSS and OOMScoreAdjust 500. The service manager then recorded an OOM kill, a stop timeout, SIGKILL of the parent and remaining worker, the failed result `oom-kill`, and automatic restart counter 3. The associated firewall unit followed its existing stop/start dependency sequence.

The old service's recorded memory peak was about 905 MiB, below its 2 GiB MemoryMax. This evidence identifies global host pressure; it is not evidence that the service exceeded its own cgroup limit. The service still has OOMPolicy=stop, Restart=on-failure, MemoryMax=2147483648 and OOMScoreAdjust=500. This investigation changed none of those settings.

The allocator invoking the OOM handler was a `tsc` process, PID 228905 / UID 1001, and the kernel names the Sentinel service cpuset. Another `tsc` process and browser processes were also present in the kernel task table. At the event, only 40 KiB of the approximately 4 GiB swap remained free, and the memory summary recorded substantial anonymous/shared memory pressure.

An allocating process is not necessarily the sole source of the memory pressure. The exact owner and complete allocation history of those already exited processes are not established by this evidence. The post-incident probe found PIDs 228905, 228733, 223816 and 224001 absent. No unowned process was killed, no unrelated cache was deleted and no global priority or resource setting was changed to shift the failure to another service.

All three Pureline lanes reported that their Oracle model/public jobs had already ended; the last public diagnostic was cleaned at 12:35:11 UTC. The native build ran on the separate Mac and completed at 12:55:18 UTC. These ownership records are retained separately from the kernel's causal evidence. They do not imply that the normal production model workers were absent.

## Recovery scope and acceptance impact

The new service cgroup reported zero memory.events at the 13:06 readback. Those counters belong to the recovered process/cgroup; they do not erase the archived OOM event. Active/running status establishes process recovery, not a successful physical-client browsing or filtering test.

The incident does not rewrite earlier source-bound quality, browser, cleanup or Mac build results. It adds a current infrastructure stability failure. Final-source endurance, reliable public browsing and release acceptance remain open. No new public/model workload will be admitted on the basis of a single recovered-memory reading while shared-host contention is unresolved.

The fixed diagnostic source controls subsequently ran in their own 50% CPU / 512 MiB / 32-task / 60-second unit with no real models or public traffic. Their pre/post identity remained the recovered PID 229474 / start_ticks 757045842 / NRestarts 3. That short bounded success does not establish a stable host under full filtering load.

The immediate containment remains within Pureline ownership: bounded, isolated diagnostic units; one model-job owner; explicit host pressure checks; preserved production limits; and no additional full workload or release promotion. A resource-isolation review must distinguish our admission rules from other shared-host workloads before a new endurance claim.

## Retained evidence

`tools/filter-quality/evidence/oracle-global-oom-20261130-1256/` contains selected exact kernel messages, Pureline service-manager events, the current identity/properties and the provenance manifest. The archive manifest SHA256 is **0bafcd03a0c89524a3b24c1b643fe0976cac6cd427c647c566069ae731b2cde7**.

The complete raw kernel and system-manager JSONL for 12:54–12:57 UTC are retained privately under `/srv/pureline-poc/quality-20261128/infrastructure-oom-20261130-1256/`, with their sizes and SHA256 hashes in provenance.json. Unrelated service/job details are not duplicated in the public evidence.

This event is separate from the two earlier global OOM incidents on 28 November. The current cumulative restart count is 3; neither prior failures nor this one are reclassified as a successful soak.
