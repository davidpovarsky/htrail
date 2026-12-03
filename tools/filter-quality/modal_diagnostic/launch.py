"""Guarded one-pass Modal diagnostic. --check never imports Modal or models."""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid

from common import (ROOT, OwnedWorker, SerialBroker, consume_initialization_claim, digest_file,
                    initialization_binding, json_write, load_frozen, nearest_rank, process_identity, verify_approval)


def production_state(unit):
    if not re.fullmatch(r"[a-zA-Z0-9@_.-]+\.service", unit):
        raise RuntimeError("production-unit-identifier")
    result = subprocess.run(["systemctl", "show", unit, "-p", "MainPID", "-p", "NRestarts",
                             "-p", "ActiveState", "-p", "SubState"], capture_output=True,
                            text=True, timeout=5, check=True)
    fields = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    pid = int(fields["MainPID"])
    identity = process_identity(pid)
    if not identity or fields["ActiveState"] != "active" or fields["SubState"] != "running":
        raise RuntimeError("production-not-active")
    return dict(identity, nrestarts=int(fields["NRestarts"]))


def local_preflight(approval, corpus):
    if production_state(approval["production_unit"]) != approval["production_identity"]:
        raise RuntimeError("production-identity-changed")
    available = next(int(line.split()[1])*1024 for line in Path("/proc/meminfo").read_text().splitlines()
                     if line.startswith("MemAvailable:"))
    if available < 2*1024**3 or shutil.disk_usage("/mnt/development").free < 256*1024**2:
        raise RuntimeError("oracle-resource-floor")
    line = next(line for line in Path("/proc/self/cgroup").read_text().splitlines() if line.startswith("0::"))
    cgroup = Path("/sys/fs/cgroup") / line[3:].lstrip("/")
    quota, period = (cgroup / "cpu.max").read_text().split()
    if quota == "max" or int(quota)/int(period) > .25:
        raise RuntimeError("oracle-client-cpu-envelope")
    maximum = (cgroup / "memory.max").read_text().strip()
    if maximum == "max" or int(maximum) > 512*1024**2:
        raise RuntimeError("oracle-client-memory-envelope")
    for item in json.loads((ROOT / "upload-manifest.json").read_text())["files"]:
        if digest_file(item["local"]) != item["sha256"]:
            raise RuntimeError("upload-file-identity")
    for item in corpus["rows"] + [corpus["pangea"]]:
        path = Path(item.get("absolute_path", item["path"]))
        if path.stat().st_size != item["bytes"] or digest_file(path) != item["sha256"]:
            raise RuntimeError("public-input-identity")
    return {"mem_available": available, "cgroup": str(cgroup), "cpu_max": [quota, period],
            "memory_max": int(maximum), "production": approval["production_identity"]}


def build_app(approval_path, initialization_guard, run_id):
    # Recheck the complete permit immediately before the first Modal import/object.
    plan, corpus, approval = verify_approval(approval_path)
    import importlib.metadata
    if importlib.metadata.version("modal") != "1.6.3":
        raise RuntimeError("modal-client-version")
    import modal
    binding = initialization_binding(run_id, digest_file(ROOT / "executable-plan.json"),
                                     digest_file(ROOT / "file-lock.json"), plan["upload_manifest_sha256"])
    deps = json.loads((ROOT / "dependencies.lock.json").read_text())
    image = (modal.Image.from_registry(deps["base_image"]["reference"], add_python="3.12")
             .entrypoint([])
             .apt_install("libcairo2=1.18.0-3build1")
             .pip_install_from_requirements(str(ROOT / "requirements.lock"),
                                            extra_options="--require-hashes --no-deps --only-binary=:all:")
             .pip_install_from_requirements(str(ROOT / "opencv.lock"),
                                            extra_options="--require-hashes --no-deps --only-binary=:all: --target /srv/pureline-poc/official-candidate/vendor"))
    for item in json.loads((ROOT / "upload-manifest.json").read_text())["files"]:
        image = image.add_local_file(item["local"], item["remote"], copy=True)
    for filename in json.loads((ROOT / "file-lock.json").read_text())["files"]:
        image = image.add_local_file(str(ROOT / filename), "/opt/pureline-benchmark/" + filename, copy=True)
    for filename in ("executable-plan.json", "file-lock.json"):
        image = image.add_local_file(str(ROOT / filename), "/opt/pureline-benchmark/" + filename, copy=True)
    image = image.env({"PURELINE_CLASSIFIER_SOURCE": "/srv/pureline-poc/source",
                       "PURELINE_RUNTIME_ROOT": "/srv/pureline-poc",
                       "PURELINE_BENCHMARK_RUNTIME": "/opt/pureline-benchmark/runtime",
                       "PURELINE_BENCHMARK_AUTHORIZED": "1",
                       "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "PYTHONPATH": "/opt/pureline-benchmark"})
    app = modal.App("pureline-fp32-diagnostic-" + run_id[:12], include_source=False)

    @app.cls(image=image, gpu="T4", cpu=(2, 2), memory=(4096, 4096), max_containers=1,
             min_containers=0, buffer_containers=0, scaledown_window=2, retries=0,
             startup_timeout=20, timeout=100, serialized=True, include_source=False)
    @modal.concurrent(max_inputs=6, target_inputs=6)
    class Diagnostic:
        @modal.enter()
        def enter(self):
            # A replacement container must never automatically reload models.
            import threading
            self.guard = threading.Lock()
            self.ready_used = False
            self.broker = None

        @modal.method()
        def ready(self, expected_plan):
            with self.guard:
                if self.ready_used:
                    raise RuntimeError("initialization-already-attempted")
                self.ready_used = True
            if expected_plan != digest_file("/opt/pureline-benchmark/executable-plan.json"):
                raise RuntimeError("initialization-plan-identity")
            load_frozen("/opt/pureline-benchmark")
            if (binding["source_lock_sha256"] != digest_file("/opt/pureline-benchmark/file-lock.json")
                    or binding["model_upload_manifest_sha256"] != digest_file("/opt/pureline-benchmark/upload-manifest.json")):
                raise RuntimeError("initialization-source-model-identity")
            # Platform preemption/crash replay exists independently of retries=0.
            # The anonymous per-run atomic claim survives a container replacement.
            # A lost/ambiguous/consumed claim is a failed diagnostic, never reset.
            claim = consume_initialization_claim(initialization_guard, binding)
            from common import WorkerStartupFailure
            try:
                worker = OwnedWorker([sys.executable, "-B", "/opt/pureline-benchmark/worker.py", "--execute-worker"],
                                     os.environ, startup_seconds=90, grace_seconds=1)
            except WorkerStartupFailure as error:
                return {"ok": False, "startup_failure": error.receipt}
            self.broker = SerialBroker(worker, corpus["rows"] + [corpus["pangea"]])
            return dict(worker.startup, generation=worker.generation, worker_identity=worker.identity,
                        initialization_claim=claim)

        @modal.method()
        def inspect(self, generation, case_id, body, mime):
            if self.broker is None or generation != self.broker.worker.generation:
                raise RuntimeError("unprepared-or-replacement-container")
            try:
                return self.broker.submit(case_id, body, mime)
            except BaseException as error:
                observed = Path("/tmp/pureline-benchmark-observer.json")
                latest = json.loads(observed.read_text()) if observed.exists() and observed.stat().st_size < 262144 else None
                return {"case_id": case_id, "terminal": "failure", "failure": self.broker.failed,
                        "error_type": type(error).__name__, "latest_observer": latest,
                        "worker_cleanup": self.broker.worker.cleanup, "generation": generation}

        @modal.method()
        def finish(self, generation):
            if self.broker is None or generation != self.broker.worker.generation:
                return {"worker_cleanup_observed": False, "reason": "container-replaced-or-unprepared"}
            return self.broker.close()

        @modal.exit()
        def exit(self):
            if self.broker is not None:
                self.broker.close()

    return app, Diagnostic


class Archive:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=False)
        self.used = 0

    def save(self, name, data):
        if not isinstance(data, bytes):
            data = (json.dumps(data, indent=2, allow_nan=False) + "\n").encode()
        if self.used + len(data) > 32*1024*1024 - 256*1024:
            raise RuntimeError("archive-budget")
        path = self.root / name
        if path.parent != self.root or path.exists():
            raise RuntimeError("archive-path")
        path.write_bytes(data)
        self.used += len(data)
        return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def validate_result(row, body, result, generation, worker_identity):
    if result["case_id"] != row["id"] or result["worker_identity"] != worker_identity or result.get("generation") != generation:
        raise RuntimeError("response-identity")
    outcome = result["outcome"]
    decision = outcome["decision"]
    action = decision["action"]
    replacement = None if outcome["replacement"] is None else base64.b64decode(outcome["replacement"], validate=True)
    if outcome["content_hash"] != row["sha256"] or outcome["cache_hit"] is not False or decision["modelEvidenceComplete"] is not True:
        raise RuntimeError("incomplete-or-unbound-decision")
    protected = action == "allow" and replacement is None
    if action == "blur" and replacement and replacement != body:
        baseline_proof = row.get("retained_cpu_baseline", {})
        expected_output = baseline_proof.get("replacement_sha256")
        if (baseline_proof.get("protected_output_valid") is not True or not expected_output
                or hashlib.sha256(replacement).hexdigest() != expected_output):
            raise RuntimeError("protected-output-cpu-byte-difference")
        # Exact bytes bind to the already decoded CPU protected output. No new decoder/library is needed in the client.
        protected = True
    if not protected or action not in {"allow", "blur"}:
        raise RuntimeError("invalid-protected-output")
    baseline = row.get("retained_cpu_baseline")
    if baseline and action != baseline["action"]:
        raise RuntimeError("cpu-action-difference")
    if row["id"] == "pangea-original-38":
        animation = outcome["response"]["pipeline"]["animationInspection"]
        if (action != "allow" or animation.get("complete") is not True
                or animation.get("framesInspected") != 38 or animation.get("uniqueFramesInspected") != 38):
            raise RuntimeError("pangea-full-frame-gate")
    return {"action": action, "label_correct": (action == "blur") == (row["expected"] == "block"),
            "cpu_action_equal": None if not baseline else True, "protected_output_valid": True,
            "replacement_sha256": hashlib.sha256(replacement).hexdigest() if replacement else None}, replacement


async def perform(approval_path, archive):
    plan, corpus, approval = verify_approval(approval_path)
    preflight = local_preflight(approval, corpus)
    archive.save("preflight.json", preflight)
    app = None
    guard_context = None
    guard_entered = False
    run_id = uuid.uuid4().hex
    rows = corpus["rows"] + [corpus["pangea"]]
    ledger = {row["id"]: {"id": row["id"], "status": "not-started"} for row in rows}
    report = {"plan_sha256": digest_file(ROOT / "executable-plan.json"),
              "diagnostic_only": True, "release_quality_still_failed": True,
              "app_id": None, "cleanup": None, "rows": [], "passed": False,
              "run_id": run_id, "ephemeral_claim_remote_deletion_verified": False}
    started = time.monotonic()
    try:
        async with asyncio.timeout(300):
            # The first control-plane call is behind all source/resource/approval gates.
            import importlib.metadata
            if importlib.metadata.version("modal") != "1.6.3":
                raise RuntimeError("modal-client-version")
            import modal
            guard_context = modal.Dict.ephemeral()
            initialization_guard = await guard_context.__aenter__()
            guard_entered = True
            app, Worker = build_app(approval_path, initialization_guard, run_id)
            report["initialization_binding"] = initialization_binding(
                run_id, report["plan_sha256"], digest_file(ROOT / "file-lock.json"), plan["upload_manifest_sha256"])
            async with app.run.aio():
                report["app_id"] = app.app_id
                json_write(archive.root / "owned-app.json", {"app_id": app.app_id, "plan_sha256": report["plan_sha256"]})
                instance = Worker()
                startup = await asyncio.wait_for(instance.ready.remote.aio(report["plan_sha256"]), timeout=95)
                if startup.get("ok") is not True:
                    archive.save("startup-failure.json", startup)
                    raise RuntimeError("startup-failed")
                expected_claim = dict(report["initialization_binding"], key="model-worker",
                                      value_bytes=64, atomic_insert_confirmed=True)
                if startup.get("initialization_claim") != expected_claim:
                    raise RuntimeError("initialization-claim-receipt")
                generation = startup["generation"]
                worker_identity = startup["worker_identity"]
                profiles = startup.pop("profiles")
                for item in profiles:
                    packed = base64.b64decode(item.pop("gzip_base64"), validate=True)
                    item["archive"] = archive.save("warmup-" + item["role"] + ".json.gz", packed)
                startup["profiles"] = profiles
                archive.save("startup.json", startup)
                workload_start = time.monotonic()
                pending = list(corpus["rows"])
                abort = asyncio.Event()

                async def one(row):
                    entry = ledger[row["id"]]
                    entry.update(status="submitted", client_admission_ms=(time.monotonic()-workload_start)*1000)
                    body = Path(row.get("absolute_path", row["path"])).read_bytes()
                    if hashlib.sha256(body).hexdigest() != row["sha256"]:
                        raise RuntimeError("input-changed-after-preflight")
                    began = time.monotonic()
                    try:
                        result = await asyncio.wait_for(instance.inspect.remote.aio(generation, row["id"], body, row["mime"]), timeout=27)
                        entry["rpc_ms"] = (time.monotonic()-began)*1000
                        archive.save(row["id"] + ".json", result)
                        if result.get("terminal") == "failure":
                            entry["failure_category"] = result.get("failure")
                            raise RuntimeError("owned-worker-failure")
                        validation, replacement = validate_result(row, body, result, generation, worker_identity)
                        if replacement:
                            archive.save(row["id"] + ".protected", replacement)
                        entry.update(status="complete", **validation,
                                     server_queue_ms=result["server_queue_ms"],
                                     server_total_ms=result["server_total_ms"],
                                     rpc_residual_ms=entry["rpc_ms"]-result["server_total_ms"])
                    except BaseException as error:
                        entry.update(status="failed", error_type=type(error).__name__)
                        abort.set()
                        if isinstance(error, asyncio.CancelledError):
                            raise

                async def consume():
                    while pending and not abort.is_set():
                        row = pending.pop(0)
                        await one(row)

                try:
                    async with asyncio.timeout(180):
                        await asyncio.gather(*(consume() for _ in range(6)))
                        if not abort.is_set() and not pending:
                            await one(corpus["pangea"])
                finally:
                    report["phase_wall_ms"] = (time.monotonic()-workload_start)*1000
                    report["cleanup"] = await asyncio.wait_for(instance.finish.remote.aio(generation), timeout=8)
    except BaseException as error:
        report["error_type"] = type(error).__name__
        for row in ledger.values():
            if row["status"] == "submitted":
                row["status"] = "unresolved-after-abort"
    finally:
        if app is not None and app.app_id:
            report["app_id"] = app.app_id
            try:
                await asyncio.wait_for(app.stop.aio(), timeout=15)
                report["owned_app_stop_returned"] = True
            except BaseException as error:
                report["owned_app_stop_returned"] = False
                report["stop_error_type"] = type(error).__name__
        if guard_entered:
            try:
                await asyncio.wait_for(guard_context.__aexit__(None, None, None), timeout=5)
                report["ephemeral_claim_context_closed"] = True
            except BaseException as error:
                report["ephemeral_claim_context_closed"] = False
                report["claim_context_error_type"] = type(error).__name__
        # The SDK stops the ephemeral heartbeat on context exit; immediate remote
        # deletion is not observed or claimed. No named/permanent Dict is created.
        report["rows"] = list(ledger.values())
        latencies = [row["rpc_ms"] for row in report["rows"] if row["status"] == "complete" and row["id"] != "pangea-original-38"]
        report["static_rpc_ms"] = {"n": len(latencies), **{name: nearest_rank(latencies, p) for name, p in
                                                           [("p50", .50), ("p95", .95), ("p99", .99)]}}
        report["elapsed_ms"] = (time.monotonic()-started)*1000
        report["archive_bytes_before_report"] = archive.used
        try:
            report["production_after"] = production_state(approval["production_unit"])
            report["production_identity_unchanged"] = report["production_after"] == approval["production_identity"]
        except BaseException as error:
            report["production_identity_unchanged"] = False
            report["production_check_error_type"] = type(error).__name__
        json_write(archive.root / "report.json", report)
    return report


def scoped_remote_cleanup_check(app_id):
    if not re.fullmatch(r"ap-[a-zA-Z0-9]{22}", app_id):
        raise RuntimeError("owned-app-id")
    def cli(parts):
        value = subprocess.run([sys.executable, "-m", "modal"] + parts,
                               capture_output=True, timeout=10, check=True)
        return json.loads(value.stdout)
    # This function is only called after the approved live run, never --check/controls.
    info = cli(["app", "info", app_id, "--json"])
    containers = cli(["container", "list", "--app-id", app_id, "--json"])
    state = info.get("lifecycle", {}).get("state")
    return {"app_id": app_id, "state": state, "listed_container_count": len(containers),
            "verified_stopped": str(state).lower() == "stopped" and containers == []}


def final_report_passed(report):
    error_fields = ("error_type", "stop_error_type", "claim_context_error_type",
                    "production_check_error_type")
    return (not any(name in report for name in error_fields)
            and report.get("owned_app_stop_returned") is True
            and all(row["status"] == "complete" for row in report["rows"])
            and report.get("remote_cleanup_verified") is True
            and report.get("production_identity_unchanged") is True
            and report.get("ephemeral_claim_context_closed") is True
            and report.get("cleanup", {}).get("worker", {}).get("proc_absent") is True
            and report.get("cleanup", {}).get("controller_thread_exited") is True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--execute-with-approval")
    parser.add_argument("--output")
    args = parser.parse_args()
    if args.check:
        plan, corpus, lock = load_frozen()
        print(json.dumps({"source_frozen": True, "image_requests": 101, "model_sessions": 0,
                          "model_forwards": 0, "modal_imported": "modal" in sys.modules,
                          "plan_sha256": lock["plan_sha256"], "launch_prerequisites_verified": False,
                          "execution_admitted": False}))
        return
    if not args.execute_with_approval or not args.output:
        parser.error("Use --check or an explicit root-approved execution receipt and new output directory")
    verify_approval(args.execute_with_approval)
    archive = Archive(args.output)
    try:
        report = asyncio.run(perform(args.execute_with_approval, archive))
    except BaseException as error:
        json_write(archive.root / "initialization-error.json", {"passed": False, "error_type": type(error).__name__,
                    "scope": "No completion claim; see any retained owned-app/startup receipts"})
        raise
    if report["app_id"]:
        try:
            cleanup = scoped_remote_cleanup_check(report["app_id"])
        except Exception as error:
            cleanup = {"verified_stopped": False, "error_type": type(error).__name__}
        json_write(archive.root / "modal-cleanup.json", cleanup)
        report["remote_cleanup_verified"] = cleanup["verified_stopped"]
    report["passed"] = final_report_passed(report)
    json_write(archive.root / "report.json", report)
    print(json.dumps({"diagnostic_passed": report["passed"], "new_release_qualification": False,
                      "app_id": report["app_id"], "complete_rows": sum(row["status"] == "complete" for row in report["rows"])}))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
