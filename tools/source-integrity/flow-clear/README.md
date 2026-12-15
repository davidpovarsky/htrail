# Focused shared-flow clear validation

Run on the existing authorized Mac with Xcode. The runner copies four exact production files into a small Swift package and extracts the four capture-limit constants from the unchanged policy. It does not resolve the product's dependencies or run its network/model/UI suites. Generated source, package cache and temporary fixtures belong outside the source checkout.

```sh
python3 tools/source-integrity/flow-clear/validate.py \
  --product-source /absolute/path/to/isolated/source \
  --work /absolute/path/to/sibling/build-cache/fixed \
  --evidence /absolute/path/to/sibling/evidence/fixed \
  --phase fixed
```

Work and evidence destinations must be new. The result binds source/test files, commands, exit codes and logs. Successful fixed validation means 20 XCTest cases plus the two iOS compiler checks. Use the retained matching evidence instead of repeating a passed run.

`--phase baseline` is only for the preserved defective baseline. It runs the same two separate-process clear tests and succeeds as a controller only when both tests fail. Their nonzero XCTest status and stale rows remain explicit. It does not silently turn those failures into a product pass.

The process probe uses only synthetic `.invalid` labels, local files and actual child processes. It opens no network connection. Baseline and fixed runs use real `SharedFlowStore` and bounded-sink implementations. The macOS-only fixture excludes the unrelated, unused iOS memory query; the actual full runtime policy is checked against the iOS SDK afterward.

The runner reuses exactly the existing `SharedFlowStoreTests` class from `FeatureTests.swift` and the bounded-capture budget method from `IntegratedRuntimeTests.swift`. Selected declaration hashes are recorded. Other product tests are not copied or executed. The native fixture's small `HTTrailCore` module contains the exact relevant files, and should not be described as a complete product-module build.

See the [repair and rollback report](../../../docs/validation/SOURCE_INTEGRITY_SHARED_FLOW_CLEAR_2026-12-02.md) for current-flow semantics, failure behavior, preservation scope and the existing integration-owner gate.
