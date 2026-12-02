# Qualified prompt bank at owned runtime startup — 2026-12-02

## Result and scope

The downstream runtime now has an explicit, default-off selector for the exact balanced-domain bank qualified by the single sixth80 evaluation. Its absence, or `original`, preserves the existing classifier and cache namespace. The default configuration, Vendor files, image-model weights, thresholds, CPU-session adapter, and active services are unchanged.

This source change closes the loader/startup/cache boundary. It does not activate the bank, rerun the accuracy corpus, or qualify a different effective configuration. The source base is network commit `0e6e92263c75a19fb4919036a34d1e14b2e8be5d`; its `configured_cpu_sessions(settings)` context remains in place and unmodified.

The focused receipt is `tools/filter-quality/evidence/qualified-prompt-bank-controls-20261202.json`. Eleven control groups pass with zero real model-constructor entries, image-model forwards, spawned worker processes, or network calls. They use the actual pinned MobileCLIP NPZ constructor with metadata-only fake sessions, the actual SQLite cache, the owned runtime-factory hook with stub model builders, and the actual private worker entry point with a stub runtime. The first receipt is retained separately as `qualified-prompt-bank-controls-20261202-01.json`; the final source-binding check follows only removal of three accidental trailing blank lines and addition of receipt timestamp/version fields.

## Exact bank identity

| Component | Required identity |
| --- | --- |
| Explicit selector | `runtime.qualified_prompt_bank = "balanced-domain-v1"` |
| Candidate NPZ | `43e76a0b8f5010af37020b1bfb8a07e9feefa72f6ff9f660682a67bd42335567` |
| Frozen specification | `228145ebd18dd243c245ff7a0d21634b99fc988baf34849480314e71b473f959` |
| Original NPZ | `26307bbcd9b677b8f0a184882a9c9a7215a72d4f0274cc7ec9ed95faa008bf0b` |
| Effective normalized matrix | `35581a825258e2ccb9b479d9cc62d3cc2a7ca69b24ed657bd9cf1e9a14c67a5e` |
| Shape, storage, class order | 4×512 float32; `woman`, `man`, `uncertain`, `notPerson` |
| Temperature | 100.0, unchanged |

`downstream/qualified_prompt_bank.py` reads the existing owned package assets at `evidence/balanced-domain-bank-v1-encoding-20261128/experimental-balanced-domain-v1.npz` and `evidence/balanced-domain-bank-v1-proposal-20261128.json`. Package/deployment assembly must retain those exact existing files when enabling this selector. No download, encoding or new asset copy is needed. The specification's historical proposal-state field is preserved; its subsequent encoding and sixth80 qualification are separate receipts.

The loader verifies both file identities before parsing with `allow_pickle=False`, then checks specification fields, exact class order, schema, float32 type, finite 4×512 values and unit norms. It applies the same row normalization as the retained evaluation helper and requires the exact resulting matrix hash above. The original configured NPZ must retain its pinned identity. These checks happen before the runtime builder can create any model sessions.

At binding, the existing classifier must still have its original normalized matrix, original class order and temperature. Its worker memory cache must be fresh. The selected matrix is a view over immutable bytes: writing it, re-enabling writeability or binding a second time is rejected. Policy, input preparation, model sessions and all other settings remain untouched.

## Cache and process lifecycle

The selected bank is bound after the existing coverage namespace. A new persistent namespace hashes that namespace together with the bank identity, candidate NPZ hash and exact matrix hash. The real SQLite controls show an original-bank result cannot satisfy a selected-bank request; selected-bank results can be reused by a new runtime with the identical bank identity; original results remain present in their original namespace. No cache is deleted or falsely credited as new inference.

`runtime_info.qualifiedPromptBank` records the selection, all bank identities, class order, temperature, original and selected namespaces, enabled-cache state and fresh-memory count. The ordinary original/default path does not add this provenance or change its namespace.

The parent add-on freezes the selector while creating its runtime and places it in the immutable private-worker command. Every initial or replacement worker compares freshly read settings with that token **before** constructing its runtime. A TOML edit cannot switch a recovered worker to another bank inside the old parent response cache. An unknown selector, different token, or invalid bank file fails startup. The existing parent can continue using its originally selected runtime; a requested selection change requires a new parent/add-on and new pool, with an empty parent cache. No live reload or per-request selector exists. The process-pool algorithm and worker IPC protocol are unchanged.

Legacy direct private-worker invocation without the new flag remains original-only. The managed add-on supplies `--qualified-prompt-bank original` or `--qualified-prompt-bank balanced-domain-v1` itself. Custom worker wrappers must preserve the same frozen startup check if they opt into the balanced bank.

## Controls and retained limits

The eleven groups cover exact accepted asset/matrix binding; the real classifier constructor; immutable single binding; persistent cache isolation and reuse; invalid classifier or used-runtime rejection; NPZ schema/class/shape/type/finite/norm failures; absent and explicit original behavior; invalid/mock selections; corrupt specification, candidate, original and effective-matrix identities; actual factory ordering and preserved CPU context; and parent/worker selection drift with fresh-pool semantics. Related variations are grouped rather than counted as independent accuracy examples.

The retained 80-image report contains scores and embedding metadata, not the actual 512-element image vectors. These controls prove the loader reaches the identical retained 4×512 class matrix; they do **not** claim an 80-image embedding replay. No image is decoded or classified here.

The prior accuracy result remains **38/40 ALLOW and 38/40 BLOCK**, with two false positives and two false negatives retained. BLOCK full-body remains 6/8. Strict v3 acquisition conformance remains **FAILED / disclosed deviation**; the root-approved prospective continuation and the separate historical regression failure are unchanged. See `SIXTH80_REMOTE_RESULT_2026-12-02.md` and `SIXTH80_RETENTION_AND_BANK_BOUNDARY_2026-12-02.md` for the exact result, acquisition limits and restore recipe.

Integration and any activation belong to the root/release owner. This commit contains an available owned startup path, not evidence of deployment or physical-device acceptance.

## Repeated-create guard: pinned lifecycle review

Root accepted commit `cec9a7f99f1c57fd6e01b65e7e3e7807b3170367` after reviewing the code, controls and actual lifecycle callsites. The source-bound receipt is `tools/filter-quality/evidence/qualified-prompt-bank-lifecycle-review-20261202.json`; it records all six exact file hashes, the active inheritance chain and the only owned `create_runtime` invocation.

`PurelineVerifiedFilter.running` calls `PurelineRemoteFilter.running`, which calls `LocalImageFilterAddon.running`; the latter contains the single `self.create_runtime(settings)` call. None of those three classes defines `configure`. The installed pinned mitmproxy master invokes its running event once in normal startup, and option changes emit only `ConfigureHook`. Script reordering preserves existing Script instances; a script reload removes the old module namespace and creates a new parent instance.

Consequently, ordinary startup and unrelated option changes do not invoke `create_runtime` a second time on the same parent. A deliberate repeated `create_runtime` or `running` call is rejected even when the selector is unchanged; callers requesting a new runtime must construct a fresh parent and pool. This is a source-only lifecycle conclusion, with no additional model calls, runtime test reruns, live reload or deployment.
