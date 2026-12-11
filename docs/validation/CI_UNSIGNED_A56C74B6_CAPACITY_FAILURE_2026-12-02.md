# Unsigned CI a56c74b6 attempt1 — hosted runner not acquired

## Terminal result

The single automatic pull-request run [46940173997](https://github.com/davidpovarsky/htrail/actions/runs/46940173997), attempt1, ended **FAILURE** on2December2026 at18:41:50UTC (20:41:50 Israel). Job143672283691 ended **CANCELLED**, with `runner_id=0`, an empty runner name and **zero steps**.

The run was created at18:26:48UTC. GitHub's job metadata records `started_at=18:26:49UTC` and `completed_at=18:41:50UTC`, a901-second interval. That start timestamp does not establish worker execution: no runner or step was recorded.

The fresh converted-weight guard, exact source composition, full strict model stager, compiler and artifact-upload steps therefore **did not execute**. This is not a failure of the conditional source repair, and it is not a successful CI verification of that repair.

## Exact GitHub annotations

A single public unauthenticated REST inspection at18:43:11UTC returned HTTP200 for the exact check and its annotations:

- Failure: “The job was not acquired by Runner of type hosted even after multiple attempts”
- Notice: “Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times.”

The complete check/annotation responses and request IDs are retained in `ci-unsigned-a56c74b6-attempt1-20261202/annotations.json`. No account, authentication or workflow configuration was changed.

## Source binding and observation

The run reports head `a56c74b68bc00aba72cad2eefd03e63391ca3609`, exactly the authorized published candidate. Before execution, GitHub PR merge object `e80e64d5e82dad963a6dad389d3a117b513c6688` was read and verified to have tree `a05182f45d30d4c89b986d6aa591e4381b5900bf`, matching the published source tree. Its parents are `09dfa21d5b27557e77d181d7aa31888d749aa91c` and the candidate head.

This is a verified **merge preflight**, not an executed checkout. Because the worker never started, `actual_checkout_sha` is explicitly null.

One read-only watcher observed the run15 times, starting18:30:07UTC and recording the terminal state18:42:10UTC. It exited18:42:14UTC. Queued cycles read run metadata; the initial and terminal detailed job snapshots were retained. No second observer, dispatch or rerun was started by this lane.

## Logs and artifacts

The job-log tool was called once for143672283691. GitHub's log-blob response was **404 BlobNotFound**. The exact returned error string is retained losslessly in `log-request.json`; no job log was fabricated or replaced with an empty success log. The artifact API returned an empty list. There was consequently no native build log, composition receipt or IPA artifact to download from this attempt.

Full run/job metadata, the observer timeline, terminal receipt and annotation response remain in Git. No Development Archive write was attempted. Prior CI failures and the verified build702/internal TestFlight evidence remain preserved separately.

## Remaining action

Root is reviewing whether one bounded targeted retry on the unchanged head/tree is appropriate after this infrastructure-only failure. The watcher is stopped and this failed attempt remains explicit. A retry, if authorized, must preserve this attempt and be observed separately; no such retry is claimed in this receipt.

The native implementation/local validation reports remain `EXACT_MOBILECLIP_COMPOSITION_2026-12-02.md` and its receipts. Physical-device acceptance remains waiting for the unavailable iPad; the historical signed-workflow criterion remains separate.
