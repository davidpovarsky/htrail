# Native stream close ordering correction — 29 November 2026

## Failure and measured mechanism

The ownership run at source `dfaef1be6b0f693fff83cd5a5bcd869c60574d01` remains an **overall failure**. Its 14-request ownership race passed, including two matched cancellation acknowledgements and the surviving duplicate. Its active-stop phase released all pool and header charges and exited normally, but the native lifecycle receipt reported three close errors. That receipt did not record exception types, so this change does not retrospectively classify those errors as expected.

The separately authorized, model-free native diagnostic used one ephemeral loopback UDP server and one public datagram. It confirmed two facts in the installed `mitmproxy_rs 0.12.15` binary: `Stream.wait_closed()` returns while the stream is still open, and closing a stream after the actual server join raises exact `OSError` once, then becomes idempotent. The complete negative and diagnostic evidence are archived by commit `32dea049a1d7a64cc2198ec9272852cf7222ec64`; the diagnostic receipt SHA256 is `c66871a329994f85ea3cac9c33597a26f454702ae6cafe59885a6ebc0a3e64f5`.

The pinned source archive SHA256 is `f1e7e3273a4ba25289a8060e2c7b2bca16d0cd59a25f0b61ca94be7938e88327`. Its `Stream.close` changes Open/HalfClosed to Closed before sending a close command. The only error path in that method is the unavailable command receiver, exposed as exact Python `OSError`. `is_closing()` also returns true for half-close and therefore cannot, alone, prove completed shutdown. Native server `wait_closed()` is the actual server-task join. The Python proxy passes the exact server instance mode object into its client connection, permitting ownership correlation without recording addresses or connection IDs.

## Narrow correction

`wireguard_lifecycle.py` closes registered writers before closing their listeners. There is no intervening `await`; listeners then stop new accepts, and the existing bounded four-second loop handles callbacks already queued before that boundary. The code always requests full stream close, including half-closed streams. It keeps strong references to registered writers and native servers throughout their bounded cleanup.

The lifecycle source gate now pins the installed Oracle native extension SHA256 `237c6ebcae03bfbd73650d769d9d468df2981e709ea4e35eb276a0fb0a1aead8`, in addition to the existing exact package versions and Python source hashes. A different binary requires explicit requalification. This is not a portable assertion about every wheel of the same version.

A native stream close exception remains a failure unless all of these facts are observed: its exact exception type is `OSError`; the pinned native object reports closing after the call; the stream is the handler's client transport; the client's exact mode object identifies the owned server instance; that instance's actual native server join completes; all observed handlers finish and the owned connection registry empties; and no wait or state-observation error occurs. Upstream or unrelated writers cannot borrow another server's join proof. Runtime errors, unknown exception classes, missing ownership, hung joins, invalid state observations, and retained connections remain failures.

Diagnostics contain bounded operation/stage/type enums, booleans and counts only. At most 16 diagnostic events are retained; excess events are counted. Exception messages, addresses, browsing URLs, cookies, keys, flow IDs and payloads are never included.

## Receipt semantics and next actual gate

The receipt distinguishes `native_server_joins_requested/completed` from `native_stream_api_waits_requested/completed`, and explicitly states `native_stream_api_wait_is_noop: true`. The legacy `native_waits_*` values remain aggregate API-completion counts for compatibility. They must not be described as that many independent transport acknowledgements.

The final acceptance checker now requires explicit integer counts proving at least one actual server join, matching stream API counts, zero state errors and unresolved close errors, and the existing empty pool/header ownership and matched normal process-exit proof. A missing field or an aggregate consisting only of stream waits fails.

The additive `--mode shutdown` runner mode starts one fresh, identity-checked phase, waits for the existing real protocol-2 workers, and submits only the existing ten-request active-stop control. It does not repeat the 14-request race, load matrix or soak. Its unchanged limits remain 18 seconds for inspection, 54 seconds for header admission, 150% CPU quota, relative CPUWeight 1000, 1536 MiB memory high and 2 GiB maximum, with the existing shared-host pressure guard. Any actual invocation requires a newly frozen plan and a separate coordinator grant. No such rerun is claimed by this source change.

## Source verification

The focused controls cover close ordering, actual server join versus stream API completion, the exact native source gate, full-close of half-closed streams, wrong-mode/upstream ownership, hung joins, retained connections, unexpected exceptions, invalid state observations, diagnostic bounds/privacy and idempotent receipt writes. The 35 local acceptance/runner controls passed after the strict proof and shutdown-only sequencing change. The pinned-environment lifecycle controls and their exact log hashes are recorded with the source receipt; no models, sockets, production mutations or new native diagnostic run are part of those controls.
