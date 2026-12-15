#!/usr/bin/env python3
"""Negative acceptance and immutable-slot controls; zero runtime/model imports."""
import copy
import json
from pathlib import Path
import tempfile
from capacity_contract import MODELS, ROLES, claim_worker, accept_audits, accept_events


def rejected(operation):
    try:
        operation()
    except (AssertionError, FileExistsError, ValueError):
        return
    raise AssertionError("invalid-observation-accepted")


def fixture():
    plan = {"inputs": {"pangea": {"sha256": "input-pangea"}, "late-blocked": {"sha256": "input-positive"}},
            "expected_blur_sha256": "blur", "pangea_frame_bindings": [
                {"frame_png_sha256": f"png-{i}", "tensor_sha256": f"tensor-{i}", "embedding_sha256": f"out-{i}"}
                for i in range(38)]}
    workers = [{"slot": i, "pid": 1000 + i, "generation": f"generation-{i}", "spawn_count": 1,
                "active_identity": None} for i in (0, 1)]
    initial = {"workers": workers}
    final = {"workers": copy.deepcopy(workers), "metrics": {}, "admitted": 0, "active_inspections": 0,
             "reserved_images": 0, "available": 2}
    events = [{"active_inspections": 2, "workers": [{"active_identity": ["a", 1]}, {"active_identity": ["b", 1]}]}]
    audits = {}
    options = {"intra_op_num_threads": 2, "inter_op_num_threads": 1,
               "session.intra_op.allow_spinning": "0", "session.inter_op.allow_spinning": "0"}
    for slot, role in ROLES.items():
        n = 38 if slot == 0 else 2
        constructors = [{"model": model, "completed": True, "fallback_disabled": True, "options": options.copy()}
                        for model in MODELS]
        forwards = [{"model": model, "request_id": None, "frame": None, "completed": True} for model in MODELS]
        forwards += [{"model": model, "request_id": 1, "frame": index, "completed": True}
                     for index in range(n) for model in MODELS]
        frames = [{"request_id": 1, "index": i, "completed": True, "model_evidence_complete": True,
                   "sha256": f"png-{i}", "action": "blur" if slot == 1 and i == 1 else "allow"} for i in range(n)]
        audits[slot] = {"slot": slot, "role": role, "pid": 1000 + slot, "generation": f"generation-{slot}",
            "qualified_prompt_bank": "original", "vendor_constructors": copy.deepcopy(constructors),
            "native_constructors": copy.deepcopy(constructors), "native_initializations": copy.deepcopy(constructors),
            "native_forwards": forwards, "frames": frames, "requests": [{"request_id": 1, "role": role,
                "input_sha256": plan["inputs"][role]["sha256"], "completed": True, "model_evidence_complete": True,
                "inspection_seconds": 10 if slot == 0 else 1, "started_monotonic": 100 if slot == 0 else 101,
                "finished_monotonic": 110 if slot == 0 else 102, "animation": {
                    "framesInspected": n, "uniqueFramesInspected": n, "complete": slot == 0},
                "action": "allow" if slot == 0 else "blur", "replacement_sha256": None if slot == 0 else "blur"}],
            "pangea_parity": [{"frame": i, "tensor_sha256": f"tensor-{i}", "embedding_sha256": f"out-{i}",
                               "bitwise_equal": True} for i in range(n)] if slot == 0 else [],
            "yunet_constructors": [{"model": "face_yunet_2026may.onnx", "completed": True}],
            "yunet_detects": [{"request_id": 1, "frame": i, "completed": True} for i in range(n)]}
    return audits, plan, initial, final, events


def main():
    groups = []
    with tempfile.TemporaryDirectory() as directory:
        claim_worker(directory, 0, "g0", "plan")
        claim_worker(directory, 1, "g1", "plan")
        rejected(lambda: claim_worker(directory, 0, "g-recovery", "plan"))
        rejected(lambda: claim_worker(directory, 2, "g2", "plan"))
        assert len(list(Path(directory).glob("worker-start-*.json"))) == 2
    groups.append("atomic-two-slot-claim-rejects-recovery-and-foreign-slot")
    original = fixture()
    accepted = accept_audits(*copy.deepcopy(original))
    assert accepted["ort_native_forwards"] == 126 and accepted["overlap_seconds"] == 1
    assert accepted["yunet_constructor_api_attempts"] == 2 and accepted["yunet_detect_api_attempts"] == 40
    groups.append("complete-overlapping-synthetic-pair-accepted")

    def corrupt(mutate):
        values = copy.deepcopy(original)
        mutate(*values)
        rejected(lambda: accept_audits(*values))

    corrupt(lambda a, *_: a[0]["native_constructors"].append(copy.deepcopy(a[0]["native_constructors"][0])))
    corrupt(lambda a, *_: a[0]["native_forwards"].append(copy.deepcopy(a[0]["native_forwards"][-1])))
    corrupt(lambda a, *_: a[0]["native_forwards"][-1].update(frame=36))
    groups.append("extra-constructor-extra-forward-and-wrong-frame-rejected")
    corrupt(lambda a, *_: a[0]["pangea_parity"][37].update(embedding_sha256="changed"))
    corrupt(lambda a, *_: a[0]["requests"][0]["animation"].update(complete=False, framesInspected=37))
    corrupt(lambda a, *_: a[0]["requests"][0].update(inspection_seconds=18.0))
    groups.append("wrong-output-incomplete-animation-and-deadline-rejected")
    corrupt(lambda a, *_: a[1]["requests"][0].update(model_evidence_complete=False))
    corrupt(lambda a, *_: a[1]["frames"][1].update(action="replace"))
    corrupt(lambda a, *_: a[1]["requests"][0].update(replacement_sha256="placeholder"))
    groups.append("operational-failure-cannot-count-as-policy-blur")
    corrupt(lambda a, *_: a[1]["requests"][0].update(started_monotonic=111, finished_monotonic=112))
    corrupt(lambda a, p, i, f, e: e.clear())
    corrupt(lambda a, p, i, f, e: f["workers"][1].update(spawn_count=2))
    groups.append("serial-execution-missing-overlap-and-respawn-rejected")
    corrupt(lambda a, *_: a[1].update(qualified_prompt_bank="balanced-domain-v1"))
    corrupt(lambda a, *_: a[0]["vendor_constructors"][0].update(fallback_disabled=False))
    corrupt(lambda a, *_: a[0]["vendor_constructors"][0]["options"].update({"session.inter_op.allow_spinning": "1"}))
    groups.append("wrong-bank-fallback-and-spinning-rejected")
    corrupt(lambda a, *_: a[1]["yunet_detects"].append(copy.deepcopy(a[1]["yunet_detects"][0])))
    corrupt(lambda a, *_: a[1]["yunet_detects"][0].update(completed=False))
    corrupt(lambda a, *_: a[0]["yunet_constructors"].append(copy.deepcopy(a[0]["yunet_constructors"][0])))
    groups.append("yunet-replay-failure-and-extra-constructor-rejected")
    audit = original[0][1]
    events = []
    for i, row in enumerate(audit["native_forwards"]):
        events.extend([{"event": "forward-start", "index": i, "monotonic": i * 2},
                       {"event": "forward-terminal", "index": i, "monotonic": i * 2 + 1, "row": row}])
    accept_events(events, audit)
    rejected(lambda: accept_events(events[:-1], audit))
    wrong = copy.deepcopy(events)
    wrong[-1]["row"]["completed"] = False
    rejected(lambda: accept_events(wrong, audit))
    groups.append("actual-native-start-terminal-pairs-required")
    print(json.dumps({"schema": 1, "passed": True, "groups": groups, "groups_passed": len(groups),
                      "real_native_constructors": 0, "real_model_forwards": 0}, indent=2))


if __name__ == "__main__":
    main()
