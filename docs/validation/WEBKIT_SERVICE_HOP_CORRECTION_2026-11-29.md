# Bounded service navigation correction — 29 November2026

The existing real no-inference WireGuard run stopped at NeverSSL's JavaScript document replacement. A separately retrieved fixed public landing document (SHA2563a85280212dfd59768f4653a0060063b19d979f9191e1746846df170b116533b) specifies a generated lowercase single subdomain of neverssl.com, HTTP, exact /online path. The harness now recognizes only that bounded hop for the NeverSSL test. The four-hop and original page deadlines are unchanged; unrelated origins remain rejected and navigation identity/measurements are reset for the new document.

The first new dispatch failed at argparse because the outer command omitted --action. It contacted no Mac build or browser. The second dispatch compiled and ad-hoc-verified the isolated WK app, and its22 JavaScript observation controls passed. The subsequent41 comparison controls retained one failure: the URL.path accessor stripped a trailing slash, so /online/ was incorrectly admitted by the exact-path guard. The source now uses URLComponents.percentEncodedPath and adds encoded-path, fragment and wrong-port controls. This does not change the permitted target; it corrects the guard to match it exactly. Apple documents the path accessor's trailing-slash behavior and the percent-encoded component API:
- https://developer.apple.com/documentation/foundation/nsurl/path
- https://developer.apple.com/documentation/foundation/urlcomponents

The new source also adds one opt-in fixed public embedded-image fixture, restricted to full-filter comparison modes. Browser acceptance requires one loaded HTTP image with an observed image request; a separate actual WireGuard probe checks its exact qualified protected bytes. No screenshot alone is treated as classifier evidence. This is not public Google Images result-page or physical-iPad acceptance.

Both failed dispatches, the successful build, their exact comparison rows and owned cleanup are retained under tools/wireguard-lab/evidence/20261129-service-hop. The corrected44-control actual rerun is pending at this source checkpoint.

## Attempt03 actual control verification

At02:44:15–02:44:32UTC, corrected Swift SHA5aa126a4a9be5ccba7dfaf5bf11d0b40214f3d67f14e0112c58af2b2ed08970d built and ad-hoc signed on the existing Mac. All22 JavaScript source controls and44 executable comparison/navigation controls PASS, including the exact encoded-path, slash, fragment and port negatives. Owned WK process was reaped; supervisor exited0/MainPID0. There were zero model calls and public browser requests, so this proves the navigation classifier rather than real-site loading. Both earlier failed attempts remain archived.
