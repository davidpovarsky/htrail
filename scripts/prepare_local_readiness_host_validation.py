#!/usr/bin/env python3
"""Prepare a source-pinned macOS XCTest fixture for local readiness epochs.

The production coordinator, health and localization sources are copied verbatim.
The state/protocol declarations and traffic statistics are exact source excerpts.
The real profile-mutating backend is excluded; VPNFixture is always injected.
This fixture cannot establish device VPN, model, or simulator acceptance.
"""
import argparse
import hashlib
import json
import pathlib
import subprocess

BASELINE = "b5649e678fc92e127fafa8efa17b55d81ecd2624"
COORDINATOR = "iosapp/WireGuardIntegration/App/PurelineVPNCoordinator.swift"
SYSTEM = "iosapp/WireGuardIntegration/App/PurelineVPNSystem.swift"
PROFILE = "iosapp/WireGuardIntegration/Shared/PurelineWGProfile.swift"
HEALTH = "iosapp/WireGuardIntegration/App/PurelineFilterHealth.swift"
L10N = "iosapp/WireGuardIntegration/App/PurelineL10n.swift"
TEST = "iosapp/WireGuardTests/PurelineVPNLifecycleTests.swift"
PACKAGE = """// swift-tools-version: 6.0
import PackageDescription
let package = Package(
    name: "PurelineLocalReadinessHostValidation",
    platforms: [.macOS(.v13)],
    targets: [
        .target(name: "PurelineWireGuardValidation"),
        .testTarget(name: "PurelineLocalReadinessHostTests",
                    dependencies: ["PurelineWireGuardValidation"])
    ],
    swiftLanguageModes: [.v5]
)
"""
BACKEND = """
// Test-only fail-closed placeholder. Every test injects VPNFixture instead.
@MainActor
final class PurelineVPNSystem: PurelineVPNManaging {
    var onChange: (() -> Void)?
    private var failure: PurelineVPNFailure {
        .message("Host validation requires the injected VPNFixture backend")
    }
    func load() async throws -> PurelineVPNSystemState { throw failure }
    func disableOnDemand() async throws { throw failure }
    func stop(profileIDs: [String]) { preconditionFailure("No real profile operations in host fixture") }
    func start(_ mode: PurelineVPNMode, whileCurrent: () -> Bool) async throws { throw failure }
    func installRemote(_ source: String) async throws { throw failure }
    func installLocal(port: Int) async throws { throw failure }
    func requestStatistics(_ reply: @escaping (Data?) -> Void) throws { throw failure }
}
"""

def sha(value):
    return hashlib.sha256(value).hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", required=True, type=pathlib.Path)
    parser.add_argument("--output-root", required=True, type=pathlib.Path)
    args = parser.parse_args()
    root = args.source_root.resolve()
    out = args.output_root.resolve()
    if out.exists():
        raise SystemExit("Output directory already exists; use a new owned destination")
    actual = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    inputs = {p: (root / p).read_bytes() for p in [COORDINATOR, SYSTEM, PROFILE, HEALTH, L10N, TEST]}
    baseline = subprocess.check_output(["git", "-C", str(root), "show", BASELINE + ":" + COORDINATOR])
    system = inputs[SYSTEM].decode()
    marker = "@MainActor\nfinal class PurelineVPNSystem:"
    if system.count(marker) != 1:
        raise SystemExit("Unexpected VPNSystem declaration; inspect fixture boundary")
    declarations = system.split(marker, 1)[0]
    profile = inputs[PROFILE].decode()
    stats_marker = "struct PurelineWGStatistics: Codable, Equatable {"
    if profile.count(stats_marker) != 1:
        raise SystemExit("Unexpected statistics declaration; inspect fixture boundary")
    statistics = "import Foundation\n\n" + stats_marker + profile.split(stats_marker, 1)[1]
    manifest = {
        "schema": 1, "head": actual, "baseline": BASELINE,
        "scope": "Native macOS coordinator logic with real Combine/NetworkExtension; injected backend only",
        "excluded": ["physical VPN", "PacketTunnel execution", "model inference", "simulator UI", "signing"],
        "source_inputs": {p: {"sha256": sha(b), "bytes": len(b)} for p, b in inputs.items()},
        "baseline_coordinator_sha256": sha(baseline),
        "candidate_coordinator_sha256": sha(inputs[COORDINATOR]),
        "fixtures": {}
    }
    out.mkdir(parents=True)
    for label, source in [("baseline", baseline), ("candidate", inputs[COORDINATOR])]:
        package = out / label
        module = package / "Sources" / "PurelineWireGuardValidation"
        tests = package / "Tests" / "PurelineLocalReadinessHostTests"
        module.mkdir(parents=True); tests.mkdir(parents=True)
        files = {
            "Package.swift": PACKAGE.encode(),
            "Sources/PurelineWireGuardValidation/PurelineVPNCoordinator.swift": source,
            "Sources/PurelineWireGuardValidation/PurelineVPNStateFixture.swift": (declarations + BACKEND).encode(),
            "Sources/PurelineWireGuardValidation/PurelineWGStatistics.swift": statistics.encode(),
            "Sources/PurelineWireGuardValidation/PurelineFilterHealth.swift": inputs[HEALTH],
            "Sources/PurelineWireGuardValidation/PurelineL10n.swift": inputs[L10N],
            "Tests/PurelineLocalReadinessHostTests/PurelineVPNLifecycleTests.swift": inputs[TEST]
        }
        manifest["fixtures"][label] = {}
        for name, content in files.items():
            (package / name).write_bytes(content)
            manifest["fixtures"][label][name] = {"sha256": sha(content), "bytes": len(content)}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps({"output": str(out), "manifest_sha256": sha((out / "manifest.json").read_bytes()),
                      "baseline": sha(baseline), "candidate": sha(inputs[COORDINATOR])}))

if __name__ == "__main__":
    main()
