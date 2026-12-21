#!/usr/bin/env python3
"""Compose the exact qualified MobileCLIP source only from an identical weight file.

Fresh converted inputs are read-only. Six small original members come from Git;
the 71 MB weight file stays external and must match its frozen size and SHA-256.
A JSON before/after receipt is emitted even when the input guard fails.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath
import shutil
import tempfile

import pureline_native_assets as assets
import prepare_qualified_mobileclip_assets as qualified
import prepare_pureline_native_assets as releases

TEMPLATE_RELATIVE = Path("scripts/qualified_mobileclip_source")
WEIGHT_PATH = qualified.PACKAGE_NAME + "/Data/com.apple.CoreML/weights/weight.bin"


class CompositionError(ValueError):
    pass


def inspect_generated(root: Path, expected: list[dict]) -> list[dict]:
    observed = assets.inventory(root)
    allowed_files = {row["path"] for row in expected}
    allowed_directories = {parent.as_posix() for relative in allowed_files
                           for parent in PurePosixPath(relative).parents if parent.as_posix() != "."}
    if any(row["path"] not in allowed_files for row in observed):
        raise CompositionError("Converted inputs contain an unexpected file path")
    for path in root.rglob("*"):
        if path.is_dir() and path.relative_to(root).as_posix() not in allowed_directories:
            raise CompositionError("Converted inputs contain an unexpected directory path")
    return observed


def compose(repo: Path, converted: Path, output: Path) -> dict:
    result = {"schema": 1, "phase": "exact-mobileclip-source-composition", "passed": False,
              "convertedModels": str(converted), "outputModels": str(output),
              "expectedSourceManifestSHA256": assets.SOURCE_SHA,
              "modelConversions": 0, "modelInferenceCalls": 0,
              "outputModelFilesWritten": False, "temporaryCompositionAttempted": False}
    try:
        source, expected = qualified.qualified_files(repo)
        result["identity"] = source["identity"]
        result["sourceManifestSHA256"] = assets.SOURCE_SHA
        result["sourceBefore"] = inspect_generated(converted, expected)
        weight = next(row for row in expected if row["path"] == WEIGHT_PATH)
        actual_weight = next((row for row in result["sourceBefore"] if row["path"] == WEIGHT_PATH), None)
        result["weightGuard"] = {"passed": actual_weight == weight,
                                 "expected": weight, "observed": actual_weight}
        if actual_weight != weight:
            raise CompositionError("Converted weight size/SHA does not match the exact qualified weight")

        templates = repo / TEMPLATE_RELATIVE
        small_files = [row for row in expected if row["path"] != WEIGHT_PATH]
        if len(small_files) != 6:
            raise CompositionError("Exactly six pinned non-weight members are required")
        assets.verify_tree(templates, small_files)
        result["templatesBefore"] = assets.inventory(templates)
        result["restoredPaths"] = [row["path"] for row in small_files]
        if (output.is_symlink() or output.parent.is_symlink() or not output.parent.is_dir()
                or output.resolve().is_relative_to(converted.resolve())
                or output.resolve().is_relative_to(templates.resolve())):
            raise CompositionError("Output must be an owned directory outside all input trees")

        result["outputBefore"] = assets.inventory(output) if output.exists() else None
        if output.exists():
            assets.verify_tree(output, expected)
            result["reusedExactOutput"] = True
            result["sourceAfter"] = inspect_generated(converted, expected)
            result["templatesAfter"] = assets.inventory(templates)
        else:
            result["reusedExactOutput"] = False
            result["temporaryCompositionAttempted"] = True
            with tempfile.TemporaryDirectory(prefix=".pureline-exact-compose-", dir=output.parent) as temporary:
                staged = Path(temporary) / "models"
                staged.mkdir()
                for row in expected:
                    target = staged / assets.relative_path(row["path"])
                    target.parent.mkdir(parents=True, exist_ok=True)
                    origin = converted if row["path"] == WEIGHT_PATH else templates
                    shutil.copyfile(origin / row["path"], target)
                assets.verify_tree(staged, expected)
                result["sourceAfter"] = inspect_generated(converted, expected)
                result["templatesAfter"] = assets.inventory(templates)
                if (result["sourceBefore"] != result["sourceAfter"]
                        or result["templatesBefore"] != result["templatesAfter"]):
                    raise CompositionError("Source changed during exact composition")
                if output.exists() or output.is_symlink():
                    raise CompositionError("Output appeared during exact composition; no replacement is allowed")
                staged.rename(output)
                result["outputModelFilesWritten"] = True

        if (result["sourceBefore"] != result["sourceAfter"]
                or result["templatesBefore"] != result["templatesAfter"]):
            raise CompositionError("Source changed during exact composition")
        assets.verify_tree(output, expected)
        result["outputAfter"] = assets.inventory(output)
        result["sourceUnchanged"] = True
        result["templatesUnchanged"] = True
        result["passed"] = True
    except (CompositionError, assets.AssetError, releases.PreparationError) as error:
        result["error"] = str(error)
    except OSError:
        result["error"] = "Bounded source composition could not access its owned files"
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--converted-models", type=Path, required=True)
    parser.add_argument("--output-models", type=Path, required=True)
    args = parser.parse_args()
    result = compose(args.repo_root, args.converted_models, args.output_models)
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
