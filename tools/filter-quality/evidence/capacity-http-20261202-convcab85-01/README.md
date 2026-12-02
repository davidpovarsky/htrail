# Capacity attempt 01: retained startup-observer failure

The frozen636af9fe/a6b5a01f stage ran once at2026-12-02 17:51:23–17:51:47 UTC. It **FAILED** the test-only20s startup observation before any HTTP request. Pangea38 and the positive GIF were not exercised; this is not an18s image latency failure.

Both actual worker slots completed their three ORT constructors/initializations and three startup warmups, plus one OpenCV YuNet constructor. Totals:6 ORT session attempts,6 ORT C.run attempts (all warmups),2 YuNet constructor API attempts,0 YuNet detects,0 image frames and0 HTTP requests. No worker restart or model replay occurred. The first parent ready record was17:51:45.998618 UTC,20.314121s after driver setup; both actual protocol/generation handshakes were valid and both slots were available. Worker startup audit snapshots were45.909870 and45.996958. These are aggregate readiness bounds, not invented individual ACK receive timestamps.

Source/AST inspection proves that shipped BoundedProcessPool.warm_up has default timeout60.0 and uses it in asyncio.timeout. The shipped addon calls warm_up without overriding that default. The harness's20s observation cut off a producer that subsequently became ready inside its existing contract. A proposed observer correction must remain separately reviewed and preserve this failed run; the per-image18s deadlines and unit90s limit have not been changed here.

The actual cgroup retained cpu.max150000/100000, CPUs0–1 on separate physical cores, memory.max2147483648, memory.swap.max0 and pids.max128. Direct in-run peak was864,018,432B, swap peak0, pids peak16 and all memory event deltas0. The lower textual systemd-run Memory peak1.2M is preserved but is not used in place of the direct in-run cgroup measurement. After unit garbage collection, systemctl's default Result=success for a not-found unit is an ownership observation, not a passing test.

Proxy shutdown returned0. External terminal receipt at17:51:47.515422 UTC proves MainPID0, unit/cgroup absent and no matching survivors. The driver's HTTP cases and origin request lists are empty. Stage3 is stopped; there is no public-WG, production or physical-device acceptance.

The full scoped logs, actual native attempts and the original failure are retained. Worker stderr was intentionally DEVNULL under the shipped process-pool contract; it is not invented or described as inspected. Ephemeral proxy CA/private configuration is excluded. receipt-manifest.json binds the evidence.
