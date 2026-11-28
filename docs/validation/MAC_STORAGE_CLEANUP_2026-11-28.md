# Scoped Mac storage cleanup — 28 November 2026

## Result

At 21:29:28–21:29:30 UTC, removed **149,504,000 allocated bytes (142.6 MiB)** of verified inactive Pureline compiler intermediates and caches. No source, dependency checkout, build product, signing material, archive, IPA, dSYM, xcresult, other evidence, simulator, or browser installation was removed.

Immediately before cleanup, df reported **4,414,852 KiB** available on /System/Volumes/Data; immediately afterward it reported **4,563,328 KiB (4.35 GiB)**. The larger before/after filesystem delta includes concurrent system activity and is not claimed as exact cleanup-attributed reclaim. The per-path allocated-byte sum is recorded separately.

The bounded inventory did not explain the preceding roughly10 GiB reduction in free space. Another project had active build processes. No global cache, unknown project or other owner's work was touched.

## Paths removed

Base: /Users/m1/caches/DerivedData/pureline-wireguard-20261127/

| Relative path | Allocated bytes removed |
|---|---:|
| Validation/Build/Intermediates.noindex | 17,940,480 |
| Validation/ModuleCache.noindex | 18,722,816 |
| Validation/SDKExplicitPrecompiledModules | 94,253,056 |
| Validation/SDKStatCaches.noindex | 3,235,840 |
| Validation/CompilationCache.noindex | 28,672 |
| CoreNative/out/CompilationCache.noindex | 28,672 |
| CoreNative/out/PCH (empty) | 0 |
| CoreNative/out/SDKStatCaches.noindex | 15,294,464 |

For every candidate, the guard verified exact canonical path containment, UID501 throughout, no symlinks, no protected artifact extensions or dependency/source trees, no matching live process argument, and no open-file reference in a successful warning-free lsof scan. Last file writes were19:19 UTC or earlier; age was supplemental evidence, not the sole inactivity test. Removal was checked afterward.

These are regenerable compiler caches and intermediates. Recompiling the retained Pureline source with the existing Xcode SDK rebuilds them. No build/test was launched solely to recreate the reclaimed caches.

## Preserved and uncertain items

- The current **Full** DerivedData tree, approximately3.08 GiB, was explicitly protected for the root's planned native240 test.
- All SourcePackages, CoreNative checkouts/repositories, WireGuard Go module/toolchain downloads and architecture libraries were retained.
- Validation/Remote/CoreNative build products and all Logs/TestResults/evidence were retained.
- The current native WebKit module cache and Chromium159/Playwright runtime were retained for pending acceptance.
- Active/planned iPad simulator6A58… and all other simulator state were untouched.
- No unrelated project's files or live build processes were changed.

No verified multi-GiB removable Pureline cache remained in the inspected scope. The available4.35 GiB is a point-in-time measurement, not a guarantee against concurrent writers. Admit the next phase according to its actual incremental disk need; no arbitrary50 GiB threshold was applied.

## Receipt

[Per-path checks and before/after filesystem measurements](../../tools/wireguard-lab/evidence/network-20261128/mac-storage-cleanup-20261128.json).

The original receipt is also retained on the Mac at /Users/m1/builds/pureline-network-protocols-20261128/mac-storage-cleanup-20261128.json. No Oracle inference was run by this cleanup task.
