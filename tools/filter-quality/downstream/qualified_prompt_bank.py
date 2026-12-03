"""One explicitly selected, qualified prompt bank; immutable worker startup only.

The default path is unchanged. This module never loads an image model, edits
settings, or supplies score thresholds. It binds the already-qualified matrix
before requests can populate either worker cache or parent response cache.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from io import BytesIO
import json
from pathlib import Path


ORIGINAL = "original"
BALANCED = "balanced-domain-v1"
CLASSES = ("woman", "man", "uncertain", "notPerson")
BANK_SHA256 = "43e76a0b8f5010af37020b1bfb8a07e9feefa72f6ff9f660682a67bd42335567"
SPEC_SHA256 = "228145ebd18dd243c245ff7a0d21634b99fc988baf34849480314e71b473f959"
ORIGINAL_SHA256 = "26307bbcd9b677b8f0a184882a9c9a7215a72d4f0274cc7ec9ed95faa008bf0b"
MATRIX_SHA256 = "35581a825258e2ccb9b479d9cc62d3cc2a7ca69b24ed657bd9cf1e9a14c67a5e"
BANK_IDENTITY = "balanced-domain-bank-v1:sha256:" + SPEC_SHA256 + ":equal-domain-mean-v1"
_PACKAGE = Path(__file__).resolve().parents[1]
_BANK_PATH = (_PACKAGE / "evidence/balanced-domain-bank-v1-encoding-20261128"
              / "experimental-balanced-domain-v1.npz")
_SPEC_PATH = _PACKAGE / "evidence/balanced-domain-bank-v1-proposal-20261128.json"


def selection_name(settings):
    selected = settings.section("runtime").get("qualified_prompt_bank", ORIGINAL)
    if type(selected) is not str or selected not in (ORIGINAL, BALANCED):
        raise ValueError("unknown-qualified-prompt-bank")
    return selected


def require_worker_selection(settings, expected):
    """The parent's immutable command also governs every replacement worker."""
    if type(expected) is not str or expected not in (ORIGINAL, BALANCED):
        raise ValueError("invalid-frozen-prompt-bank-selection")
    if selection_name(settings) != expected:
        raise ValueError("prompt-bank-change-requires-new-parent-pool")


def _verified_bytes(path, expected):
    content = Path(path).read_bytes()
    if hashlib.sha256(content).hexdigest() != expected:
        raise ValueError("qualified-prompt-bank-file-identity-mismatch")
    return content


def _normalized_npz(content):
    import numpy as np

    with np.load(BytesIO(content), allow_pickle=False) as data:
        if set(data.files) != {"class_names", "embeddings"}:
            raise ValueError("qualified-prompt-bank-npz-schema")
        names = data["class_names"]
        values = data["embeddings"]
        if names.shape != (4,) or names.tolist() != list(CLASSES):
            raise ValueError("qualified-prompt-bank-class-order")
        if (values.dtype != np.dtype("float32") or values.shape != (4, 512)
                or not np.isfinite(values).all()):
            raise ValueError("qualified-prompt-bank-matrix-format")
        norms = np.linalg.norm(values, axis=1, keepdims=True)
        if not np.all(np.abs(norms - 1) < 1e-5):
            raise ValueError("qualified-prompt-bank-nonunit-vectors")
        # Exactly the normalization used by the retained evaluation helper.
        normalized = values / np.maximum(norms, 1e-12)
    return np.ascontiguousarray(normalized, dtype="<f4").tobytes()


@dataclass(frozen=True)
class VerifiedBank:
    matrix_bytes: bytes
    original_matrix_bytes: bytes


def read_qualified_bank(settings):
    if selection_name(settings) == ORIGINAL:
        return None
    if settings.section("runtime").get("mock_models", False):
        raise ValueError("qualified-prompt-bank-requires-real-runtime")
    spec = json.loads(_verified_bytes(_SPEC_PATH, SPEC_SHA256))
    if (spec.get("candidate") != "balanced-domain-bank-v1"
            or spec.get("class_names") != list(CLASSES)
            or spec.get("total_prompts") != 108
            or spec.get("aggregation", {}).get("domain_weights") != {
                "original": 0.25, "painting": 0.25, "drawing": 0.25, "illustration": 0.25}):
        raise ValueError("qualified-prompt-bank-specification")
    matrix = _normalized_npz(_verified_bytes(_BANK_PATH, BANK_SHA256))
    if hashlib.sha256(matrix).hexdigest() != MATRIX_SHA256:
        raise ValueError("qualified-prompt-bank-effective-matrix-mismatch")
    original = _normalized_npz(_verified_bytes(
        settings.path("models.mobileclip.prompt_embeddings_path"), ORIGINAL_SHA256))
    return VerifiedBank(matrix, original)


def bind_qualified_bank(base, bank):
    """Apply once to a newly built owned pipeline, after coverage namespacing."""
    if bank is None:
        return
    import numpy as np

    if type(bank) is not VerifiedBank or hashlib.sha256(bank.matrix_bytes).hexdigest() != MATRIX_SHA256:
        raise ValueError("unverified-qualified-prompt-bank")
    if "qualifiedPromptBank" in base.runtime_info:
        raise ValueError("prompt-bank-already-bound")
    classifier = base.mobileclip.inner
    if classifier.class_names != list(CLASSES) or classifier.temperature != 100.0:
        raise ValueError("qualified-prompt-bank-classifier-contract")
    original = np.frombuffer(bank.original_matrix_bytes, dtype="<f4").reshape(4, 512)
    if not np.array_equal(classifier.embeddings, original):
        raise ValueError("qualified-prompt-bank-original-matrix-mismatch")
    if base.cache.stats()["memoryEntries"] != 0:
        raise ValueError("prompt-bank-binding-requires-fresh-runtime")
    original_namespace = base.cache.namespace
    namespace = hashlib.sha256((original_namespace + ":qualified-prompt-bank:"
                               + BANK_IDENTITY + ":" + BANK_SHA256 + ":" + MATRIX_SHA256)
                              .encode()).hexdigest()[:24]
    # Immutable bytes-backed ndarray: callers cannot re-enable writeability.
    classifier.embeddings = np.frombuffer(bank.matrix_bytes, dtype="<f4").reshape(4, 512)
    base.cache.namespace = namespace
    base.runtime_info["qualifiedPromptBank"] = {
        "selection": BALANCED,
        "mode": "explicit-startup-only",
        "bankIdentity": BANK_IDENTITY,
        "bankFileSHA256": BANK_SHA256,
        "bankSpecificationSHA256": SPEC_SHA256,
        "originalBankFileSHA256": ORIGINAL_SHA256,
        "effectiveClassVectorsSHA256": MATRIX_SHA256,
        "classOrder": list(CLASSES),
        "temperature": 100.0,
        "originalCacheNamespace": original_namespace,
        "bankQualifiedCacheNamespace": namespace,
        "cacheEnabled": base.cache.enabled,
        "freshCacheMemoryEntries": 0,
        "extraPerImageModelCalls": 0,
    }
