#!/usr/bin/env python3
"""One bounded diagnostic replay; hashes only, frozen product code unchanged."""
from __future__ import annotations
import argparse, hashlib, io, json, os, sys, time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

def utc(): return datetime.now(timezone.utc).isoformat()
def sha_bytes(value): return hashlib.sha256(value).hexdigest()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--unit", required=True)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    original_unit = plan["cgroup"]["unit"]
    plan["cgroup"]["unit"] = args.unit
    from run_v5_continuation import attest_cgroup, verify_source
    assert os.getuid() == 1002
    observed = attest_cgroup(plan)
    verify_source(plan)
    summary = json.loads(Path(plan["runner_receipt"]).read_text())
    assert len(summary["phases"]) == 5 and not summary["fresh34_run"]
    assert all(p["observed_n"] == p["expected_n"] and not p["timed_out"] for p in summary["phases"])
    formats_phase = next(p for p in plan["phases"] if p["id"] == "formats116")
    formats = json.loads(Path(formats_phase["output"]).read_text())
    prior = next(r for r in formats["rows"] if r["id"] == "pangea-38-frames")
    assert prior["passed"] is False and prior.get("error") == "AnimationInspectionError"
    args.output_dir.mkdir(exist_ok=False)
    journal = (args.output_dir / "events.jsonl").open("x")
    def event(item):
        journal.write(json.dumps(dict(utc=utc(), **item)) + "\n")
        journal.flush()
    event({"stage": "begin", "original_unit": original_unit, "observed_cgroup": observed,
           "plan_sha256": sha_bytes(args.plan.read_bytes()), "prior_failure": prior,
           "single_unchanged_replay": True, "fourth34_run": False})
    source = Path(plan["pangea"]["path"]).read_bytes()
    assert len(source) == plan["pangea"]["bytes"] and sha_bytes(source) == plan["pangea"]["sha256"]
    here = Path(plan["source_worktree"]) / "tools/filter-quality"
    sys.path.insert(0, str(here))
    from runtime_contract import prepare_runtime
    prepare_runtime()
    import numpy as np
    from PIL import Image
    from local_image_filter.config import load_settings
    from local_image_filter.image.decode import decode_image
    from downstream.runtime_factory import build_verified_runtime
    from downstream.coverage_pipeline import FrameGeometry, AspectPreservingClassifier
    from downstream.animation_pipeline import AnimationInspectionError
    settings = load_settings(here / "candidate.toml")
    assert settings.section("proxy")["request_timeout_seconds"] == 18
    assert not settings.section("cache")["enabled"]
    start = time.perf_counter()
    runtime = build_verified_runtime(settings)
    startup_ms = (time.perf_counter() - start) * 1000
    base = runtime.pipeline
    wrappers = []
    animation = None
    while "inner" in vars(base):
        wrappers.append(type(base).__name__)
        if type(base).__name__ == "AnimationInspectingPipeline": animation = base
        base = base.inner
    assert animation is not None and animation.maximum_seconds == 18
    clip = base.mobileclip.inner
    def tensor_record(tensor):
        contiguous = np.ascontiguousarray(tensor)
        return {"shape": list(contiguous.shape), "dtype": contiguous.dtype.str,
                "sha256": hashlib.sha256(memoryview(contiguous).cast("B")).hexdigest()}
    # Pure preprocessing of all displayed frames, with no model calls. These
    # are hypothetical whole-scene inputs, distinct from the observed prefix.
    geometry = FrameGeometry()
    tensor_only = SimpleNamespace(input_size=clip.input_size,
        classify=lambda image, person_id, crop_id: clip._tensor(image))
    preparer = AspectPreservingClassifier(tensor_only, geometry=geometry)
    prepared = []
    processing = settings.section("processing")
    preprocessing_start = time.perf_counter()
    with Image.open(io.BytesIO(source)) as original:
        for index in range(plan["pangea"]["frames"]):
            original.seek(index)
            frame = original.convert("RGBA")
            buffer = io.BytesIO()
            frame.save(buffer, format="PNG")
            body = buffer.getvalue()
            decoded = decode_image(body, maximum_dimension=processing["maximum_dimension"],
                maximum_total_pixels=processing["maximum_total_pixels"], animated_image_mode="replace")
            with geometry.inspection() as record:
                record.crop_sources["diagnostic-scene"] = "wholeImageFallback"
                tensor = preparer.classify(decoded.image, "diagnostic-scene", "diagnostic-crop")
            prepared.append({"frame": index, "composited_png_sha256": sha_bytes(body),
                             "hypothetical_whole_scene_tensor": tensor_record(tensor)})
        try: original.seek(plan["pangea"]["frames"])
        except EOFError: pass
        else: raise AssertionError("Unexpected extra source frame")
    preprocessing_ms = (time.perf_counter() - preprocessing_start) * 1000
    event({"stage": "static-preprocessing", "frames": len(prepared),
           "unique_composited_frames": len({r["composited_png_sha256"] for r in prepared}),
           "unique_hypothetical_whole_scene_tensors": len({r["hypothetical_whole_scene_tensor"]["sha256"] for r in prepared}),
           "no_model_calls_in_this_stage": True, "ms": round(preprocessing_ms, 3)})
    calls, frames, context = [], [], {"frame": None}
    sessions = {"mobileclip": base.mobileclip.session,
                "person": base.person_detector.primary.detector.session,
                "nudenet": base.nudenet.detector.session.inner}
    hash_ms = [0.0]
    for role, session in sessions.items():
        original_run = session.run
        def observe(feeds, output_names=None, _run=original_run, _role=role):
            begun = time.perf_counter()
            recorded = {name: tensor_record(value) for name, value in sorted(feeds.items())}
            hash_ms[0] += (time.perf_counter() - begun) * 1000
            call = {"role": _role, "frame": context["frame"], "inputs": recorded,
                    "output_names": output_names, "completed": False}
            calls.append(call)
            begun = time.perf_counter()
            try:
                result = _run(feeds, output_names)
                call["completed"] = True
                return result
            finally: call["ms"] = round((time.perf_counter() - begun) * 1000, 3)
        session.run = observe
    original_filter = animation.inner.filter_bytes
    def observe_frame(content, mime_type, source_url=None):
        index = len(frames)
        row = {"frame": index, "composited_png_sha256": sha_bytes(content), "completed": False}
        assert index < len(prepared) and row["composited_png_sha256"] == prepared[index]["composited_png_sha256"]
        frames.append(row)
        context["frame"] = index
        begun = time.perf_counter()
        try:
            result = original_filter(content, mime_type, source_url)
            row.update(completed=True, action=result.decision.action.value,
                       model_evidence_complete=result.decision.model_evidence_complete,
                       scene_probe_count=result.response.get("sceneEvidence", {}).get("probeCount"),
                       stages_ms={name: value.get("durationMs", 0) for name, value in result.response.get("pipeline", {}).get("modules", {}).items()})
            return result
        finally:
            row["ms"] = round((time.perf_counter() - begun) * 1000, 3)
            event({"stage": "frame", **row})
            context["frame"] = None
    animation.inner.filter_bytes = observe_frame
    outcome = {"completed": False}
    replay_start = time.perf_counter()
    try:
        result = runtime.pipeline.filter_bytes(source, "image/gif")
        outcome.update(completed=True, action=result.decision.action.value,
                       model_evidence_complete=result.decision.model_evidence_complete,
                       animation=result.response.get("pipeline", {}).get("animationInspection"))
    except Exception as error:
        allowed = {"animation-deadline", "animation-byte-limit", "animation-frame-limit",
                   "animation-decoded-pixel-limit", "animation-frame-pixel-limit", "animation-decode-failed"}
        reason = error.args[0] if isinstance(error, AnimationInspectionError) and error.args else None
        outcome.update(error=type(error).__name__, reason=reason if reason in allowed else "unclassified")
    outcome["ms"] = round((time.perf_counter() - replay_start) * 1000, 3)
    verify_source(plan)
    totals = {}
    for role in sessions:
        selected = [c for c in calls if c["role"] == role]
        totals[role] = {"calls": len(selected), "completed_calls": sum(c["completed"] for c in selected),
            "ms": round(sum(c["ms"] for c in selected), 3),
            "unique_input_keys": len({json.dumps(c["inputs"], sort_keys=True) for c in selected})}
    actual_clip = [c for c in calls if c["role"] == "mobileclip"]
    matches = all(len(c["inputs"]) == 1 and next(iter(c["inputs"].values())) == prepared[c["frame"]]["hypothetical_whole_scene_tensor"] for c in actual_clip)
    cgroup_path = Path(observed["cgroup_path"])
    resources = {name: (cgroup_path/name).read_text().strip() for name in ("memory.events", "memory.peak", "cpu.stat")}
    report = {"schema_version": 1, "finished_utc": utc(), "frozen_commit": plan["frozen_lane_commit"],
        "script_sha256": sha_bytes(Path(__file__).read_bytes()), "source_sha256": sha_bytes(source),
        "observed_cgroup": observed, "resource_counters": resources, "wrappers": wrappers,
        "actual_models": True, "single_unchanged_replay": True, "fourth34_run": False,
        "product_deadline_seconds": 18, "startup_ms": round(startup_ms, 3),
        "static_preprocessing_ms": round(preprocessing_ms, 3),
        "static_preprocessing_note": "All 38 hypothetical whole-scene tensors, computed without forwarding models; observed model calls are reported separately.",
        "static_frames": prepared, "outcome": outcome, "frames": frames, "model_calls": calls,
        "model_totals": totals, "normalized_input_hash_overhead_ms": round(hash_ms[0], 3),
        "actual_clip_inputs_match_hypothetical_scene_frames": matches,
        "output_pixels_or_model_vectors_logged": False, "new_independent_samples": 0}
    (args.output_dir/"receipt.json").write_text(json.dumps(report, indent=2)+"\n")
    event({"stage": "end", "outcome": outcome, "model_totals": totals,
           "frames_completed": sum(r["completed"] for r in frames), "actual_clip_inputs_match_static": matches})
    journal.close()
    print(json.dumps({"outcome": outcome, "model_totals": totals, "frames_completed": sum(r["completed"] for r in frames), "actual_clip_inputs_match_static": matches}), flush=True)
    return 0

if __name__ == "__main__": raise SystemExit(main())
