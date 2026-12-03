# Final production liveness observation — 2 December 2026

This is a bounded read-only observation, collected through the existing authorized routes. No model or browsing qualification request was sent, and no service, archive or cleanup operation was performed.

- Oracle observation: 2026-12-02 18:32:31.553373 UTC (20:32:31 Israel time), unprivileged UID 1002 through Remote Desktop Commander.
- Google capacity observation: 2026-12-02 18:32:30.444405 UTC, existing SentinelX route with sudo disabled.
- Oracle Pureline service: active/running, retained PID 2463669, started 07:00:01 UTC, NRestarts 0. Service cgroup CPU, memory and IO PSI averages were zero; memory events were zero.
- Production swap differs from the capacity lab: memory.swap.max=max, current and peak 65,536 bytes; the lab enforced memory.swap.max=0.
- Host swap was nearly full, while host memory PSI averages remained zero. This point-in-time observation does not establish a new incident or qualify service performance.
- The capacity-02 failure and all original raw evidence are unchanged.

The receipt includes the exact systemd and cgroup readings, host PSI and memory totals, and the separate Google filesystem reading. The project source a56c74b68bc00aba72cad2eefd03e63391ca3609 was already published; this follow-up is evidence and scope documentation only.
