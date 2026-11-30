# Source-only shared validation admission guard

## Current status

**Current review snapshot: v2, still unexecuted.** Independent admission and
lifecycle reviews found real blockers in v1 before controls were allowed. The
original v1 plan/source commit remain retained unchanged. The additive v2 plan
is `control-plan-v2.json`, SHA256
`645a3b5df558bb0f841a1df44b2b64013d24ce5c701ac072612248609230635e`.
It retains the same36 named groups and explicitly lists the extended subcases.
`source-review-v1-findings.json` records the original findings. V2 itself still
requires independent fixed-source review and the bounded synthetic execution.

V2 revalidates the held lease directory against the fixed pathname, bounds a
plan read to32769 bytes before parsing, and inventories exact slice children
and direct tasks before giving any credit for current aggregate memory. It
checks the captured lab service identity continuously, with a separate stopped
state for legitimate cleanup.

The Mac protocol now prepares a stable phase lock and durable stop marker. Each
transport/browser launcher records its exact identity before a possible child
spawn, and checks the marker under the lock. Cleanup marks the phase stopped
first, quiesces the recorded launchers, acquires the lock, then reads and stops
the stable child set. A delayed launcher cannot create a new child after a
reported successful cleanup. Missing/partial startup remains failed evidence;
the marker survives failed lock acquisition or acknowledgement. No automatic
recovery removes it.

The existing `webkit-lab/run_webkit_lab.py` participates only in the explicitly
admitted full-filter browser mode. Historical and independent offline/SVG paths
retain their existing behavior. The admitted path records exact browser PID,
start stamp, full command and owned process group, and checks that identity
before each TERM/KILL. A failed process observation is never absence. A zombie
may lose command text; it is waited for without signalling or claiming it has
disappeared. Local/native/Oracle/lease cleanup stages isolate failures so another
owned layer still receives its cleanup attempt. No Swift/native product or
filter/model code changed.

This is a reviewable harness change. No slice, lease directory, service setting,
production setting, model, browser workload or public request has been installed
or executed by this work. The first frozen 36-case synthetic plan is
`tools/wireguard-lab/evidence/20261130-validation-admission/control-plan-v1.json`.
Its SHA256 is `b863498ec90ab9cc39dfbbd97627151c0d7c8432e3350b9bbd3d815a5b4e1059`.
The only preparation check so far parsed Python syntax without importing or
running the controls. Actual outcomes must be appended as a separate receipt.

The change follows the separately archived global-OOM incident and proposal:
`SHARED_HOST_CONTAINMENT_PROPOSAL_2026-11-30.md`, original source commit
`57e71dd5fd41231b76829f55d2c456224de549e7`, published as `20baf95` by the
integrator. Kernel allocation by the observed `tsc` process did not establish
that process as the sole cause or owner of all host pressure. The production
restart was already retained independently. This change makes no causal claim
about the OOM and does not retrospectively qualify earlier browser runs.

## Participating launch protocol

`run_filtered_webkit.execute` now requires the exact byte hash of an externally
reviewed JSON plan. The plan binds the clean canonical commit, candidate runtime,
configuration hash, exact harness file hashes, existing labels/order, fresh
output identity, production PID/start/restart incarnation, boot/global-oom epoch,
fixed validation caps, stable preflight, maximum elapsed time and declared disk
budgets. It does not modify filtering policy, model files, response bytes,
quality thresholds, browser predicate or existing per-navigation budgets.

The supervisor opens a pre-provisioned, root-owned stable inode at
`/run/pureline-validation-admission/lease.lock`. The directory must be exactly
0700, the lock exactly0600, both owned by root:root. The helper rejects writable
or symlink ancestors, final symlinks, unexpected owners/modes/types, hard links,
inode replacement and unknown record fields. It does not create, unlink or
replace the lock. Provisioning remains a separate owner action.

A nonblocking exclusive flock remains in the longest-lived supervisor. Only the
phase starter inherits that descriptor through `pass_fds`; commands for SSH,
WebKit and systemd close other descriptors. The starter verifies the live direct
parent PID/start/boot identity, the inode and the kernel lock description in
`/proc/self/fdinfo`, plus the reviewed source/runtime/current phase. It never
calls `LOCK_UN`: inherited descriptors refer to the same open file description,
so unlocking one would also unlock the supervisor's lease. A dummy-child control
will check that closing the parent descriptor does not free the lock while a
child retains it.

The separate0600 journal is atomically replaced and fsynced. A launch intent is
persisted before `systemd-run`. A completed startup requires an explicit,
source-bound `OwnedUnit.capture` acknowledgement. An interrupted or unknown
startup never becomes clean merely because one snapshot shows no unit. A
previous held journal, pending journal, surviving unit/cgroup/PID or unknown
native outcome blocks reacquisition and requires separate manual owner review.
There is no automatic stale-intent reconciliation or broad cleanup.

The admitted phase path no longer calls historical `stop_owned()`. Unadapted
`lab_phase.py` callers fail before source staging or service startup. The
historical helper remains for retained code/evidence; it is not an admitted
fallback. Explicit historical `/system.slice/<unit>` observations remain
separate from `validation-v1` observations.

## Fixed topology and caps

The repository contains two **source-only** templates. Nothing installs or
starts them. A future owner-reviewed provisioning action must establish both
exact root-owned0644 files, no drop-ins, active units, expected systemd properties
and the following topology before admission can succeed:

| Unit | Required cgroup |
| --- | --- |
| `pureline.slice` | `/pureline.slice` |
| `pureline-validation.slice` | `/pureline.slice/pureline-validation.slice` |
| Fresh phase service | `/pureline.slice/pureline-validation.slice/pureline-acceptance-<generation>.service` |

Both aggregate slice templates declare CPUQuota150%, MemoryHigh1536MiB,
MemoryMax2GiB, MemorySwapMax0 and TasksMax128. The phase uses the same memory,
swap, task and CPU limits and the existing CPUWeight1000. Existing phase
OOMScoreAdjust700 is preserved; production priority and service policy are not
changed. The implementation requires exact installed source bytes and current
properties. It will not silently start a missing unbounded slice. The hyphenated
slice name is checked under its actual `pureline.slice` parent, rather than
assuming it belongs under `system.slice`.

This is an admission protocol for participating launchers plus a proposed
aggregate kernel cap for processes actually placed in those slices. Historical
copies, other launchers, privileged alternate commands, the parent process and
unrelated host workloads are not globally kernel-enforced by this helper. Root
host coordination remains necessary. The templates have not been installed or
validated against a running slice in this work; synthetic property readers do
not prove a live installation.

## Memory, disk and incarnation checks

The guard reuses the existing host-pressure conditions:1.5GiB available-memory
floor, sustained full-memory PSI and a maximum5-second sampling gap. It requires
60 seconds of valid preflight before staging or launching a phase. Subsequent
observations occur at the existing approximately0.5-second supervisor polling
interval and are also attempted during cleanup.

Required available memory equals the1.5GiB floor plus unused capacity under the
planned2GiB validation cap, unused capacity under the unchanged2GiB production
cap, and64MiB supervisor allowance. At preflight the validation group must have
no unexpected workload. Swap is not counted as available memory. The retained
13:25 observation in the containment proposal had approximately3.34GB available
against approximately5.26GB required, so this proposal did **not** establish
admissibility for another real workload on the existing host.

The reviewed plan binds production PID, process start ticks and restart count.
A changed boot, changed global `oom_kill` counter, changed incarnation, malformed
counter, insufficient reserve, failed sample cadence, exceeded elapsed bound or
exceeded disk declaration fails the guard. A later healthy reading cannot erase
that failure. The journal and output receipt retain it even if exact-owned
cleanup succeeds. An immutable terminal journal record preserves that failed
guard evidence across later leases; terminal records are never automatically
removed.

Disk checks require the256MiB development/root reserve plus planned remaining
writes. Owned output/phase regular-file bytes are inventoried without following
symlinks; exceeding the declared retained/staging allowance fails. This is a
polling/admission guard, not a filesystem quota or a reservation against another
writer. It makes no guarantee that unrelated writers cannot consume free space
between samples. Provisioning and host-wide budget coordination remain owner
decisions. No cleanup of unowned data is performed.

## Oracle and Mac terminal ownership

The lease covers Oracle startup, browser work and terminal Mac transport
cleanup. The previous browser driver returned while its final Mac proxy/relay
were left to an outer wrapper; that lifetime gap is closed in the admitted path.
Fresh Mac helpers use the existing binaries, ports and secret-config pathname.
The helper never reads that secret. It refuses any live previous transport
helper and does not invoke the old restart script's previous-owner stop path.

Each new helper gets a fresh process group and a phase/lease token receipt with
PID, exact command and start identity. Cleanup rechecks those identities before
signalling the exact owned PID, waits within a bound and requires PID
disappearance. Partial or missing startup acknowledgement remains an unknown
outcome. A missing browser startup receipt also fails cleanup instead of
asserting that the child must be absent. Original failed evidence remains
unchanged.

Oracle cleanup still requires the original native server-join lifecycle gates.
The helper additionally requires `LoadState=not-found`, inactive/dead with
MainPID0, exact cgroup disappearance, and absence of every observed owned PID
including the acknowledged main PID. Only then, with Mac/WebKit absence proved,
can the phase intent clear. Final cleanup failures leave dirty intent for owner
review. Successful cleanup does not turn a failed guard or page into a pass.

## Frozen synthetic verification scope

The36 named controls cover lock exclusivity, inherited lifetime, safe path/owner
checks, journal/plan tampering, source/runtime/parent mismatch, dirty-intent
refusal, unknown startup, full terminal absence, sticky failures, budget
boundaries, preflight/cadence, production/boot/OOM changes, exact slice topology,
cleanup ownership and refusal of an unadapted launcher. Tiny dummy children and
temporary flock files are permitted. Slice files and property readers are
fixtures under a unique owned temporary directory. No control calls actual
systemd management, models, public endpoints or the Mac.

The outer control unit is separately limited to CPU50%,512MiB,32tasks and60s.
The source and new evidence stay under1MiB with a256MiB development admission
floor. Production pre/post identity must remain PID229474/start757045842/N3.
The fixed source hashes, plan hash, actual per-case outcomes, failed attempts,
child terminal states and unit/cgroup/PID cleanup must be retained separately.

## Reporting correction

`heartbeat-reporting-correction.json` records the brief mistaken use of the
Pureline project ID as a project name, the supported `stopped` correction for
that erroneous report, and the resumed existing run under canonical Pureline.
No dashboard database/configuration was edited and no audit evidence erased.

## Primary protocol references

- [Linux flock(2)](https://man7.org/linux/man-pages/man2/flock.2.html): advisory
  lock semantics, inherited open-file descriptions and close/unlock lifetime.
- [Python subprocess](https://docs.python.org/3.12/library/subprocess.html):
  explicit descriptor inheritance and closing other descriptors.
- [systemd255 resource control](https://www.freedesktop.org/software/systemd/man/255/systemd.resource-control.html):
  cgroup resource properties and limits.
- [Linux cgroup v2](https://docs.kernel.org/admin-guide/cgroup-v2.html):
  hierarchical memory accounting and OOM events.
