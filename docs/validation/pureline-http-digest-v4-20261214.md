# Rewritten image integrity metadata

## Problem and behavior

Origin Digest, Content-Digest and Repr-Digest values remained attached to image bodies replaced by filtering, including compressed input, generated safety placeholders and rasterized SVG output. Redirect image bodies were emptied while two newer digest fields and trailers survived. These values describe the original content or representation and become stale after a body rewrite (RFC 9530: https://www.rfc-editor.org/rfc/rfc9530.html).

The existing representation invalidation list now includes the three digest fields. One helper removes invalidated fields from both headers and trailers and updates the Trailer declaration while preserving unrelated fields. Replacement, blur, SVG rasterization and empty redirect bodies use that helper. HEAD, untouched ALLOW and ignored non-image responses retain their existing integrity metadata and bytes. Filtering policy, cache rules, origin routing and model decisions are unchanged.

## Focused regression

Base: 0b296534e441f4a78e34b0f3c2af70a68a9a2b09 (prior HTTP fixes retained).
Candidate branch: fix/pureline-rewrite-digests-v4-449e7f70.

The committed runner tools/filter-quality/tests/check_rewrite_digests.py exercises actual addon response hooks and mitmproxy response objects with synthetic 2x2 PNGs and completed fake verdicts. No proxy server is started. Model imports and network connect/bind attempts are forbidden. A manifest binds the runtime, modules, runner and controller before and after the one-shot process.

| Cases | Baseline | Candidate |
| --- | --- | --- |
| Direct replacement; absent trailers; digest-only trailers | 3 FAIL, stale integrity headers | 3 PASS |
| BLUR; REPLACE; SVG rasterized allow | 3 FAIL, stale integrity headers | 3 PASS |
| Missing rewrite; ERROR placeholder | 2 FAIL, stale integrity headers | 2 PASS |
| Unchanged ALLOW; ignored text; HEAD | 3 PASS | 3 PASS |
| Empty image redirect body | 1 FAIL, stale integrity headers | 1 PASS |
| Total | 9 FAIL / 3 PASS | 12 PASS |

Each rewritten case also verifies trailer cleanup, unrelated metadata preservation and body/status/cache semantics. PNG replacement bytes or generated placeholder decoding are checked. Six completed verdict fixtures are observed; native model imports, model initialization and network attempts are zero.

## Evidence and bounded execution

Evidence root: /mnt/development/projects/agent-evidence/pureline-erez-v4-449e7f70-20261214.

- Baseline job job_b375c2c2c268; frozen plan cd6b790d50c9e3210770fd6789373cf1fe32c5c8a7d33a5fb057984a29eae49e; receipt e564cb2490448c99ec338555356258779382c6176ce3806159d8b3027f58691d.
- Candidate job job_0c4f2ad4b774; frozen plan 87eac396526a5d499a6e63cb52ebb2d32eb715b6ed9db08e1e5d6480a1197e62; receipt 933c79f25126e7ab79899778cadbdd58c53d03e5beb159ebe26ca3115108fb5f.
- Identical runner SHA256: 2dbeb66af1de262fdcf17610a1893ba91960ee2bb9916d564cf3faee2179521d.
- Candidate product hashes: pureline_http_addon.py 5443835fd33aa42675d2e37d653df031533c6234cc9716f580390a1f756c3ee7; pureline_addon_v2.py 494a18997142e27e0ff17bf26f020a0b59a5b70c0fe233b56f1e7e6b36a2dd9e.
- All 71 file bindings stayed unchanged in each run.
- Original no-model supervisor limits retained: CPU 50%, CPUs 2-3, 512 MiB memory, zero swap, 64 tasks, private network, 110-second unit/120-second whole envelope and original host-pressure floors.
- Both units ended with MainPID=0 and no owned processes. The baseline nonzero result is retained as reproduced failure; the candidate ended successfully and its unit was removed.
- The original missing environment was restored offline from its 51 pinned wheels into a new read-only location. No old proof or runtime path was overwritten. An initial plan-writing assertion expected the short literal PASS instead of the verified receipt's full status; it aborted before plan creation/test execution and is recorded separately.

Run the frozen plan once with the evidence controller (no automatic repeats). This is a response contract fix; it does not establish browser interoperability, actual model accuracy, gallery performance, WireGuard behavior or physical iPad acceptance. Integration/device/release remain the coordinated Codex lane.
