#!/usr/bin/env python3
"""Focused startup/NPZ/cache controls; fake sessions, zero image inference."""
from __future__ import annotations

import argparse
from contextlib import contextmanager, ExitStack
import copy
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from runtime_contract import prepare_runtime
prepare_runtime()
import numpy as np
import onnxruntime as ort
from local_image_filter.cache.store import AnalysisCache
from local_image_filter.config import load_settings
from local_image_filter.domain.models import FilterAction, FilterDecision
from local_image_filter.inference.mobileclip import MobileCLIPClassifier
from local_image_filter.inference.onnx_session import OnnxSession
from downstream import qualified_prompt_bank as bank
from downstream import runtime_factory as factory
from downstream import pipeline_worker
from downstream.process_pool import BoundedProcessPool
from downstream.pureline_addon_candidate import PurelineVerifiedFilter


def sha(content):
    return hashlib.sha256(content).hexdigest()


def rejected(call, message=None):
    try:
        call()
    except (ValueError, RuntimeError) as error:
        if message is not None:
            assert str(error) == message, (message, str(error))
        return
    raise AssertionError("expected rejection")


class FakeSession:
    forwards = 0
    inputs = [SimpleNamespace(name="image", type="tensor(float)")]
    outputs = [SimpleNamespace(name="embedding", type="tensor(float)")]

    def run(self, *args, **kwargs):
        type(self).forwards += 1
        raise AssertionError("these controls must not classify images")


class Wrapper:
    def __init__(self, inner, *args, **kwargs):
        self.inner = inner


class Memo:
    def wrap(self, name, session):
        return session


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--original-bank", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    groups = []
    real_model_entries = []

    def forbid_model(*args, **kwargs):
        real_model_entries.append("unexpected-session-construction")
        raise AssertionError("real model construction forbidden")

    with TemporaryDirectory(prefix="pureline-bank-controls-") as temporary, ExitStack() as guards:
        guards.enter_context(patch.object(ort, "InferenceSession", forbid_model))
        guards.enter_context(patch.object(OnnxSession, "__init__", forbid_model))
        temp = Path(temporary)
        settings = load_settings(HERE / "candidate.toml")
        settings.data["models"]["mobileclip"]["prompt_embeddings_path"] = str(args.original_bank)
        settings.data["cache"].update(enabled=False, sqlite_path=str(temp / "cache.sqlite"))
        settings.data["diagnostics"].update(enabled=False, directory=str(temp / "diagnostics"))
        settings.data["runtime"]["qualified_prompt_bank"] = bank.BALANCED
        selected = bank.read_qualified_bank(settings)
        assert sha(selected.matrix_bytes) == bank.MATRIX_SHA256
        assert len(selected.matrix_bytes) == 4 * 512 * 4
        groups.append("exact-qualified-npz-specification-normalization-identity")

        def base(*, cache_enabled=False):
            classifier = MobileCLIPClassifier(FakeSession(), settings.section("models")["mobileclip"],
                                             args.original_bank)
            cache = AnalysisCache(cache_enabled, 8, temp / "persistent.sqlite", 3600,
                                  namespace="original-covered-namespace", policy_fingerprint="same-policy",
                                  manifest_fingerprint="same-model-manifest")
            return SimpleNamespace(mobileclip=Wrapper(classifier), cache=cache, runtime_info={})

        # Real pinned classifier NPZ constructor, with a metadata-only session.
        primary = base()
        original_matrix = primary.mobileclip.inner.embeddings.copy()
        bank.bind_qualified_bank(primary, selected)
        assert sha(primary.mobileclip.inner.embeddings.tobytes()) == bank.MATRIX_SHA256
        assert primary.mobileclip.inner.temperature == 100.0
        assert primary.mobileclip.inner.class_names == list(bank.CLASSES)
        assert not np.array_equal(primary.mobileclip.inner.embeddings, original_matrix)
        rejected(lambda: primary.mobileclip.inner.embeddings.setflags(write=True))
        rejected(lambda: bank.bind_qualified_bank(primary, selected), "prompt-bank-already-bound")
        groups.append("real-classifier-constructor-exact-matrix-immutable-single-binding")

        # Actual SQLite store: old and selected-bank decisions coexist, never collide.
        old = base(cache_enabled=True)
        old.cache.put("same-content", {"bank": "original"}, FilterDecision(FilterAction.ALLOW, (), ()))
        active = base(cache_enabled=True)
        bank.bind_qualified_bank(active, selected)
        assert active.cache.get("same-content") is None
        active.cache.put("same-content", {"bank": bank.BALANCED}, FilterDecision(FilterAction.BLUR, (), ()))
        restarted = base(cache_enabled=True)
        bank.bind_qualified_bank(restarted, selected)
        assert restarted.cache.get("same-content").response == {"bank": bank.BALANCED}
        assert base(cache_enabled=True).cache.get("same-content").response == {"bank": "original"}
        assert active.runtime_info["qualifiedPromptBank"]["bankQualifiedCacheNamespace"] == active.cache.namespace
        groups.append("persistent-cache-separation-reuse-and-provenance")

        for change, reason in (
                (lambda b: setattr(b.mobileclip.inner, "temperature", 99), "qualified-prompt-bank-classifier-contract"),
                (lambda b: setattr(b.mobileclip.inner, "class_names", list(reversed(bank.CLASSES))), "qualified-prompt-bank-classifier-contract"),
                (lambda b: setattr(b.mobileclip.inner, "embeddings", np.zeros((4, 512), dtype=np.float32)), "qualified-prompt-bank-original-matrix-mismatch"),
                (lambda b: b.cache._memory.update({"used": object()}), "prompt-bank-binding-requires-fresh-runtime")):
            invalid = base()
            change(invalid)
            namespace = invalid.cache.namespace
            rejected(lambda: bank.bind_qualified_bank(invalid, selected), reason)
            assert invalid.cache.namespace == namespace and invalid.runtime_info == {}
        groups.append("classifier-contract-original-matrix-and-used-runtime-rejected")

        def npz(values, names=bank.CLASSES, **extra):
            buffer = BytesIO()
            np.savez(buffer, class_names=np.asarray(names), embeddings=values, **extra)
            return buffer.getvalue()

        values = np.frombuffer(selected.matrix_bytes, dtype="<f4").reshape(4, 512).copy()
        for invalid in (npz(values, tuple(reversed(bank.CLASSES))), npz(values[:, :511]),
                        npz(values.astype(np.float64)), npz(values * 0),
                        npz(np.full((4, 512), np.nan, dtype=np.float32)), npz(values, extra=np.array(1))):
            rejected(lambda: bank._normalized_npz(invalid))
        groups.append("npz-class-shape-dtype-finite-unit-and-schema-rejections")

        before = copy.deepcopy(settings.data)
        default = copy.deepcopy(settings)
        default.data["runtime"].pop("qualified_prompt_bank")
        with patch.object(bank, "_verified_bytes", side_effect=AssertionError("default read new bank assets")):
            assert bank.read_qualified_bank(default) is None
            default.data["runtime"]["qualified_prompt_bank"] = bank.ORIGINAL
            assert bank.read_qualified_bank(default) is None
        assert settings.data == before
        groups.append("absent-and-explicit-original-defaults-do-not-load-new-assets")

        for invalid in (None, False, True, "balanced-domain-v2", ""):
            wrong = copy.deepcopy(settings)
            wrong.data["runtime"]["qualified_prompt_bank"] = invalid
            rejected(lambda: bank.read_qualified_bank(wrong), "unknown-qualified-prompt-bank")
        wrong = copy.deepcopy(settings)
        wrong.data["runtime"]["mock_models"] = True
        rejected(lambda: bank.read_qualified_bank(wrong), "qualified-prompt-bank-requires-real-runtime")
        groups.append("unknown-malformed-and-mock-selections-fail-closed")

        for attribute in ("_BANK_PATH", "_SPEC_PATH"):
            corrupted = temp / attribute
            corrupted.write_bytes(getattr(bank, attribute).read_bytes() + b" ")
            with patch.object(bank, attribute, corrupted):
                rejected(lambda: bank.read_qualified_bank(settings), "qualified-prompt-bank-file-identity-mismatch")
        wrong = copy.deepcopy(settings)
        wrong.data["models"]["mobileclip"]["prompt_embeddings_path"] = str(bank._BANK_PATH)
        rejected(lambda: bank.read_qualified_bank(wrong), "qualified-prompt-bank-file-identity-mismatch")
        with patch.object(bank, "MATRIX_SHA256", "0" * 64):
            rejected(lambda: bank.read_qualified_bank(settings), "qualified-prompt-bank-effective-matrix-mismatch")
        groups.append("npz-specification-original-file-and-effective-matrix-corruption-rejected")

        # Run the actual downstream factory hook, replacing all model builders
        # and runtime-only wrappers. Its CPU context still encloses the builder.
        events = []
        built_bases = []

        @contextmanager
        def cpu_context(received):
            assert received is settings or received is default
            events.append("cpu-enter")
            try:
                yield
            finally:
                events.append("cpu-exit")

        def builder(received):
            assert events[-1] == "cpu-enter"
            events.append("builder")
            fresh = base()
            fresh.mobileclip = fresh.mobileclip.inner
            fresh.person_detector = object()
            fresh.policy = object()
            fresh.nudenet = SimpleNamespace(detector=SimpleNamespace(session=object()))
            built_bases.append(fresh)
            manifest = SimpleNamespace(model=lambda role: {"source": "apple/MobileCLIP2-S2"}
                                       if role == "mobileCLIP2" else {"runtimeFile": "person_official_decoded.onnx"})
            return SimpleNamespace(pipeline=fresh, manifest=manifest)

        with ExitStack() as stubs:
            stubs.enter_context(patch.object(factory, "configured_cpu_sessions", cpu_context))
            stubs.enter_context(patch.object(factory, "build_runtime", builder))
            stubs.enter_context(patch.object(factory, "install_ort_cancellation", lambda p: None))
            stubs.enter_context(patch.object(factory, "SceneEvidencePolicy", lambda p: p))
            stubs.enter_context(patch.object(factory, "RequestInferenceMemo", Memo))
            for name in ("FaceFallbackPersonDetector", "CancellationCheckedDetector", "AspectPreservingClassifier",
                         "CoverageCheckedPipeline", "StrongBlurPipeline", "AnimationInspectingPipeline",
                         "SVGInspectingPipeline", "RequestMemoPipeline", "CancellationCheckedPipeline"):
                stubs.enter_context(patch.object(factory, name, Wrapper))
            factory.build_verified_runtime(settings)
            qualified_base = built_bases[-1]
            assert sha(qualified_base.mobileclip.inner.embeddings.tobytes()) == bank.MATRIX_SHA256
            assert qualified_base.cache.namespace != "original-covered-namespace"
            assert settings.data == before
            assert events == ["cpu-enter", "builder", "cpu-exit"]
            factory.build_verified_runtime(default)
            unselected_base = built_bases[-1]
            assert "qualifiedPromptBank" not in unselected_base.runtime_info
            assert np.array_equal(unselected_base.mobileclip.inner.embeddings, original_matrix)
            assert unselected_base.cache.namespace == sha(("original-covered-namespace:" + factory.COVERAGE_REVISION).encode())[:24]
            bad_spec = temp / "bad-spec"
            bad_spec.write_bytes(b"bad")
            count = len(built_bases)
            with patch.object(bank, "_SPEC_PATH", bad_spec):
                rejected(lambda: factory.build_verified_runtime(settings), "qualified-prompt-bank-file-identity-mismatch")
            assert len(built_bases) == count
        groups.append("actual-factory-hook-preconstruction-validation-cpu-scope-and-unchanged-default")

        parent = PurelineVerifiedFilter()
        parent.runtime = parent.create_runtime(settings)
        frozen_command = parent.worker_command()
        assert frozen_command[-2:] == ["--qualified-prompt-bank", bank.BALANCED]
        rejected(lambda: parent.create_runtime(default), "prompt-bank-change-requires-new-parent-pool")
        fresh_parent = PurelineVerifiedFilter()
        fresh_parent.runtime = fresh_parent.create_runtime(default)
        assert fresh_parent.worker_command()[-1] == bank.ORIGINAL
        pool = BoundedProcessPool(frozen_command, workers=1)
        pool.cache["old-parent-only"] = object()
        fresh_pool = BoundedProcessPool(fresh_parent.worker_command(), workers=1)
        assert not fresh_pool.cache and pool.workers[0].command == tuple(frozen_command)
        pool.close_now()
        fresh_pool.close_now()
        assert not pool.cache and all(w.process is None for w in pool.workers + fresh_pool.workers)
        groups.append("parent-selection-frozen-new-pool-empty-no-workers-spawned")

        # Actual worker entry point, including its argument parsing. No builder
        # may run when a replacement worker observes a different selector.
        entries = []
        served = []
        def fake_worker_runtime(received):
            entries.append(bank.selection_name(received))
            return SimpleNamespace(settings=received)
        for loaded, expected, should_pass in (
                (settings, bank.BALANCED, True), (default, bank.ORIGINAL, True),
                (settings, bank.ORIGINAL, False), (default, bank.BALANCED, False)):
            with (patch.object(sys, "argv", ["pipeline_worker.py", "unused.toml", "--qualified-prompt-bank", expected]),
                  patch.object(sys, "stdout", sys.stdout),
                  patch("local_image_filter.config.load_settings", return_value=loaded),
                  patch.object(factory, "build_verified_runtime", fake_worker_runtime),
                  patch.object(pipeline_worker, "serve_worker", side_effect=lambda *a, **kw: served.append(True))):
                if should_pass:
                    pipeline_worker.main()
                else:
                    n = len(entries)
                    rejected(pipeline_worker.main, "prompt-bank-change-requires-new-parent-pool")
                    assert len(entries) == n
        assert entries == [bank.BALANCED, bank.ORIGINAL] and len(served) == 2
        groups.append("actual-worker-startup-and-recovery-selector-drift-rejected-before-builder")

        assert not real_model_entries and FakeSession.forwards == 0
        result = {
            "schema": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
            "passed": True, "groups": groups, "group_count": len(groups),
            "real_model_constructor_entries": len(real_model_entries), "image_model_forwards": FakeSession.forwards,
            "worker_processes_spawned": 0, "network_calls": 0,
            "numpy_version": np.__version__, "onnxruntime_version": ort.__version__,
            "bank_npz_sha256": bank.BANK_SHA256, "specification_sha256": bank.SPEC_SHA256,
            "effective_matrix_sha256": bank.MATRIX_SHA256, "shape": [4, 512],
            "class_order": list(bank.CLASSES), "temperature": 100.0,
            "retained80_embedding_replay": False,
            "scope": "Offline loader/startup/cache binding only; no accuracy run or production activation.",
            "source_sha256": {str(p.relative_to(HERE)): sha(p.read_bytes()) for p in [
                Path(__file__), HERE / "downstream/qualified_prompt_bank.py", HERE / "downstream/runtime_factory.py",
                HERE / "downstream/pipeline_worker.py", HERE / "downstream/pureline_addon_candidate.py",
                HERE / "downstream/ort_cpu_options.py", HERE / "candidate.toml", HERE / "runtime-contract.json"]},
        }
    text = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
