import XCTest
import NetworkExtension
@testable import PurelineWireGuardValidation

@MainActor
private final class VPNFixture: PurelineVPNManaging {
    var onChange: (() -> Void)?
    var state = PurelineVPNSystemState(profiles: PurelineVPNMode.allCases.map {
        PurelineVPNProfileState(id: $0.rawValue, mode: $0, status: .disconnected,
                                selected: true, endpoint: "192.0.2.1:51820")
    })
    var loadError = false
    var onDemandError = false
    var onDemandSaves = 0
    var starts: [PurelineVPNMode] = []
    var stops: [String] = []
    var installs = 0
    var removals = 0
    var startGate: (() async -> Void)?
    var statisticsReply: ((Data?) -> Void)?

    func load() async throws -> PurelineVPNSystemState {
        if loadError { throw PurelineVPNFailure.message("Fixture preference read failed") }
        return state
    }
    func disableOnDemand() async throws {
        onDemandSaves += 1
        if onDemandError { throw PurelineVPNFailure.message("Fixture on-demand save failed") }
    }
    func stop(profileIDs: [String]) {
        for id in profileIDs {
            guard let p = state.profiles.first(where: { $0.id == id }), p.status != .disconnecting else { continue }
            stops.append(id); emit(id: id, status: .disconnecting)
        }
    }
    func start(_ mode: PurelineVPNMode, whileCurrent: () -> Bool) async throws {
        if let startGate { await startGate() }
        guard whileCurrent() else { throw CancellationError() }
        XCTAssertTrue(state.active.allSatisfy { $0.mode == mode && $0.selected }, "Competing profile was started")
        starts.append(mode)
        if let index = state.profiles.firstIndex(where: { $0.mode == mode && $0.selected }) {
            state.profiles[index].onDemand = true
        }
        if state.status(mode) != .connected { emit(mode, .connecting) }
    }
    func removeRemote() async throws { removals += 1 }
    func installRemote(_ source: String) async throws { installs += 1 }
    func installLocal(port: Int) async throws { installs += 1 }
    func requestStatistics(_ reply: @escaping (Data?) -> Void) throws { statisticsReply = reply }

    func emit(_ mode: PurelineVPNMode, _ status: NEVPNStatus) { emit(id: mode.rawValue, status: status) }
    func emit(id: String, status: NEVPNStatus) {
        state.profiles = state.profiles.map {
            $0.id == id ? PurelineVPNProfileState(id: $0.id, mode: $0.mode, status: status,
                selected: $0.selected, endpoint: $0.endpoint, routesIPv6: $0.routesIPv6,
                configurationReference: $0.configurationReference,
                connectedAt: status == .disconnected ? nil : $0.connectedAt, onDemand: $0.onDemand) : $0
        }
        onChange?()
    }
}

#if os(iOS)
private final class DeviceMemory: PurelineMembershipStoring {
    var member: PurelineMembership?
    var lock: PurelineCodeLock?
    func load() -> PurelineMembership? { member }
    func save(_ value: PurelineMembership?) { member = value }
    func loadLock() -> PurelineCodeLock? { lock }
    func saveLock(_ lock: PurelineCodeLock?) { self.lock = lock }
}
#endif

@MainActor
final class PurelineVPNLifecycleTests: XCTestCase {
    private func coordinator(_ fixture: VPNFixture, timeout: TimeInterval = 5,
                             initial: PurelineVPNMode = .remote) -> PurelineVPNCoordinator {
        PurelineVPNCoordinator(backend: fixture, supportsTunnel: true, operationTimeout: timeout,
            healthLoader: { throw PurelineVPNFailure.message("Fixture server unavailable") },
            initialMode: initial, useLaunchPreview: false)
    }

    private func eventually(_ predicate: () -> Bool, file: StaticString = #filePath, line: UInt = #line) async {
        for _ in 0..<200 {
            if predicate() { return }
            try? await Task.sleep(nanoseconds: 5_000_000)
        }
        XCTFail("Expected lifecycle event did not arrive", file: file, line: line)
    }

    #if os(iOS)
    func testLockRequiresMembershipRemoteConnectionAndApproval() async {
        let fixture = VPNFixture(), memory = DeviceMemory()
        let subject = coordinator(fixture)
        let unjoined = PurelineDevice(coordinator: subject, store: memory)
        await unjoined.lock(code: "1234")
        XCTAssertFalse(unjoined.locked)
        memory.member = .init(token: "test", certificate: "", device: nil, trusted: false)
        fixture.emit(.remote, .connected)
        await subject.refresh()
        let untrusted = PurelineDevice(coordinator: subject, store: memory)
        await untrusted.lock(code: "1234")
        XCTAssertFalse(untrusted.locked)
        memory.member?.trusted = true
        let device = PurelineDevice(coordinator: subject, store: memory)
        fixture.emit(.remote, .disconnected)
        await subject.refresh()
        await device.lock(code: "1234")
        XCTAssertFalse(device.locked)
        fixture.emit(.local, .connected)
        await subject.refresh()
        await device.lock(code: "1234")
        XCTAssertFalse(device.locked)
        fixture.emit(.local, .disconnected)
        fixture.emit(.remote, .connected)
        await subject.refresh()
        await device.lock(code: "1234")
        XCTAssertTrue(device.locked)
        XCTAssertNotNil(memory.lock)
    }

    func testReinstallKeepsOnlyALockWithAMembership() async throws {
        let memory = DeviceMemory()
        memory.lock = try PurelineCodeLock.create(code: "1234")
        memory.member = .init(token: "test", certificate: "", device: nil, trusted: true)
        let device = PurelineDevice(coordinator: coordinator(VPNFixture()), store: memory)
        XCTAssertTrue(device.locked)
        memory.member = nil
        let orphan = PurelineDevice(coordinator: coordinator(VPNFixture()), store: memory)
        XCTAssertFalse(orphan.locked)
        XCTAssertNil(memory.lock)
    }

    func testLockedProfilesCannotBeReplacedStoppedOrSwitched() async throws {
        let fixture = VPNFixture(), memory = DeviceMemory()
        memory.member = .init(token: "test", certificate: "", device: nil)
        memory.lock = try PurelineCodeLock.create(code: "1234")
        let subject = coordinator(fixture)
        let device = PurelineDevice(coordinator: subject, store: memory)
        let held = PurelineCodeLock.Failure.held.localizedDescription
        // Even during an external stop the profile is protected.
        await subject.installRemote("replacement")
        XCTAssertEqual(subject.error, held)
        await PurelineWGController(coordinator: subject).install("import")
        let installed = await subject.installLocal(port: 8080)
        await subject.removeRemote()
        XCTAssertFalse(installed)
        XCTAssertEqual(fixture.installs, 0)
        XCTAssertEqual(fixture.removals, 0)
        fixture.emit(.remote, .connected)
        await subject.refresh()
        subject.select(.local)
        XCTAssertNil(subject.requestConnection(.local))
        let connected = await subject.connect(.local)
        XCTAssertFalse(connected)
        XCTAssertEqual(subject.selectedMode, .remote)
        subject.requestDisconnect()
        await PurelineWGController(coordinator: subject).disconnect()
        XCTAssertEqual(subject.error, held)
        XCTAssertFalse(subject.busy)
        XCTAssertEqual(fixture.onDemandSaves, 0)
        XCTAssertTrue(fixture.stops.isEmpty && fixture.starts.isEmpty)
        await device.unlock(code: "1234")
        subject.requestDisconnect()
        await eventually { fixture.stops == ["remote"] }
        fixture.emit(.remote, .disconnected)
        await eventually { !subject.busy }
    }

    func testLockedRepairRestoresOnDemandAndStartsOnlyOncePerStop() async throws {
        let fixture = VPNFixture(), memory = DeviceMemory()
        memory.member = .init(token: "test", certificate: "", device: nil)
        memory.lock = try PurelineCodeLock.create(code: "1234")
        let subject = coordinator(fixture)
        let device = PurelineDevice(coordinator: subject, store: memory, service: {
            throw PurelineJoinService.Failure.unreachable
        })
        fixture.emit(.remote, .connected)
        await device.keepOn()
        await eventually { fixture.starts == [.remote] && !subject.busy }
        await device.keepOn()
        XCTAssertFalse(subject.busy)
        fixture.emit(.remote, .disconnected)
        await device.keepOn()
        await eventually { fixture.starts == [.remote, .remote] }
        await device.keepOn()
        fixture.emit(.remote, .connected)
        await eventually { !subject.busy }
        XCTAssertEqual(fixture.starts, [.remote, .remote])
        XCTAssertEqual(fixture.onDemandSaves, 0)
        XCTAssertTrue(device.locked)
    }

    #endif

    func testAllNEStatusesAreProjectedWithoutPretendingTheyAreConnected() async {
        let fixture = VPNFixture()
        let subject = coordinator(fixture)
        let cases: [(NEVPNStatus, PurelineConnectionPhase)] = [
            (.invalid, .disconnected), (.disconnected, .disconnected), (.connecting, .connecting),
            (.reasserting, .reconnecting), (.disconnecting, .disconnecting), (.connected, .connected)
        ]
        for (status, phase) in cases {
            fixture.emit(.remote, status)
            await subject.refresh()
            XCTAssertEqual(subject.phase, phase)
        }
    }

    func testLocalToRemoteWaitsForTerminalSystemEventAndClearsError() async {
        let fixture = VPNFixture(); fixture.emit(.local, .connected)
        let subject = coordinator(fixture)
        subject.requestConnection(.remote)
        await eventually { fixture.stops == ["local"] }
        XCTAssertEqual(subject.phase, .disconnecting)
        XCTAssertTrue(fixture.starts.isEmpty)
        fixture.emit(.local, .disconnected)
        await eventually { fixture.starts == [.remote] }
        fixture.emit(.remote, .connected)
        await eventually { subject.phase == .connected && !subject.busy }
        XCTAssertNil(subject.error)
        XCTAssertEqual(subject.system.status(.local), .disconnected)
    }

    /// The choice of where pictures are checked left the interface, so a device
    /// that used the on-device mode must reach the server without one.
    func testDeviceLeftInLocalModeMovesToTheServer() async {
        let idle = VPNFixture()
        let waiting = coordinator(idle, initial: .local)
        await waiting.refresh()
        waiting.leaveLocalMode()
        XCTAssertEqual(waiting.selectedMode, .remote)
        XCTAssertTrue(idle.starts.isEmpty, "Filtering that was off must stay off")

        let running = VPNFixture(); running.emit(.local, .connected)
        let subject = coordinator(running, initial: .local)
        await subject.refresh()
        subject.leaveLocalMode()
        await eventually { running.stops == ["local"] }
        running.emit(.local, .disconnected)
        await eventually { running.starts == [.remote] }
        running.emit(.remote, .connected)
        await eventually { subject.phase == .connected && !subject.busy }
        XCTAssertEqual(subject.selectedMode, .remote)
    }

    func testLocalFilteringIsNotEndedWhenThereIsNoServerToMoveTo() async {
        let fixture = VPNFixture(); fixture.emit(.local, .connected)
        fixture.state.profiles.removeAll { $0.mode == .remote }
        let subject = coordinator(fixture, initial: .local)
        await subject.refresh()
        subject.leaveLocalMode()
        try? await Task.sleep(nanoseconds: 100_000_000)
        XCTAssertTrue(fixture.stops.isEmpty)
        fixture.emit(.local, .disconnected)
        await subject.refresh()
        subject.leaveLocalMode()
        XCTAssertEqual(subject.selectedMode, .remote)
    }

    func testRemoteToLocalHandlesEveryActiveRemoteStatus() async {
        for initial in [NEVPNStatus.connecting, .connected, .reasserting, .disconnecting] {
            let fixture = VPNFixture(); fixture.emit(.remote, initial)
            let subject = coordinator(fixture)
            subject.requestConnection(.local)
            await eventually { subject.phase == .disconnecting && fixture.onDemandSaves > 0 }
            XCTAssertTrue(fixture.starts.isEmpty)
            fixture.emit(.remote, .disconnected)
            await eventually { fixture.starts == [.local] }
            fixture.emit(.local, .connected)
            await eventually { subject.phase == .connected && !subject.busy }
            XCTAssertNil(subject.error)
        }
    }

    func testDisconnectingCanOutliveLegacyThreeSecondsWithoutCompetingStart() async throws {
        let fixture = VPNFixture(); fixture.emit(.local, .disconnecting)
        let subject = coordinator(fixture, timeout: 6)
        subject.requestConnection(.remote)
        await eventually { fixture.onDemandSaves > 0 }
        try await Task.sleep(nanoseconds: 3_150_000_000)
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertNil(subject.error)
        fixture.emit(.local, .disconnected)
        await eventually { fixture.starts == [.remote] }
        fixture.emit(.remote, .connected)
        await eventually { subject.phase == .connected }
    }

    func testOnDemandSaveFailurePreventsStartAndRetryClearsError() async {
        let fixture = VPNFixture(); fixture.onDemandError = true
        let subject = coordinator(fixture)
        subject.requestConnection(.remote)
        await eventually { subject.phase == .failed }
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertNotNil(subject.error)
        fixture.onDemandError = false
        subject.requestConnection(.remote)
        XCTAssertNil(subject.error)
        await eventually { fixture.starts == [.remote] }
        fixture.emit(.remote, .connected)
        await eventually { subject.phase == .connected }
        XCTAssertNil(subject.error)
    }

    func testRepeatedTapsKeepOnlyLatestIntent() async {
        let fixture = VPNFixture()
        let owner = coordinator(fixture)
        owner.requestConnection(.remote)
        owner.requestDisconnect()
        owner.requestConnection(.local)
        await eventually { fixture.starts == [.local] }
        XCTAssertFalse(fixture.starts.contains(.remote))
        fixture.emit(.local, .connected)
        await eventually { owner.phase == .connected }
    }

    func testCancellationDuringAsyncStartCannotIssueStaleStart() async {
        let fixture = VPNFixture()
        let subject = coordinator(fixture)
        var resume: CheckedContinuation<Void, Never>?
        fixture.startGate = { await withCheckedContinuation { resume = $0 } }
        subject.requestConnection(.remote)
        await eventually { resume != nil }
        subject.requestDisconnect()
        resume?.resume(); resume = nil
        await eventually { subject.phase == .disconnected && !subject.busy }
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertNil(subject.error)
    }

    func testForegroundRefreshAdoptsRunningTunnelWithoutStartingAnother() async {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        let subject = coordinator(fixture, initial: .local)
        await subject.refresh()
        XCTAssertEqual(subject.selectedMode, .remote)
        XCTAssertEqual(subject.phase, .connected)
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertEqual(fixture.onDemandSaves, 0)
        fixture.emit(.remote, .reasserting)
        await subject.refresh()
        XCTAssertEqual(subject.phase, .reconnecting)
        fixture.emit(.remote, .connected)
        await subject.refresh()
        XCTAssertEqual(subject.phase, .connected)
    }

    func testRepeatedPreferenceRefreshDoesNotDuplicateConnectingStart() async {
        let fixture = VPNFixture()
        let owner = coordinator(fixture)
        owner.requestConnection(.remote)
        await eventually { fixture.starts.count == 1 }
        for _ in 0..<5 { await owner.refresh() }
        XCTAssertEqual(fixture.starts, [.remote])
        fixture.emit(.remote, .connected)
        await eventually { owner.phase == .connected }
    }

    func testPreferenceFailureClearsStaleProfileAndStatistics() async {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        let subject = coordinator(fixture)
        await subject.refresh()
        XCTAssertNotNil(subject.remoteProfile)
        fixture.loadError = true
        await subject.refresh()
        await eventually { subject.phase == .failed }
        XCTAssertNil(subject.remoteProfile)
        XCTAssertEqual(subject.system.status(.remote), .invalid)
        XCTAssertNil(subject.statisticsAt)
    }

    func testWatchdogDoesNotStartOverDisconnectingAndLateSuccessClearsError() async {
        let fixture = VPNFixture(); fixture.emit(.local, .disconnecting)
        let subject = coordinator(fixture, timeout: 0.05)
        subject.requestConnection(.remote)
        await eventually { subject.phase == .failed }
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertEqual(subject.system.status(.local), .disconnecting)
        fixture.emit(.local, .disconnected)
        fixture.emit(.remote, .connected)
        await subject.refresh()
        XCTAssertEqual(subject.phase, .connected)
        XCTAssertNil(subject.error)
    }

    func testLateStatisticsCannotReturnAfterDisconnect() async throws {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        let subject = coordinator(fixture)
        await subject.refresh()
        subject.refreshTelemetry()
        let oldReply = fixture.statisticsReply
        subject.requestDisconnect()
        oldReply?(try JSONEncoder().encode(PurelineWGStatistics(receivedBytes: 99, sentBytes: 88, latestHandshake: 1)))
        fixture.emit(.remote, .disconnected)
        await eventually { subject.phase == .disconnected && !subject.busy }
        XCTAssertNil(subject.statisticsAt)
        XCTAssertEqual(subject.statistics, PurelineWGStatistics())
    }


    func testConnectedRemoteProfileChangeRejectsPreviousTrafficSample() async throws {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        let subject = coordinator(fixture)
        await subject.refresh()
        subject.refreshTelemetry()
        fixture.statisticsReply?(try JSONEncoder().encode(PurelineWGStatistics(receivedBytes: 7, sentBytes: 3, latestHandshake: 1)))
        await eventually { subject.statistics.receivedBytes == 7 }
        subject.refreshTelemetry()
        let previousReply = try XCTUnwrap(fixture.statisticsReply)

        fixture.state.profiles = fixture.state.profiles.map {
            $0.mode == .remote
                ? PurelineVPNProfileState(id: "replacement-remote", mode: .remote, status: .connected,
                                          selected: true, endpoint: $0.endpoint, routesIPv6: $0.routesIPv6)
                : $0
        }
        await subject.refresh()
        XCTAssertEqual(subject.phase, .connected)
        XCTAssertNil(subject.statisticsAt)
        XCTAssertEqual(subject.statistics, PurelineWGStatistics())
        previousReply(try JSONEncoder().encode(PurelineWGStatistics(receivedBytes: 99, sentBytes: 88, latestHandshake: 1)))
        await Task { @MainActor in }.value
        XCTAssertNil(subject.statisticsAt)
        XCTAssertEqual(subject.statistics, PurelineWGStatistics())

        subject.refreshTelemetry()
        fixture.statisticsReply?(try JSONEncoder().encode(PurelineWGStatistics(receivedBytes: 11, sentBytes: 5, latestHandshake: 1)))
        await eventually { subject.statistics.receivedBytes == 11 }
        XCTAssertTrue(subject.isStatisticsFresh)
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertTrue(fixture.stops.isEmpty)
    }

    func testConnectedRemoteEndpointChangeInvalidatesVerifiedFilteringEvidence() async {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        let health = PurelineRemoteHealth(schema: 1, nonce: String(repeating: "a", count: 32),
            ready: true, runtime_manifest: String(repeating: "b", count: 64),
            timestamp: Int(Date().timeIntervalSince1970),
            coverage: .init(ipv4: "filtered", ipv6: "unsupported"))
        let subject = PurelineVPNCoordinator(backend: fixture, supportsTunnel: true,
            healthLoader: { health }, initialMode: .remote, useLaunchPreview: false)
        await subject.refresh()
        subject.refreshTelemetry()
        await eventually { subject.remoteHealth == health }

        fixture.state.profiles = fixture.state.profiles.map {
            $0.mode == .remote
                ? PurelineVPNProfileState(id: $0.id, mode: .remote, status: .connected,
                                          selected: true, endpoint: "192.0.2.9:51820",
                                          routesIPv6: $0.routesIPv6)
                : $0
        }
        await subject.refresh()
        XCTAssertNil(subject.remoteHealth)
        XCTAssertEqual(subject.filtering, .checking)
        XCTAssertEqual(subject.phase, .connected)
        subject.refreshTelemetry()
        await eventually { subject.remoteHealth == health }
        await subject.refresh()
        XCTAssertEqual(subject.remoteHealth, health, "An unchanged profile should retain current evidence")
    }


    func testConnectedRemoteReferenceChangeInvalidatesSameEndpointEvidence() async throws {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        func setReference(_ reference: Data) {
            fixture.state.profiles = fixture.state.profiles.map {
                var profile = $0
                if profile.mode == .remote { profile.configurationReference = reference }
                return profile
            }
        }
        setReference(Data([1, 2]))
        let health = PurelineRemoteHealth(schema: 1, nonce: String(repeating: "a", count: 32),
            ready: true, runtime_manifest: String(repeating: "b", count: 64),
            timestamp: Int(Date().timeIntervalSince1970),
            coverage: .init(ipv4: "filtered", ipv6: "unsupported"))
        let subject = PurelineVPNCoordinator(backend: fixture, supportsTunnel: true,
            healthLoader: { health }, initialMode: .remote, useLaunchPreview: false)
        await subject.refresh()
        subject.refreshTelemetry()
        let previousReply = try XCTUnwrap(fixture.statisticsReply)
        await eventually { subject.remoteHealth == health }
        fixture.state.profiles = fixture.state.profiles.map {
            $0.mode == .remote
                ? PurelineVPNProfileState(id: "remote-after-reordering", mode: $0.mode, status: $0.status,
                                          selected: $0.selected, endpoint: $0.endpoint, routesIPv6: $0.routesIPv6,
                                          configurationReference: $0.configurationReference)
                : $0
        }
        await subject.refresh()
        XCTAssertEqual(subject.remoteHealth, health, "The same opaque reference should keep current evidence after manager reordering")

        setReference(Data([3, 4]))
        await subject.refresh()
        XCTAssertNil(subject.remoteHealth)
        XCTAssertEqual(subject.filtering, .checking)
        XCTAssertEqual(subject.phase, .connected)
        previousReply(try JSONEncoder().encode(PurelineWGStatistics(receivedBytes: 99, sentBytes: 88, latestHandshake: 1)))
        await Task { @MainActor in }.value
        XCTAssertNil(subject.statisticsAt)
        XCTAssertEqual(subject.statistics, PurelineWGStatistics())

        subject.refreshTelemetry()
        fixture.statisticsReply?(try JSONEncoder().encode(PurelineWGStatistics(receivedBytes: 11, sentBytes: 5, latestHandshake: 1)))
        await eventually { subject.statistics.receivedBytes == 11 && subject.remoteHealth == health }
        await subject.refresh()
        XCTAssertEqual(subject.statistics.receivedBytes, 11)
        XCTAssertEqual(subject.remoteHealth, health)
        XCTAssertTrue(subject.isStatisticsFresh)
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertTrue(fixture.stops.isEmpty)
    }

    func testConnectedRemoteSessionChangeInvalidatesCachedEvidenceAndOldReply() async throws {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        func observeSession(_ date: Date) {
            fixture.state.profiles = fixture.state.profiles.map {
                var profile = $0
                if profile.mode == .remote {
                    profile.configurationReference = Data([1, 2])
                    profile.connectedAt = date
                }
                return profile
            }
        }
        observeSession(Date(timeIntervalSince1970: 1_000))
        let health = PurelineRemoteHealth(schema: 1, nonce: String(repeating: "a", count: 32),
            ready: true, runtime_manifest: String(repeating: "b", count: 64),
            timestamp: Int(Date().timeIntervalSince1970),
            coverage: .init(ipv4: "filtered", ipv6: "unsupported"))
        let subject = PurelineVPNCoordinator(backend: fixture, supportsTunnel: true,
            healthLoader: { health }, initialMode: .remote, useLaunchPreview: false)
        await subject.refresh()
        subject.refreshTelemetry()
        fixture.statisticsReply?(try JSONEncoder().encode(PurelineWGStatistics(receivedBytes: 7, sentBytes: 3, latestHandshake: 1)))
        await eventually { subject.remoteHealth == health && subject.statistics.receivedBytes == 7 }
        await subject.refresh()
        XCTAssertEqual(subject.remoteHealth, health, "An unchanged connection date must preserve current evidence")
        XCTAssertEqual(subject.statistics.receivedBytes, 7)
        subject.refreshTelemetry()
        let previousReply = try XCTUnwrap(fixture.statisticsReply)

        // The app missed intermediate statuses. The profile, opaque reference
        // and endpoint are unchanged, but the system reports a new session.
        observeSession(Date(timeIntervalSince1970: 2_000))
        await subject.refresh()
        XCTAssertEqual(subject.phase, .connected)
        XCTAssertNil(subject.remoteHealth)
        XCTAssertNil(subject.statisticsAt)
        XCTAssertEqual(subject.filtering, .checking)
        previousReply(try JSONEncoder().encode(PurelineWGStatistics(receivedBytes: 99, sentBytes: 88, latestHandshake: 1)))
        await Task { @MainActor in }.value
        XCTAssertEqual(subject.statistics, PurelineWGStatistics())
        XCTAssertNil(subject.statisticsAt)

        subject.refreshTelemetry()
        fixture.statisticsReply?(try JSONEncoder().encode(PurelineWGStatistics(receivedBytes: 11, sentBytes: 5, latestHandshake: 1)))
        await eventually { subject.remoteHealth == health && subject.statistics.receivedBytes == 11 }
        await subject.refresh()
        XCTAssertEqual(subject.remoteHealth, health)
        XCTAssertEqual(subject.statistics.receivedBytes, 11)
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertTrue(fixture.stops.isEmpty)
    }

    func testConnectedRemoteSessionChangeRejectsLateHealthReply() async {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        let index = fixture.state.profiles.firstIndex { $0.mode == .remote }!
        fixture.state.profiles[index].connectedAt = Date(timeIntervalSince1970: 1_000)
        let oldHealth = PurelineRemoteHealth(schema: 1, nonce: String(repeating: "a", count: 32),
            ready: true, runtime_manifest: String(repeating: "b", count: 64),
            timestamp: Int(Date().timeIntervalSince1970),
            coverage: .init(ipv4: "filtered", ipv6: "filtered"))
        var reply: CheckedContinuation<PurelineRemoteHealth, Never>?
        var returned = false
        let subject = PurelineVPNCoordinator(backend: fixture, supportsTunnel: true,
            healthLoader: {
                let value = await withCheckedContinuation { reply = $0 }
                returned = true
                return value
            }, initialMode: .remote, useLaunchPreview: false)
        await subject.refresh()
        subject.refreshTelemetry()
        await eventually { reply != nil }
        fixture.state.profiles[index].connectedAt = Date(timeIntervalSince1970: 2_000)
        await subject.refresh()
        reply?.resume(returning: oldHealth)
        reply = nil
        await eventually { returned }
        await Task { @MainActor in }.value
        XCTAssertNil(subject.remoteHealth, "A late old-session capability reply must not become current")
        XCTAssertEqual(subject.filtering, .checking)
        XCTAssertEqual(subject.phase, .connected)
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertTrue(fixture.stops.isEmpty)
    }

    private func setSession(_ fixture: VPNFixture, date: Date?, reference: Data? = Data([1, 2])) {
        fixture.state.profiles = fixture.state.profiles.map {
            var profile = $0
            if profile.mode == .remote { profile.connectedAt = date; profile.configurationReference = reference }
            return profile
        }
    }

    private func healthySubject(_ fixture: VPNFixture) -> PurelineVPNCoordinator {
        PurelineVPNCoordinator(backend: fixture, supportsTunnel: true, healthLoader: {
            PurelineRemoteHealth(schema: 1, nonce: String(repeating: "a", count: 32), ready: true,
                runtime_manifest: String(repeating: "b", count: 64), timestamp: Int(Date().timeIntervalSince1970),
                coverage: .init(ipv4: "filtered", ipv6: "unsupported"))
        }, initialMode: .remote, useLaunchPreview: false)
    }

    func testReloadWithoutConnectionDateKeepsWorkingStatusAndTraffic() async throws {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        let start = Date(timeIntervalSince1970: 1_000)
        setSession(fixture, date: nil, reference: nil)
        let subject = healthySubject(fixture)
        await subject.refresh()
        subject.refreshTelemetry()
        fixture.statisticsReply?(try JSONEncoder().encode(PurelineWGStatistics(receivedBytes: 7, sentBytes: 3, latestHandshake: 1)))
        await eventually { subject.remoteHealth != nil && subject.statistics.receivedBytes == 7 }
        // What repeated preference reads report during one unbroken tunnel.
        let reads: [(Date?, Data?)] = [(start, Data([1, 2])), (nil, nil),
                                       (start.addingTimeInterval(0.4), Data([1, 2])), (nil, Data([1, 2]))]
        for (date, reference) in reads {
            setSession(fixture, date: date, reference: reference)
            await subject.refresh()
            XCTAssertNotNil(subject.remoteHealth)
            XCTAssertEqual(subject.statistics.receivedBytes, 7)
            guard case .remoteReady = subject.filtering else { return XCTFail("Working filter lost its status") }
        }
    }

    func testReconnectHiddenByMissingDateIsStillDetected() async {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        setSession(fixture, date: Date(timeIntervalSince1970: 1_000))
        let subject = healthySubject(fixture)
        await subject.refresh()
        subject.refreshTelemetry()
        await eventually { subject.remoteHealth != nil }
        setSession(fixture, date: nil)
        await subject.refresh()
        XCTAssertNotNil(subject.remoteHealth)
        setSession(fixture, date: Date(timeIntervalSince1970: 2_000))
        await subject.refresh()
        XCTAssertNil(subject.remoteHealth)
        XCTAssertEqual(subject.filtering, .checking)
    }

    func testReloadedConnectionAnnouncingKnownStatusDoesNotReloadAgain() async throws {
        let manager = NETunnelProviderManager()
        let proto = NETunnelProviderProtocol()
        proto.providerBundleIdentifier = PurelineWGContract.providerID
        proto.providerConfiguration = [PurelineWGContract.modeKey: PurelineWGContract.remoteMode]
        manager.protocolConfiguration = proto
        let system = PurelineVPNSystem(preferenceLoader: { [manager] })
        var changes = 0
        system.onChange = { changes += 1 }
        // Announced before the load finishes, then again afterwards.
        NotificationCenter.default.post(name: .NEVPNStatusDidChange, object: manager.connection)
        _ = try await system.load()
        for _ in 0..<5 { NotificationCenter.default.post(name: .NEVPNStatusDidChange, object: manager.connection) }
        try await Task.sleep(nanoseconds: 500_000_000)
        XCTAssertEqual(changes, 0)
        // A connection from another load may carry the only real news.
        let other = NETunnelProviderManager()
        NotificationCenter.default.post(name: .NEVPNStatusDidChange, object: other.connection)
        try await Task.sleep(nanoseconds: 500_000_000)
        XCTAssertEqual(changes, 1)
    }

    func testConnectedLocalSessionChangeRequiresNewHeartbeat() async {
        let fixture = VPNFixture(); fixture.emit(.local, .connected)
        let index = fixture.state.profiles.firstIndex { $0.mode == .local }!
        fixture.state.profiles[index].connectedAt = Date(timeIntervalSince1970: 1_000)
        let subject = coordinator(fixture, initial: .local)
        await subject.refresh()
        let previous = Date()
        func publish(_ heartbeat: Date) {
            subject.setLocalEvidence(enabled: true, isLocalTarget: true, revisionMatches: true,
                acknowledgementAt: previous, engineHeartbeat: heartbeat)
        }
        publish(previous)
        guard case .localPolicyApplied = subject.filtering else { return XCTFail("Initial evidence missing") }
        fixture.state.profiles[index].connectedAt = Date(timeIntervalSince1970: 2_000)
        await subject.refresh()
        if case .localPending = subject.filtering {} else { XCTFail("Readiness crossed an unobserved reconnect") }
        publish(previous)
        if case .localPending = subject.filtering {} else { XCTFail("Previous session heartbeat was accepted") }
        publish(Date())
        if case .localPolicyApplied = subject.filtering {} else { XCTFail("New session evidence did not restore readiness") }
        await subject.refresh()
        if case .localPolicyApplied = subject.filtering {} else { XCTFail("Unchanged session discarded current evidence") }
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertTrue(fixture.stops.isEmpty)
    }

    func testConnectedLocalProfileChangeRequiresNewHeartbeat() async {
        let fixture = VPNFixture(); fixture.emit(.local, .connected)
        let subject = coordinator(fixture, initial: .local)
        await subject.refresh()
        let previous = Date()
        func publish(_ heartbeat: Date) {
            subject.setLocalEvidence(enabled: true, isLocalTarget: true, revisionMatches: true,
                acknowledgementAt: previous, engineHeartbeat: heartbeat)
        }
        publish(previous)
        guard case .localPolicyApplied = subject.filtering else { return XCTFail("Initial evidence missing") }
        fixture.state.profiles = fixture.state.profiles.map {
            $0.mode == .local
                ? PurelineVPNProfileState(id: "replacement-local", mode: .local, status: .connected,
                                          selected: true, endpoint: $0.endpoint, routesIPv6: $0.routesIPv6)
                : $0
        }
        await subject.refresh()
        if case .localPending = subject.filtering {} else { XCTFail("Readiness crossed a local profile change") }
        publish(previous)
        if case .localPending = subject.filtering {} else { XCTFail("Previous profile heartbeat was accepted") }
        publish(Date())
        if case .localPolicyApplied = subject.filtering {} else { XCTFail("New profile evidence did not restore readiness") }
        await subject.refresh()
        if case .localPolicyApplied = subject.filtering {} else { XCTFail("Unchanged profile discarded fresh evidence") }
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertTrue(fixture.stops.isEmpty)
    }

    func testConnectedTunnelDoesNotImplyAvailableFilterServer() async {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        let subject = coordinator(fixture)
        await subject.refresh()
        subject.refreshTelemetry()
        await eventually { if case .unavailable = subject.filtering { return true }; return false }
        XCTAssertEqual(subject.phase, .connected)
        XCTAssertNil(subject.error)
    }

    func testOlderProviderReplyCannotOverwriteNewerTrafficSample() async throws {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        let subject = PurelineVPNCoordinator(backend: fixture, supportsTunnel: true,
            statisticsTimeout: 0.03,
            healthLoader: { throw PurelineVPNFailure.message("Fixture server unavailable") },
            initialMode: .remote, useLaunchPreview: false)
        await subject.refresh()
        subject.refreshTelemetry()
        let oldReply = fixture.statisticsReply
        await eventually { subject.statisticsMessage != nil }
        subject.refreshTelemetry()
        fixture.statisticsReply?(try JSONEncoder().encode(PurelineWGStatistics(receivedBytes: 7, sentBytes: 3, latestHandshake: 1)))
        await eventually { subject.statistics.receivedBytes == 7 }
        oldReply?(try JSONEncoder().encode(PurelineWGStatistics(receivedBytes: 99, sentBytes: 88, latestHandshake: 1)))
        await Task.yield()
        XCTAssertEqual(subject.statistics.receivedBytes, 7)
        XCTAssertTrue(subject.isStatisticsFresh)
    }

    func testLocalReadinessRequiresEnabledMatchingPolicyFreshEngineAndLocalTarget() async {
        let fixture = VPNFixture(); fixture.emit(.local, .connected)
        let subject = coordinator(fixture, initial: .local)
        await subject.refresh()
        for evidence in [(false, true, true), (true, false, true), (true, true, false)] {
            subject.setLocalEvidence(enabled: evidence.0, isLocalTarget: evidence.1,
                revisionMatches: evidence.2, acknowledgementAt: Date(), engineHeartbeat: Date())
            if case .localPending = subject.filtering {} else { XCTFail("Incomplete local evidence reported as ready") }
        }
        subject.setLocalEvidence(enabled: true, isLocalTarget: true, revisionMatches: true,
            acknowledgementAt: Date(), engineHeartbeat: Date())
        if case .localPolicyApplied = subject.filtering {} else { XCTFail("Matching current policy not shown") }
        XCTAssertTrue(subject.filtering.detail.contains("does not guarantee that every picture"))
        subject.setLocalEvidence(enabled: true, isLocalTarget: true, revisionMatches: true,
            acknowledgementAt: Date(), engineHeartbeat: Date().addingTimeInterval(-10))
        if case .localPending = subject.filtering {} else { XCTFail("Stale heartbeat accepted") }
    }

    func testLocalReconnectCannotReuseThePreviousSessionsReadiness() async {
        let fixture = VPNFixture(); fixture.emit(.local, .connected)
        let subject = coordinator(fixture, initial: .local)
        await subject.refresh()
        subject.setLocalEvidence(enabled: true, isLocalTarget: true, revisionMatches: true,
            acknowledgementAt: Date(), engineHeartbeat: Date())
        if case .localPolicyApplied = subject.filtering {} else { return XCTFail("Initial evidence missing") }
        subject.requestDisconnect()
        await eventually { fixture.stops == ["local"] }
        fixture.emit(.local, .disconnected)
        await eventually { subject.phase == .disconnected && !subject.busy }
        subject.requestConnection(.local)
        await eventually { fixture.starts == [.local] }
        fixture.emit(.local, .connected)
        await eventually { subject.phase == .connected && !subject.busy }
        if case .localPending = subject.filtering {} else { XCTFail("Readiness from the stopped local session was reused") }
        subject.setLocalEvidence(enabled: true, isLocalTarget: true, revisionMatches: true,
            acknowledgementAt: Date(), engineHeartbeat: Date())
        if case .localPolicyApplied = subject.filtering {} else { XCTFail("New current evidence did not restore readiness") }
    }

    func testInitialConnectedLocalLoadRequiresCurrentHeartbeat() async {
        let fixture = VPNFixture(); fixture.emit(.local, .connected)
        let previousSession = Date().addingTimeInterval(-1)
        let subject = coordinator(fixture, initial: .local)
        await subject.refresh()
        XCTAssertEqual(subject.phase, .connected)
        subject.setLocalEvidence(enabled: true, isLocalTarget: true, revisionMatches: true,
            acknowledgementAt: previousSession, engineHeartbeat: previousSession)
        if case .localPending = subject.filtering {} else {
            XCTFail("An initial connected load accepted a heartbeat from before observation")
        }
        let currentSession = Date()
        subject.setLocalEvidence(enabled: true, isLocalTarget: true, revisionMatches: true,
            acknowledgementAt: currentSession, engineHeartbeat: currentSession)
        if case .localPolicyApplied = subject.filtering {} else {
            XCTFail("A current heartbeat did not establish readiness after initial load")
        }
        await subject.refresh()
        if case .localPolicyApplied = subject.filtering {} else {
            XCTFail("An unchanged connected preference refresh invalidated current evidence")
        }
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertEqual(fixture.onDemandSaves, 0)
    }

    func testSystemLocalReconnectRejectsThePreviousSessionsHeartbeat() async {
        let fixture = VPNFixture(); fixture.emit(.local, .connected)
        let subject = coordinator(fixture, initial: .local)
        await subject.refresh()
        let previous = Date() // Current evidence for the first observed session.
        func publish(_ heartbeat: Date) {
            subject.setLocalEvidence(enabled: true, isLocalTarget: true, revisionMatches: true,
                acknowledgementAt: previous, engineHeartbeat: heartbeat)
        }
        publish(previous)
        guard case .localPolicyApplied = subject.filtering else { return XCTFail("Expected initial readiness") }
        fixture.emit(.local, .reasserting)
        await subject.refresh()
        fixture.emit(.local, .connected)
        await subject.refresh()
        if case .localPending = subject.filtering {} else { XCTFail("Cached readiness crossed a system reconnect") }
        publish(previous)
        if case .localPending = subject.filtering {} else { XCTFail("Old shared heartbeat became current") }
        publish(Date())
        if case .localPolicyApplied = subject.filtering {} else { XCTFail("Current heartbeat did not recover") }
    }

    func testExpiredProviderReplyDoesNotRefreshCountersBeforeNextPoll() async throws {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        let subject = PurelineVPNCoordinator(backend: fixture, supportsTunnel: true,
            statisticsTimeout: 0.03,
            healthLoader: { throw PurelineVPNFailure.message("Fixture server unavailable") },
            initialMode: .remote, useLaunchPreview: false)
        await subject.refresh()
        subject.refreshTelemetry()
        let expired = try XCTUnwrap(fixture.statisticsReply)
        await eventually { subject.statisticsMessage != nil }
        expired(try JSONEncoder().encode(PurelineWGStatistics(receivedBytes: 99, sentBytes: 88, latestHandshake: 1)))
        // The provider completion schedules a MainActor task.
        await Task { @MainActor in }.value
        XCTAssertNil(subject.statisticsAt)
        XCTAssertFalse(subject.isStatisticsFresh)
        XCTAssertEqual(subject.statistics.receivedBytes, 0)
        XCTAssertNotNil(subject.statisticsMessage)
        subject.refreshTelemetry()
        let current = try XCTUnwrap(fixture.statisticsReply)
        current(try JSONEncoder().encode(PurelineWGStatistics(receivedBytes: 7, sentBytes: 3, latestHandshake: 1)))
        await eventually { subject.statistics.receivedBytes == 7 }
        XCTAssertTrue(subject.isStatisticsFresh)
    }

    func testPausedLocalMonitoringRequiresFreshEvidenceAfterResume() async {
        let fixture = VPNFixture(); fixture.emit(.local, .connected)
        let subject = coordinator(fixture, initial: .local)
        await subject.refresh()
        let previous = Date()
        func publish(_ heartbeat: Date) {
            subject.setLocalEvidence(enabled: true, isLocalTarget: true, revisionMatches: true,
                acknowledgementAt: previous, engineHeartbeat: heartbeat)
        }
        publish(previous)
        if case .localPolicyApplied = subject.filtering {} else { return XCTFail("Initial evidence missing") }
        subject.pauseMonitoring()
        await subject.refresh()
        if case .localPending = subject.filtering {} else { XCTFail("Resume republished cached readiness") }
        // The view can reread the same still-recent App Group heartbeat after
        // foregrounding. It must not revive the epoch that was just discarded.
        publish(previous)
        if case .localPending = subject.filtering {} else { XCTFail("Pre-pause heartbeat became current after resume") }
        publish(Date())
        if case .localPolicyApplied = subject.filtering {} else { XCTFail("Current evidence did not restore readiness") }
        await subject.refresh()
        if case .localPolicyApplied = subject.filtering {} else { XCTFail("Ordinary refresh discarded current evidence") }
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertTrue(fixture.stops.isEmpty)
    }

    func testPausedLocalMonitoringRejectsEvidenceUntilPreferenceRead() async {
        let fixture = VPNFixture(); fixture.emit(.local, .connected)
        let subject = coordinator(fixture, initial: .local)
        await subject.refresh()
        subject.pauseMonitoring()
        let whilePaused = Date()
        func publish(_ heartbeat: Date) {
            subject.setLocalEvidence(enabled: true, isLocalTarget: true, revisionMatches: true,
                acknowledgementAt: whilePaused, engineHeartbeat: heartbeat)
        }
        publish(whilePaused)
        if case .localPending = subject.filtering {} else { XCTFail("Evidence was accepted without a resumed observation") }
        await subject.refresh()
        // A tunnel can restart unseen during suspension. Even a heartbeat
        // written after pause must follow the resumed preference observation.
        publish(whilePaused)
        if case .localPending = subject.filtering {} else { XCTFail("Unobserved-session heartbeat survived resume") }
        publish(Date())
        if case .localPolicyApplied = subject.filtering {} else { XCTFail("Resumed-session evidence was rejected") }
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertTrue(fixture.stops.isEmpty)
    }

    func testActiveProfileCannotBeReplaced() async {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        let subject = coordinator(fixture)
        await subject.refresh()
        await subject.installRemote("No keys in this fixture")
        XCTAssertEqual(fixture.installs, 0)
        XCTAssertNotNil(subject.error)
    }

    func testPreviewCannotMutateProfilesEvenWithPhysicalCapability() async {
        #if DEBUG
        let fixture = VPNFixture()
        let subject = PurelineVPNCoordinator(backend: fixture, supportsTunnel: true,
            useLaunchPreview: false, previewStateForTesting: "disconnected")
        await subject.installRemote("No keys in this fixture")
        _ = await subject.installLocal(port: 9090)
        subject.requestConnection(.remote)
        subject.requestDisconnect()
        await subject.refresh()
        subject.refreshTelemetry()
        XCTAssertTrue(fixture.starts.isEmpty)
        XCTAssertTrue(fixture.stops.isEmpty)
        XCTAssertEqual(fixture.installs, 0)
        XCTAssertEqual(fixture.onDemandSaves, 0)
        XCTAssertNil(fixture.statisticsReply)
        #endif
    }

    func testDuplicateOwnedProfileStopsBeforeSelectedProfileIsAccepted() async {
        let fixture = VPNFixture(); fixture.emit(.remote, .connected)
        fixture.state.profiles.append(PurelineVPNProfileState(id: "duplicate", mode: .remote,
                                                            status: .connecting, selected: false))
        let subject = coordinator(fixture)
        subject.requestConnection(.remote)
        await eventually { fixture.stops.contains("duplicate") }
        XCTAssertTrue(subject.busy)
        fixture.emit(id: "duplicate", status: .disconnected)
        await eventually { subject.phase == .connected && !subject.busy }
        XCTAssertNil(subject.error)
    }
}

final class PurelineRemoteHealthTests: XCTestCase {
    private let nonce = String(repeating: "a", count: 32)
    private let now = Date(timeIntervalSince1970: 1_800_000_000)

    private func body(_ changes: [String: Any] = [:]) throws -> Data {
        var value: [String: Any] = ["schema": 1, "nonce": nonce, "ready": true,
            "runtime_manifest": String(repeating: "b", count: 64), "timestamp": 1_800_000_000,
            "coverage": ["ipv4": "filtered", "ipv6": "unsupported"]]
        value.merge(changes) { _, new in new }
        return try JSONSerialization.data(withJSONObject: value)
    }

    func testFreshNonceBoundHealthIncludesCoverageWithoutInventingIPv6() throws {
        let value = try PurelineRemoteHealth.validate(data: body(), status: 200, nonce: nonce, now: now)
        XCTAssertTrue(value.ready)
        XCTAssertEqual(value.coverage.ipv6, "unsupported")
    }

    func testRejectsReplayStaleFutureMissingManifestAndUnready() throws {
        let cases: [[String: Any]] = [["nonce": String(repeating: "c", count: 32)],
            ["timestamp": 1_799_999_000], ["timestamp": 1_800_001_000], ["runtime_manifest": NSNull()],
            ["runtime_manifest": String(repeating: "Z", count: 64)], ["ready": false], ["schema": 2],
            ["coverage": ["ipv4": "unknown", "ipv6": "unsupported"]]]
        for changes in cases {
            XCTAssertThrowsError(try PurelineRemoteHealth.validate(data: body(changes), status: 200, nonce: nonce, now: now))
        }
        XCTAssertThrowsError(try PurelineRemoteHealth.validate(data: body(), status: 503, nonce: nonce, now: now))
        XCTAssertThrowsError(try PurelineRemoteHealth.validate(data: Data(repeating: 32, count: 513), status: 200, nonce: nonce, now: now))
    }
}
