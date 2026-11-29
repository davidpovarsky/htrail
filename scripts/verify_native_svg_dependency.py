#!/usr/bin/env python3
"""Verify the generated Xcode SwiftPM lock against the reviewed SVG source pin.

No network, dependency installation, model loading or modification of the lock.
The same ImageFilterCore build is linked by the app, extension and test host.
"""
import argparse
import hashlib
import json
import pathlib


def verify(project_directory, resolved_path=None):
    root = pathlib.Path(project_directory).resolve()
    pin_path = root / "DependencyPins/SwiftDraw.json"
    lock_path = pathlib.Path(resolved_path) if resolved_path else root / "HTTrailiOS.xcodeproj/project.xcworkspace/xcshareddata/swiftpm/Package.resolved"
    if pin_path.is_symlink() or lock_path.is_symlink():
        raise ValueError("SVG dependency pin/lock must be ordinary files")
    pin_bytes = pin_path.read_bytes()
    lock_bytes = lock_path.read_bytes()
    if len(pin_bytes) > 16384 or len(lock_bytes) > 1048576:
        raise ValueError("SVG dependency metadata size limit")
    pin = json.loads(pin_bytes)
    lock = json.loads(lock_bytes)
    if pin.get("schema") != 1 or pin.get("sourceModified") is not False:
        raise ValueError("SVG source pin is invalid")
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
        "schema": 1, "verified": True, "identity": pin["identity"], "revision": pin["revision"],
        "pinSHA256": hashlib.sha256(pin_bytes).hexdigest(),
        "resolvedSHA256": hashlib.sha256(lock_bytes).hexdigest(),
        "scope": "generated Xcode resolution lock; source checkout and built framework are separately attested",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-directory", required=True)
    parser.add_argument("--resolved")
    parser.add_argument("--receipt", required=True)
    args = parser.parse_args()
    result = verify(args.project_directory, args.resolved)
    target = pathlib.Path(args.receipt)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
