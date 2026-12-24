import XCTest
@testable import PurelineWireGuardValidation

@MainActor
final class PurelineHomeTests: XCTestCase {
    private func summary(_ phase: PurelineConnectionPhase, _ filtering: PurelineFilteringState = .off,
                         mode: PurelineVPNMode = .remote, hasProfile: Bool = true) -> PurelineDeviceSummary {
        PurelineDeviceSummary(phase: phase, filtering: filtering, mode: mode, hasProfile: hasProfile)
    }

    /// The home screen says one thing. It may say "on" only with evidence that
    /// images are checked, never because the VPN happens to be connected.
    func testOnlyVerifiedFilteringIsReportedAsOn() {
        XCTAssertEqual(summary(.connected, .remoteReady(.now)).state, .on)
        XCTAssertEqual(summary(.connected, .localPolicyApplied(.now), mode: .local).state, .on)
        XCTAssertEqual(summary(.connected, .off).state, .checking)
        XCTAssertEqual(summary(.connected, .checking).state, .checking)
        XCTAssertEqual(summary(.connected, .unavailable("x")).state, .unconfirmed)
        XCTAssertEqual(summary(.connected, .localPending("x"), mode: .local).state, .unconfirmed)
        // Stale readiness must not survive the loss of the connection.
        for phase in PurelineConnectionPhase.allCases where phase != .connected {
            XCTAssertNotEqual(summary(phase, .remoteReady(.now)).state, .on, "\(phase)")
        }
    }

    func testMissingProfileAsksForSetupOnlyInRemoteMode() {
        XCTAssertEqual(summary(.disconnected, hasProfile: false).state, .needsSetup)
        XCTAssertEqual(summary(.disconnected, mode: .local, hasProfile: false).state, .off)
    }

    func testRequestDecisionChangesOnlyThatPerson() throws {
        let home = PurelineHousehold.sample()
        let request = try XCTUnwrap(home.requests.first)
        let others = home.members.filter { $0.id != request.memberID }
        home.resolve(request, approved: true)
        XCTAssertTrue(home.requests.isEmpty)
        XCTAssertEqual(home.member(request.memberID)?.apps.first { $0.name == request.app }?.access, .unfiltered)
        XCTAssertEqual(home.members.filter { $0.id != request.memberID }, others)
    }

    func testDeclinedRequestKeepsTheAppBlocked() throws {
        let home = PurelineHousehold.sample()
        let request = try XCTUnwrap(home.requests.first)
        home.resolve(request, approved: false)
        XCTAssertEqual(home.member(request.memberID)?.apps.first { $0.name == request.app }?.access, .blocked)
    }

    func testNewPersonStartsAtTheStrictestLevel() {
        let home = PurelineHousehold(members: [])
        home.addMember(named: "  ")
        XCTAssertTrue(home.members.isEmpty)
        home.addMember(named: " דן ")
        XCTAssertEqual(home.members.first?.name, "דן")
        XCTAssertEqual(home.members.first?.level, .high)
    }

    /// A household without a service behind it must not appear by default.
    func testSampleHouseholdNeedsAnExplicitFlag() {
        XCTAssertNil(PurelineHousehold.launchSample())
    }
}
