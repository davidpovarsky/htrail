#!/usr/bin/env python3
"""Verify Xcode's SwiftPM resolution against the reviewed SVG source pin.

No network, dependency installation, model loading or modification of the lock.
The same ImageFilterCore build is linked by the app, extension and test host.
"""
import argparse
import hashlib
import json
import pathlib
import subprocess


def read_metadata(path, limit):
    if path.is_symlink():
        raise ValueError("SVG dependency metadata must be ordinary files")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("SVG dependency metadata size limit")
    return data, json.loads(data)


def verify_workspace_state(package_directory, pin):
    """Attest the exact checkout used when Xcode has not emitted a lockfile."""
    package_directory = pathlib.Path(package_directory).resolve()
    state_bytes, workspace = read_metadata(package_directory / "workspace-state.json", 1048576)
    dependencies = workspace["object"]["dependencies"]
    matches = [row for row in dependencies if row["packageRef"]["identity"] == pin["identity"]]
    if len(matches) != 1:
        raise ValueError("Reviewed SVG dependency must occur exactly once in SwiftPM workspace state")

    dependency = matches[0]
    reference = dependency["packageRef"]
    state = dependency["state"]
    if reference["location"] != pin["repository"]:
        raise ValueError("SVG dependency repository differs from reviewed source")
    if state["name"] not in ("checkout", "sourceControlCheckout") or state["checkoutState"]["revision"] != pin["revision"]:
        raise ValueError("SVG dependency revision differs from reviewed source")

    checkout_root = package_directory / "checkouts"
    checkout = checkout_root / dependency["subpath"]
    if checkout.resolve().parent != checkout_root.resolve() or checkout.is_symlink():
        raise ValueError("SVG dependency checkout must be inside SwiftPM's checkout directory")
    git = ["git", "--no-replace-objects", "--no-optional-locks", "-C", str(checkout)]
    top = subprocess.check_output(git + ["rev-parse", "--show-toplevel"], text=True).strip()
    revision = subprocess.check_output(git + ["rev-parse", "--verify", "HEAD"], text=True).strip()
    status = subprocess.check_output(git + ["status", "--porcelain", "--untracked-files=all"], text=True)
    if pathlib.Path(top).resolve() != checkout.resolve() or revision != pin["revision"] or status:
        raise ValueError("SVG dependency checkout does not match the reviewed clean revision")
    return {
        "workspaceStateSHA256": hashlib.sha256(state_bytes).hexdigest(),
        "scope": "Xcode SwiftPM workspace state and exact clean source checkout",
    }


def verify(project_directory, resolved_path=None, source_packages_directory=None):
    root = pathlib.Path(project_directory).resolve()
    pin_path = root / "DependencyPins/SwiftDraw.json"
    lock_path = pathlib.Path(resolved_path) if resolved_path else root / "HTTrailiOS.xcodeproj/project.xcworkspace/xcshareddata/swiftpm/Package.resolved"
    pin_bytes, pin = read_metadata(pin_path, 16384)
    if pin.get("schema") != 1 or pin.get("sourceModified") is not False:
        raise ValueError("SVG source pin is invalid")
    receipt = {
        "schema": 1, "verified": True, "identity": pin["identity"], "revision": pin["revision"],
        "pinSHA256": hashlib.sha256(pin_bytes).hexdigest(),
    }
    if source_packages_directory and not resolved_path and not lock_path.exists() and not lock_path.is_symlink():
        return {**receipt, **verify_workspace_state(source_packages_directory, pin)}

    lock_bytes, lock = read_metadata(lock_path, 1048576)
    pins = lock.get("pins", lock.get("object", {}).get("pins", []))
    matches = [row for row in pins if row.get("identity", row.get("package", "")).lower() == pin["identity"]]
    if len(matches) != 1:
        raise ValueError("Reviewed SVG dependency must occur exactly once in Package.resolved")
    selected = matches[0]
    if selected.get("state", {}).get("revision") != pin["revision"]:
        raise ValueError("SVG dependency revision differs from reviewed source")
    if selected.get("location", selected.get("repositoryURL")) != pin["repository"]:
        raise ValueError("SVG dependency repository differs from reviewed source")
    return {
        **receipt,
        "resolvedSHA256": hashlib.sha256(lock_bytes).hexdigest(),
        "scope": "generated Xcode resolution lock; source checkout and built framework are separately attested",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-directory", required=True)
    parser.add_argument("--resolved")
    parser.add_argument("--source-packages-directory")
    parser.add_argument("--receipt", required=True)
    args = parser.parse_args()
    result = verify(args.project_directory, args.resolved, args.source_packages_directory)
    target = pathlib.Path(args.receipt)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
