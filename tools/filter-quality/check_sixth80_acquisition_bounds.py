"""No-network controls for declared and resumed source-acquisition bounds."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import acquire_sixth80_v3_public as acquisition

results = []
network_calls = []
constructors = []


def no_network(*args, **kwargs):
    network_calls.append(True)
    raise AssertionError("network-not-permitted-in-controls")


def no_acquisition(*args, **kwargs):
    constructors.append(True)
    raise AssertionError("acquisition-must-not-initialize")


def reject(callback, expected):
    try:
        callback()
    except ValueError as error:
        assert str(error) == expected, str(error)
    else:
        raise AssertionError("expected-bound-rejection")


here = Path(__file__).resolve().parent
protocol_path = here / "corpus/sixth80/acquisition-v3-protocol.json"
prior_path = here / "corpus/sixth80/prior-source-index.json"
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


with tempfile.TemporaryDirectory() as temporary, \
        patch.object(acquisition.urllib.request, "urlopen", no_network):
    root = Path(temporary)
    target = root / "must-not-be-created"
    argv = ["acquire_sixth80_v3_public.py", "--protocol", str(protocol_path),
            "--protocol-sha", sha(protocol_path), "--prior-index", str(prior_path),
            "--prior-sha", sha(prior_path), "--previous", str(root / "absent-previous.json"),
            "--out", str(target), "--phase", "discover"]
    with patch.object(sys, "argv", argv), \
            patch.object(acquisition.SerialAcquisition, "__init__", no_acquisition):
        reject(acquisition.main, "inconsistent-aggregate-candidate-capacity")
    assert not target.exists() and not constructors and not network_calls
    results.append("unchanged-historical140x14-vs408-protocol-rejected-before-output-or-network")

    protocol = {"seeds": [{"key": "first"}, {"key": "second"}],
                "rules": {"max_seeds": 2, "max_candidates": 4, "max_candidates_per_seed": 2}}
    fixture = root / "valid"
    (fixture / "metadata").mkdir(parents=True)
    path = fixture / "metadata/first.json"
    path.write_text(json.dumps({"seed": {"key": "first"}, "candidates": [{}, {}]}))
    observed = acquisition.validate_candidate_bounds(protocol, fixture, ("second", 2))
    assert observed["metadata_entries"] == observed["aggregate_limit"] == 4
    results.append("consistent-plan-accepts-exact-aggregate-bound")
    reject(lambda: acquisition.validate_candidate_bounds(protocol, fixture, ("second", 3)),
           "per-seed-candidate-bound-exceeded")
    results.append("new-oversized-seed-rejected-before-persistence")
    reject(lambda: acquisition.validate_candidate_bounds(protocol, fixture, ("first", 1)),
           "existing-metadata-membership-is-immutable")
    results.append("resume-cannot-replace-existing-membership")
    path.write_text(json.dumps({"seed": {"key": "first"}, "candidates": [{}, {}, {}]}))
    reject(lambda: acquisition.validate_candidate_bounds(protocol, fixture),
           "per-seed-candidate-bound-exceeded")
    results.append("resumed-oversized-metadata-rejected")
    assert not network_calls and not constructors

report = {"passed": True, "controls_passed": len(results), "controls": results,
          "network_calls": len(network_calls), "acquisition_initializations": len(constructors),
          "real_model_calls": 0, "sample_images_loaded": 0,
          "original_v3_protocol_sha256": sha(protocol_path),
          "historical_acquisition_conformance": "FAILED / unchanged"}
Path(sys.argv[1]).write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report))
