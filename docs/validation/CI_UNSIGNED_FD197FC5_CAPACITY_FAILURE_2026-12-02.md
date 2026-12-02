# Initial unsigned CI for fd197fc5: hosted-capacity failure — 2026-12-02

## Result

The **initial automatic CI run for the accepted SharedFlowStore / PurelineBoundedFlowSink integration failed before obtaining a hosted runner**. Run **46961817997**, attempt **1**, ended with `failure`. Job **143751672658** ended `cancelled`, with `runner_id: 0`, an empty runner name and **zero steps**.

No checkout, model conversion, exact-weight guard, six-file source composition, strict native stage or compiler ran. The cold-CI repair therefore remains unqualified by execution. The successful local paired app/PacketTunnel build remains its separate, source-bound integration result.

This was the existing PR workflow's automatic response to a real product-source change. It was not a retry of the earlier a56 run. The native lane issued no dispatch, retry or cancellation, and started no additional build, test, model work or simulator operation during this observation.

## Source binding

| Item | Verified value |
| --- | --- |
| Repository / PR | `davidpovarsky/htrail`, PR 3 |
| Workflow / event | `.github/workflows/build-ios-unsigned.yml`, `pull_request` |
| Published and reported head | `fd197fc5271a79c86908e55eec005086cc9f61aa` |
| Published tree | `cfda25630c03a08d9b397754bc555f6f76b5fd71` |
| Published parents | `a56c74b68bc00aba72cad2eefd03e63391ca3609`, `dc090e37b6575298e64a5424a4532a0d0325e745` |
| PR merge preflight | `2ca39913fbb3eb6387be27448c062d4bf7fbd70e`, same tree `cfda2563…` |
| Actual checkout SHA | None: no runner or checkout step executed |

The published Git commit, live PR metadata and merge preflight are retained in `source-bindings.json`. They establish the selected source. They are not described as an executed checkout. Root verified that the 209 main native inputs match the locally tested `0eed26eae597e7dec8901fe72d2ceaeabb7513f5`; subsequent changes are documentation and evidence. The paired build's full source/binary/resource proof remains in `MATCHED_APP_PACKETTUNNEL_0EED26EA_2026-12-02.md`, commit `4d5b420df6ab0c4b0a866374185436f7323f8cf4`.

## Terminal evidence

The run was created at **20:18:22 UTC** (22:18:22 Israel time). The job reports `started_at` **20:18:23 UTC** and `completed_at` **20:33:24 UTC** (22:33:24 Israel time). The 901-second interval is a scheduler timestamp interval, not worker execution time.

A single public, unauthenticated REST read of the exact check and annotations returned HTTP 200 at **20:33:53 UTC**. GitHub reported:

- Failure: “The job was not acquired by Runner of type hosted even after multiple attempts”
- Notice: “Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times.”

One job-log request returned **404 `BlobNotFound`**. The exact response is retained losslessly in JSON, including the BOM, XML, request ID and server timestamp. No empty or synthetic job log is substituted. One artifact-list request returned `artifacts: []`.

## Observation and retention

There was one observer and **no runtime interruption** in this observation. Initial discovery/PR/Git records were written promptly to disk. The long-lived watcher began at **20:20:35.514 UTC**, persisted every complete run/jobs response, and finished at **20:33:34.438 UTC** after **15 full observations**. The final terminal state was observed at 20:33:30.248 UTC. Each original persisted file is identified by filename, byte size and SHA-256 in the consolidated observation record.

The evidence directory `ci-unsigned-fd197fc5-attempt1-20261202/` contains the terminal run/jobs responses, source binding, check/annotations, lossless log-request response, empty artifact inventory, all retained observation data and a self-contained receipt. No Drive write was attempted. Raw observations remain in the scratch mirror and the complete evidence is committed in the native lane for root integration.

Both previous a56 capacity failures remain preserved: attempt 1 in `6ab002b26530f19cab3c276f0b6b5c346a570f24`, attempt 2 in `a8cf86b47b98bf9869515d9e631e3e323de36031`. The earlier, distinct model-identity failure is not replaced or reinterpreted by these infrastructure results.

## Remaining boundaries

The one local matched app/extension build passed with exact qualified assets and full retained binaries/resources. The new source has not been installed to a simulator or physical device and has not been uploaded to TestFlight; build 702 remains the previously delivered internal candidate. Physical acceptance still waits for the user's device, and the separately requested signed GitHub workflow criterion remains open.

Root owns the final Asana reconciliation and canonical-only evidence publication. PR 3 remains pinned to the actual CI source `fd197fc5`; this receipt does not authorize another run or retry.

## Primary records

- Run: https://github.com/davidpovarsky/htrail/actions/runs/46961817997
- Job: https://github.com/davidpovarsky/htrail/actions/runs/46961817997/job/143751672658
- Exact check: https://api.github.com/repos/davidpovarsky/htrail/check-runs/143751672658
- Exact annotations: https://api.github.com/repos/davidpovarsky/htrail/check-runs/143751672658/annotations?per_page=100
