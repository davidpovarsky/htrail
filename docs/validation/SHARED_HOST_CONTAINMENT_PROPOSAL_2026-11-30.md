> Archival update: this proposal was completed while Oracle writes were blocked by ENOSPC. Root subsequently recovered small-write headroom and authorized this archive. The original draft is preserved byte-for-byte in the accompanying evidence directory (SHA256 6cba5faffd91982a357160e6be79ad737fef7486d331c3c255bf676a78f42d6a). The historical13:09 snapshot and calculations below are not replaced by the separately retained archive-time observation. No resource setting, service or execution hold changed.

# Pureline shared-host containment proposal — 30 November 2026

Status: source/evidence analysis only. No service, quota, OOM priority, firewall, swap, production configuration or unrelated project was changed. The incident archive remains owned by the root integrator.

## Decision

Keep new Oracle model, public-browser and soak execution on hold. The selected evidence proves a host-wide OOM and a Pureline production victim. Pureline's current per-service ceiling does not reserve RAM, and its lab polling guard does not protect an idle production service against unrelated allocation growth.

Within Pureline ownership, the feasible next changes are a single machine-enforced heavy-job lease, an aggregate cap on all Pureline validation children, and a pre-start budget that accounts for the planned job plus production growth and the existing emergency margin. These measures bound Pureline's contribution. They cannot establish production survival while other owners may allocate unbounded memory. A coordinated host-capacity window or an independently isolated execution environment is therefore an additional precondition.

A new ENOSPC failure also blocks archival and launch: creating the proposal directory in the network worktree on /mnt/development failed before any file was written. No cleanup was attempted by this lane.

## What the retained incident proves

The source is the root-owned directory tools/filter-quality/evidence/oracle-global-oom-20261130-1256/ in the canonical repository.

The kernel record identifies global_oom with CONSTRAINT_NONE at 12:56:21.220 UTC. The killed process was Python PID 2286897 in /system.slice/pureline-poc.service, UID 1002, with about 314,120 KiB combined anonymous/file RSS and oom_score_adj 500. The unit later reported a 905.0 MiB peak against its configured 2 GiB maximum.

The allocator-trigger record names tsc, UID 1001, under the Sentinel cgroup. It does not establish that this process supplied all memory pressure or identify its project/job owner. The relevant process identities no longer existed when root inspected them. The selected host record also shows only 40 KiB free out of approximately 4 GiB swap. These facts support global exhaustion; they are not sufficient for a single-owner attribution.

Systemd recorded the child OOM, attempted to stop the unit, then killed the remaining service processes and recorded an oom-kill result. Its automatic restart produced PID 229474 with NRestarts 3 at approximately 12:56:26 UTC. Firewall-unit stop/start events are retained in the same incident record. No operator-directed restart was claimed by any Pureline lane. The prior successful cleanup at 12:35 remains valid for its own interval; it does not erase this later incident.

The restarted cgroup's zero memory.events values are a new incarnation, not proof that no historical OOM occurred. The original kernel/systemd evidence and old production identity must remain part of the release/stability record.

## Actual current design

The read-only service snapshot at 13:09:49 UTC reported:

| Property | Active production | Existing validation runner |
| --- | --- | --- |
| Placement | system.slice/pureline-poc.service | Separate transient services under system.slice |
| CPU quota | 150% | 150% per service |
| CPU weight | Unset | Selected 100 or 1000 |
| MemoryHigh | infinity | 1536 MiB |
| MemoryMax | 2 GiB | 2 GiB per service |
| MemoryLow / MemoryMin | 0 / 0 | No protection proposed here |
| MemorySwapMax | infinity | Not explicitly set by the runner |
| TasksMax | 128 | 128 per service |
| OOMPolicy | stop | stop |
| OOMScoreAdjust | 500 | 700; unchanged by this proposal |

Active production MemoryCurrent was 732,889,088 bytes and MemoryPeak was 993,923,072 bytes. PID 229474, start_ticks 757045842 and NRestarts 3 remained active/running. The host had 3,175,628,800 bytes available (2.958 GiB) and 256 KiB free swap.

The release preparer describes a future MemoryHigh of 1536 MiB and OOMScoreAdjust of 0, but those staged values are not the active service settings. This proposal does not activate them or use an OOM score change as incident remediation. Setting a high watermark above the observed 905 MiB incident peak would not, by itself, explain or prevent this particular global OOM.

The existing HostGuard uses a 1536 MiB available-memory floor, full memory PSI avg10 of at least 10% sustained for 10 seconds, and a maximum sample gap of 5 seconds. It is sticky after failure and stops only an exactly attested validation unit. It is an abort mechanism after observation, not a reservation. The existing manual one-model-slot coordination is valuable but does not impose an aggregate kernel limit across every possible Pureline job.

## Proposed containment within Pureline ownership

### 1. Keep one accountable heavy-job owner

Every new Pureline Oracle model run, validation service, synthetic compiler/worker control, or large conversion should enter one common lease before spawning heavy children. The lease records the reviewed source/runtime, exact transient unit, supervisor identity, bounded command and planned limits. It remains owned through terminal child/cgroup cleanup. Do not permit a different Pureline launcher to bypass it through a raw Sentinel child.

Existing remote Mac build routing continues to keep Apple compilation off Oracle. Small read-only administration and source edits remain separate from heavy execution. No service belonging to another project is stopped, moved, capped or cleaned.

### 2. Bound the total validation subtree

Propose a Pureline-validation-only slice with aggregate MemoryHigh=1536M, MemoryMax=2G, MemorySwapMax=0, CPUQuota=150% and TasksMax=128. Individual jobs retain their reviewed equal-or-smaller caps and deadline. This prevents several individually bounded jobs from collectively claiming several copies of the validation envelope. Production remains outside this validation slice.

This is a proposed execution-envelope change, requiring source review and synthetic controls before use. The present ownership guard hardcodes /system.slice/<unit> in capture, validation and stop. A slice change must update these exact expected paths and negative ownership checks together. It must never broaden cleanup to arbitrary cgroups or process names.

The swap cap prevents future validation jobs from treating the already exhausted shared swap as extra budget. It can make a validation job fail locally sooner; that failure must be retained. It does not reserve host RAM or make production immune to a global OOM.

No MemoryMin, MemoryLow, OOMScoreAdjust, swapoff, host-wide reclaim, firewall or production restart change is proposed.

### 3. Reserve a concrete pre-start budget

For a reviewed new 2 GiB validation envelope, propose:

Required available RAM =
existing 1.5 GiB emergency floor
+ full new-job MemoryMax
+ sum of remaining growth to the caps of already-running Pureline-owned services
+ 64 MiB bounded supervisor allowance.

Using the 13:09:49 snapshot:

- Remaining production growth: 2,147,483,648 - 732,889,088 = 1,414,594,560 bytes.
- Proposed requirement: 1,610,612,736 + 2,147,483,648 + 1,414,594,560 + 67,108,864 = 5,239,799,808 bytes (4.880 GiB).
- Observed available: 3,175,628,800 bytes (2.958 GiB).
- Shortfall: 2,064,171,008 bytes (1.922 GiB).

The present observation fails this conservative admission test. It would be misleading to substitute the best observed 905 MiB peak for the still-reviewed 2 GiB production cap merely to make the calculation pass. The proposed 64 MiB supervisor allowance must itself be verified against the chosen launcher. No swap is counted as free budget.

Before a future start, require the budget condition, unchanged production incarnation and no new OOM event over a proposed 60-second observation window, then continue the existing guard and production-identity checks during execution. This proposal strengthens admission rather than changing the frozen classifier, image budgets or quality criteria.

This arithmetic is necessary containment, not a guarantee under arbitrary external allocation growth. The host owner must separately establish a bounded or non-concurrent heavy-work window for other owners. If that is unavailable, Oracle cannot support a truthful stable-production/soak qualification claim under the current shared-host arrangement.

### 4. Keep restart-aware failure evidence outside transient cgroups

At preflight, periodically during the approved job, and at terminal cleanup, retain only bounded host and owned-service data: MemAvailable, swap usage, memory PSI, host oom_kill counter, production PID/start_ticks/NRestarts, cgroup identity and memory.events, and owned validation counters. Any production incarnation change, host OOM increment, owned OOM/guard failure or monitor gap invalidates that run's infrastructure/soak gate. Preserve the previous incarnation before a new cgroup's counters reset.

The observer may abort only the exact owned validation unit. It must not restart production or terminate an unrelated allocator. No raw process command lines or other projects' sensitive data are needed.

### 5. Treat storage as an independent gate

ENOSPC is an observed blocker. Root owns cleanup decisions. A future plan should declare its maximum staging and retained-artifact/log footprint and require that amount plus a proposed 256 MiB operator reserve on each affected volume. The short Wikipedia diagnostic can be planned with an explicit 64 MiB retained-output budget, subject to a real owned-path byte cap/abort; longer runs need their own declared budget.

These are proposed operational limits, not permission to delete evidence. None is a guarantee against unrelated disk writers. Do not launch while available storage or the identity of the writer remains unresolved. Do not erase the incident or failed validation receipts to create space.

## Why priority changes are not the remedy

MemoryHigh throttles/reclaims a cgroup; MemoryMax limits that cgroup and may cause a local OOM. Neither allocates exclusive host memory. CPU weights only distribute runnable CPU share. MemoryLow is best-effort reclaim protection, and overcommitted MemoryMin can aggravate host OOM pressure. OOMPolicy=stop explains the unit-wide reaction to its victim; changing it to continue would require a separate product-recovery qualification. No such change is proposed.

Primary references, checked against the installed systemd 255 and unified hierarchy:

- https://www.freedesktop.org/software/systemd/man/255/systemd.resource-control.html
- https://docs.kernel.org/admin-guide/cgroup-v2.html
- https://www.freedesktop.org/software/systemd/man/255/systemd.service.html

## Source identities

| Evidence/source | SHA256 |
| --- | --- |
| Incident current-service.json | d6cfae731a11b5f9a3c83d4e479c5d5145834043aa279c96876e70bbfd292486 |
| Incident kernel-selected.json | 6dcaf9d3476535f4b8b7e81b1e2322c665719baa0f5e99f0929d7e88c433c032 |
| Incident systemd-selected.json | c9b189315ebc3f6a7f12546f3b56cbab5c05f02b3ce714d2775c9f40e6546350 |
| Incident provenance.json | 04ae855afb8992b72c12b32cab29988a3b88e04bed8604313ddd9e3e99867052 |
| tools/wireguard-lab/lab_host_guard.py | 7632f74d5372105b24cd3b55129026bf64733967ccb28016be0438d245d5c530 |
| tools/wireguard-lab/lab_phase.py | 46c7e841ac3124591eb6159e59bf29d36731e98fb7ed7100b2c1740330b210b2 |
| deploy/pureline-wireguard-20261129/prepare_verified_release.py | cf40f121de4303d84e1555c2eb57fc583e44fa099d68c092fe499a29de8200d0 |
| Shared-host plan dated29November | 1467f701cb227df0625f4d07557fddb001a493a55cf00663746b31ce5956b8dd |

The complete failure-origin diagnostic implementation is already committed separately as e1df40380deaffbb0b09deae397b8996679eeee5, runtime670fb88422b83a94edf97f3b84232291946f6fef8f53d0400f84880bdb963fff. Its tiny approved no-model unit completed at13:04:20 UTC with98.4MiB peak, no swap, all owned PIDs/cgroup absent, and unchanged production identity during that interval. It is not the host OOM incident or a live public defect fix.

