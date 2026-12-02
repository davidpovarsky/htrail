#!/usr/bin/env python3
"""Stage pinned product assets, attest each compiled target, verify before signing.

No model inference, dependency installation, download, credential or signing work.
Compiled hashes deliberately belong to this build/platform, not a Simulator run.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import tempfile

SOURCE_SHA = "5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db"
SOURCE_NAME = "PurelineNativeSourceManifest.json"
BANK_NAME = "PurelineBalancedDomainPromptEmbeddings.json"
COMPILED_NAME = "PurelineNativeCompiledAssets.json"
RESOURCE_RELATIVE = Path("iosapp/ImageFilterIntegration/Resources")
MAX_TOTAL = 256 * 1024 * 1024


class AssetError(ValueError):
    pass


def sha_file(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise AssetError("Asset must be a regular file")
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(64 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def bounded_data(path: Path, maximum: int) -> bytes:
    if path.is_symlink() or not path.is_file() or not 0 <= path.stat().st_size <= maximum:
        raise AssetError("Missing, indirect or oversized metadata")
    data = path.read_bytes()
    if len(data) != path.stat().st_size or len(data) > maximum:
        raise AssetError("Metadata changed during read")
    return data


def relative_path(value: str) -> str:
    if not isinstance(value, str) or "\\" in value:
        raise AssetError("Unsafe relative path")
    parts = value.split("/")
    if not parts or any(part in ("", ".", "..") for part in parts) or PurePosixPath(value).is_absolute():
        raise AssetError("Unsafe relative path")
    return value


def inventory(root: Path) -> list[dict]:
    if root.is_symlink() or not root.is_dir():
        raise AssetError("Missing or indirect model directory")
    result = []
    total = 0
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise AssetError("Model directory contains a symlink")
        if path.is_dir():
            continue
        if not path.is_file():
            raise AssetError("Model directory contains a special file")
        size = path.stat().st_size
        total += size
        if len(result) >= 128 or not 0 <= size <= 96 * 1024 * 1024 or total > MAX_TOTAL:
            raise AssetError("Model resource budget exceeded")
        result.append({"path": relative_path(path.relative_to(root).as_posix()), "bytes": size, "sha256": sha_file(path)})
    if not result:
        raise AssetError("Empty model directory")
    return result


def validated_expected(expected: list[dict]) -> list[dict]:
    if not expected or len(expected) > 128:
        raise AssetError("Invalid expected model inventory")
    for item in expected:
        relative_path(item["path"])
        if type(item["bytes"]) is not int or not 0 <= item["bytes"] <= 96 * 1024 * 1024:
            raise AssetError("Invalid expected file size")
        if not isinstance(item["sha256"], str) or len(item["sha256"]) != 64 or any(c not in "0123456789abcdef" for c in item["sha256"]):
            raise AssetError("Invalid expected file hash")
    if len({item["path"] for item in expected}) != len(expected):
        raise AssetError("Duplicate model inventory path")
    return sorted(expected, key=lambda item: item["path"])


def inventory_differences(expected: list[dict], actual: list[dict]) -> list[dict]:
    """Bounded metadata only; never include model payloads or absolute host paths."""
    wanted = {row["path"]: row for row in expected}
    found = {row["path"]: row for row in actual}
    return [{"path": path,
             "status": "missing" if path not in found else "extra" if path not in wanted else "changed",
             "expected": wanted.get(path), "actual": found.get(path)}
            for path in sorted(set(wanted) | set(found)) if wanted.get(path) != found.get(path)]


def verify_tree(root: Path, expected: list[dict]) -> None:
    expected = validated_expected(expected)
    actual = inventory(root)
    if actual != expected:
        differences = inventory_differences(expected, actual)
        detail = {"resource": root.name, "differences": differences[:16],
                  "omittedDifferences": max(0, len(differences) - 16)}
        raise AssetError("Model file identity mismatch: " + json.dumps(detail, sort_keys=True))


def source_at(directory: Path) -> dict:
    data = bounded_data(directory / SOURCE_NAME, 128 * 1024)
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA:
        raise AssetError("Source manifest identity mismatch")
    return json.loads(data)


def verify_bank(directory: Path, source: dict) -> None:
    data = bounded_data(directory / BANK_NAME, 128 * 1024)
    if len(data) != source["prompt"]["bytes"] or hashlib.sha256(data).hexdigest() != source["prompt"]["sha256"]:
        raise AssetError("Product prompt bank identity mismatch")


def verify_raw(repo: Path, source: dict, *, supplemental: Path | None = None) -> None:
    verify_bank(repo / RESOURCE_RELATIVE, source)
    for model in source["models"]:
        path = repo / relative_path(model["sourcePath"])
        if model["resource"] == "PurelineYOLOXNanoDecoded416" and supplemental is not None:
            path = supplemental
        verify_tree(path, model["files"])
    original = repo / "Vendor/AI-Image-Classifier/AI-Image-Classifier/Models"
    if sha_file(original / "MobileCLIP2S2PromptEmbeddings.json") != source["originalVendorPromptSHA256"]:
        raise AssetError("Original Vendor bank changed")
    if sha_file(original / "MobileCLIP2S2ModelManifest.json") != source["originalVendorManifestSHA256"]:
        raise AssetError("Original Vendor model manifest changed")


def inspect_raw(repo: Path) -> dict:
    """Read every pinned resource after a failed preparation; do not stage or run it."""
    source = source_at(repo / RESOURCE_RELATIVE)
    models = []
    for model in source["models"]:
        row = {"resource": model["resource"], "sourcePath": model["sourcePath"], "passed": False}
        try:
            expected = validated_expected(model["files"])
            row["expectedFiles"] = expected
            actual = inventory(repo / relative_path(model["sourcePath"]))
            row["observedFiles"] = actual
            row["differences"] = inventory_differences(expected, actual)
            row["passed"] = actual == expected
        except AssetError as error:
            row["error"] = str(error)
        except OSError:
            row["error"] = "Model inventory could not be read"
        models.append(row)

    metadata = []
    original = "Vendor/AI-Image-Classifier/AI-Image-Classifier/Models/"
    expected_metadata = [
        ((RESOURCE_RELATIVE / BANK_NAME).as_posix(), source["prompt"]["sha256"], source["prompt"]["bytes"]),
        (original + "MobileCLIP2S2PromptEmbeddings.json", source["originalVendorPromptSHA256"], None),
        (original + "MobileCLIP2S2ModelManifest.json", source["originalVendorManifestSHA256"], None),
    ]
    for relative, expected_sha, expected_bytes in expected_metadata:
        row = {"path": relative, "expectedSHA256": expected_sha, "passed": False}
        if expected_bytes is not None:
            row["expectedBytes"] = expected_bytes
        try:
            data = bounded_data(repo / relative_path(relative), 128 * 1024)
            row["observedBytes"] = len(data)
            row["observedSHA256"] = hashlib.sha256(data).hexdigest()
            row["passed"] = (row["observedSHA256"] == expected_sha
                             and (expected_bytes is None or len(data) == expected_bytes))
        except AssetError as error:
            row["error"] = str(error)
        except OSError:
            row["error"] = "Metadata could not be read"
        metadata.append(row)
    return {"schema": 1, "phase": "inspect-raw", "identity": source["identity"],
            "sourceManifestSHA256": SOURCE_SHA, "models": models, "metadata": metadata,
            "passed": all(row["passed"] for row in models + metadata), "modelInferenceCalls": 0}


def stage(repo: Path, package: Path) -> dict:
    source = source_at(repo / RESOURCE_RELATIVE)
    verify_raw(repo, source, supplemental=package)
    supplemental = next(item for item in source["models"] if item["resource"] == "PurelineYOLOXNanoDecoded416")
    destination = repo / supplemental["sourcePath"]
    if destination.exists() or destination.is_symlink():
        # Never replace another agent's or an unrecognized model artifact.
        verify_tree(destination, supplemental["files"])
        reused = True
    else:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(prefix=".pureline-native-stage-", dir=destination.parent))
        try:
            for item in supplemental["files"]:
                target = temporary / item["path"]
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(package / item["path"], target)
            verify_tree(temporary, supplemental["files"])
            temporary.rename(destination)
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)  # Only this invocation's owned temporary directory.
        reused = False
    return {"passed": True, "phase": "stage", "identity": source["identity"], "sourceManifestSHA256": SOURCE_SHA,
            "reusedExactPackage": reused, "modelInferenceCalls": 0}


def verify_bundle(bundle: Path) -> dict:
    source = source_at(bundle)
    verify_bank(bundle, source)
    data = bounded_data(bundle / COMPILED_NAME, 1024 * 1024)
    compiled = json.loads(data)
    expected_names = {item["resource"] for item in source["models"]}
    models = compiled.get("models", [])
    if (type(compiled.get("schema")) is not int or compiled.get("schema") != 1 or compiled.get("identity") != source["identity"]
            or compiled.get("sourceManifestSHA256") != SOURCE_SHA
            or len(models) != len(expected_names) or {item.get("resource") for item in models} != expected_names):
        raise AssetError("Compiled manifest identity mismatch")
    total = 0
    for model in models:
        verify_tree(bundle / (model["resource"] + ".mlmodelc"), model["files"])
        total += sum(item["bytes"] for item in model["files"])
    if total > MAX_TOTAL:
        raise AssetError("Total compiled resource budget exceeded")
    return {"passed": True, "phase": "verify-bundle", "identity": source["identity"], "sourceManifestSHA256": SOURCE_SHA,
            "compiledManifestSHA256": hashlib.sha256(data).hexdigest(), "compiledBytes": total,
            "modelCount": len(models), "modelInferenceCalls": 0}


def attest(repo: Path, bundle: Path, platform: str, sdk: str) -> dict:
    source = source_at(repo / RESOURCE_RELATIVE)
    verify_raw(repo, source)
    if source_at(bundle) != source:
        raise AssetError("Copied source manifest changed")
    verify_bank(bundle, source)
    models = [{"resource": item["resource"], "files": inventory(bundle / (item["resource"] + ".mlmodelc"))}
              for item in source["models"]]
    if sum(file["bytes"] for model in models for file in model["files"]) > MAX_TOTAL:
        raise AssetError("Total compiled resource budget exceeded")
    compiled = {"schema": 1, "identity": source["identity"], "sourceManifestSHA256": SOURCE_SHA,
                "build": {"platform": platform, "sdk": sdk}, "models": models}
    data = (json.dumps(compiled, indent=2, sort_keys=True) + "\n").encode()
    destination = bundle / COMPILED_NAME
    if destination.is_symlink():
        raise AssetError("Indirect compiled manifest destination")
    descriptor, name = tempfile.mkstemp(prefix=".pureline-native-attest-", dir=bundle)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    result = verify_bundle(bundle)
    result["phase"] = "attest-build"
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["stage", "attest-build", "verify-bundle", "inspect-raw"])
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--yolox-package", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--platform", default=os.environ.get("PLATFORM_NAME", "unspecified"))
    parser.add_argument("--sdk", default=os.environ.get("SDK_VERSION_ACTUAL", "unspecified"))
    args = parser.parse_args()
    if args.phase == "inspect-raw":
        try:
            result = inspect_raw(args.repo_root)
        except (AssetError, OSError, ValueError):
            result = {"schema": 1, "phase": "inspect-raw", "passed": False,
                      "error": "Pinned source manifest is missing, unreadable or invalid",
                      "sourceManifestSHA256": SOURCE_SHA, "modelInferenceCalls": 0}
    elif args.phase == "stage":
        if args.yolox_package is None:
            parser.error("stage requires --yolox-package")
        result = stage(args.repo_root, args.yolox_package)
    else:
        if args.bundle is None:
            parser.error("bundle phase requires --bundle")
        result = (attest(args.repo_root, args.bundle, args.platform, args.sdk)
                  if args.phase == "attest-build" else verify_bundle(args.bundle))
    print(json.dumps(result, sort_keys=True))
    if args.phase == "inspect-raw" and not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
