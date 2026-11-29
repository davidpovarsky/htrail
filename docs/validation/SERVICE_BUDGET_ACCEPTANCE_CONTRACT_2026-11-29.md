# Service-budget and V6 delivery acceptance contract

This is an isolated acceptance-harness change. It starts no model, listener,
browser, production service or deployment. The performance targets remain the
ones frozen before the earlier measurements; no result is retroactively passed.

## Actual runtime limits, not configuration labels

Plan schema 2 binds arrival-to-dispatch 100 seconds, arrival-to-finish 120 seconds,
body acquisition 18 seconds, assigned-worker execution 18 seconds and the fixed
unique-job aggregate queue bound of 72 seconds. The old production TOML still
contains a 54-second legacy queue setting. The plan names that value separately;
it does not claim that it is the effective header deadline under the reviewed
service-budget code.

The lab observer reads `candidate.effective_service_limits()` from the live
candidate and writes those actual values alongside the worker generation,
protocol and owned-charge observations. Startup and shutdown acceptance reject
missing limits or any discrepancy. The release recipe requires and hashes
`service_budget.py`, `fair_admission.py` and `http_body_bounds.py` in addition to
the cancellation/worker modules. The plan also binds the V6 preparer itself.

The client observation limit remains 180 seconds. Cold complete-gallery limits
remain 5.5/12/25/50/100 seconds for 10/25/50/100/200 images, with zero placeholders
or transport failures. Fully primed repeats must complete within 3 seconds with
all parent-cache hits and no new inspections. Critical HTML/CSS/JS still require
p95 at most 250 ms and maximum at most 1 second. The existing host guard,
CPUWeight 1000, CPUQuota 150%, memory limits and ownership/shutdown proof remain.

## Delivery-byte oracle and quality are separate observations

The new, separately versioned V6 preparer consumes the exact retained actual
holdout240 report, SHA256
`2702ad9f46dc936ae680c5e971d14ff74bf00474cba507a00f8164881fb18762`.
Its recorded quality flag is **false**, with new regression
`randomuser-men-03`. The preparer preserves that flag and regression list in
both manifests and the final plan. It never changes a ground-truth label or
represents delivery consistency as a quality pass.

All 240 ordered rows must have the same IDs, input hashes, MIME values and labels
as the frozen public/private mapping. Every row must be an uncached single-frame
observation with complete decision evidence, valid protected output and accounted
model calls. ALLOW uses the unchanged input hash only with complete allow
evidence. BLUR requires positive blocking evidence and a distinct protected
replacement hash. Infrastructure and observation failures reject the oracle.
The report, approved plan, source identity and runtime manifest are independently
byte-pinned. Every classifier/geometry/format file must match that actual V6
runtime; only specifically reviewed, byte-pinned HTTP/lifecycle/scheduling
deltas and modules are permitted.

The existing V5 preparer and all predecessor manifests remain untouched. The
new placeholder manifest reuses the previously decoded and verified placeholder
hashes through exact predecessor checksums, rewrite-source checksum and the same
private index-to-input mapping. It explicitly records 240 reused placeholder
proofs and zero newly read image bytes, model sessions or model calls. It does
not claim a new image-decode run. Fresh versioned output paths are mandatory.

## Verification and limits

The focused control set exercises plan migration, live-limit mismatches, required
release modules, terminal ownership, V6 evidence completeness, input/order/label
binding, invalid protected hashes, changed classifier source, omitted budget
source and attempts to falsify the retained quality failure. Existing V5 metadata
controls are retained unchanged. Actual integrated image delivery, latency,
browser behavior and long stability remain separate execution gates under a
reviewed frozen plan. The known 38-frame Pangea timeout remains failed with the
unchanged 18-second active inference budget; this patch enables no 90-second
animation policy.

### Recorded checks before plan generation

On 2026-11-29, all 55 focused methods passed locally and on the Oracle standard
Python interpreter. The Oracle run was 03:13:03.664457–03:13:04.178732 UTC;
its source hashes and complete stdout/stderr are retained beside the local
receipt. The separate actual saved-evidence preflight at 03:12:43.069647 UTC
verified all 240 rows and 28 runtime/resource files. Only index 72,
`randomuser-men-03`, changes output from the V5 predecessor (ALLOW to BLUR).
The V6 report still has `passed=false` and that regression remains in the proof.
This preparation read no image pixels and loaded or called no model.

### Explicit MIME-routing source delta

The V6 preparer additionally pins the root-reviewed `http_input.py` hash
`c69e602a997093756b1b31b108e0802ea601d62322e84d1db0faf88a730b65f5`
and base addon hash
`5256594f679c1baa9cd8e4e3aebf53c539bec59f20e92fa4371d219ee6b81163`.
Read-only comparison confirms an additional required-inspection signal for
wrong-MIME image destinations, bounded Accept parsing, safe non-2xx handling
and removal of untrusted origin verdict headers. The fixed correctly labelled
2xx raster pipeline and all classifier/geometry/format sources remain unchanged.
Eight V6 provenance controls passed after these exact allowlist changes. The
initial source-transfer newline typo failed compilation before execution; its
negative output is retained and the corrected file matches the local source
SHA256 `74f68d66c1757fdb88da5c4e3ee1455479d3625fe34ea3171c346dbd20fc1d75`.
A read-only peer review found no concrete false-pass or effective-limit readback
blocker. That review and the pure controls are not actual load acceptance.
