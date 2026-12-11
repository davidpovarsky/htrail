# Actual upstream MIME stream result — 30 November 2026

## Result

All seven frozen real-upstream cases passed at source
`db734258bf33debb422ede4d856675af5b4b4a28`, from11:50:51 to11:51:13UTC.
The routed test runtime identity was
`9513d0cfdadcc08d84161833376980537fa7a0f9d16406e4cdbb1f57c77ecb72`.

The five image variants returned the exact independently qualified1009-byte
JPEG with SHA256
`c3780d9a4324d90a15f89d20ac76a75ea16790044e60ece184d585668190f2cd`.
Every image response had image/jpeg, the filter's blur/policy result and no
stale content encoding. Neither original bytes nor a placeholder could pass.
Both non-image controls preserved their exact encoded body and encoding.

| Actual upstream response | Result | Bytes received | Observed elapsed seconds |
| --- | --- | ---: | ---: |
| No Content-Type, identity JPEG |Qualified blur, cache miss|1009|1.308|
| text/plain, identity JPEG |Qualified blur, cache hit|1009|0.204|
| application/octet-stream, gzip JPEG |Qualified blur, cache hit|1009|0.221|
| text/plain, two gzip layers |Qualified blur, cache hit|1009|0.203|
| text/html, deflate JPEG |Qualified blur, cache hit|1009|0.200|
| No Content-Type, gzip CSS |Exact encoded bytes and gzip retained|84|0.198|
| application/javascript, identity script |Exact bytes, encoding absent|42|0.204|

This is a fixed positive-image correctness result, not an independent quality
sample or sustained-load speed qualification.

## Proof that the upstream path ran

The Mac used the unchanged port80-only proxy policy. Seven fixed virtual-host
GET paths crossed the actual encrypted WireGuard peer over its pinned SSH/TCP
carrier. The explicitly enabled, manifest-bound phase-only addon changed only
those destinations to the owned Oracle loopback HTTP origin.

The origin recorded exactly one completed socket request for every label,
including all original encoded bytes and the intended application write sizes.
The route addon recorded one mapping for each label and zero synthetic
responses. It never creates a response or supplies a filter decision. The
normal native HTTP adapter consumed those actual upstream response headers and
body writes before the existing image pipeline ran.

The first body writes were1,1,2,7,31 and128 bytes where the payload was long
enough. These are application write boundaries, not proof of individual TCP
packet sizes. Existing pinned state-machine controls separately cover
byte-by-byte prefix events.

The corrected test addon is the only addition to the routed manifest. Every
ordinary filter runtime file remained identical to ordinary runtime
`4383324bf27a3827af3f07cb95ccd7ecf40a082d2c0ef3bc30c5662cb81078e4`.
Production staging does not install this addon; its load-time phase-path,
environment and manifest checks reject a production/non-phase load.

## Inference and resource evidence

Worker summaries recorded exactly one image inspection and one blur. Each
model-stage counter—MobileCLIP2, person detection, full-image NudeNet and crop
NudeNet—recorded one entry. The other four equivalent decoded images used
verified response-cache hits. This is not a claim of one total low-level model
forward.

The unit retained CPUQuota150%, relative weight1000, MemoryHigh1536MiB and
MemoryMax2GiB. Its actual MemoryPeak was1,033,019,392bytes; the highest sampled
MemoryCurrent was1,032,998,912bytes. The minimum sampled host MemAvailable was
2,318,708,736bytes. All recorded memory-event counters were zero, and no host
guard fired.

## Cleanup and retained failure

The unit ended inactive/not-found with MainPID0. Its cgroup was absent and a
scoped process scan found no remaining process whose command identified this
owned phase. All seven Mac curl processes were verified reaped. The origin
listener and thread closed, with zero active handlers. The native server join
completed1/1, with zero pending tasks, final connections, close errors or wait
errors.

Production remained active at PID2286638/NRestarts2, with691,089,408bytes
MemoryCurrent in both pre/post snapshots. No production configuration,
firewall, route, peer, private key, profile or CA trust store changed.

Stream01 remains a separate failed attempt: its18979 client URL was rejected
by the Mac proxy before WireGuard, before any origin request and before image
inference. The correction did not weaken the proxy's allowed-port policy.
That failure's raw receipts remain under20261130-stream-attempt-01 and are
not replaced by this passing attempt.

## Evidence and remaining gates

`tools/wireguard-lab/evidence/20261130-stream-attempt-02/` retains the supervisor,
preflight/source identities, seven client results, real origin and route
observations, worker counters, native cleanup, resource ledger and verified
terminal summary with a SHA256 archive inventory.

The ordinary public eight-label browser collection and final-source soak
remain separate work. This result does not imply broad public-site
compatibility, physical iPad Network Extension/IPv6 handover, native WAN UDP,
model-quality acceptance or production/TestFlight release readiness.
