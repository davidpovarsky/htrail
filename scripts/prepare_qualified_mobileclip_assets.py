#!/usr/bin/env python3
"""Import the unchanged qualified MobileCLIP source bytes; never convert or infer.

No release asset ID is assumed. Until the exact archive is published and read back,
callers must select an explicit local archive/models directory. The common build
script only opts in when one of the documented input environment variables is set.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
import urllib.error
import zipfile

import pureline_native_assets as assets
import prepare_pureline_native_assets as releases

MODEL_NAME = "MobileCLIP2S2ImageEncoder"
PACKAGE_NAME = MODEL_NAME + ".mlpackage"
MODELS_RELATIVE = Path("Vendor/AI-Image-Classifier/AI-Image-Classifier/Models")
ARCHIVE_NAME = "pureline-mobileclip2-s2-source-qualified-v1.zip"
ARCHIVE_BYTES = 71802694
ARCHIVE_SHA256 = "250b0879d18f23813641244ec37d69ef69d3f4c408f4098eca192ef3ad4fa0bb"
MAX_ARCHIVE_BYTES = 80 * 1024 * 1024
FILES = [
    {
        "path": "MobileCLIP2S2-MODEL-LICENSE.md",
        "bytes": 6141,
        "sha256": "b939e6c51a3e6c4fd7ceb2d74e8a6e7dc4cb0a9cd995c08493031251914b0bef"
    },
    {
        "path": "MobileCLIP2S2ConversionReport.json",
        "bytes": 277,
        "sha256": "38db92db33e34a50b688e5b41369baf12e18e11ee9ab2f2edbae3ce55a0f90ce"
    },
    {
        "path": "MobileCLIP2S2ImageEncoder.mlpackage/Data/com.apple.CoreML/model.mlmodel",
        "bytes": 336826,
        "sha256": "b664729faa99f8c8ecdaac2f729435ff11d370abb2b3ee469e78a439bc21a5ad"
    },
    {
        "path": "MobileCLIP2S2ImageEncoder.mlpackage/Data/com.apple.CoreML/weights/weight.bin",
        "bytes": 71397632,
        "sha256": "aeddb3adbdfe179261639817572e49d1d1c19213f84a3bd913a7736e075388a9"
    },
    {
        "path": "MobileCLIP2S2ImageEncoder.mlpackage/Manifest.json",
        "bytes": 617,
        "sha256": "e57ac590814c8ba5b6606e457b6171a4d1ec11dfaa04dd7f9860d44cb9179412"
    },
    {
        "path": "MobileCLIP2S2ModelManifest.json",
        "bytes": 943,
        "sha256": "ccdfeb440160c94a7c9e694011f1e4b3a4dd6d42f7141a1cb6b4ad6359c2a8ac"
    },
    {
        "path": "MobileCLIP2S2PromptEmbeddings.json",
        "bytes": 59054,
        "sha256": "8f411353a134d8c32fd9d6e309bc228481fce5b8dd46e867a864c0f4d139aedf"
    }
]


def qualified_files(repo: Path) -> tuple[dict, list[dict]]:
    source = assets.source_at(repo / assets.RESOURCE_RELATIVE)
    model = next(row for row in source["models"] if row["resource"] == MODEL_NAME)
    package_files = sorted(
        [dict(row, path=PACKAGE_NAME + "/" + row["path"]) for row in model["files"]],
        key=lambda row: row["path"])
    expected = sorted(FILES, key=lambda row: row["path"])
    if (len(expected) != 7 or package_files != [row for row in expected if row["path"].startswith(PACKAGE_NAME + "/")]
            or next(row["sha256"] for row in expected if row["path"] == "MobileCLIP2S2PromptEmbeddings.json")
            != source["originalVendorPromptSHA256"]
            or next(row["sha256"] for row in expected if row["path"] == "MobileCLIP2S2ModelManifest.json")
            != source["originalVendorManifestSHA256"]):
        raise releases.PreparationError("Qualified MobileCLIP inputs disagree with the frozen product source manifest")
    return source, expected


def read_members(data: bytes, expected: list[dict]) -> dict[str, bytes]:
    wanted = {assets.relative_path(row["path"]): row for row in expected}
    if len(wanted) != 7 or len(expected) != 7:
        raise releases.PreparationError("Expected MobileCLIP inventory must contain exactly seven files")
    payloads = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        names = [member.filename for member in members]
        if len(names) != 7 or len(set(names)) != 7 or set(names) != set(wanted):
            raise releases.PreparationError("Archive differs from the exact seven qualified paths")
        for member in members:
            row = wanted[member.filename]
            if (member.is_dir() or stat.S_IFMT(member.external_attr >> 16) != stat.S_IFREG
                    or member.flag_bits & 1 or member.compress_type != zipfile.ZIP_STORED
                    or member.file_size != row["bytes"] or member.compress_size != row["bytes"]):
                raise releases.PreparationError("MobileCLIP archive member has unsupported type, encoding or size")
            with archive.open(member) as stream:
                payload = stream.read(row["bytes"] + 1)
            if len(payload) != row["bytes"] or hashlib.sha256(payload).hexdigest() != row["sha256"]:
                raise releases.PreparationError("MobileCLIP archive member differs from qualified source bytes: " + row["path"])
            payloads[row["path"]] = payload
    return payloads


def verify_file(path: Path, row: dict) -> None:
    data = assets.bounded_data(path, row["bytes"])
    if len(data) != row["bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
        raise releases.PreparationError("Qualified MobileCLIP file identity mismatch: " + row["path"])


def verify_target(root: Path, target: str, expected: list[dict]) -> None:
    if target == PACKAGE_NAME:
        rows = [dict(row, path=row["path"][len(PACKAGE_NAME) + 1:])
                for row in expected if row["path"].startswith(PACKAGE_NAME + "/")]
        assets.verify_tree(root / PACKAGE_NAME, rows)
    else:
        verify_file(root / target, next(row for row in expected if row["path"] == target))


def verify_inputs(root: Path, expected: list[dict]) -> None:
    if root.is_symlink() or not root.is_dir():
        raise releases.PreparationError("Qualified models directory is missing or indirect")
    for target in sorted({PurePosixPath(row["path"]).parts[0] for row in expected}):
        verify_target(root, target, expected)


def checked_destination(repo: Path) -> Path:
    if repo.is_symlink() or not repo.is_dir():
        raise releases.PreparationError("Repository root is missing or indirect")
    current = repo
    for part in MODELS_RELATIVE.parts:
        current = current / part
        if current.is_symlink() or (current.exists() and not current.is_dir()):
            raise releases.PreparationError("Models destination contains an indirect or non-directory parent")
    return current


def stage(repo: Path, source_root: Path, expected: list[dict]) -> dict:
    verify_inputs(source_root, expected)
    destination = checked_destination(repo)
    targets = sorted({PurePosixPath(row["path"]).parts[0] for row in expected})
    present = []
    missing = []
    # Check every existing target before creating any product input.
    for target in targets:
        path = destination / target
        if path.exists() or path.is_symlink():
            verify_target(destination, target, expected)
            present.append(target)
        else:
            missing.append(target)
    installed = []
    if missing:
        destination.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".pureline-mobileclip-stage-", dir=destination) as temporary:
            staged = Path(temporary)
            for row in expected:
                target = staged / assets.relative_path(row["path"])
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source_root / row["path"], target)
            verify_inputs(staged, expected)
            for name in missing:
                target = destination / name
                if target.exists() or target.is_symlink():
                    # A concurrently installed exact artifact is reusable; others fail closed.
                    verify_target(destination, name, expected)
                    present.append(name)
                    continue
                if name == PACKAGE_NAME:
                    (staged / name).rename(target)
                else:
                    os.link(staged / name, target)  # Atomic exclusive file creation; never overwrite.
                installed.append(name)
    verify_inputs(destination, expected)
    return {"installedTargets": installed, "reusedTargets": present, "reusedAllInputs": not installed}


def prepare(repo: Path, *, models_dir: Path | None = None, archive: Path | None = None,
            asset_id: str | None = None) -> dict:
    if sum(value is not None for value in (models_dir, archive, asset_id)) > 1:
        raise releases.PreparationError("Select one models directory, local archive or numeric release asset ID")
    source, expected = qualified_files(repo)
    result = {"passed": True, "phase": "qualified-mobileclip-source", "identity": source["identity"],
              "sourceManifestSHA256": assets.SOURCE_SHA, "modelInferenceCalls": 0, "modelConversions": 0}
    if asset_id is not None:
        releases.asset_endpoint(asset_id, os.environ.get("GITHUB_REPOSITORY", releases.REPOSITORY))
    if models_dir is not None:
        result.update(stage(repo, models_dir, expected), inputKind="explicit-qualified-models")
    elif archive is None and asset_id is None:
        installed = checked_destination(repo)
        verify_inputs(installed, expected)
        result.update(inputKind="existing-qualified-models", reusedAllInputs=True,
                      installedTargets=[], reusedTargets=sorted({PurePosixPath(row["path"]).parts[0] for row in expected}))
    else:
        with tempfile.TemporaryDirectory(prefix="pureline-qualified-mobileclip-") as temporary:
            root = Path(temporary)
            if archive is None:
                archive = root / ARCHIVE_NAME
                releases.download_archive(asset_id, archive, expected_bytes=ARCHIVE_BYTES, deadline_seconds=120)
            data = releases.read_exact_archive(archive, ARCHIVE_BYTES, ARCHIVE_SHA256, maximum=MAX_ARCHIVE_BYTES)
            payloads = read_members(data, expected)
            unpacked = root / "models"
            # No member is materialized until the outer identity and all seven file hashes pass.
            unpacked.mkdir()
            for relative, payload in payloads.items():
                target = unpacked / assets.relative_path(relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
            result.update(stage(repo, unpacked, expected))
        result.update(inputKind="qualified-release-archive" if asset_id is not None else "qualified-local-archive",
                      archiveSHA256=ARCHIVE_SHA256, archiveBytes=ARCHIVE_BYTES)
        if asset_id is not None:
            result["releaseAssetID"] = asset_id
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--models-dir", type=Path)
    group.add_argument("--archive", type=Path)
    group.add_argument("--asset-id")
    args = parser.parse_args()
    models_dir, archive, asset_id = args.models_dir, args.archive, args.asset_id
    if models_dir is None and archive is None and asset_id is None:
        models_value = os.environ.get("PURELINE_QUALIFIED_MOBILECLIP_MODELS")
        archive_value = os.environ.get("PURELINE_QUALIFIED_MOBILECLIP_ARCHIVE")
        asset_id = os.environ.get("PURELINE_NATIVE_MOBILECLIP_ASSET_ID") or None
        models_dir = Path(models_value) if models_value else None
        archive = Path(archive_value) if archive_value else None
    try:
        result = prepare(args.repo_root, models_dir=models_dir, archive=archive, asset_id=asset_id)
    except (releases.PreparationError, assets.AssetError) as error:
        parser.exit(1, "Qualified MobileCLIP staging failed: " + str(error) + "\n")
    except (OSError, ValueError, zipfile.BadZipFile, urllib.error.URLError):
        parser.exit(1, "Qualified MobileCLIP staging failed during bounded file or HTTPS processing\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
