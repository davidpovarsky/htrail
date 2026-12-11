# Release source location and dated staging — 1 December 2026

The release preparation script retained an Oracle development checkout path and accepted only names dated 29 November. This would prevent an explicitly identified release checkout from being prepared after development moved to Google Cloud.

The preparer now accepts an absolute `--source-root`, resolves it before use, invokes Git as that checkout's actual owner, validates a real YYYYMMDD release date, and records the source location/owner. The existing default location remains compatible. Full source SHA, clean worktree, runtime-manifest and previous-production-configuration checks remain mandatory. The script still stages an immutable release and rollback snapshot; it does not activate a service.

Six real command-line rejection checks passed: current and historical valid dates reached the clean/exact-source guard; an invalid calendar date, path traversal, oversized suffix and relative source root were rejected. No Git safety exception was installed. The tests did not create a release or start models. See [the receipt](../../deploy/pureline-wireguard-20261201/evidence/release-source-guards.json).

These results are preparer guard coverage only. Actual final-source staging, rollback rehearsal, production deployment, image quality and physical VPN acceptance remain separate gates.
