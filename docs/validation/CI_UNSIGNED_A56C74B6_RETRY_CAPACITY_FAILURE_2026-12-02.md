# Unsigned CI a56c74b6: final authorized infrastructure retry — 2026-12-02

## Result

Run **46940173997**, attempt **2**, ended in **failure before a hosted runner was acquired**. Job **143697794173** is `completed/cancelled`, with `runner_id: 0`, an empty runner name and **zero steps**. Neither the conditional exact-source composition nor the compiler ran. This is a CI infrastructure failure, not a successful qualification or a new model/source failure.

The original attempt remains separately preserved in `CI_UNSIGNED_A56C74B6_CAPACITY_FAILURE_2026-12-02.md` and commit `6ab002b26530f19cab3c276f0b6b5c346a570f24`. Root authorized and issued exactly one targeted retry of that failed job. The native lane only observed it and made no dispatch, retry, cancellation or workflow change.

## Exact source and execution boundary

| Item | Evidence |
| --- | --- |
| Repository / PR | `davidpovarsky/htrail`, PR 3 |
| Workflow / event | `.github/workflows/build-ios-unsigned.yml`, `pull_request` |
| Reported and expected head | `a56c74b68bc00aba72cad2eefd03e63391ca3609` |
| Published tree | `a05182f45d30d4c89b986d6aa591e4381b5900bf` |
| Previously verified PR merge preflight | `e80e64d5e82dad963a6dad389d3a117b513c6688`, same tree |
| Actual checkout | None: no runner or checkout step executed |
| Fresh conversion and exact-weight guard | Not executed |
| Six-file composition and unchanged full native verifier | Not executed |
| Compile, package and artifact upload | Not executed |
| Returned artifact inventory | Empty |

The merge commit/tree is preflight Git-data evidence only. It is not described as an executed checkout. The exact failed-CI weight identity from the earlier run remains unknown; this infrastructure result provides no new model bytes to inspect. The accepted local composition controls and independent review remain their original evidence, not a substitute for cold CI.

## Authoritative terminal state

The run reports a retry-start timestamp of **18:44:58 UTC**. GitHub continued exposing attempt 1 with no current job while creating the retry. Attempt 2 and job 143697794173 appeared with `created_at` and `started_at` **19:04:12 UTC**. Those timestamps do not establish worker execution. The job reports `completed_at` **19:19:14 UTC**, and the run reports `updated_at` **19:19:21 UTC**.

A public, unauthenticated REST read at **19:28:25 UTC** returned HTTP 200 for the exact check and its annotations:

- Failure: “The job was not acquired by Runner of type hosted even after multiple attempts”
- Notice: “Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times.”

One job-log request returned **404 `BlobNotFound`**. The full returned error string is retained losslessly in JSON, including its BOM, XML, request identifier and server timestamp. No empty or synthetic job log has been substituted. One artifact-list request returned `artifacts: []`.

## Observation continuity and its limits

The first retry watcher (`g4:278`) last reported a queued/no-job checkpoint at **19:03:20.678 UTC**. A transport failure was followed by an explicit report that the exec runtime had been replaced, losing that cell and its in-memory raw observations. Those earlier raw observations are not claimed as retained. The recovery read found attempt 2 generated at 19:04:12 UTC. Only after the original cell was confirmed lost was one replacement observer (`g5:3`) created.

The replacement wrote its initial full run/jobs recovery snapshot and **16 subsequent complete run/jobs observations** to disk immediately. These are consolidated without dropping fields in `watcher-observations.json`, with SHA-256 and byte size of each original persisted file. Its last persisted queued checkpoint is **19:19:18.729 UTC**. The following wait was interrupted; a later attempt to resume the exact cell returned `cell belongs to a stale code-mode host generation`.

The second recovery read at **19:28:04.949 UTC** found the run already terminal. No third observer was started. The API's last queued snapshot was received after the job's retrospective completion timestamp; both facts are preserved. The record does not infer unobserved worker activity from that timing discrepancy.

## Retention and remaining scope

The evidence directory `ci-unsigned-a56c74b6-attempt2-20261202/` contains the terminal run/jobs responses, check/annotations, lossless log-request error, artifact response, both recovery records, all retained full observer snapshots, and a self-contained receipt. No Drive archive write was attempted because the shared archive quota remains blocked. The raw observations and this report are retained in the owned native Git worktree and its scratch mirror for root integration.

Build **1.0 (702)** remains the previously verified and delivered internal TestFlight candidate from source `62efe47463c259e63f3df1f121f0e226ae2d6adb`; it was not rebuilt or uploaded during this work. The narrowly scoped UI task remains complete. Physical Network Extension acceptance still waits for the user's unavailable iPad. The separately requested signed GitHub workflow criterion has not been executed by this unsigned run or by the managed-Mac delivery.

The single authorized retry is exhausted. No additional run, routing change, hash relaxation or skip gate is authorized by this receipt.

## Primary records

- Run: https://github.com/davidpovarsky/htrail/actions/runs/46940173997
- Attempt-2 job: https://github.com/davidpovarsky/htrail/actions/runs/46940173997/job/143697794173
- Exact check: https://api.github.com/repos/davidpovarsky/htrail/check-runs/143697794173
- Exact annotations: https://api.github.com/repos/davidpovarsky/htrail/check-runs/143697794173/annotations?per_page=100
