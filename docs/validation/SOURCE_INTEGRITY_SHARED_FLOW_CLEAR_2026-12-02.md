# Shared capture clearing across the app and Packet Tunnel

## Candidate and integration status

This isolated SOURCE-05 repair is based on canonical integration commit `60521c1ed99c6d2314ba475d8c5a5fe6757f8f47`, tree `857830920a4229ad3d7ad174af883167d460a613`, on `codex/pureline-integration-20261128`. It is prepared on `source-integrity/pureline-f798ad97` for the existing integration coordinator to review. Existing draft PR #3, the shared product board, signed candidates, release decisions and physical-device gates remain under that coordinator.

The affected current sources are `SharedFlowStore.swift` (baseline blob `d94378c7da3b5339c51ffdc99a5268340c15213e`) and `PurelineBoundedFlowSink.swift` (baseline blob `2e0749be09ec82fcbdf86203396b7c44b2a11ae2`). Current callers were checked against this exact tree: `AppModel.beginCaptureSession` and `clearFlows` clear the shared store; the app refreshes shared flows on its timer; `PacketTunnelProvider` constructs the bounded sink. This therefore affects the active shared-capture path.

## Confirmed defect and clear semantics

The extension's `SharedFlowStore` retained its own row dictionary after the app cleared the persistent file. A later event could rewrite that stale dictionary and restore previously cleared flows. The bounded sink kept a second dictionary and could independently resubmit an old row while reducing retained body bytes. Clearing just one dictionary did not cover the process boundary or both caches.

Two actual writer/clearer process pairs reproduced the defect against unchanged baseline source. Each writer recorded `before-clear.invalid`, stayed alive with its cache, and resumed after a different process had cleared and verified the empty file. Both later recorded `after-clear.invalid` and produced both rows. The baseline run contains two expected test failures, with process identifiers and observed rows retained in its log.

Clear removes the retained shared snapshot at its serialized position. A flow event recorded after clear is new input, including a terminal update for a request that was already in flight. Such an update remains visible. The repair prevents unrelated previously retained rows from being replayed. A dedicated regression preserves this distinction.

## Repair

`SharedFlowStore` now reads, normalizes, updates and atomically replaces the current file while holding a POSIX exclusive lock on a stable sibling, `<data-file>.lock`. Writes and clear retain that lock file's inode. Locking the data file itself would be insufficient because atomic replacement changes its inode. Independent store instances and processes use the same lock path.

The store exposes one bounded transaction for capture adapters. `PurelineBoundedFlowSink` applies its existing body/count policy to the transaction's current persisted rows and writes the resulting snapshot once. Its local rows and counters advance only after the store reports a successful commit. The memory-only sink continues to use its local retained rows. This also avoids the former sequence of separate writes for old trimmed rows and the current event.

The NDJSON format, flow IDs, upsert ordering, newest-first read API and existing best-effort record/clear signatures remain compatible. The core remains in Swift 5 language mode. App Group IDs, entitlements, dependency/workflow files, runtime policy and both Vendor pins are unchanged.

### Failure behavior

An unsuccessful lock acquisition or strict load prevents the mutation. A malformed existing file is preserved; reader compatibility still recovers individually valid lines. Explicit clear can intentionally discard a malformed file. Encoding and atomic-write errors return transaction failure, and the bounded sink retains its last committed in-memory snapshot and counters. It does not later publish a flow whose prior write failed.

The focused tests inject a real permission failure on the lock, a real directory permission failure during atomic write, and malformed persisted data. They verify retained bytes, stable lock identity and recovery without failed or stale rows. Lock-file creation can occur before a transaction fails; the capture file is the protected payload. The existing best-effort clear caller still has no UI error acknowledgement. This repair does not establish physical-device behavior under suspension, file protection or power loss.

Reloading the bounded snapshot adds a read/decode to ordinary writes. It replaces repeated bounded-sink rewrites with one transaction when several old bodies are trimmed. No physical performance result is inferred from these correctness checks.

## Validation

| Check | Observed result |
|---|---|
| Unchanged baseline, separate writer/clearer processes | 2 expected failures; both cache layers replayed the old row |
| Fixed focused native XCTest cases | 20 passed, 0 failures |
| Separate-process clear, shared store | Only the post-clear row retained |
| Separate-process clear, bounded sink | Only the post-clear row retained, full allowed new body preserved |
| Concurrent independent writers | 80 of 80 distinct flows retained |
| Actual changed core sources, iOS 17 deployment target | Module compilation passed with extension-safe API checking |
| Actual changed sink plus original runtime policy, iOS 17 target | Typecheck passed with extension-safe API checking |

The 20 cases comprise nine new core tests, four new bounded-sink tests, three process tests, and four unchanged existing compatibility tests. The existing cases cover store round-trip, upsert, capacity and bounded capture budgets. Only the two process clear regressions ran on the baseline. The complete product suite, MITM/network tests and simulator/device journeys were not run.

The installed authority was Xcode 27.0 / Swift 6.4 on the Scaleway Mac. The macOS fixture compiles the exact `Flow`, `AppGroup`, `SharedFlowStore` and bounded-sink source files, using the four unchanged capture-limit constants extracted from the runtime policy. The first fixture build attempted the complete policy and correctly failed because `os_proc_available_memory` is explicitly unavailable in macOS. That failed attempt is retained. Its unused iOS-only memory query is excluded only from the macOS fixture; the complete unchanged policy is included in the successful iOS SDK check. This is scoped source validation, rather than a full `HTTrailCore`, app or Packet Tunnel build.

Exact commands, source/test hashes, platform qualification and raw logs are retained under [`tools/source-integrity/flow-clear/evidence`](../../tools/source-integrity/flow-clear/evidence). The focused runner is [`validate.py`](../../tools/source-integrity/flow-clear/validate.py).

## Preservation and rollback

Before product edits, a new independent shallow checkout was created at the exact canonical commit. Its complete tracked root tree was archived and restored to a different directory. Both the original checkout and restored tree matched all 3,557 Git blob IDs and tracked modes, including six symbolic links. Both Gitlink references were retained: classifier `5291eedb9b46fa978e36ccec4f5504b017afe809` and WireGuard `2fec12a6e1f6e3460b6ee483aa00ad29cddadab1`.

The 92,026,669-byte archive has SHA-256 `58f35095a5e8585e8b1bf5aef5479856fd5f43813d27fad19b0f8a1d4000b5fa`; the complete file manifest has SHA-256 `ec5b43b302b7a24f221e59754da3cc490f63f4f100cae6a0820d08c3ce8c3b38`. The restore receipt records their retained locations. This preserves the tracked root tree, not unobserved history, submodule contents, dirty owner workspaces, ACLs or xattrs. Existing workspaces and all originals remain retained.

Rollback is a coordinator-reviewed revert of the scoped source commit, restoring both affected files together. Leave the stable lock file in place: older code ignores it, and deleting it while any repaired process is using the store would split lock ownership. The data format needs no migration. A mixed old/new app-extension pair does not establish the new cross-process guarantee; integration should validate a matched updated pair and keep the physical acceptance gates explicit.

## Authority references

The repository's `apple-devtools` guidance selected installed Apple SDK/compiler checks. Apple's [App Extension Programming Guide](https://developer.apple.com/library/archive/documentation/General/Conceptual/ExtensibilityPG/ExtensionScenarios.html) requires synchronization of shared-container access and lists POSIX locks among the supported mechanisms. [Technical Note TN2408](https://developer.apple.com/library/archive/technotes/tn2408/) discusses `flock` and process suspension. These references support the coordination mechanism; the native process tests and iOS compiler results provide this candidate's implementation evidence.
