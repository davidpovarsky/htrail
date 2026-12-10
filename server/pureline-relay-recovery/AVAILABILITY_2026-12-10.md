# Pureline relay availability candidate — 10 December 2026

This change addresses the restart-budget failure recorded in Asana task
1220467013046239 on 8 December. The watchdog exited after a stalled RPC;
repeated startup failures then exhausted systemd's two-start / ten-minute
budget. The service stayed failed until an authorized manual restart.

## What changes

`95-restart-backoff.conf` is a candidate drop-in for the existing relay unit.
It preserves `Restart=on-failure`, the first 20-second retry, and the original
two starts per 600 seconds. `RestartSteps=1` increases later retry delays
to 610 seconds, beyond the rate-limit window. This allows an existing
enabled service to retry after a persistent provider outage without
resetting the rate limit, adding another service, or changing the watchdog,
models, RPC region, container cap, traffic, or TLS policy.

This deliberately trades faster repeated retries for slower recovery after
the first failed restart. It is not a cold-start speed improvement and is
not a promise of recovery from every provider failure. Repeated retries can
consume existing provider resources, so current billing/caps must be checked
before activation.

The directives are documented by the installed systemd 255 generation:
https://www.freedesktop.org/software/systemd/man/255/systemd.service.html
They require systemd 254 or later. The deployment host version must be
checked; the GCP test host was systemd 255.4.

## Actual test and preserved failure

`check_systemd_restart_policy.py` ran once on the isolated GCP development
host at 15:06:32–15:06:41 UTC. Two transient services ran a local fixture
that exits 75 on its first two starts and stays alive on its third.
The services had no network, no Modal SDK, a 64 MiB memory cap and 10% CPU.

- Baseline: two starts, then the journal recorded
  `Start request repeated too quickly.` It remained failed with MainPID 0
  after the three-second test rate-limit window had elapsed.
- Candidate: a short first delay and a later delay exceeding the same
  rate-limit window recovered on attempt three. It was observed active/
  running, then stopped cleanly.
- The original test harness returned failure because it expected
  `Result=start-limit-hit`. This systemd version retained
  `Result=exit-code` even when the journal recorded the rate-limit refusal.
  The original receipt is preserved unchanged; the separate adjudication
  records the corrected interpretation using the original journal.
  No service experiment was rerun to replace that failure.
- Both owned transient services ended with MainPID 0. Only their own test
  failure metadata was reset during cleanup.
- The exact proposed 600/20/610-second drop-in passed
  `systemd-analyze verify` with zero diagnostics.

The shortened experiment checks the same delay ordering and rate-limit
behavior, not elapsed production recovery time. The fixture is not a real
Modal outage, remote cancellation test, model test, or physical iPad test.

Evidence:

- `restart-policy-initial-receipt-20261210.json`
- `restart-policy-baseline-journal-20261210.log`
- `restart-policy-adjudication-20261210.json`

## Activation status and rollback gate

NOT DEPLOYED. The live relay source and production units were left unchanged.
Oracle's existing relay was observed healthy before these local tests.
Live current billing/cap verification was unavailable through the permitted
reader in this run; no image/GPU test was invoked.

Before activation, verify the current authorized service-management route,
billing/caps/credit, systemd version, exact current unit and ownership.
Back up the effective unit/drop-ins and their SHA-256. Require the expected
existing Restart=on-failure, 20-second delay, 600-second interval and burst 2
instead of silently overriding a changed policy. Stage this single file
under a new owned rollback directory, verify it, then install it only as
the relay's additional drop-in and reload that one service definition
through the authorized mechanism.

For rollback, remove only this newly installed owned drop-in and reload
the prior effective definition. Do not reset the production start-limit
counter. Any actual relay restart must remain subject to the existing
provider/cost guard and must be followed by readiness and fixed-fixture
checks. Preserve the main proxy, client peers, host trust and model policy.

## Other new evidence from this lane

On 10 December, Oracle loopback HTTP and certificate-verified HTTPS
HTTP/1.1 and HTTP/2 controls passed with the original production manifest.
The existing Mac WireGuard lab passed fresh handshake/readiness, HTTP,
HTTPS1.1, HTTPS2 and scoped utun controls; synchronized server counters
recorded four successful DNS replies. A system-trust-only negative control
correctly rejected the lab MITM certificate. No global trust was changed.

Those are current laboratory transport results. They do not prove image
filtering, physical iPad Safari behavior, logged-in ChatGPT use, IPv6
filtering or QUIC fallback. The 38/40 quality results and earlier performance
failures remain unchanged. The original relay activation and December 8
single-failure recovery receipts remain historical evidence in this folder.
