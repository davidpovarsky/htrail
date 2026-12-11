# Oracle guest memory-pressure incident — 28 November 2026

## Established facts and scope

During the current remote acceptance work, Oracle guest connectivity and the isolated WireGuard data path became unresponsive. The guest later recovered without a reboot. Kernel evidence confirms **four global out-of-memory kills at 21:15:07 UTC**, including the active production v6 service and one separate WPEWebProcess. Production restarted automatically once.

This is a new incident. The user's earlier Build 602 physical-test window had no recorded service crash or OOM; that observation must not be extended to this later acceptance window.

The observations below establish whole-host memory pressure and actual OOM victims. They do **not** establish which workload originally caused the pressure. An OOM victim, an allocation caller, or a large virtual address reservation alone is insufficient for that attribution. The WPE process owner remains unverified; this lane ran native WebKit on the Mac and did not launch Linux WPE.

## Timeline (UTC)

| Time | Observed evidence |
|---|---|
| 20:52:13–20:55:05 | Chromium public-page run completed before the observed guest-agent metrics gap. |
| 20:56:05 | Native Mac WebKit validated a fresh nonce and exact frozen runtime readiness. |
| 20:57:07 | Last WireGuard handshake observed in the Mac client before the outage. |
| 20:58 | Last returned guest-agent CPU/memory/load metric points before the outage; they must not be treated as instantaneous outage maxima. |
| About 20:59–21:00 | Oracle management calls delayed; Sentinel disconnected. Native WebKit later targets timed out. |
| 21:03:56 | Fixed lab health through the Mac proxy timed out after 8.011 seconds. |
| 21:09–21:12 | Existing OCI credentials permitted read-only cloud metadata and metrics. VM RUNNING, primary VNIC AVAILABLE; infrastructure instance_status=0 through21:11 and maintenance_status=0 through21:12. These cloud signals do not prove guest responsiveness. |
| 21:10:49 | Existing pinned SSH alias, only its HostName overridden to the OCI-verified public endpoint, timed out during banner exchange after8 seconds. |
| 21:15:01 | Sentinel reconnected on its own. |
| 21:15:07 | Four global OOM kills in the existing kernel journal. |
| 21:17:09 | The one authorized30-second SSH retry authenticated in360ms using the unchanged existing key and host pin. |
| 21:17:55–21:18:36 | Read-only post-recovery guest/cgroup snapshot. No reboot: uptime86days. |
| 21:20:32 | Owned frozen lab returned nonce-verified HTTP200, ready=true, exact9168…manifest. Evidence captured, then only the idle lab service was stopped on parent instruction. Production PID unchanged before/after. |

The cloud APIs were authenticated with the user's existing Windows OCI DEFAULT configuration. Credentials, signatures, raw OCIDs, private keys, cookies and console content were not exported. List-only queries found zero existing console connections and zero console histories. No console capture/connection, VM reset, firewall change, new credentials or paid resource was created.

## Actual kernel OOM evidence

All selections reported global_oom and CONSTRAINT_NONE. This differs from a lab hitting its own configured2GiB cgroup ceiling.

| Killed PID | Process | Attribution | Anonymous RSS at kill |
|---|---|---|---:|
| 1405776 | python | /system.slice/pureline-poc.service | 376,648KiB |
| 1433045 | python | /system.slice/pureline-poc.service | 363,696KiB |
| 1405719 | mitmdump | /system.slice/pureline-poc.service | 82,656KiB |
| 1978256 | WPEWebProcess | Separate cgroup, ownership not established | 3,306,976KiB |

The WPE process also had a much larger virtual address reservation; virtual size is not resident consumption and is not used as the causal measure.

The post-recovery snapshot showed4GiB swap effectively full, MemAvailable3,512,068KiB, load1/5/15=15.36/194.75/207.69, memory-full PSI avg300=43.45%, and I/O-some PSI avg300=55.48%. The300-second PSI windows include the outage. By21:18:36 memory PSI avg10 was0; historical pressure was still decaying. These snapshots are not a continuous performance measurement.

OCI guest-agent metrics for the queried20:35–21:12 interval ended at20:58: CPU last64.46%/maximum94.40%; memory last80.18%/maximum84.43%; load last5.2575/maximum8.1667; allocation stalls last3.25/maximum193.67. Resolution was one-minute mean. No instance-accessibility-status stream was returned.

## Services and safe handback

Production automatically restarted as PID1979963 with two live child workers, NRestarts=1, approximately956–973MiB current cgroup memory. Its existing v6 release was not redeployed or manually restarted by this lane. A live PID is not a complete end-to-end production filtering test.

The isolated tcp-v2-recovery-browser service retained PID1943416 throughout, NRestarts=0, two workers, current memory749,838,336bytes, peak1,105,784,832bytes, and zero cgroup OOM counters. Its source, manifest, start receipt, aggregate transport data and worker summaries were captured before stop. The phase directory, cache and original diagnostic files remain on disk. The final fixed health probe returned ready=true with exact manifest9168f129e951fba2c6068478b347b3f089f61f574e8eb962bff2f40d90dc7120. The authorized service stop succeeded; state became inactive/dead, PID0. Production's PID and restart counter were unchanged.

Disk space at21:18:36 was3,532,140,544bytes available on root and5,576,781,824bytes on /mnt/development. No cleanup of unknown work was attempted. The parent plans bounded, lower-priority acceptance cgroups so test jobs are preferable OOM victims; this report does not claim that change has been deployed.

No reboot was needed. If connectivity fails again, existing pinned SSH and read-only cloud health can separate guest unresponsiveness from an infrastructure state change. A cloud reset or new console capture would be a separate recovery decision because this guest hosts other work.

## Evidence and interpretation cautions

All receipts are under tools/wireguard-lab/evidence/network-20261128:

- outage-oci-instance-metadata.json
- outage-oci-metrics.json
- outage-oci-existing-consoles.json
- outage-public-ssh-recovered.json
- outage-post-recovery-guest.json
- outage-kernel-oom-attribution.json
- outage-mac-wg-health.json and outage-mac-tailnet.json
- tcp-v2-recovery-before-orderly-stop.json and tcp-v2-recovery-orderly-stop.json
- tcp-v2-recovery-final-snapshot/ (manifest, start receipt, privacy transport and worker summaries)

The preserved outage-mac-ssh-routes-original-harness.json has a known classification defect: its public-route tcp_connected=false also covers a successful socket connect followed by a banner receive timeout. Do not use that Boolean as evidence that TCP connect failed. The separate Windows SSH result specifically identified banner exchange timeout, and the later retry verified authentication.

The original WebKit result retains a previous Google CAPTCHA document after three later navigation timeouts. Its late DOM/captcha fields do not identify the content of those later targets. The companion browsing report and derived interpretation exclude those stale metrics without editing the raw receipt.

Primary reference for cloud metric semantics: [OCI compute infrastructure health metrics](https://docs.oracle.com/en-us/iaas/Content/Compute/References/infrastructurehealthmetrics.htm), [compute instance monitoring metrics](https://docs.oracle.com/en-us/iaas/Content/Compute/References/computemetrics.htm).
