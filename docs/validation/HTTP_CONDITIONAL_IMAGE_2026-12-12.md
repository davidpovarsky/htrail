# Pureline — conditional image HTTP correction

Owner: עידו (Ido), agent `agent-7231abb71a934d69aaec4ef834b68823`, run `chat-1145c7304dd44adaaff7835ac7bf09cb`, conversation `conv-f7fcb128031f48f280bc87d0b1fdd3ee`.

Source acceptance task: [1220463839994749](https://app.asana.com/0/0/1220463839994749/f). Base: `ae3e34baa1c01cf0349dd218a9a3b5fba86e36d5`. Branch: `fix/pureline-http-conditional-f7fcb128`. Erez owns integration and the source-task update.

## Result and change

The original source failed two of three frozen direct-image HTTP cases. The candidate passed all three with identical assertions, fixture deadline, worker, source pins and resource bounds. There was one baseline run and one candidate run; no suite replay or model call.

The six-line product change in `tools/filter-quality/downstream/pureline_addon_v2.py` removes `If-None-Match`, `If-Modified-Since`, `Range` and `If-Range` only for GET requests recognized by the existing `image_destination` helper. This obtains a complete representation for inspection instead of returning an uninspected 304 cache signal or unnecessarily replacing a requested fragment. Other client Cache-Control directives remain intact.

| Frozen case | Original ae3 result | Candidate result |
|---|---|---|
| Image revalidation | FAIL: origin saw both validators; client received 304 with no body or verdict | PASS: origin saw no validators; 200, exact 43-byte GIF, fake-worker allow |
| Image Range | FAIL: origin saw Range/If-Range and returned 206; client received safe replacement instead of the full image | PASS: origin saw neither header; 200, exact 43-byte GIF, fake-worker allow |
| Unsolicited image 206 | PASS: original fragment contained | PASS: 200 valid 1973-byte PNG replacement, no-store; Content-Range/ETag/Accept-Ranges removed |

Synthetic 1×1 GIFs and the existing `tests/fake_pipeline_worker.py` were used through real mitmproxy 12.2.3 and loopback sockets. The full existing network fixture was imported only for GIF/free-port/response helpers; its main suite was not called. The original runtime-contract/source guards remained enabled. The fake worker process command was observed, and the candidate completed exactly two fake verdict requests.

## Executed evidence

| Evidence | Baseline | Candidate |
|---|---|---|
| Sentinel job | `job_6109afcfdc09` | `job_7268f21d35d4` |
| UTC window | 2026-12-12 22:30:40.943–22:30:55.102 | 2026-12-12 22:32:32.794–22:32:46.419 |
| Whole duration |14.159s|13.625s|
| Peak cgroup memory |140,312,576B|138,403,840B|
| Cgroup CPU time |6,848,617,000ns|6,478,714,000ns|
| Input bindings unchanged |81|87, including baseline custody|
| Maximum host sample gap |0.531s|0.536s|
| Maximum memory full PSI avg10 |0|0.16|
| Worker/origin/cgroup survivors |0/0/0|0/0/0|

Both runs used a private network namespace with loopback as its only interface; effective CPU affinity 2–3, quota 0.5 CPU, memory 512 MiB, swap 0, process cap 64. The original fixture's 0.8s image deadline was unchanged. The unit deadline was 110s, inner 105s and whole acceptance bound 120s. Host preflight required 3 GiB available RAM / 1 GiB disk; the finite supervisor retained the 1.5 GiB runtime RAM floor, PSI > 10 for 10s stop condition and maximum 5s observation gap. It stopped only its own unit. No standing reservation remains.

Input/source and result hashes:

- Product SHA256: `f40e3fdf7fdcc85449c0a43eb540d791407cc93395f88703576ebc772b243c00`.
- Product patch: `f4357a691b140d5aa15a4fdef8b45824fa03a6cb28170f1945d39ffca86c7616`.
- Tested runner: `449a6c5b9eb3420fdc4895ec8443a1ee71f326e06ec05e6a43fadf8e8937c7f6`.
- Delivered runner: `9240b6eee5ada3803fb0519560b5dd2252d29c400ac5ce492b99cebc84fa88dd` (one trailing blank line removed after execution; Python AST identical).
- Finite supervisor: `279ebf752206e5e86d84a4d8df00153a595f5b26f19ade40f32bf0556fcf9065`.
- Baseline plan: `31b198d277a436356b70826e82c7acbda374fbad4ea79ee9a1159b16674dacf5`.
- Baseline inner receipt: `e3eba45cd4ec3c1c92b9c984d4c315f1bd65b8ab941e4ad35d731ed2202582a6`.
- Baseline terminal: `e92e1b3e537eb43beb8265be03c9f3f4064f20220b66bd9959e30ac2d93b4c5d`.
- Candidate plan: `c4f49675b59bb24424743e1ce77b5d651d26ea9d906fbd0c0da6ac30f353119f`.
- Candidate inner receipt: `4010a69fdb1d419cdbbb5152f4c5021a42b379cc545be4522c38030d96be390d`.
- Candidate terminal: `0f197213886f81d129042b7354bc5f57575c0e45eb2484a7c234879602089963`.

The first staged `git diff --check` failed only for one extra blank line at the runner's EOF. That single newline was removed; the failure and normalization receipt were retained. The exact tested runner remains in `source-snapshots/tested-check-http-conditionals.py`. No product bytes or test semantics changed and no tests were repeated for this formatting correction.

Original complete evidence remains under `/mnt/development/projects/agent-evidence/pureline-ido-http-conditional-f7fcb128-20261212/`, with separate `attempt-01-baseline` and `attempt-02-candidate` directories. The safe delivery manifest identifies the shareable files. Ephemeral mitmproxy CA private files remain in the private original confdirs and are excluded from Git and the shareable archive.

## Scope limits and reuse

This establishes the three recorded synthetic semantics for recognized image GETs. It does not qualify model accuracy, browser memory/disk-cache reuse without a network request, ambiguous destinations, unsolicited 304 from an origin with no validators, legacy Accept-only classification, non-GET or non-image paths, real applications, VPN transport, signing or release. Those paths were not newly exercised. The physical iPad gate remains open.

Existing valid network/embedded tests were not repeated. Historical Chromium fallback evidence from 2026-11-28 was recovered from the canonical tree: summary blob `1414ca91ddb0af7ac78fe24cbb2244dcc82e4633`, seeded blob `e1c583346befdbcef8d6327873cb11b3c4f02117`, and documentation blob `d0827e99892d285de695e8e8fda6e3198245e0a0`. Four ordinary profiles produced 16 HTML + 16 JavaScript H2/200 responses; the separate seeded profile produced 4 + 4 after a seeded QUIC refusal. Chromium 159.0.8154.6 used scoped lab-CA SPKI, no ignore_https_errors/forced H3 and no HTTP disk cache. This is historical private TCP/SSH-carried WireGuard fixture evidence, not current Safari/iPad/public-WAN-UDP qualification. New browser runs: 0.

The broader task remains open for Erez's integration and the outstanding acceptance conditions. Gallery latency, quality/user acceptance and physical-device gates are unaffected.
