"""Frozen two-input acceptance rules; imports no runtime or model packages."""
from collections import Counter
import json
import os
from pathlib import Path
import time


MODELS = ("official_mobileclip2_s2_image_encoder.onnx", "nudenet320n.onnx",
          "person_detector_official_decoded.onnx")
ROLES = {0: "pangea", 1: "late-blocked"}
FORWARD_BUDGETS = {0: 117, 1: 9}


def claim_worker(output, slot, generation, plan_sha):
    if type(slot) is not int or slot not in ROLES or not generation:
        raise ValueError("unexpected-owned-slot")
    path = Path(output) / f"worker-start-{slot}.json"
    # This immutable slot claim precedes all runtime/model imports. A recovered
    # process cannot spend another constructor or forward budget.
    with path.open("x") as stream:
        json.dump({"slot": slot, "role": ROLES[slot], "generation": generation,
                   "pid": os.getpid(), "plan_sha256": plan_sha, "at": time.time()}, stream)
    return path


def accept_audits(audits, plan, initial, final, proxy_events):
    assert set(audits) == {0, 1}
    assert len(plan["pangea_frame_bindings"]) == 38
    assert len(initial["workers"]) == len(final["workers"]) == 2
    assert len({item["pid"] for item in initial["workers"]}) == 2
    cases = {}
    yunet_count = 0
    for slot in (0, 1):
        audit = audits[slot]
        role = ROLES[slot]
        assert audit["role"] == role
        count = 38 if role == "pangea" else 2
        before, after = initial["workers"][slot], final["workers"][slot]
        assert before["slot"] == after["slot"] == audit["slot"] == slot
        assert before["spawn_count"] == after["spawn_count"] == 1
        assert before["pid"] == after["pid"] == audit["pid"]
        assert before["generation"] == after["generation"] == audit["generation"]
        assert audit["qualified_prompt_bank"] == "original"
        for name in ("vendor_constructors", "native_constructors", "native_initializations"):
            rows = audit[name]
            assert len(rows) == 3 and all(row["completed"] for row in rows)
            assert Counter(row["model"] for row in rows) == Counter(MODELS)
        for row in audit["vendor_constructors"]:
            assert row["fallback_disabled"] is True
            options = row["options"]
            assert options["intra_op_num_threads"] == 2 and options["inter_op_num_threads"] == 1
            assert options["session.intra_op.allow_spinning"] == "0"
            assert options["session.inter_op.allow_spinning"] == "0"
        forwards = audit["native_forwards"]
        assert len(forwards) == FORWARD_BUDGETS[slot]
        assert all(row["completed"] for row in forwards)
        warmups = [row for row in forwards if row["request_id"] is None]
        assert len(warmups) == 3 and Counter(row["model"] for row in warmups) == Counter(MODELS)
        actual = Counter((row["request_id"], row["frame"], row["model"])
                         for row in forwards if row["request_id"] is not None)
        expected = Counter((1, frame, model) for frame in range(count) for model in MODELS)
        assert actual == expected
        assert len(audit["yunet_constructors"]) == 1
        assert audit["yunet_constructors"][0]["model"] == "face_yunet_2026may.onnx"
        assert audit["yunet_constructors"][0]["completed"] is True
        detects = audit["yunet_detects"]
        assert len(detects) <= count and all(row["completed"] for row in detects)
        identities = [(row["request_id"], row["frame"]) for row in detects]
        assert len(set(identities)) == len(identities)
        assert all(request == 1 and type(frame) is int and 0 <= frame < count for request, frame in identities)
        yunet_count += len(detects)
        assert len(audit["requests"]) == 1
        case = audit["requests"][0]
        assert case["request_id"] == 1 and case["role"] == role
        assert case["input_sha256"] == plan["inputs"][role]["sha256"]
        assert case["completed"] is True and case["model_evidence_complete"] is True
        assert 0 < case["inspection_seconds"] < 18
        assert case["finished_monotonic"] > case["started_monotonic"]
        animation = case["animation"]
        assert animation["framesInspected"] == animation["uniqueFramesInspected"] == count
        frames = audit["frames"]
        assert len(frames) == count
        assert [(row["request_id"], row["index"]) for row in frames] == [(1, i) for i in range(count)]
        assert all(row["completed"] and row["model_evidence_complete"] for row in frames)
        if role == "pangea":
            assert case["action"] == "allow" and animation["complete"] is True
            assert [row["action"] for row in frames] == ["allow"] * 38
            assert case["replacement_sha256"] is None
            parity = audit["pangea_parity"]
            assert len(parity) == 38
            for i, binding in enumerate(plan["pangea_frame_bindings"]):
                assert frames[i]["sha256"] == binding["frame_png_sha256"]
                assert parity[i] == {"frame": i, "tensor_sha256": binding["tensor_sha256"],
                    "embedding_sha256": binding["embedding_sha256"], "bitwise_equal": True}
        else:
            assert case["action"] == "blur" and animation["complete"] is False
            assert [row["action"] for row in frames] == ["allow", "blur"]
            assert case["replacement_sha256"] == plan["expected_blur_sha256"]
            assert audit["pangea_parity"] == []
        cases[role] = case
    pangea, positive = cases["pangea"], cases["late-blocked"]
    overlap = min(pangea["finished_monotonic"], positive["finished_monotonic"]) - max(
        pangea["started_monotonic"], positive["started_monotonic"])
    assert overlap > 0, "two-workers-did-not-overlap"
    assert any(value.get("active_inspections") == 2 and
               sum(worker["active_identity"] is not None for worker in value.get("workers", [])) == 2
               for value in proxy_events), "no-observed-two-slot-ownership"
    for metric in ("cancel_hard_fallbacks", "recovery_attempts", "cancel_terminal_acks"):
        assert not final["metrics"].get(metric, 0), metric
    assert final["admitted"] == final["active_inspections"] == final["reserved_images"] == 0
    assert final["available"] == 2
    return {"ort_native_constructors": 6, "ort_native_initializations": 6, "ort_native_forwards": 126,
            "yunet_constructor_api_attempts": 2, "yunet_detect_api_attempts": yunet_count,
            "warmup_forwards": 6, "overlap_seconds": overlap, "pangea_frames": 38,
            "positive_policy_frames": ["allow", "blur"]}


def accept_events(events, audit):
    count = len(audit["native_forwards"])
    assert len(events) == count * 2
    for index in range(count):
        start, end = events[index * 2:index * 2 + 2]
        assert start["event"] == "forward-start" and end["event"] == "forward-terminal"
        assert start["index"] == end["index"] == index
        assert end["row"] == audit["native_forwards"][index]
        assert start["monotonic"] <= end["monotonic"]
