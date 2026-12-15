import XCTest
import NetworkExtension
@testable import PurelineWireGuardValidation

final class PurelineWireGuardTests: XCTestCase {
    // Synthetic public test material, never used by a real peer.
    private var profile: String {
        """
        [Interface]
        PrivateKey = \(Data(repeating: 1, count: 32).base64EncodedString())
        Address = 10.255.0.2/32
        DNS = 10.255.0.53
        MTU = 1280
        [Peer]
        PublicKey = \(Data(repeating: 2, count: 32).base64EncodedString())
        AllowedIPs = 0.0.0.0/0
        Endpoint = 192.0.2.1:51820
        PersistentKeepalive = 25
        """
    }

    @MainActor
    private func remoteProtocol(includeAll: Bool, excludeLocal: Bool) -> NETunnelProviderProtocol {
        let proto = NETunnelProviderProtocol()
        proto.providerBundleIdentifier = PurelineWGContract.providerID
        proto.providerConfiguration = [PurelineWGContract.modeKey: PurelineWGContract.remoteMode]
        proto.includeAllNetworks = includeAll
        proto.excludeLocalNetworks = excludeLocal
        return proto
    }

    @MainActor
    func testRemoteContainmentAcceptsRequiredPersistedFlags() throws {
        try PurelineWGContainment.validate(includeAllNetworks: true, excludeLocalNetworks: false)
        try PurelineVPNSystem.verifyRemoteContainment(remoteProtocol(includeAll: true, excludeLocal: false))
    }

    @MainActor
    func testRemoteContainmentRejectsStaleIPv4OnlyProtocol() {
        XCTAssertThrowsError(try PurelineVPNSystem.verifyRemoteContainment(remoteProtocol(includeAll: false, excludeLocal: false))) { error in
            XCTAssertTrue(error.localizedDescription.contains("Open Pureline"))
            XCTAssertFalse(error.localizedDescription.contains("192.0.2"))
        }
        XCTAssertThrowsError(try PurelineWGContainment.validate(includeAllNetworks: false, excludeLocalNetworks: false))
    }

    @MainActor
    func testRemoteContainmentRejectsLocalNetworkExclusion() {
        XCTAssertThrowsError(try PurelineVPNSystem.verifyRemoteContainment(remoteProtocol(includeAll: true, excludeLocal: true)))
        XCTAssertThrowsError(try PurelineWGContainment.validate(includeAllNetworks: true, excludeLocalNetworks: true))
    }

    @MainActor
    func testRemoteContainmentRejectsBothUnsafeFlags() {
        XCTAssertThrowsError(try PurelineVPNSystem.verifyRemoteContainment(remoteProtocol(includeAll: false, excludeLocal: true)))
        XCTAssertThrowsError(try PurelineWGContainment.validate(includeAllNetworks: false, excludeLocalNetworks: true))
    }

    @MainActor
    func testRemoteContainmentVerificationRejectsWrongModeOrProvider() {
        let proto = remoteProtocol(includeAll: true, excludeLocal: false)
        proto.providerConfiguration = [:]
        XCTAssertThrowsError(try PurelineVPNSystem.verifyRemoteContainment(proto))
        proto.providerConfiguration = [PurelineWGContract.modeKey: PurelineWGContract.remoteMode]
        proto.providerBundleIdentifier = "example.unrelated.provider"
        XCTAssertThrowsError(try PurelineVPNSystem.verifyRemoteContainment(proto))
        XCTAssertThrowsError(try PurelineVPNSystem.verifyRemoteContainment(nil))
    }

    func testAcceptsFullIPv4ProfileAndReportsIPv6Gap() throws {
        let parsed = try PurelineWGProfile.parse(profile)
        XCTAssertEqual(parsed.endpoint, "192.0.2.1:51820")
        XCTAssertFalse(parsed.routesIPv6)
        XCTAssertEqual(parsed.tunnel.peers.count, 1)
    }

    func testRecognizesExplicitIPv6Coverage() throws {
        let text = profile.replacingOccurrences(of: "AllowedIPs = 0.0.0.0/0", with: "AllowedIPs = 0.0.0.0/0, ::/0")
        XCTAssertTrue(try PurelineWGProfile.parse(text).routesIPv6)
    }

    func testRejectsShellHooksRatherThanExecutingOrIgnoringThem() {
        let text = profile.replacingOccurrences(of: "MTU = 1280", with: "PostUp = echo private-data")
        XCTAssertThrowsError(try PurelineWGProfile.parse(text)) { error in
            XCTAssertFalse(error.localizedDescription.contains("private-data"))
        }
    }

    func testRejectsDuplicatePrivateKeyWithoutExposingValue() {
        let text = profile.replacingOccurrences(of: "Address =", with: "PrivateKey = secret-material\nAddress =")
        XCTAssertThrowsError(try PurelineWGProfile.parse(text)) { error in
            XCTAssertFalse(error.localizedDescription.contains("secret-material"))
        }
    }

    func testRejectsDuplicatePeersBeforeUpstreamFatalPrecondition() {
        let peer = profile.components(separatedBy: "[Peer]")[1]
        XCTAssertThrowsError(try PurelineWGProfile.parse(profile + "\n[Peer]" + peer))
    }

    func testRejectsDistinctSecondPeerWithAmbiguousDefaultRoute() {
        let second = """
        [Peer]
        PublicKey = \(Data(repeating: 3, count: 32).base64EncodedString())
        AllowedIPs = 0.0.0.0/0
        Endpoint = 192.0.2.99:51820
        """
        XCTAssertThrowsError(try PurelineWGProfile.parse(profile + "\n" + second)) { error in
            XCTAssertTrue(error.localizedDescription.contains("exactly one Peer"))
            XCTAssertFalse(error.localizedDescription.contains("192.0.2.99"))
        }
    }

    @MainActor
    func testFailedPreferenceReloadThrowsAndClearsPreviousProfile() async throws {
        enum ReadFailure: Error { case unavailable }
        let saved = NETunnelProviderManager()
        let proto = NETunnelProviderProtocol()
        proto.providerBundleIdentifier = PurelineWGContract.providerID
        proto.serverAddress = "192.0.2.1:51820"
        proto.providerConfiguration = [
            PurelineWGContract.modeKey: PurelineWGContract.remoteMode,
            "routesIPv6": true
        ]
        saved.protocolConfiguration = proto
        var failRead = false
        let backend = PurelineVPNSystem(preferenceLoader: {
            if failRead { throw ReadFailure.unavailable }
            return [saved]
        })

        let first = try await backend.load()
        XCTAssertNotNil(first.selected(.remote))
        XCTAssertEqual(first.selected(.remote)?.endpoint, "192.0.2.1:51820")
        XCTAssertTrue(first.selected(.remote)?.routesIPv6 == true)

        failRead = true
        do {
            _ = try await backend.load()
            XCTFail("A mutation-time preference failure must propagate.")
        } catch ReadFailure.unavailable {
            // Expected: the caller must stop before any preference/key mutation.
        } catch {
            XCTFail("Unexpected preference error type.")
        }
        XCTAssertTrue(backend.managers.isEmpty)
        #if targetEnvironment(simulator)
        XCTAssertFalse(PurelineWGController.supportsTunnel)
        #endif
    }

    func testRejectsSplitTunnelPresentedAsWholeDeviceFiltering() {
        XCTAssertThrowsError(try PurelineWGProfile.parse(profile.replacingOccurrences(of: "0.0.0.0/0", with: "10.0.0.0/8")))
    }

    func testRejectsMissingDNSAndInvalidMTU() {
        XCTAssertThrowsError(try PurelineWGProfile.parse(profile.replacingOccurrences(of: "DNS = 10.255.0.53\n", with: "")))
        XCTAssertThrowsError(try PurelineWGProfile.parse(profile.replacingOccurrences(of: "MTU = 1280", with: "MTU = 99999")))
    }

    func testRejectsOversizedAndInvalidKeyMaterial() {
        XCTAssertThrowsError(try PurelineWGProfile.parse(String(repeating: "a", count: 65_537)))
        XCTAssertThrowsError(try PurelineWGProfile.parse(profile.replacingOccurrences(of: Data(repeating: 1, count: 32).base64EncodedString(), with: "bad-secret"))) { error in
            XCTAssertFalse(error.localizedDescription.contains("bad-secret"))
        }
    }

    func testStatisticsProjectionContainsNoRawConfiguration() throws {
        let first = "public_key=do-not-emit\nlast_handshake_time_sec=123\ntx_bytes=8\nrx_bytes=12"
        let second = "public_key=another-peer\nlast_handshake_time_sec=120\ntx_bytes=7\nrx_bytes=4"
        let parsed = try XCTUnwrap(PurelineWGStatistics.parse("private_key=do-not-emit\n" + first + "\n" + second))
        XCTAssertEqual(parsed.receivedBytes, 16)
        XCTAssertEqual(parsed.sentBytes, 15)
        XCTAssertEqual(parsed.latestHandshake, 123)
        let encoded = String(data: try JSONEncoder().encode(parsed), encoding: .utf8)!
        XCTAssertFalse(encoded.contains("do-not-emit"))
        XCTAssertFalse(encoded.contains("private"))
    }

    func testUnavailablePeerCountersAreNotAZeroTrafficSample() {
        let complete = "public_key=fixture\nlast_handshake_time_sec=0\ntx_bytes=0\nrx_bytes=0"
        XCTAssertEqual(PurelineWGStatistics.parse(complete), PurelineWGStatistics())
        for missing in ["", "private_key=ignored", "rx_bytes=1\ntx_bytes=1\nlast_handshake_time_sec=0",
                        "public_key=fixture\nrx_bytes=10\ntx_bytes=2",
                        "public_key=fixture\nlast_handshake_time_sec=0\ntx_bytes=2",
                        "public_key=fixture\nlast_handshake_time_sec=0\nrx_bytes=2",
                        complete + "\npublic_key=incomplete"] {
            XCTAssertNil(PurelineWGStatistics.parse(missing))
        }
    }

    func testMalformedPeerCountersAreUnavailableAndCompleteTotalsSaturate() throws {
        let sample = "public_key=fixture\nlast_handshake_time_sec=1\ntx_bytes=2\nrx_bytes=3"
        for invalid in [sample.replacingOccurrences(of: "rx_bytes=3", with: "rx_bytes=-1"),
                        sample.replacingOccurrences(of: "tx_bytes=2", with: "tx_bytes="),
                        sample.replacingOccurrences(of: "time_sec=1", with: "time_sec=nan"),
                        sample + "\nrx_bytes=4"] {
            XCTAssertNil(PurelineWGStatistics.parse(invalid))
        }
        let maxPeer = "public_key=first\nlast_handshake_time_sec=0\ntx_bytes=18446744073709551615\nrx_bytes=18446744073709551615"
        let total = try XCTUnwrap(PurelineWGStatistics.parse(maxPeer + "\n" + sample))
        XCTAssertEqual(total.receivedBytes, UInt64.max)
        XCTAssertEqual(total.sentBytes, UInt64.max)
        XCTAssertEqual(total.latestHandshake, 1)
    }

    @MainActor
    func testSimulatorCannotReportVPNAsConnected() {
        #if targetEnvironment(simulator)
        let controller = PurelineWGController()
        XCTAssertFalse(PurelineWGController.supportsTunnel)
        XCTAssertFalse(controller.isActive)
        XCTAssertNotEqual(controller.statusLabel, "VPN connected")
        #endif
    }
}
