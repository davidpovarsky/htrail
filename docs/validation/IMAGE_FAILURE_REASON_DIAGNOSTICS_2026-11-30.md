# Bounded image failure reason diagnostics — 30 November 2026

## Reason for the change

The fixed public8 collection recorded six `image_pipeline_failure` replacements:
three on Wikipedia and three on Commons. Worker summaries had no module
failures, but the existing transport aggregate did not distinguish decoding,
model, policy, queue, timeout or worker failures. The original outcomes and
receipts remain unchanged.

`PurelineRemoteFilter` now adds a reason counter whenever either of its
existing aggregate failure branches runs. The original aggregate count,
response decision, replacement bytes, headers, classifier policy, model
configuration, timeout and queue limits are unchanged. The reason is added
before the existing aggregate may flush so one written snapshot contains both
increments.

The complete diagnostic vocabulary is fixed:

- `model-failure`, `missing-rewrite`, `policy-error`;
- `inspection-timeout`, `inspection-queue-full`, `worker-failure`;
- `image-encoded-too-large`, `image-decoded-too-large`, `image-decode-error`;
- `image-encoding-member-limit`, `unsupported-content-encoding`;
- `unknown` for anything outside those exact strings.

Only the corresponding `image_pipeline_failure_reason_<enum>` key is emitted,
with hyphens normalized to underscores. Arbitrary origin reason text, exception
text, URLs, hosts, headers, bodies and credentials never enter the key.
Unrecognized non-failure response reasons do not acquire a new aggregate
failure classification. This is an observability change, not a causal fix.

## Focused checks

`check_image_failure_counters.py` exercises the actual response hook using real
HTTP objects and bounded fake inherited verdicts. Six test methods passed with
37observed cases:

| Control group | Cases |
| --- | ---: |
| Fixed recognized reason counters and unchanged aggregate |11|
| Unknown/non-string/private-canary inputs reduced to unknown |11|
| Six existing inherited response failure branches |6|
| Actual bounded HTTP decode rejection branches |3|
| Existing non-failure decision branches remain unchanged |4|
| Atomic reason/aggregate flush and nonfatal diagnostic I/O failure |2|

All tests passed in0.875seconds wall time, with0model constructions and0network
requests. The controls compare unchanged response body/status/reason behavior
and confirm diagnostic payloads do not contain the private canary.

Addon source SHA256:
`c9dc37a5bc0bc637a233e51018efdf4e5787c97af1311988bf6d4d5d6a2ec761`.

Control source SHA256:
`9798a6cc72e065b4b38eef186393332ad5438efba99ddd288e62e127a70014b9`.

A source-only staged runtime has manifest
`9d9a99abb83bed0cc100573cda95a946da0b5c851f9ff8f37bb2cad8c14f8e16`.
Comparison with public8's ordinary runtime4383324b shows exactly one changed
runtime file: `downstream/pureline_addon_v2.py`. No runtime files were added or
removed. No service or listener was started during these checks.

## Proposed single Wikipedia diagnostic

The fixed plan is retained as `wikipedia-diagnostic-plan.json` alongside the
focused evidence. It is prepared only; execution requires the parent's next
clean canonical source pin and shared-host model-slot grant after the
performance lane's bounded run has exited.

Use the existing filtered-WebKit runner for the single `wikipedia` label,
two navigations in one nonpersistent browser store, one fresh worker/cache
phase, ordinary candidate transport and the original50s/120s navigation/gallery
budgets. Use the same CPU150%/weight1000, MemoryHigh1.5GiB/MemoryMax2GiB, host
guard and native/browser ownership cleanup. The existing browser-command limit
stays470seconds; a600-second supervisor bound allows preparation and cleanup.
Stop on infrastructure, guard or ownership failure. No automatic retry or
additional public target is included.

Collect the enum counters, raw worker events, original browser audit,
resource samples and terminal cleanup, regardless of pass or fail. A reproduced
reason identifies the new diagnostic's operational failures. It cannot assign
a missing historical reason to the old six events without evidence, and zero
reproduced failures would not erase them.

This diagnostic does not provide classification-quality, isolated-performance,
full public8, soak, physical-iPad or production-release acceptance.
