# Pureline — contain unexpected image 304 responses

Owner: עידו (Ido), `agent-7231abb71a934d69aaec4ef834b68823`, conversation `conv-f7fcb128031f48f280bc87d0b1fdd3ee`, run `chat-1145c7304dd44adaaff7835ac7bf09cb`. Source acceptance task: [1220463839994749](https://app.asana.com/0/0/1220463839994749/f).

This isolated follow-up starts at HTTP3 commit `53294f6c5f13e774198464cdd2c5fab81211a50e`. The previous three synthetic cases and their failures remain recorded in [the HTTP3 report](HTTP_CONDITIONAL_IMAGE_2026-12-12.md); they were not run again.

## Actual result and product change

The new single-case baseline failed: an unconditional recognized-image GET received the origin's 304, empty body, ETag, Last-Modified, Accept-Ranges and public cache policy. Removing client conditional headers alone could not contain an unsolicited origin 304.

The candidate passed the same case once. The client received status 200, a valid 2,097-byte PNG replacement, `Cache-Control: no-store` and reason `image-origin-not-modified`. Origin validators and range/encoding metadata were absent. Replacement SHA256: `bc8d1c91dcdfb22e03fe826080849cd4bf51fca76d02fc09ae0d926dcc3b6672`. One origin GET was observed; no request was admitted to or completed by the fake worker.

The product change is in `PurelineVerifiedFilter.responseheaders` in `tools/filter-quality/downstream/pureline_addon_candidate.py`, not in the test wrapper. After the existing parent header hook, a guard accepts only response status 304 plus GET and the existing `image_destination` classification. It invokes the original `_replace`, increments a fixed aggregate counter and returns. The helper marks TERMINAL and disables streaming. The pinned HTTP adapter observes TERMINAL immediately after the header hook and uses its existing abort/send-response path. The existing response hook skips the pool and releases admission in its finally block. This was independently reviewed by Erez before the result was accepted.

No `http_input.py`, content-policy, model, timeout, source pin or resource limit changed. HEAD and unknown destinations do not enter the new branch. The earlier six-line request-header fix remains byte-identical.

## Frozen execution and custody

| Evidence | Baseline | Candidate |
|---|---|---|
| Sentinel job | `job_f3edd52b6c14` | `job_4284f24891af` |
| Result |1 FAIL|1 PASS|
| Whole duration |10.991s|12.095s|
| Peak cgroup memory |140,328,960B|100,098,048B|
| CPU time |5,328,416,000ns|5,852,074,000ns|
| Source/input bindings unchanged |92|98|
| Fake worker requests |0|0|
| Remaining admission/waiters/workers/origin tasks/unit PIDs |0|0|
| Maximum host sample gap |0.537s|0.536s|

Both runs used the original deterministic fake worker, actual mitmproxy 12.2.3 and real loopback sockets. PrivateNetwork was enabled with only loopback interfaces; effective affinity was CPUs 2–3, CPU quota 0.5, RAM 512 MiB, swap 0, task cap 64. The same finite supervisor retained the 110s unit / 105s inner / 120s whole bounds, original 0.8s image fixture deadline and host memory/PSI observation gates. Runtime or accuracy model calls: 0. No process or resource reservation remains from either run.

- Baseline plan: `724191200f122fe3b7167929b671f0d7dee7fd171a722a8734b415a46fd2c11b`.
- Baseline inner receipt: `b9d9c418c9df2572d216c4da68868ba593fdc4a12398502cf9f9c339994e9857`.
- Baseline terminal: `200abc63b459d231c3f81d9a332eb94dfc10ca8688563be1ebf3e98315df6768`.
- Candidate plan: `3dea26cd4849054721deeeba44d284da11d0b915af7804e4ded22d643c7a6461`.
- Candidate inner receipt: `a0bfc0ddb70e961d48386524c9f6dacb56a5d36f4e04f0f65aeb702bd25dd0de`.
- Candidate terminal: `127c0db021a91b5deee7377ff82e45db083a44843efe0b7ad44470245001191c`.
- Unchanged one-case runner: `30a5d74638d62b1ab0d51a74da4e63198e3355de143b5570447a6800f78617a3`.
- Narrow product patch: `3bfd9f46bdc90414d5baaae54893e7bdea130c4bab11ac89cf192e9ee988a2d9`.

The complete original evidence is retained below `/mnt/development/projects/agent-evidence/pureline-ido-http-conditional-f7fcb128-20261212/`, in separate `attempt-03-unsolicited304-baseline` and `attempt-04-unsolicited304-candidate` directories. Private mitmproxy CA material remains in the private original confdirs and is excluded from shared artifacts/Git.

## Exact product inputs for integration

| Path | SHA256 |
|---|---|
| `tools/filter-quality/downstream/pureline_addon_v2.py` | `f40e3fdf7fdcc85449c0a43eb540d791407cc93395f88703576ebc772b243c00` |
| `tools/filter-quality/downstream/pureline_addon_candidate.py` | `cc5feb05d23fe591f65cddee3ca4b53ec0d8226cc9ac57a04ebda48f2d561ef2` |

Gallery preparation must account for both files. Its independently owned intra-thread/source guards must remain intact when combining changes; a combined file may therefore have a different declared SHA. Erez owns that integration and the source-task update.

This case establishes the recorded synthetic recognized-image GET behavior only. It does not qualify HEAD, unknown destinations, browser cache reuse without a network request, standalone unpinned runtime variants, model accuracy, real websites/applications, physical iPad/NE, or release. No universal interception claim or broad task closure follows.
