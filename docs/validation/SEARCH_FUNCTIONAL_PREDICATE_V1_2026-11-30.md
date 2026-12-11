# Search functional predicate v1 — 30 November 2026

## Correction and retained evidence

The fixed public8 collection reported five labels passing its existing page-render checks. The original `google_search` receipt is retained unchanged, but its raw pass does not establish functioning Google Search: its audited document had 44 body characters, three inline scripts, no visible search control, no external scripts or resource entries, no links and no active images. The same empty functional state was observed for the failed image query. No new Google request was made to correct this measurement gap.

The exact original `google_search` browser receipt SHA256 is `b898f4172327202eee14266ae4294721e586d595b7894f3130c8425e15d080e0`. A separately versioned predicate now requires the existing privacy-safe audit's visible search control. It preserves the distinction between a text-search page, an image-search landing page and an image-results page. Image-results pages additionally need at least one loaded active image, as required by the existing image-page check; the landing page does not. Existing navigation identity, HTTP status, trust, challenge, stylesheet, JavaScript and gallery checks remain in force.

Each new browser row carries the fixed booleans and role in `search_functional_evidence`, and each receipt declares `functional_predicate_versions.search = 1`. No DOM text, URL, exception message, filter decision, inference budget or runtime source is added or changed by this harness correction.

This predicate establishes minimum observed functional availability. It does not prove search-result relevance or semantic image quality. Historical results are not recomputed or overwritten.

## Scoped validation

The exact edited `WebKitLab.swift` SHA256 is `92a15808af8474f6dca24753957975266c1350b83c09f0c7b18bed97200d22b3`. It was built in the isolated `pureline-search-functional-20261130` Mac directory, leaving the standard public/Wikipedia browser app unchanged. The build, ad hoc signature and verification succeeded. All 22 existing JavaScript source controls passed. Compile/build time was 5.701 seconds, using SDK 27.0.

The resulting executable SHA256 is `f4482e22c268bb268e16be91a66fb182570101f706a3806282b396e1f3360b74`. Its comparison-control mode passed all 72 cases: 61 existing controls and 11 new cases. The new controls include the retained no-control audit under all three search roles, a visible text control, a visible image landing control, an image-results page without and with an image, absent styles, an invalid control type, missing audit fields and a non-search label. The exact retained audit is a negative control, not a fabricated live result.

The run made zero network requests and zero model calls. It exited zero after 0.283 seconds, and owned PID 21511 was reaped. No fresh full8, Google diagnosis, filter-quality pass or deployment is claimed.

## Archive and integration note

`tools/wireguard-lab/evidence/20261130-search-functional-v1/` contains the retained negative audit, build/source-control/comparison receipts, exact process-start evidence, compile logs and SHA256 archive manifest. It also preserves the source-edit preparation assertion that rejected an ambiguous anchor before any file was written.

Before a future public browser collection, the standard app must be synchronized and built from the newly pinned canonical source, with the normal source/binary evidence checks. The previously completed Wikipedia diagnostic used the earlier standard harness and is independent of this change.
