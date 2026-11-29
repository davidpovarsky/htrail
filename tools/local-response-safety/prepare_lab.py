#!/usr/bin/env python3
"""Stage an exact-source, model-free macOS SwiftPM response-safety lab.

This does not modify the product package, main app workspace, certificates,
simulators, or global SwiftPM configuration. ImageFilterCore here contains only
the exact production configuration value types; no model implementation is
stubbed, built, or called. The complete HTTrailCore is compiled from its tracked
production files. Full iOS app/extension compilation remains a separate gate.
"""
import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", required=True)
    parser.add_argument("--destination", required=True)
    args = parser.parse_args()
    repository = pathlib.Path(args.repository).resolve()
    destination = pathlib.Path(args.destination).resolve()
    if destination.exists():
        raise SystemExit("destination must be new; prior evidence is retained")
    tracked = subprocess.check_output(["git", "-C", str(repository), "ls-files", "Sources/HTTrailCore", "Sources/CZlib"], text=True).splitlines()
    sources = {name: name for name in tracked}
    sources.update({
        "Tests/HTTrailCoreTests/ResponseSafetyTests.swift": "Tests/HTTrailCoreTests/ResponseSafetyTests.swift",
        "Tests/HTTrailCoreTests/RequiredImagePrefixTests.swift": "Tests/HTTrailCoreTests/RequiredImagePrefixTests.swift",
        "iosapp/ImageFilterIntegration/Core/PurelineFilterConfiguration.swift": "Configuration/PurelineFilterConfiguration.swift",
        "iosapp/PurelineIntegration/ImageFiltering/PurelineInspectionAdmissionController.swift": "PolicyTests/PurelineInspectionAdmissionController.swift",
        "iosapp/PurelineIntegration/ImageFiltering/PurelineImageResponsePolicy.swift": "PolicyTests/PurelineImageResponsePolicy.swift",
        "iosapp/RuntimeTests/PurelineLocalDocumentContainmentTests.swift": "PolicyTests/PurelineLocalDocumentContainmentTests.swift",
        "Package.resolved": "Package.resolved",
    })
    destination.mkdir(parents=True)
    inventory = []
    copies = list(sources.items())
    # Compile the same downstream policy into the real loopback test target.
    # The repository's ordinary Core tests do not depend on ImageFilterCore;
    # these additional cases are enabled only in this exact-source lab.
    copies.extend((source, "Tests/HTTrailCoreTests/ProductPolicy/" + pathlib.Path(source).name)
                  for source in [
                      "iosapp/PurelineIntegration/ImageFiltering/PurelineInspectionAdmissionController.swift",
                      "iosapp/PurelineIntegration/ImageFiltering/PurelineImageResponsePolicy.swift"])
    for source, relative in copies:
        original = repository / source
        if not original.is_file() or original.is_symlink():
            raise SystemExit("missing or linked input: " + source)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, target)
        data = target.read_bytes()
        inventory.append({"source": source, "staged": relative, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    original_manifest = (repository / "Package.swift").read_text()
    dependency_start = original_manifest.index("    dependencies: [")
    dependency_end = original_manifest.index("    targets: [", dependency_start)
    dependencies = original_manifest[dependency_start:dependency_end]
    manifest = '''// swift-tools-version: 6.0
import PackageDescription
let package = Package(name: "PurelineResponseSafetyLab", platforms: [.macOS(.v14)],
''' + dependencies + '''
    targets: [
        .systemLibrary(name: "CZlib"),
        .target(name: "HTTrailCore", dependencies: ["CZlib",
            .product(name: "NIOCore", package: "swift-nio"),
            .product(name: "NIOPosix", package: "swift-nio"),
            .product(name: "NIOHTTP1", package: "swift-nio"),
            .product(name: "NIOWebSocket", package: "swift-nio"),
            .product(name: "NIOSSL", package: "swift-nio-ssl"),
            .product(name: "X509", package: "swift-certificates"),
            .product(name: "Crypto", package: "swift-crypto"),
            .product(name: "_CryptoExtras", package: "swift-crypto"),
            .product(name: "SwiftASN1", package: "swift-asn1")
        ], path: "Sources/HTTrailCore", swiftSettings: [.swiftLanguageMode(.v5)]),
        .target(name: "ImageFilterCore", path: "Configuration"),
        .testTarget(name: "HTTrailCoreTests", dependencies: ["HTTrailCore", "ImageFilterCore"], path: "Tests/HTTrailCoreTests",
                    swiftSettings: [.define("PURELINE_IMAGE_POLICY_TESTS")]),
        .testTarget(name: "LocalPolicyTests", dependencies: ["HTTrailCore", "ImageFilterCore"], path: "PolicyTests")
    ])
'''
    (destination / "Package.swift").write_text(manifest)
    receipt = {
        "schema_version": 1,
        "source_commit": subprocess.check_output(["git", "-C", str(repository), "rev-parse", "HEAD"], text=True).strip(),
        "model_calls": 0,
        "full_ios_build": False,
        "production_source_files": inventory,
        "generated_lab_manifest_sha256": hashlib.sha256(manifest.encode()).hexdigest(),
        "product_manifest_sha256": hashlib.sha256(original_manifest.encode()).hexdigest(),
    }
    (destination / "source-inventory.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps({"destination": str(destination), "sources": len(inventory), "source_commit": receipt["source_commit"]}))


if __name__ == "__main__":
    main()
