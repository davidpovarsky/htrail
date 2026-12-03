"""Explicit test-only prompt injection; production imports never use this file."""
from __future__ import annotations
from dataclasses import dataclass
import copy, hashlib, json
from pathlib import Path
import numpy as np

CLASSES = ["woman", "man", "uncertain", "notPerson"]

def file_sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def settings_sha(settings):
    return hashlib.sha256(json.dumps(settings.data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
def normalized(values):
    return values / np.maximum(np.linalg.norm(values, axis=1, keepdims=True), 1e-12)

@dataclass(frozen=True)
class VerifiedBank:
    embeddings: np.ndarray
    original_embeddings: np.ndarray
    file_sha256: str
    original_file_sha256: str
    manifest_sha256: str
    identity: str

def read_verified_bank(spec, *, allowed_root):
    root = Path(allowed_root).resolve()
    bank_path = Path(spec["npz_path"]).resolve()
    if not bank_path.is_relative_to(root): raise ValueError("experimental-bank-outside-owned-lab")
    if file_sha(bank_path) != spec["npz_sha256"]: raise ValueError("experimental-bank-hash-mismatch")
    original_path = Path(spec["original_npz_path"])
    if file_sha(original_path) != spec["original_npz_sha256"]: raise ValueError("original-bank-hash-mismatch")
    if (not spec["identity"].startswith("experimental-balanced-domain-bank-v1:sha256:") or
            spec["manifest_sha256"] not in spec["identity"]):
        raise ValueError("missing-explicit-experimental-identity")
    def load(path):
        with np.load(path, allow_pickle=False) as data:
            if data["class_names"].tolist() != CLASSES: raise ValueError("class-order-mismatch")
            values = np.asarray(data["embeddings"], dtype=np.float32)
        if values.shape != (4,512) or not np.isfinite(values).all(): raise ValueError("invalid-class-vectors")
        if not np.all(np.abs(np.linalg.norm(values,axis=1)-1) < 1e-5): raise ValueError("nonunit-class-vectors")
        values = normalized(values).copy();values.setflags(write=False)
        return values
    return VerifiedBank(load(bank_path), load(original_path), spec["npz_sha256"],
                        spec["original_npz_sha256"], spec["manifest_sha256"], spec["identity"])

def build_with_experimental_bank(original_builder, settings, bank):
    # Refuse this before constructing sessions: experiments cannot inherit
    # previously computed original-bank image decisions.
    if settings.section("cache").get("enabled") is not False:
        raise ValueError("experimental-replay-requires-disabled-cache")
    before = copy.deepcopy(settings.data)
    before_sha = settings_sha(settings)
    runtime = original_builder(settings)
    base = runtime.pipeline
    while "inner" in vars(base): base = base.inner
    classifier = base.mobileclip.inner
    if classifier.class_names != CLASSES or classifier.temperature != 100.0:
        raise ValueError("unexpected-classifier-contract")
    if not np.array_equal(classifier.embeddings, bank.original_embeddings):
        raise ValueError("original-prototypes-not-observed-before-injection")
    if base.cache.enabled is not False or base.cache.stats()["memoryEntries"] != 0:
        raise ValueError("experimental-replay-cache-not-fresh")
    if settings.data != before: raise ValueError("settings-mutated-during-runtime-build")
    original_namespace = base.cache.namespace
    namespace = hashlib.sha256((original_namespace+":experimental-bank:"+bank.file_sha256).encode()).hexdigest()[:24]
    classifier.embeddings = bank.embeddings.copy()
    classifier.embeddings.setflags(write=False)
    base.cache.namespace = namespace
    proof = {"mode":"explicit-test-only-experimental-prompt-bank", "bankIdentity":bank.identity,
        "bankFileSHA256":bank.file_sha256, "bankManifestSHA256":bank.manifest_sha256,
        "activeOriginalBankSHA256":bank.original_file_sha256,
        "effectiveClassVectorsSHA256":hashlib.sha256(np.ascontiguousarray(classifier.embeddings).tobytes()).hexdigest(),
        "originalCacheNamespace":original_namespace, "bankQualifiedCacheNamespace":namespace,
        "cacheEnabled":False, "freshCacheMemoryEntries":0,
        "settingsSHA256Before":before_sha, "settingsSHA256After":settings_sha(settings),
        "policyProcessingImageModelWeightsAndTemperatureChanged":False,
        "classPrototypesChanged":True,
        "extraPerImageModelCalls":0, "classOrder":CLASSES, "temperature":100.0}
    if proof["settingsSHA256After"] != before_sha: raise ValueError("settings-mutated-during-injection")
    base.runtime_info["experimentalPromptBank"] = proof
    return runtime, proof
