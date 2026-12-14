# WireGuard lifecycle runtime pin negative control

Date: 2026-12-14 (Asia/Hebron). Noam / Pureline DEVELOPMENT-ONLY-V4.

## Defect and correction

The qualified runtime verifier in `wireguard_lifecycle.py` reads the native extension hash from `NATIVE_EXTENSION_SHA256_BY_PLATFORM`. Its existing `Controls.test_reviewed_runtime_sources` still patched the older `NATIVE_EXTENSION_SHA256` module constant. That constant was already copied into the platform dictionary at import time, so changing it did not corrupt the binding used by the verifier. The negative assertion therefore failed even on the exact approved runtime.

The test now patches the dictionary entry for the actual `(platform.system(), platform.machine())`. Both original assertions remain: the unmodified runtime must pass, and the corrupted current-platform hash must fail. The production verifier and every production version/source/native hash pin remain unchanged.

## Actual focused results

One original method was executed once per revision on Linux x86_64, with Python 3.12.3, mitmproxy 12.2.3, mitmproxy_rs 0.12.15 and mitmproxy-linux 0.12.15.

| Revision | Outcome | Failures / errors / skips | Elapsed including imports | Peak RSS |
| --- | --- | --- | --- | --- |
| Baseline `52275c3b27db2997316ca0ba76ea1836959f17da` test | 1 FAIL | 1 / 0 / 0 | 0.2306 s | 40,611,840 B |
| Corrected test | 1 PASS | 0 / 0 / 0 | 0.2126 s | 40,357,888 B |

The actual baseline failure was `AssertionError: True is not false` at the negative assertion. Before and after each test, the unchanged production verifier passed its exact source and binary pins. The harness enforced a 512 MiB address-space limit, a 10-second CPU limit and a 20-second wall timeout per process. No network/listener/subprocess calls were attempted through the guarded Python APIs, and no model modules were loaded. The selected method only exercises source/version/binary qualification.

Production module SHA256: `7b85e1a0bf28eae7a111e0104197b925422234c5abc6d8245d53ca865696fde9`.

Original test SHA256: `b70f48df0c4f65ce67931e4792b845ac93aac5291e54510ec5ccbbcb40e5f812`.

Corrected test SHA256: `82141f5538c79f664da737c7082ff199cb3bb4415f7ffce94a4bc7191dedba9d`.

## Exact runtime restoration

The shared V4 environment initially contained mitmproxy_rs 0.12.16. It was not treated as the approved 0.12.15 runtime, and it was not changed. The test used a private overlay and Python prefix, borrowing other dependencies from the shared environment read-only.

The retained mitmproxy_rs 0.12.15 x86_64 wheel was checked against the [official release metadata](https://pypi.org/pypi/mitmproxy_rs/0.12.15/json). Its wheel SHA256 is `dfb364abc722a0c55099047fcdc2987c44d496ea7f5ae199a238268de1b09d15`; its native extension SHA256 is `237d523892a47c14d861fb9c340c5f16a21ddeec0c07bf015eab1de14445c6cc`, matching the production pin.

The matching mitmproxy-linux 0.12.15 dependency was restored from the [official release metadata](https://pypi.org/pypi/mitmproxy-linux/0.12.15/json), with wheel SHA256 `b5b1c277980ba37de4af21da19fd67466e0ebdefba7c0c325d6c9d48c32a94f8`. The private prefix resolves the 0.12.15 redirector, SHA256 `93049ca65327f64eadbb49267eefb800d4721247350b58afbf9cb2ad85e87895`. The redirector was read for verification and was not executed. All 31 overlay files were recorded in a manifest. No package was installed into the shared environment.

## Evidence and scope

Evidence root on the authorized development host:

`/mnt/development/projects/agent-evidence/pureline-noam-vpn-v4-449e7f70-20261214/wireguard-pin-test`

The retained original and corrected test sources, `pin-test.patch`, official metadata, wheel/overlay manifests, exact-runtime preflight, frozen runner plan, `baseline-result.json`, `candidate-result.json` and both terminal receipts preserve the result. Runner SHA256: `11ae1edec05dfe0a9e0f3ea1283f8ec0b28ca5dabfcd3c13d992e219c9a83438`.

This is a repaired qualification test, not a new transport-shutdown, filtering-performance, physical VPN, device or release acceptance result. The separate local VPN resume source patch `ccc5823448c37aa2eb9209258ecfa629eef55426` still has native XCTest marked NOT_RUN for the coordinated Codex lane.
