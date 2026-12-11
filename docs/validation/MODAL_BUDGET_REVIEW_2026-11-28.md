# Modal budget review — 28 November 2026

## Decision

A new GPU benchmark was **not started**. The user's current instruction allows performance work subject to the existing budget and forbids a new paid commitment without appropriate authorization. That condition cannot yet be established from the available read-only evidence: neither the saved workspace Usage budget, the saved net Spend limit, nor remaining usable credits could be verified.

This is a specific evidence gap, not a request to reapprove routine engineering. A current authorized view of those settings and applicable credits would let the already-authorized bounded benchmark be evaluated. Alternatively, an explicit, enforceable cost allowance would define a new boundary. No permanent paid GPU is authorized by this review.

## Live observations

Using the existing `chatgpt-agent` account and installed Modal CLI on `torah-social`, the read-only checks at **2026-11-28 19:23:34 UTC** found:

| Item | Observed value | What it establishes |
|---|---:|---|
| Active profile | `pureline-trial`, workspace `davidpovarski1` | Existing configured account identity; no credential values were read or printed |
| November metered usage | USD 0.09002797 | Recorded consumption in that billing cycle |
| November billed amount | USD 0 | Current historical billing summary |
| Credits adjustment | USD −0.09000000 | Credits already applied to recorded consumption |
| Network egress allowance adjustment | USD −0.00002797 | Recorded allowance adjustment |
| Listed apps / containers | 0 / 0 | No entries returned by the current account's list commands |
| Listed environments | `main`, active | Scope visible to the existing account |

These values do **not** prove a remaining credit balance, a current zero-dollar spend cap, or the absence of future charges. The filtered command receipt is [modal-budget-readonly-20261128.json](../../tools/wireguard-lab/evidence/network-20261128/modal-budget-readonly-20261128.json).

## Available read-only interfaces and limits

Installed SDK **1.6.3** exposes `Workspace.billing.rates`, `.report`, and `.summary`, and `Environment.billing.report` and `.summary`. Inspection was limited to public method metadata and performed no RPC. Those interfaces did not expose a getter for the saved workspace budgets or remaining credits.

The existing budget task, [Asana 1220465992561672](https://app.asana.com/0/0/1220465992561672), records a prior `EnvironmentGetBudget` `PERMISSION_DENIED` response because environment budgets were not enabled. The task also explains that zero-valued absent protobuf fields are not saved settings. This review did not repeat that denied operation or try to bypass its restriction. Environment budget settings would in any event not establish the workspace's net spend limit or remaining credits.

The owner-reported Usage budget of USD 30 and Spend limit of USD 0 remain **reported, not independently verified**. The task's most recent browser attempt recorded a missing originating browser context; this review used the existing CLI and public SDK metadata only.

Modal's official [budget documentation](https://modal.com/docs/guide/budgets) distinguishes pre-credit workspace Usage budgets from post-credit net Spend limits. The official [billing CLI](https://modal.com/docs/cli/latest/billing) documents rates, reports, and summaries; its historical cost output must not be interpreted as a settings read. The [environment CLI](https://modal.com/docs/cli/latest/environment) likewise does not make an environment billing summary a workspace credit or spend-cap verification.

## Existing benchmark evidence

[Asana 1220461357904448](https://app.asana.com/0/0/1220461357904448) records prior bounded T4 experiments. The historical model-only MobileCLIP comparison was approximately 14.57 ms median on T4 versus 630 ms on Oracle ARM, while an earlier complete 17-image pipeline had approximately 80.73 ms median computation. It also records substantial queue/network overhead under concurrent requests. These are historical test-specific results, not a completed current representative-gallery benchmark, nor proof of current budget availability.

A useful future authorized experiment would compare a frozen representative set of unique images through the complete filtered route, recording end-to-end p50/p95/p99, queue time, network time, inference time, output correctness, and bounded resource/cost usage. It should use the already described one-container, short-timeout design, with no permanent minimum capacity, only after the budget condition above is satisfied.

No GPU, app, container, paid resource, budget, or account setting was created or changed in this review. No token, credential, or private key was printed.

## Independent browser verification attempt at 19:48 UTC

After completing the CLI review, the parent requested a separate read-only inspection of the existing authorized Modal console session. The `browser:control-browser` skill was read and its supported connected-extension bootstrap was invoked. Before any tab or account could be inspected, the Browser connector returned:

> Browser access requires the originating browser context. Open ChatGPT in the browser with the connected extension and try again.

This is an unavailable originating browser context, not evidence of any particular Modal account, permission, saved cap, or credit balance. No tab, logged-in session, Usage budget, net Spend limit, or remaining credits was observed. The task required the existing authorized session, so a different browser or a new login would not have been an appropriate substitute. No such substitution was attempted.

The browser portion stopped after that response. There was no navigation, login, credential access, screenshot, budget change, GPU run, or paid resource creation. The exact sanitized blocker is recorded in [modal-browser-context-blocker.json](../../tools/wireguard-lab/evidence/network-20261128/modal-browser-context-blocker.json). A future authorized originating browser context is needed for this UI read; historical cost summaries remain insufficient to establish the budget condition.
