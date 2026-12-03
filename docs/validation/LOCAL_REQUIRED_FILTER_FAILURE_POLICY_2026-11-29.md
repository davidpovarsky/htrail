# Local required-filter failure policy

## Source and boundary

Runtime source `f1d3405f365efde3e3a08e1798e80b88847e6086` rejects an enabled configuration containing any of the five `failurePolicy` fail-open actions or fail-open queue overflow. Import errors name the exact field. Legacy enum values remain decodable for a disabled configuration; Capture OFF remains transparent.

The response policy also provides an unconditional safe inspection fallback while filtering is required. Unsupported encoding, partial images, excessive body size, memory pressure and admission failure cannot stream unchecked image bytes even if an invalid configuration reaches the policy directly. The PacketTunnel bridge no longer returns a nil response edit on an inspection failure. The appended privacy change maps errors to a fixed category; it does not persist arbitrary NSError/model/path/URL descriptions.

The encoded configuration schema, built-in value, default JSON, analyzer, model assets, prompt bank, recognition thresholds and crop logic are unchanged. This patch does not establish new classifier accuracy, animation or SVG support.

## Actual no-model verification

On the existing isolated Mac SwiftPM lab, one incremental build/test invocation ran from 2026-11-29 03:40:52.705218 to 03:41:06.550916 UTC. It compiled the exact configuration and response policy plus full HTTrailCore, with existing dependencies and automatic resolution disabled. All **32 distinct XCTest cases passed**: 14 policy controls and 18 actual loopback controls. There were zero model calls, zero public requests, and the owned process was reaped.

New cases independently exercise each invalid enabled failure action, the disabled round trip, unchanged default encoding, required safe body fallback, capacity exhaustion and stale/unvalidated configurations. Existing controls retain MIME/status, duplicate CSP, OFF/ON and streaming/buffered/synthetic response coverage.

The post-test receipt parser failed on an overescaped regular expression after the test process had already exited 0. The original receipt remains `complete=false`, `passed=false`; it has not been rewritten. `derived-test-summary.json` parses the retained log without a test rerun and records all 32 individual successes. This preserves the bookkeeping failure separately from the actual tests.

| Artifact | SHA-256 |
| --- | --- |
| source inventory | `9ac064768c205020480e74e3849c717e0f26840268d9e7e3bd8b4a24ddab5a8f` |
| original receipt | `e21f1a8995b4d45390d0cbac6afa14e233a1953afd15fc5677cb529eb28699a0` |
| complete build/test log | `5fe7576c1d34444bea7aa0d848d05fccc4e408afa607b3281a7397047203c3f8` |
| evidence archive | `f045833af3cd980cd87d0fef35154fb1ff0c07d4e256e4915307aaa432b9f59f` |

Evidence is under `tools/local-response-safety/evidence/20261129-required-filter/`. Mac original: `/Users/m1/builds/pureline-local-response-safety-20261129-d2f58ca/compile-controls-attempt05-required-filter`. The bridge's small fixed-category logging change follows this run and still requires the final app/extension build; the standalone lab does not compile PacketTunnel or run Network Extension.
