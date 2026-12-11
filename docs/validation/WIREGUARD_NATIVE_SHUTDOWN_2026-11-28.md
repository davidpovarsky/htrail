# WireGuard native shutdown repair — 2026-11-28

## Finding and scope

The synthetic IP-family audit exposed native-process crashes during deliberate
mitmproxy shutdown. Those failures are retained. The problem occurred with and
without the strict transport policy, and with ordinary SIGTERM as well as
SIGINT. It must not be concealed with exit-status exceptions or described as
successful shutdown.

The pinned installed runtime is mitmproxy 12.2.3 and mitmproxy_rs 0.12.15.
`Master.run()` awaits `Master.done()` before its asyncio loop returns.
`AddonManager.trigger_event()` awaits asynchronous addon callbacks. Conversely,
`Proxyserver` has no shutdown/done handler, and generic server `_stop()` closes
native listeners without awaiting `wait_closed()`, with a comment referring to
an asyncio-server CPython issue. These exact source seams are hashed by the new
addon; no installed or vendor file is edited.

The failure pattern is consistent with native transports surviving into
interpreter teardown. No native stack dump was retained, so this is a bounded
lifecycle diagnosis rather than proof of the exact invalid memory access.
The controlled repair removes the outstanding native shutdown operations and
eliminates the reproduced failures.

## Preserved controls

| Control | Result |
| --- | --- |
| Initial IP-family run, SIGINT |6/7 abnormal native exits |
| Corrected traffic run, SIGINT |5/7 abnormal native exits |
| Idle server, SIGTERM and SIGINT |2/2 exit 0 |
| TCP drained, 8 logical UDP clients retained |4/6 SIGBUS exits; 2/3 with each signal |
| All TCP and UDP clients naturally drained |2/2 SIGTERM exit 0; UDP expiry required about 17.9s after the last probe traffic |
| New explicit native shutdown addon, idle |2/2 exit 0 |
| New addon, client still issuing H2/DNS requests |6/6 exit 0; 3 SIGTERM and 3 SIGINT |

All processes were waited for and reaped before the namespace ended. The
initial diagnosis was not a namespace teardown race or merely use of SIGINT.
Requiring external users to stay idle for the fixed 20-second UDP inactivity
timeout would be an unsuitable production fix.

## Implemented repair

`deploy/pureline-wireguard-20261128/wireguard_lifecycle.py` is an explicitly
loaded, Pureline-owned addon. Its asynchronous `done` callback runs in the
reviewed live asyncio loop and performs these operations under one 4-second
deadline:

1. Retain the process's native server handles and close its listeners, stopping
   new accepts.
2. Close writers and cancel owned TCP/UDP connection-handler tasks, including
   callbacks accepted just before the listener closed.
3. Await real WireGuard/native UDP server and stream close acknowledgements.
4. Wait for connection cleanup and return through ordinary mitmproxy shutdown.

It does not change signal handlers, call a special process-exit function,
install `SuccessExitStatus`, change certificate validation, add forwarding
fallbacks, or wait for users to stop sending traffic. A deadline or incomplete
native join is recorded as `shutdown_failed`; it is not counted as a completed
join. The unit control deliberately hangs a native join and proves bounded
failure. The scope is the reviewed WireGuard/regular-server runtime.

Diagnostics contain process/epoch identity, aggregate close/cancel counts,
elapsed time, loop status and success/failure. They omit connection identities,
addresses, URLs, packet bodies, keys, headers and raw exception strings. Files
are written atomically with mode 0600; an older process cannot replace a newer
process's receipt.

## Final actual-WireGuard validation

Run 22:16:20–22:18:24 UTC used new private keys and CAs, real encrypted WireGuard,
and synthetic local endpoints in a new network namespace. The cgroup was
limited to 20% CPU and 384 MiB, with no swap and OOMScoreAdjust 700. No inference,
public browser, global route, production key or production service was involved.

Before each of six active stops, the live client had one TCP and ten UDP
logical connections. A newly issued HTTPS request passed ordinary CA and
hostname verification and DNS succeeded. The client kept issuing requests
across server shutdown; subsequent HTTP/DNS attempts failed as expected with
the listener closed. There was no host fallback dialer.

Each active stop canceled 11 handlers and received 12 native close
acknowledgements. All ended with zero connections and zero pending tasks,
without close/wait errors. The native close phase took 11–68ms under the capped
lab conditions. Both idle controls took 3ms. These are lifecycle observations,
not public-browsing performance claims.

All eight server processes and all six active clients exited0 normally. No
forced kills were needed. The final snapshot found no remaining owned native
process, runtime core file or matching apport file. The active preflight also
retained 84 expected HTTP/TLS/DNS/raw-transport observations, including verified
IPv4/IPv6 H1/H2, unknown-CA rejection and zero raw-TCP/UDP origin delivery.

Six focused controls passed: exact source seam, listener-before-handler order,
real asynchronous join accounting, bounded timeout failure, live-loop/privacy
behavior, and protection from an older writer. This complements the earlier 25
network-policy controls and 12 real-WireGuard TLS security controls.

## Integration contract

The parent integration owner must include `wireguard_lifecycle.py` in the staged
runtime manifest and load it explicitly using `-s`. Set
`PURELINE_TRANSPORT_LIFECYCLE_PATH` to the release/phase diagnostic directory.
For `lab_phase.py`, add the file to `stage_candidate`'s copied-file list and the
candidate addon list, and add the diagnostic environment variable. Source
hashes then participate in the existing runtime identity automatically.

Do not apply the addon to unreviewed mitmproxy versions: its loader checks the
exact package versions and five relevant source hashes. The runtime runner,
installed dependencies and normal service exit behavior remain intact.

Before production cutover, the parent still needs the integrated full-model
candidate's shutdown/soak check and exact deployment manifest. No production
shutdown was performed by this lane. Physical iPad, public IPv6 and model
quality acceptance are unaffected by this synthetic lifecycle result.

## Reproduction and evidence

`run_ip_family_audit.py --lifecycle` reproduces the unpatched signal/drain
comparison; `--drain-all` adds the bounded natural UDP-expiry comparison.
`--lifecycle --active-shutdown-trial` explicitly loads the new addon and keeps
clients sending during shutdown. Invoke only through `unshare --net` under the
documented cgroup bounds and with a new private runtime directory.

`check_wireguard_shutdown_receipt.py` independently checks exit statuses,
native acknowledgements, active before/after traffic, preflight outcomes and
the final process/core snapshot. It never treats a nonzero process exit as a
pass. Receipts are under
`tools/wireguard-lab/evidence/network-20261128/native-shutdown/`.
