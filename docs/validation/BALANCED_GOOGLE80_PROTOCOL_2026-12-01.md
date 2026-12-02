# One frozen remote bank candidate — 1 December 2026

## Decision before any model call

Evaluate exactly the already encoded equal-domain prompt bank on the current
remote V6 pipeline. This is a new combination/candidate, not a rounding fix:
native uses this bank, while the current remote uses the original bank.
The native and remote detectors/backends still differ.

Candidate NPZ SHA-256:
43e76a0b8f5010af37020b1bfb8a07e9feefa72f6ff9f660682a67bd42335567.
Original bank remains
26307bbcd9b677b8f0a184882a9c9a7215a72d4f0274cc7ec9ed95faa008bf0b.
No prompt encoding, sweep, threshold change, image weight/precision change,
source replacement, relabeling, inference skipping or production activation.

The test-only adapter already used on 28 November is reused unchanged. It
validates original prototypes before explicit injection, disables decision
cache/diagnostics, and qualifies the namespace by the exact candidate hash.
The main runtime factory and active config stay unchanged.

## Preserved acceptance and stopping rules

The pre-existing PROSPECTIVE_QUALITY_GATE_2026-11-29.md explicitly distinguishes
the current per-class criterion from the older zero-new-regression rule.
The historical bank rejection for postfix-29 and all earlier zero-new-regression
failures remain FAILED. No gate is being waived here.

Current complete qualification still requires original240 >=236/240 and >=90%
in each class; >=90% separately in every named reused suite; all116 format
cases; and a separately frozen independent sample after candidate selection.
Errors, placeholders or incomplete outcomes never count as valid recognition.

First run the unchanged consumed fifth80 (manifest revision2
925bf84dd809897981d0b6836f3cbdb993f9dd10886ba64c37f07622245103f0).
Require >=36/40 recognized allows and >=36/40 positive protected blocks,
zero invalid/missing/observer-error outcomes. All80 have already been observed;
this contributes ZERO new independent samples.

If this initial necessary gate fails, stop this candidate without sweeping or
spending more calls on other regression suites. If it passes, all remaining
known suites and fresh prelabelled cohort remain mandatory before activation.
The retained ARM64 baseline differs from this Google x86_64 environment, so
decision comparisons are not a bank-only causal experiment.

## Frozen run and evidence

Base Git SHA:17cca9fd3de136a025fc317417909fac670e469f.
Owner:/root/quality_ai, conversation conv-2167abe0b8ca43538d81b2980d4f972d.
Plan:tools/filter-quality/evidence/balanced-google-fifth80-plan-20261201.json.
Plan SHA-256:bf886c9d4ef45fe9358d720c7510f435fcac16cdc6b4168440944d640768d285.

The plan binds32 source files,7 input/config/receipt files and all80 byte hashes
and frozen labels. Before model execution, the input preflight passed all80
source/canvas checks and8 focused acceptance controls passed with zero sessions
and zero forwards. The first preparation stopped on an incorrect assumption
that the historical receipt was uncompressed. That no-model failure is retained;
the original gzip receipt is read directly and stays unchanged.

One owned systemd unit, normal ubuntu UID1000, CPUQuota100%, MemoryHigh768MiB,
MemoryMax1GiB, TasksMax128, OOMScoreAdjust700,15-minute hard bound.
Three model sessions/three existing warmups; per-row actual-forward limits
person1, MobileCLIP12, NudeNet25, YuNet1. The unchanged test observer records
crop geometry, scores, exact input hashes and actual calls without extra inference.

All new row outcomes, partial failures, resource counts and terminal status
will be retained. Protected blocks require the positive-proof flag AND a changed,
valid image output. Allow requires complete coverage and no replacement.
No production deployment, UI claim, physical-iPad claim, gallery-speed claim
or TestFlight qualification follows from this single regression check.
