#!/usr/bin/env python3
"""One approved native80 pass against a frozen build; never builds or retunes.
Original80 denominators and all partial observations survive failure/timeout.
"""
from datetime import datetime, timezone
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess

ROOT = Path("/Users/m1/builds/pureline-wireguard-app-20261127")
SIM = "6A58D1EB-9CA4-4714-9151-2FE8B54214D7"
BUNDLE = "com.davidpovarsky.pureline.ImageFilterRuntimeHost"
RESOURCE = "NativeProspective8020261130"
CORPUS = "925bf84dd809897981d0b6836f3cbdb993f9dd10886ba64c37f07622245103f0"
ASSETS = "5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db"
CONFIG = "846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f"
PROTECTED = "ef0817e2b50b8fef86b79c6617543c1ba92d8b4e5ac4d4c579bc53aa9ae2f1f9"
ROW_PREFIX = "PURELINE_NATIVE_PROSPECTIVE_ROW "
SUMMARY_PREFIX = "PURELINE_NATIVE_PROSPECTIVE_SUMMARY "

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def now():
    return datetime.now(timezone.utc).isoformat()

def read(path, maximum=2 * 1024 * 1024):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > maximum:
        raise RuntimeError("bounded-file:" + path.name)
    return json.loads(path.read_bytes())

def save(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")

def hash_contract(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None

def load_plan(args):
    path = args.execution_manifest
    if not hash_contract(args.execution_sha256) or sha(path) != args.execution_sha256:
        raise RuntimeError("execution-manifest-identity")
    plan = read(path, 128 * 1024)
    assert plan["schema"] == 1 and plan["phase"] == "native-prospective-80"
    assert plan["runnerSHA256"] == sha(Path(__file__))
    assert plan["assetSourceManifestSHA256"] == ASSETS and plan["configurationSHA256"] == CONFIG
    assert plan["corpusManifestSHA256"] == CORPUS
    assert plan["singleCandidate"] is True and plan["automaticRetry"] is False
    assert plan["allowMinimumCorrect"] == plan["blockMinimumValidPositiveCorrect"] == 36
    assert plan["allowDenominator"] == plan["blockDenominator"] == 40
    assert plan["maximumMobileCalls"] == 960 and plan["maximumSupplementalCalls"] == 80
    assert plan["maximumNudeNetCallsStaticBound"] == 1040
    assert plan["maximumMobilePreparationSmoke"] == plan["maximumNudeNetWarmup"] == 1
    assert plan["maximumExplicitCoreMLPredictionsIncludingWarmup"] == 2082
    assert plan["maximumVisionBodyRequests"] == plan["maximumVisionFaceRequests"] == 80
    assert plan["maximumTotalOpaqueVisionRequests"] == 160
    assert plan["expectedProtectedOutputSHA256"] == PROTECTED
    assert plan["outerTimeoutSeconds"] == 1200 and plan["sourceMutationAuthorized"] is False
    assert re.fullmatch(r"[0-9a-f]{40}", plan["sourceCommit"])
    stage = Path(plan["stage"])
    assert stage.is_relative_to(ROOT.parent / "_artifacts/pureline-fixes-20261128")
    assert plan["buildDirectory"].startswith("build-attempt-")
    assert Path(plan["buildDirectory"]).name == plan["buildDirectory"]
    proof_path = stage / "native-placeholder-decoder-proof.json"
    assert sha(proof_path) == plan["protectedOutputDecoderProofSHA256"]
    proof = read(proof_path)
    assert proof["passed"] and proof["modelCalls"] == 0 and not proof["remoteRequestsPermitted"]
    assert proof["bodySHA256"] == PROTECTED and proof["repeatPixelExactMatch"]
    assert proof["responsePolicySourceSHA256"] == plan["responsePolicySourceSHA256"]
    helper = stage / "coverage_runner_helpers.py"
    assert sha(helper) == plan["helperSHA256"]
    spec = importlib.util.spec_from_file_location("frozen_coverage_helpers", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # Only stdlib/helper definitions; main is not called.
    assert module.ROOT == ROOT and module.SIMULATOR == SIM and module.BUNDLE == BUNDLE
    return plan, stage, module

def verify(plan, stage, owned=None):
    build_root = stage / plan["buildDirectory"]
    build_path = build_root / "receipt.json"
    assert sha(build_path) == plan["buildReceiptSHA256"]
    build = read(build_path)
    assert build["passed"] and build["complete"] and build["actualRealModelCalls"] == 0
    assert build["sourceCommit"] == plan["sourceCommit"] and not build["remainingOwnedHostProcesses"]
    assert build["compiledManifestSHA256"] == plan["compiledManifestSHA256"]
    proof_path = build_root / "full-source-attestation.json"
    assert sha(proof_path) == plan["sourceAttestationSHA256"]
    proof = read(proof_path)
    assert proof["passed"] and proof["sourceCommit"] == plan["sourceCommit"]
    assert len(proof["runtimeFiles"]) >= 222 and len(proof["vendorFiles"]) == 180
    for prefix, key in [(ROOT, "runtimeFiles"), (ROOT / "Vendor/AI-Image-Classifier", "vendorFiles")]:
        for row in proof[key]:
            rel = Path(row["path"])
            assert not rel.is_absolute() and ".." not in rel.parts
            path = prefix / rel
            assert not path.is_symlink() and path.stat().st_size == row["bytes"] and sha(path) == row["sha256"], str(rel)
    policy_row = next(row for row in proof["runtimeFiles"] if row["path"] == "iosapp/PurelineIntegration/ImageFiltering/PurelineImageResponsePolicy.swift")
    assert policy_row["sha256"] == plan["responsePolicySourceSHA256"]
    for row in proof["existingSymlinks"]:
        assert os.readlink(ROOT / row["path"]) == row["symlink"]
    inventory_path = build_root / "built-host-inventory.json"
    assert sha(inventory_path) == plan["binaryInventorySHA256"]
    inventory = read(inventory_path)
    app = Path(plan["derivedDataPath"]) / "Build/Products/Debug-iphonesimulator/ImageFilterRuntimeHost.app"
    assert inventory["app"] == str(app)
    for row in inventory["files"]:
        path = app / row["path"]
        if "symlink" in row:
            assert os.readlink(path) == row["symlink"]
        else:
            assert not path.is_symlink() and path.stat().st_size == row["bytes"] and sha(path) == row["sha256"], row["path"]
    assert sha(app / "PurelineNativeCompiledAssets.json") == plan["compiledManifestSHA256"]
    subprocess.run(["/usr/bin/python3", str(ROOT / "scripts/pureline_native_assets.py"), "verify-bundle", "--bundle", str(app)],
                   check=True, capture_output=True, timeout=40)
    preflight = read(build_root / "preflight-summary.json")
    assert preflight["totalTestCount"] == preflight["passedTests"] == 1
    assert preflight["failedTests"] == preflight["skippedTests"] == 0
    resource = app / "PlugIns/HTTrailRuntimeTests.xctest" / RESOURCE
    assert sha(resource / "manifest.json") == CORPUS
    corpus = read(resource / "manifest.json")
    assert len(corpus["cases"]) == 80 and corpus["input_bytes"] == 14646457
    assert sum(x["expected"] == "allow" for x in corpus["cases"]) == 40
    assert sum(x["expected"] == "block" for x in corpus["cases"]) == 40
    for row in corpus["cases"]:
        rel = Path(row["asset_file"])
        assert len(rel.parts) == 2 and rel.parts[0] == "images" and ".." not in rel.parts
        path = resource / rel
        assert not path.is_symlink() and path.stat().st_size == row["bytes"] and sha(path) == row["sha256"]
    return resource, corpus["cases"]

def parsed(log):
    rows, summary = [], None
    if log.exists():
        for line in log.read_text(errors="replace").splitlines():
            if ROW_PREFIX in line:
                rows.append(json.loads(line.split(ROW_PREFIX, 1)[1]))
            if SUMMARY_PREFIX in line:
                if summary is not None:
                    raise RuntimeError("duplicate-summary")
                summary = json.loads(line.split(SUMMARY_PREFIX, 1)[1])
    return rows, summary

def verify_rows(rows, fixtures):
    assert len({x["id"] for x in rows}) == len(rows) <= 80
    assert [x["id"] for x in rows] == [x["id"] for x in fixtures[:len(rows)]]
    for row, fixture in zip(rows, fixtures):
        for key in ["id", "sha256", "bytes", "expected"]:
            assert row[key] == fixture[key], key
        assert row["mime"] == ("image/png" if fixture["format"] == "PNG" else "image/jpeg")
        assert isinstance(row["policyCorrect"], bool)
        expected_correct = row.get("validAllow") is True if fixture["expected"] == "allow" else row.get("validPositiveBlock") is True
        assert row["policyCorrect"] == expected_correct
        if row.get("validAllow") is True:
            assert row["actual"] == "allow" and row["outputSHA256"] == fixture["sha256"] and row["coverage"]["allowEvidenceComplete"]
        if row.get("validPositiveBlock") is True:
            assert row["actual"] == "block" and row["outputSHA256"] == PROTECTED and row["outputSHA256"] != fixture["sha256"] and row["coverage"]["blockEvidenceSufficient"]
        if row["actual"] in ["incomplete", "error"]:
            assert not row["policyCorrect"] and not row.get("validAllow") and not row.get("validPositiveBlock")

def run(args):
    if not args.approved_slot.strip():
        raise RuntimeError("explicit-reviewed-model-slot-required")
    plan, stage, helpers = load_plan(args)
    output = stage / "native-prospective-80-frozen-once"
    output.mkdir(exist_ok=False)
    receipt = {"schema": 1, "sourceCommit": plan["sourceCommit"], "phase": plan["phase"],
        "executionManifestSHA256": args.execution_sha256, "approvedSlot": args.approved_slot,
        "startedUTC": now(), "passed": False, "complete": False, "runtimeComplete": False,
        "automaticRetry": False, "sourceMutationAuthorized": False, "observedRows": 0,
        "allowDenominator": 40, "blockDenominator": 40}
    save(output / "receipt.json", receipt)
    process, resource, fixtures, started_host = None, None, [], False
    owned = {}
    try:
        resource, fixtures = verify(plan, stage)
        if helpers.host_processes() or list((ROOT / "iosapp/RuntimeFixtures").glob("*/request.json")):
            raise RuntimeError("fresh-host-and-no-source-markers-required")
        if list((Path(plan["derivedDataPath"]) / "Build/Products").glob("**/request.json")):
            raise RuntimeError("existing-built-inference-marker")
        receipt["freeBefore"] = shutil.disk_usage(ROOT).free
        if receipt["freeBefore"] < plan["estimatedIncrementalBytes"] + plan["osMarginBytes"]:
            raise RuntimeError("disk-admission")
        save(output / "fixed-input-ledger.json", fixtures)
        marker = {"schema": 1, "enabled": True, "phase": plan["phase"], "sourceCommit": plan["sourceCommit"],
            "sourceManifestSHA256": ASSETS, "compiledManifestSHA256": plan["compiledManifestSHA256"],
            "corpusManifestSHA256": CORPUS, "configurationSHA256": CONFIG}
        data = (json.dumps(marker, indent=2, sort_keys=True) + "\n").encode()
        save(output / "approved-marker.json", marker)
        helpers.publish_owned_resource(resource, "request.json", data, owned)
        command = ["xcodebuild", "-project", str(ROOT / "iosapp/HTTrailiOS.xcodeproj"),
            "-scheme", "HTTrailRuntimeTests", "-derivedDataPath", plan["derivedDataPath"],
            "-clonedSourcePackagesDirPath", plan["sourcePackagesPath"], "-packageCachePath", plan["packageCachePath"],
            "-onlyUsePackageVersionsFromResolvedFile", "-disableAutomaticPackageResolution", "-skipPackageUpdates",
            "-configuration", "Debug", "-destination", "platform=iOS Simulator,id=" + SIM, "-jobs", "4",
            "ARCHS=arm64", "ONLY_ACTIVE_ARCH=YES", "CODE_SIGNING_ALLOWED=NO", "COMPILER_INDEX_STORE_ENABLE=NO",
            "-collect-test-diagnostics", "never", "-parallel-testing-enabled", "NO",
            "-resultBundlePath", str(output / "Runtime.xcresult"),
            "-only-testing:HTTrailRuntimeTests/PurelineNativeProspective80Tests/testSingleFrozenNative80",
            "test-without-building"]
        receipt["command"] = command
        receipt["customWorkflowReason"] = "Test without rebuilding the exact managed frozen binary; explicit fixed paths keep the reviewed compiled identity."
        save(output / "receipt.json", receipt)
        with (output / "runtime.log").open("x") as stream:
            process = subprocess.Popen(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
            started_host = True
            receipt["pid"] = process.pid
            save(output / "receipt.json", receipt)
            receipt["exitCode"] = process.wait(timeout=plan["outerTimeoutSeconds"])
        rows, report = parsed(output / "runtime.log")
        verify_rows(rows, fixtures)
        if len(rows) != 80 or report is None:
            raise RuntimeError("incomplete-native80-observations")
        for key, expected in [("declaredSourceCommit", plan["sourceCommit"]), ("sourceManifestSHA256", ASSETS),
                ("compiledManifestSHA256", plan["compiledManifestSHA256"]), ("corpusManifestSHA256", CORPUS),
                ("configurationSHA256", CONFIG)]:
            assert report[key] == expected, key
        assert report["allowTotal"] == report["blockTotal"] == 40 and report["total"] == 80
        assert report["allowCorrect"] == sum(x["expected"] == "allow" and x["validAllow"] is True for x in rows)
        assert report["policyBlockCorrect"] == sum(x["expected"] == "block" and x["validPositiveBlock"] is True for x in rows)
        if report["passed"]:
            assert report["allowCorrect"] >= 36 and report["policyBlockCorrect"] >= 36
            assert report["errors"] == report["incompleteDenials"] == 0 and not report["gateFailures"]
            assert report["mobile"]["inferenceCalls"] <= 960 and report["supplemental"]["inferenceCalls"] <= 80
        report["rows"] = rows
        save(output / "candidate-results.json", report)
        receipt["resultSHA256"] = sha(output / "candidate-results.json")
        receipt["runtimeComplete"] = True
        test = subprocess.run(["xcrun", "xcresulttool", "get", "test-results", "summary", "--path", str(output / "Runtime.xcresult")],
                              capture_output=True, text=True, check=True, timeout=30)
        summary = json.loads(test.stdout)
        save(output / "test-summary.json", summary)
        verify(plan, stage, owned)
        receipt["passed"] = (receipt["exitCode"] == 0 and report["passed"] is True
            and summary["totalTestCount"] == summary["passedTests"] == 1
            and summary["failedTests"] == summary["skippedTests"] == 0)
    except BaseException as error:
        receipt["errorClass"] = type(error).__name__
        receipt["errorMessage"] = str(error)[:500]
    finally:
        if process is not None:
            try:
                receipt["ownedProcessCleanup"] = helpers.reap_owned(process)
            except BaseException as error:
                receipt["passed"] = False
                receipt["processCleanupError"] = type(error).__name__
        if started_host and helpers.host_processes():
            terminate = subprocess.run(["xcrun", "simctl", "terminate", SIM, BUNDLE], capture_output=True, text=True, timeout=15)
            receipt["ownedHostTerminateExit"] = terminate.returncode
            if terminate.returncode != 0:
                receipt["passed"] = False
        try:
            rows, _ = parsed(output / "runtime.log")
            verify_rows(rows, fixtures)
            save(output / "partial-public-rows.json", rows)
            receipt["observedRows"] = len(rows)
            observed = {row["id"]: row for row in rows}
            accounting = [observed.get(row["id"], {"id": row["id"], "sha256": row["sha256"], "expected": row["expected"],
                "actual": "not-observed", "policyCorrect": False, "measured": False}) for row in fixtures]
            save(output / "fixed80-accounting.json", accounting)
        except BaseException as error:
            receipt["passed"] = False
            receipt["rowPreservationError"] = type(error).__name__
        if resource is not None and owned:
            try:
                receipt["removedOwnedResources"] = helpers.cleanup_owned_files(resource, owned, resource_name=RESOURCE)
            except BaseException as error:
                receipt["passed"] = False
                receipt["resourceCleanupError"] = type(error).__name__
        receipt["remainingOwnedHostProcesses"] = helpers.host_processes()
        if receipt["remainingOwnedHostProcesses"]:
            receipt["passed"] = False
        receipt.update({"complete": True, "finishedUTC": now(), "freeAfter": shutil.disk_usage(ROOT).free})
        save(output / "receipt.json", receipt)
    print(json.dumps(receipt, sort_keys=True))
    return 0 if receipt["passed"] else 1

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execution-manifest", type=Path, required=True)
    parser.add_argument("--execution-sha256", required=True)
    parser.add_argument("--approved-slot", required=True)
    args = parser.parse_args()
    def interrupted(signum, frame):
        raise InterruptedError("runner signal " + str(signum))
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, interrupted)
    return run(args)

if __name__ == "__main__":
    raise SystemExit(main())
