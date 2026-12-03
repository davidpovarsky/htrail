# Actual header ownership passes; overall shutdown acceptance remains failed

The single authorized `ownership` run used integration
`dfaef1be6b0f693fff83cd5a5bcd869c60574d01` and runtime
`4323901a0aa489b704d49112a6b150293b5ba0cc8f978c24e1a8dc5d6c55f5fa`.
It ran on 29 November 2026, 01:43:17.294–01:43:37.515 UTC, through native
encrypted loopback WireGuard and certificate-verified HTTP/2. It is not a
physical iPad, WAN, public browsing, full matrix or soak result.

The immutable review plan SHA was
`6ea111165a88b5a8a223f993125acf8603e42c854856d0d7652f88ac83192406`.
The approved copy changed only `prepared_for_review_only` to false; its SHA is
`03bded8eafc6ba481671c0e6ed6ca4944ad3792d5aca8bdcf0d87b42e6925b83`.
The 18/54-second budgets, two workers, ten retained body slots, 256 payload-free
waiters, 4 MiB image bound and original FP32 model/prompt/policy bytes were kept.
The actual owned cgroup readback verified CPUWeight 1000, quota 150%, MemoryHigh
1536 MiB and MemoryMax 2 GiB. Relative priority is not a CPU reservation.

## Observed ownership result

The targeted race passed. Exactly ten inspections and ten header permits were
charged while two additional requests waited without body ownership. The two
original streams were reset. The real generation/request-ID matched worker
terminal ACKs arrived after 26.486 ms and 29.344 ms. At both ACK boundaries the
observer still recorded ten header permits, ten charged pool inspections, two
drain leases, ten subscriber release signals and two deferred release requests.

All ten surviving/arriving requests matched the qualified V5 action and output
SHA. The independent duplicate pair performed one inspection; cancelling one
subscriber did not cancel its survivor. Both workers retained their original
PID/generation with one spawn each. Capacity rejections, timeouts, model failures,
recovery attempts, unverified bytes and unsafe original outputs were all zero.
The race scheduled 14 image requests; the subsequent active-stop scheduled ten.

The new immutable oracle preparation reverified all 240 original inputs,
11,272,063 bytes. All labels, actions, replacement SHA values and dimension-only
placeholder hashes match the previous V5 oracle. The old manifests were not
modified. This is delivery-oracle continuity, not a new 240-image quality run.

## The shutdown gate failed and remains failed

At active-stop there were ten charged inspections, two worker exchanges and
185,543 retained input bytes. All ten shutdown responses were safe replacements
with zero unsafe/unverified bytes and no client transport error. They are not
successful gallery outputs.

Both workers were reaped. The pool and addon closed with every ownership count
zero, including `owned_inspections`, `inspection_releases` and
`release_requested`. Parent PID 2705033 had a matching unit/runtime exit receipt
reporting normal exit status zero. Nevertheless, the native lifecycle receipt
recorded `close_errors=3`, `phase=shutdown_failed`, and `success=false`. The
supervisor correctly preserved `native-wireguard-close-not-proven` as a failed
acceptance gate. It did not retry or start the matrix/soak.

The legacy lifecycle counters reported four native wait calls completed in four
milliseconds, zero wait errors, zero pending tasks and zero remaining
connections. Source inspection below establishes that three of those calls were
stream API no-ops; they must not be described as three independent transport
acknowledgements. The one server wait has a separate real shutdown contract.

The owned cgroup peak was 997,883,904 bytes. Minimum observed host MemAvailable
was 2,988,584,960 bytes. Every sampled cgroup memory event was zero and the host
guard did not fire. Both the lab phase and its supervisor were subsequently
observed inactive with MainPID zero. All raw receipts, including the failed
summary (SHA `47e2780069bd129ee4733a26239e0d135ffa1937c3d8903e874b26f44cc749e6`),
are retained with per-file hashes under
`tools/wireguard-lab/evidence/ownership-actual-20261129/`.

## Pinned native API investigation

The official [mitmproxy_rs 0.12.15 source distribution](https://pypi.org/project/mitmproxy-rs/0.12.15/)
was retrieved without installing or changing dependencies. Its 1,332,240 bytes
match SHA `f1e7e3273a4ba25289a8060e2c7b2bca16d0cd59a25f0b61ca94be7938e88327`.
The installed native binary used by the diagnostic has SHA
`237c6ebcae03bfbd73650d769d9d468df2981e709ea4e35eb276a0fb0a1aead8`.
Exact source files, upstream license and source hashes are archived as evidence.

In that pinned implementation, `Stream.close()` changes an open or half-closed
stream to fully closed and sends a close command. Its error path is an `OSError`
when the command channel's server receiver has already disappeared.
`is_closing()` also covers half-closed streams, so it cannot alone prove full
closure. `Stream.wait_closed()` returns immediately and does not wait for a
transport acknowledgement. In contrast, `WireGuardServer.wait_closed()` and
`UdpServer.wait_closed()` wait for their owned server's shutdown notification.

The old Python lifecycle closes native listeners before their registered
streams. That order permits the receiver to disappear before a later stream
close request. The historical receipt retained no exception type or state, and
its private stderr is empty, so the three historical exceptions are not
retroactively classified as benign.

## One model-free actual native diagnostic

Root authorized one five-second diagnostic with one ephemeral UDP server bound
to 127.0.0.1 and one public byte, no keys, external hosts or models. The probe ran
on the same pinned Rust Stream/base Server API at 01:52:56 UTC, completing its
measured native work in 4.411 ms.

The real stream's wait API returned while `is_closing()` remained false. After
the real server close and awaited server shutdown, the stream reported closing;
its first close raised exact type `OSError`, and its second close completed
idempotently. The client socket and real server join completed during cleanup.
Exactly one native callback/datagram/server was recorded. The probe unit ended
inactive with MainPID zero. Receipt SHA:
`c66871a329994f85ea3cac9c33597a26f454702ae6cafe59885a6ebc0a3e64f5`.

This establishes a concrete pinned API ordering mechanism. It does not turn the
earlier failed shutdown into a pass. A separately reviewed correction and a new
bounded actual WireGuard shutdown receipt are still required. No production
change, full load rerun or soak is reported here.
