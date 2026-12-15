#!/usr/bin/env python3
"""Prepare bindings and retained-tensor hashes only; never loads a model."""
import datetime
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import numpy as np

SOURCE = "e9d5cf55d26b743a44a2da9edfffd9900beade6d"
TREE = "7665a07a0a55bf633e0c3f34368c5e14c5bb2c5c"
ROOT = Path("/mnt/development/projects/agent-workspaces")
REPO = ROOT / "pureline-network-capacity-20261202-convcab85"
OLD = ROOT / "pureline-network-20261202-convcab85"
RUNTIME = ROOT / "pureline-runtime-20261201"
LAB = ROOT / "pureline-network-lab-20261202-convcab85"
CANDIDATE = REPO / "tools/filter-quality/capacity_http_candidate"


def sha(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def git(*args):
    return subprocess.check_output(["git", "-C", str(REPO), *args], text=True).strip()


def main():
    assert git("rev-parse", "HEAD") == SOURCE and git("rev-parse", "HEAD^{tree}") == TREE
    assert not git("diff", SOURCE, "--", "tools/filter-quality/downstream", "tools/filter-quality/runtime_contract.py",
                   "tools/filter-quality/runtime-contract.json")
    old = json.loads((OLD / "tools/filter-quality/managed_http_candidate/plan.json").read_text())
    stage = LAB / "capacity-http-02"
    stage.mkdir(exist_ok=False)
    (stage / ".storage-pin").write_text("/root/network; frozen capacity stage pending execution review; retain all receipts\n")
    config = Path(old["config"]).read_text().replace("max_parallel_images = 1", "max_parallel_images = 2")
    config = config.replace("process_workers = 1", "process_workers = 2")
    config = config.replace("max_concurrent_inference = 1", "max_concurrent_inference = 2")
    config = config.replace("cpu_thread_spinning = false", 'cpu_thread_spinning = false\nqualified_prompt_bank = "original"')
    config = "# Isolated Google two-worker capacity stage; no production activation.\n" + config
    (stage / "config.toml").write_text(config)
    (CANDIDATE / "config.toml").write_text(config)
    topology = {
        "at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "architecture": platform.machine(),
        "lscpu": json.loads(subprocess.check_output(["lscpu", "--json"], text=True)),
        "cpu_core_mapping": subprocess.check_output(["lscpu", "-e=CPU,CORE,SOCKET,NODE,ONLINE"], text=True),
        "siblings": {str(i): Path(f"/sys/devices/system/cpu/cpu{i}/topology/thread_siblings_list").read_text().strip() for i in range(4)},
        "selected": [0, 1], "memory_available": next(line for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemAvailable:")),
        "memory_pressure": Path("/proc/pressure/memory").read_text(), "disk": shutil.disk_usage(str(stage))._asdict(),
        "oracle_comparison": {"architecture": "aarch64", "cpu_model": "ARM Neoverse-N1", "physical_cores": 2,
            "logical_cpus": 2, "cpu_max": "150000 100000", "memory_max": 2147483648,
            "evidence": "Root authorized production capacity read 2026-12-02 17:06:48 UTC; child read-only lscpu via approved unprivileged DC route. This x86 stage does not establish ARM performance."}}
    assert topology["siblings"] == {"0": "0,2", "1": "1,3", "2": "0,2", "3": "1,3"}
    (CANDIDATE / "topology.json").write_text(json.dumps(topology, indent=2) + "\n")
    metadata = json.loads(Path(old["parity_manifest"]).read_text())
    assert sha(old["parity_manifest"]) == "6f1d4bf39ed0ddf8d7234a51eb67d222ff8f2b538af87bcfb04f3493b3a92540"
    assert sha(old["original_embeddings"]) == "a3b567c79d48cc95e22f5bba63a52dba4e0c233f92f67b66ebc0c9fa27795762"
    with np.load(old["original_embeddings"], allow_pickle=False) as archive:
        original = archive["original"].copy()
    assert original.shape == (46, 512) and original.dtype == np.float32
    bindings = [{"frame": i, "frame_png_sha256": metadata["rows"][i]["image_sha256"],
                 "tensor_sha256": metadata["rows"][i]["tensor_sha256"],
                 "embedding_sha256": hashlib.sha256(original[i].tobytes()).hexdigest()} for i in range(38)]
    files = {}
    for name, expected in old["files"].items():
        path = Path(name)
        if path.is_relative_to(OLD):
            continue
        assert sha(path) == expected, path
        if path == Path(old["config"]):
            continue
        files[str(path)] = expected
    for relative in git("ls-files", "tools/filter-quality/downstream").splitlines():
        if relative.endswith(".py"):
            path = REPO / relative
            assert hashlib.sha256(subprocess.check_output(["git", "-C", str(REPO), "show", SOURCE + ":" + relative])).hexdigest() == sha(path)
            files[str(path)] = sha(path)
    paths = [REPO / "tools/filter-quality" / name for name in (
        "runtime_contract.py", "runtime-contract.json", "managed_http_candidate/probe_managed_http.py",
        "no_spin_candidate/ort_attempt_audit.py")]
    paths += sorted(CANDIDATE.glob("*.py")) + [CANDIDATE / "controls.json", CANDIDATE / "config.toml",
        CANDIDATE / "yunet-controls.json", CANDIDATE / "topology.json", stage / "config.toml", RUNTIME / ".venv/bin/python",
        RUNTIME / "official-candidate/vendor/cv2/__init__.py", RUNTIME / "official-candidate/vendor/cv2/cv2.abi3.so"]
    for path in paths:
        files[str(path)] = sha(path)
    plan = {
        "schema": 1, "name": "final-source-two-worker-capacity-20261202", "owner": "/root/network",
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "source_base": SOURCE, "source_tree": TREE,
        "workspace": str(REPO), "candidate_attempts": 1, "qualified_prompt_bank": "original", "workers": 2,
        "maximum_sessions": 6, "maximum_initializations": 6, "maximum_forwards": 126, "warmup_forwards": 6,
        "maximum_forwards_scope": "ORT C.run attempts only. Separately observe up to40 OpenCV YuNet detect API attempts.",
        "slot_budgets": {"0": {"role": "pangea", "sessions": 3, "forwards": 117, "yunet_constructors": 1, "yunet_detects": 38},
                         "1": {"role": "late-blocked", "sessions": 3, "forwards": 9, "yunet_constructors": 1, "yunet_detects": 2}},
        "cpu_quota_percent": 150, "cpu_period_microseconds": 100000, "allowed_cpus": [0, 1],
        "memory_max_bytes": 2147483648, "memory_swap_max_bytes": 0, "tasks_max": 128,
        "maximum_sessions_scope": "ORT C.InferenceSession attempts; OpenCV YuNet is accounted separately.",
        "maximum_yunet_constructors": 2, "maximum_yunet_detects": 40,
        "yunet_model": str(RUNTIME / "official-candidate/face_yunet_2026may.onnx"),
        "cv2_module": str(RUNTIME / "official-candidate/vendor/cv2/__init__.py"),
        "deadline_seconds": 18, "runtime_max_seconds": 90, "startup_observation_seconds": 60,
        "unit": "pureline-capacity-http-20261202-convcab85-02", "python": str(RUNTIME / ".venv/bin/python"),
        "driver": str(CANDIDATE / "probe_capacity_http.py"), "addon": str(CANDIDATE / "capacity_probe_addon.py"),
        "launcher": str(CANDIDATE / "launch_one.py"), "config": str(stage / "config.toml"), "output": str(stage / "result"),
        "origin_port": 18082, "proxy_port": 18083, "mitmdump": old["mitmdump"],
        "parity_manifest": old["parity_manifest"], "original_embeddings": old["original_embeddings"],
        "expected_blur_sha256": old["expected_blur_sha256"], "inputs": old["inputs"],
        "pangea_frame_bindings": bindings, "files": files, "session_options": old["session_options"],
        "package_versions": {name: importlib.metadata.version(name) for name in ("onnxruntime", "numpy", "Pillow", "mitmproxy")},
        "environment": {"PURELINE_CLASSIFIER_SOURCE": str(ROOT / "pureline-resume-20261201/Vendor/AI-Image-Classifier"),
                        "PURELINE_RUNTIME_ROOT": str(RUNTIME), "PYTHONDONTWRITEBYTECODE": "1", "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"},
        "sequence": [
            "Warm exactly two real worker slots once: three native constructors and three model warmups per slot, original bank checked through the integrated parent-to-worker startup token.",
            "One Pangea HTTP request goes to initial available slot0. At its first frame0 CLIP native-entry marker, launch the sole positive GIF request into slot1; no client reset is replayed.",
            "Require actual overlapping worker request intervals and a parent state observing both active slot identities. Each input has one total18s HTTP deadline from connect through complete body/EOF; both inner animation and pool deadlines remain18s.",
            "Pangea must inspect38 distinct frames in order with exact PNG/tensor binding, identical saved original FP32 embeddings and complete ALLOW. HTTP200 must deliver the original316480-byte GIF unchanged.",
            "The existing positive control must execute ALLOW then actual policyBLUR with complete model evidence and the exact retained staticPNG; preserve no-store and invalidate origin representation headers. REPLACE/timeout/error never counts as BLOCK.",
            "Observe actual native construction, initialization and every forward start/terminal at the C boundary. Require exactly6/6/126 on PASS, six warmups, no fallback, extra forward, respawn or recovery. Immutable slot claims reject a restarted slot before model imports.",
            "Observe the separate unchanged OpenCV YuNet path: one FaceDetectorYN_create per worker and at most one detect API attempt for each of38+2 original frames. Failures consume their attempt; preserve real input/return identity and associate every detect with its request/frame. These are separate from ORT counts.",
            "Close proxy/pool normally, reap owned workers, retain resource counters and the separate launcher terminal/cgroup/zero-survivor receipt. Preserve any failure; do not retry or extend budgets."],
        "runtime_changes": "No product or Vendor edits. The final integrated e9d5cf55 runtime is unchanged. Added diagnostic wrappers observe the real addon, pool, worker main/protocol and model path; the new bank selection check/token is explicitly preserved and verified as original.",
        "capacity_scope": "The2GiB limit covers driver, origin, mitmdump and both model workers. MemorySwapMax0 forbids transient swap; TasksMax128 matches the measured production service ceiling, not a new host process-count admission rule. Previous accepted managed stage used1worker/2CPU/1GiB. This candidate uses2workers/1.5CPU/2GiB, matching production CPU quota/worker count/memory ceiling but on x86_64. Oracle production is aarch64 Neoverse-N1 and remains unmodified/unqualified by this stage. Worker caches remain disabled for these cold inputs; parent cache defaults are unchanged and cannot bypass the exact per-frame forward predicates.",
        "timing_bounds": "Startup observation60s, aligned to the shipped pool warm_up default60s; this observer starts before the producer's own timer and cannot extend that product timer. First-native marker5s, post-delivery state3s, normal proxy shutdown8s, unitRuntimeMax90s remain unchanged. Each complete client response uses one asyncio18s deadline; no per-read deadline renewal. Per-frame processing and original policy remain unchanged.",
        "evidence_reuse": {"managed_cancel_commit": "0e6e92263c75a19fb4919036a34d1e14b2e8be5d",
            "managed_cancel_receipt_sha256": "b2fb6796d472cfaa9bd961b2c90fc3b5e18e5ab6599529c0f800e069c4ccb0dd",
            "reason": "The actual C cancellation/HTTP-drain check already passed; cancellation.py, worker_service.py, process_pool.py and the HTTP seam are byte-identical. No cancellation replay or fresh quality samples. The selector adds checked startup binding only.",
            "ort_guard_controls": "Six fake-native controls retained unchanged in no_spin_candidate/check_ort_attempt_audit.py; product options eight controls retained in managed_http_candidate/check_cpu_options.py.",
            "new_controls": "Nine synthetic acceptance/slot groups plus four fake-native YuNet groups, no runtime imports or model calls, receipts controls.json and yunet-controls.json."},
        "stop": "Any operational replacement, over18s delivery, incomplete/wrong frame/output, positive control without policy evidence, hidden model attempt/recovery, missing overlap, memory pressure event/swap, or unsafe ownership cleanup fails this one stage. Stage3 stops after a stage2 failure; no quota/time increase, parameter matrix or inference rerun follows automatically.",
        "conditional_next_stage": {"authorized_by_this_plan": False,
            "requires": "This capacity stage PASS including external terminal receipt, followed by separately frozen public-WG instrumentation/manifest and root GO.",
            "proposal": "One cold and one warm visit of the same retained Wikipedia page through the existing real x86 WireGuard + pinned Mac WK/SSH carrier at1.5CPU/2workers/2GiB, original bank/no-spin and18s image budgets. Require exact Pangea original GIF and inspected SVG PNG with no operational placeholders; complete DOM/scroll/header/transport evidence. No broad public8/gallery rerun.",
            "limitations": "This would qualify only that public lab path. Physical iPad is unavailable; direct public UDP/HTTP3 and actual ARM production acceptance remain separate root-owned work."},
        "retention": "No model export/download/archive-helper write. Retain scoped source, raw receipts and terminal evidence; exclude generated ephemeral proxy credentials. Existing exporter source and both verified local containers remain pinned after the external Drive403 failure.",
        "resources_at_freeze": topology,
        "preparation_model_calls": 0
    }
    (CANDIDATE / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")
    assert all(sha(path) == expected for path, expected in files.items())
    print(json.dumps({"plan": str(CANDIDATE / "plan.json"), "plan_sha256": sha(CANDIDATE / "plan.json"),
                      "files": len(files), "pangea_frame_bindings": len(bindings), "model_calls": 0,
                      "source": SOURCE, "disk_free": shutil.disk_usage(str(stage)).free}))


if __name__ == "__main__":
    main()
