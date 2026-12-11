#!/usr/bin/env python3
"""Focused real-source native tests; no app launch, model, VPN or network suite.

Stages four exact product files and the four unchanged capture-limit constants
into a dependency-free Swift package outside the checkout. The iOS-only memory
query in RuntimePolicy is not part of this macOS test target; the full policy is
compiled in the iOS check. Reuses the three existing SharedFlowStore tests and the existing
bounded-capture budget method, alongside the new clear/failure/process cases.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time


CORE = ["Sources/HTTrailCore/Model/Flow.swift", "Sources/HTTrailCore/AppGroup.swift",
        "Sources/HTTrailCore/SharedFlowStore.swift"]
CAPTURE = ["iosapp/PurelineIntegration/Capture/PurelineBoundedFlowSink.swift",
           "iosapp/PurelineIntegration/FailOpen/PurelineRuntimePolicy.swift"]
HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parents[2]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def declaration(text, marker):
    start = text.index(marker)
    opening = text.index("{", start)
    depth = 0
    for index in range(opening, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1] + "\n"
    raise ValueError("Unclosed existing test declaration: " + marker)


def execute(command, cwd, env, log, timeout=55):
    started = time.monotonic()
    with log.open("xb") as stream:
        child = subprocess.Popen(command, cwd=cwd, env=env, stdout=stream,
                                 stderr=subprocess.STDOUT, start_new_session=True)
        try:
            status = child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGTERM)
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
            raise RuntimeError("Owned native command timed out; retained " + str(log))
    return {"command": command, "cwd": str(cwd), "exit_code": status,
            "seconds": round(time.monotonic() - started, 3), "log": str(log), "log_sha256": sha(log)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product-source", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--phase", choices=["baseline", "fixed"], required=True)
    args = parser.parse_args()
    source = Path(args.product_source).resolve(strict=True)
    work, evidence = Path(args.work).resolve(), Path(args.evidence).resolve()
    if source == work or source in work.parents or REPOSITORY in work.parents:
        raise ValueError("Generated package/cache must be outside source")
    work.mkdir(parents=True, exist_ok=False)
    evidence.mkdir(parents=True, exist_ok=False)
    fixture = work / "fixture"
    fixture.mkdir()
    inputs = []

    def copy(path, destination, kind):
        destination.parent.mkdir(parents=True, exist_ok=True)
        data = path.read_bytes()
        destination.write_bytes(data)
        assert sha(destination) == sha(path)
        inputs.append({"path": str(path), "sha256": sha(path), "bytes": len(data), "kind": kind})

    for relative in CORE:
        copy(source / relative, fixture / "Sources/HTTrailCore" / Path(relative).name, "actual-product")
    for relative in CAPTURE[:1]:
        copy(source / relative, fixture / "Sources/PurelineCapture" / Path(relative).name, "actual-product")
    policy = source / CAPTURE[1]
    names = ["requestPreviewBytes", "responsePreviewBytes", "totalCaptureBodyBytes", "recentFlowCount"]
    constants = []
    for name in names:
        matches = re.findall(r"^    public static let " + name + r" = [0-9 *]+$", policy.read_text(), re.M)
        if len(matches) != 1:
            raise ValueError("Capture default needs explicit fixture review: " + name)
        constants.append(matches[0])
    adapter = "public enum PurelineRuntimePolicy {\n" + "\n".join(constants) + "\n}\n"
    (fixture / "Sources/PurelineCapture/PurelineRuntimePolicy.swift").write_text(adapter)
    inputs.append({"path": str(policy), "sha256": sha(policy), "kind": "unchanged-capture-constants-only-on-macOS",
                   "adapter_sha256": hashlib.sha256(adapter.encode()).hexdigest(),
                   "excluded": "Unused os_proc_available_memory query is unavailable in macOS; full original policy typechecked on iOS"})
    copy(HERE / "FlowClearProbe.swift", fixture / "Sources/FlowClearProbe/FlowClearProbe.swift", "synthetic-process-probe")
    tests = fixture / "Tests/ClearRegressionTests"
    copy(REPOSITORY / "Tests/HTTrailCoreTests/SharedFlowClearRegressionTests.swift",
         tests / "SharedFlowClearRegressionTests.swift", "new-core-regression")
    for filename in ["BoundedFlowClearRegressionTests.swift", "FlowClearProcessTests.swift"]:
        copy(HERE / filename, tests / filename, "new-regression")
    feature = source / "Tests/HTTrailCoreTests/FeatureTests.swift"
    existing_core = declaration(feature.read_text(), "final class SharedFlowStoreTests: XCTestCase")
    (tests / "ExistingSharedFlowStoreTests.swift").write_text(
        "import Foundation\nimport XCTest\n@testable import HTTrailCore\n" + existing_core)
    runtime = source / "iosapp/RuntimeTests/IntegratedRuntimeTests.swift"
    existing_budget = declaration(runtime.read_text(), "func testBoundedCaptureNeverExceedsPreviewOrAggregateBudgets()")
    (tests / "ExistingCaptureBudgetTests.swift").write_text(
        "import Foundation\nimport XCTest\nimport HTTrailCore\nimport PurelineCapture\n"
        "final class ExistingCaptureBudgetTests: XCTestCase {\n" + existing_budget + "}\n")
    for path, selected in [(feature, existing_core), (runtime, existing_budget)]:
        inputs.append({"path": str(path), "sha256": sha(path), "kind": "existing-test-source",
                       "selected_declaration_sha256": hashlib.sha256(selected.encode()).hexdigest()})
    (fixture / "Package.swift").write_text('''// swift-tools-version: 6.0
import PackageDescription
let package = Package(name: "FlowClearFocused", platforms: [.macOS(.v14)],
    products: [.executable(name: "FlowClearProbe", targets: ["FlowClearProbe"])],
    targets: [
        .target(name: "HTTrailCore", swiftSettings: [.swiftLanguageMode(.v5)]),
        .target(name: "PurelineCapture", dependencies: ["HTTrailCore"], swiftSettings: [.swiftLanguageMode(.v5)]),
        .executableTarget(name: "FlowClearProbe", dependencies: ["HTTrailCore", "PurelineCapture"], swiftSettings: [.swiftLanguageMode(.v5)]),
        .testTarget(name: "ClearRegressionTests", dependencies: ["HTTrailCore", "PurelineCapture"], swiftSettings: [.swiftLanguageMode(.v5)])
    ])
''')
    env = os.environ.copy()
    temporary = work / "temporary"
    temporary.mkdir()
    env["TMPDIR"] = str(temporary) + "/"
    scratch = work / "swift-build"
    common = ["--package-path", str(fixture), "--scratch-path", str(scratch)]
    result = {"phase": args.phase, "product_source": str(source), "inputs": inputs,
              "scope": "Four exact product files and four unchanged policy constants in a focused macOS fixture; full five files iOS typechecked; not a full HTTrailCore or app build",
              "network": "No application network operations; no package dependencies",
              "swift_language_mode": 5, "commands": [], "status": "INCOMPLETE"}
    report = evidence / "result.json"
    try:
        build = execute(["/usr/bin/xcrun", "swift", "build", "--build-tests", *common], fixture, env, evidence / "build.log")
        result["commands"].append(build)
        if build["exit_code"]:
            raise RuntimeError("Focused native fixture failed to build")
        binary_dir = subprocess.check_output(["/usr/bin/xcrun", "swift", "build", "--show-bin-path", *common],
                                             cwd=fixture, env=env, text=True, timeout=15).strip()
        probe = Path(binary_dir) / "FlowClearProbe"
        assert probe.is_file()
        env["FLOW_CLEAR_PROBE"] = str(probe)
        command = ["/usr/bin/xcrun", "swift", "test", "--skip-build", *common]
        if args.phase == "baseline":
            command += ["--filter", "FlowClearProcessTests.*testSeparateProcessesClear"]
        tests_result = execute(command, fixture, env, evidence / "tests.log")
        result["commands"].append(tests_result)
        text = (evidence / "tests.log").read_text()
        counts = re.findall(r"Executed (\d+) tests?, with (\d+) failures?", text)
        if not counts:
            raise RuntimeError("No terminal XCTest count in native log")
        count, failures = map(int, counts[-1])
        result["tests"] = {"executed": count, "failures": failures, "exit_code": tests_result["exit_code"],
                           "process_proofs": [line for line in text.splitlines() if line.startswith("PROCESS_")]}
        if args.phase == "baseline":
            assert count == 2 and failures == 2 and tests_result["exit_code"] != 0
            assert len(result["tests"]["process_proofs"]) == 2
            result["status"] = "EXPECTED_BASELINE_DEFECTS_CONFIRMED"
        else:
            assert count == 20 and failures == 0 and tests_result["exit_code"] == 0
            ios = work / "ios-typecheck"
            ios.mkdir()
            sdk = subprocess.check_output(["/usr/bin/xcrun", "--sdk", "iphoneos", "--show-sdk-path"], text=True).strip()
            flags = ["-swift-version", "5", "-sdk", sdk, "-target", "arm64-apple-ios17.0",
                     "-application-extension", "-module-cache-path", str(ios / "module-cache")]
            module = execute(["/usr/bin/xcrun", "swiftc", *flags, "-parse-as-library", "-emit-module",
                              "-module-name", "HTTrailCore", "-emit-module-path", str(ios / "HTTrailCore.swiftmodule"),
                              *[str(source / path) for path in CORE]], ios, env, evidence / "ios-core.log")
            result["commands"].append(module)
            if module["exit_code"]:
                raise RuntimeError("Changed core source iOS module check failed")
            capture = execute(["/usr/bin/xcrun", "swiftc", *flags, "-typecheck", "-I", str(ios),
                               *[str(source / path) for path in CAPTURE]], ios, env, evidence / "ios-capture.log")
            result["commands"].append(capture)
            if capture["exit_code"]:
                raise RuntimeError("Changed capture source iOS extension check failed")
            result["status"] = "PASS_FOCUSED_NATIVE_AND_IOS_TYPECHECK"
    finally:
        result["harness_sha256"] = sha(Path(__file__))
        report.write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps({key: result[key] for key in ["status", "phase", "tests"] if key in result}))


if __name__ == "__main__":
    main()
