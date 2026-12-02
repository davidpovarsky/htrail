# Native model identity diagnostics — 2 December 2026

The unsigned CI attempt2 failure is retained independently in `CI_UNSIGNED_ATTEMPT2_MODEL_IDENTITY_FAILURE_2026-12-02.md`. That run did not retain a per-file inventory of its converted package, so its exact mismatching file remains unknown.

This change preserves the existing strict comparison and every qualified source hash. A failed tree comparison now names the resource and expected/observed relative file paths, byte counts and SHA-256 values. Console output includes at most16 differences; the diagnostic JSON retains the complete bounded inventory. The new read-only `inspect-raw` command examines all three model packages and the balanced/original prompt metadata, even after an earlier package fails. It exits1 on any mismatch or an invalid pinned manifest. The existing diagnostic collector retains its JSON and stderr after preparation fails.

Thirteen focused controls passed, including all nine prior integrity controls plus exact changed-file reporting, missing/extra distinctions, continued read-only inspection, and a failing CLI exit code. Shell syntax and `git diff --check` passed. See `native-identity-diagnostics-20261202/validation.json`. No model conversion, inference, Apple build, CI dispatch or asset publication occurred.

This fixes future failure visibility. It does not establish that CI is repaired or retroactively identify the missing file from the failed run. Retrieval of the unchanged qualified MobileCLIP source package is a separate reviewable change.
