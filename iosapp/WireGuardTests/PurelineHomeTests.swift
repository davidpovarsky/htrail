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

    func testTypedAddressesBecomeOneSite() {
        for text in ["example.co.il", " https://www.Example.co.il/page?q=1 ", "http://example.co.il"] {
            XCTAssertEqual(PurelineWebsite.host(from: text), "example.co.il", text)
        }
        for text in ["", "example", "two words.com", "ftp://example.com", "a..com", "https://", "javascript:alert(1)"] {
            XCTAssertNil(PurelineWebsite.host(from: text), text)
        }
    }

    func testPageIconsPreferTheTouchIcon() throws {
        let base = try XCTUnwrap(URL(string: "https://example.com/he/"))
        let html = """
        <link rel="stylesheet" href="/a.css"><link rel='shortcut icon' href='/tab.ico'>
        <LINK href="//cdn.example.com/touch.png?a=1&amp;b=2" rel="apple-touch-icon" sizes="180x180">
        <link rel="icon" href="http://example.com/plain.png"><link rel="mask-icon" href="/m.svg">
        """
        XCTAssertEqual(PurelineWebsite.iconLinks(in: html, base: base).map(\.absoluteString),
                       ["https://cdn.example.com/touch.png?a=1&b=2", "https://example.com/tab.ico"])
    }

    func testStoreAnswerIsRead() throws {
        let json = #"{"resultCount":1,"results":[{"trackName":"WhatsApp","bundleId":"net.whatsapp.WhatsApp","artistName":"WhatsApp Inc.","artworkUrl100":"https://example.com/i.jpg","primaryGenreId":6005}]}"#
        let app = try XCTUnwrap(PurelineAppCatalog.decode(Data(json.utf8)).first)
        XCTAssertEqual(app.bundleID, "net.whatsapp.WhatsApp")
        XCTAssertEqual(app.icon?.host(), "example.com")
        XCTAssertEqual(PurelineContentType(storeGenre: app.genre), .social)
    }

    /// Adding something by hand must never loosen the filtering by itself.
    func testAddedItemsStartAtThePersonsLevelAndOnlyOnce() throws {
        let home = PurelineHousehold.sample()
        let person = try XCTUnwrap(home.members.first { $0.level == .medium })
        home.addSite("example.com", to: person.id)
        home.addSite("example.com", to: person.id)
        let added = try XCTUnwrap(home.member(person.id)?.sites)
        XCTAssertEqual(added.map(\.host), ["example.com"])
        XCTAssertEqual(added.first?.access, .medium)
        home.add(.init(name: "WhatsApp", bundleID: "net.whatsapp.WhatsApp", access: .unfiltered), to: person.id)
        XCTAssertEqual(home.member(person.id)?.apps, person.apps)
        home.remove(site: "example.com", from: person.id)
        XCTAssertEqual(home.member(person.id)?.sites, [])
    }

    func testSortingAndNarrowingTheLists() {
        let now = Date.now
        func app(_ name: String, _ access: PurelineAppAccess, _ type: PurelineContentType, added: Double, changed: Double) -> PurelineManagedApp {
            .init(name: name, access: access, type: type, addedAt: now.addingTimeInterval(-added * 86_400),
                  changedAt: now.addingTimeInterval(-changed * 86_400))
        }
        let items = [app("B", .high, .games, added: 10, changed: 1), app("A", .blocked, .social, added: 2, changed: 2),
                     app("C", .unfiltered, .games, added: 40, changed: 20)]
        func names(_ options: PurelineListOptions) -> String { options.apply(to: items, now: now).map(\.name).joined() }
        XCTAssertEqual(names(.init(order: .added)), "ABC")
        XCTAssertEqual(names(.init(order: .changed)), "BAC")
        XCTAssertEqual(names(.init(order: .level)), "CBA")
        XCTAssertEqual(names(.init(order: .type)), "ABC")
        XCTAssertEqual(names(.init(order: .name)), "ABC")
        XCTAssertEqual(names(.init(order: .name, type: .games)), "BC")
        XCTAssertEqual(names(.init(access: .blocked)), "A")
        XCTAssertEqual(names(.init(added: .week)), "A")
        XCTAssertEqual(names(.init(changed: .week)), "AB")
        XCTAssertEqual(names(.init(type: .games, added: .month)), "B")
        var narrowed = PurelineListOptions(order: .level, kind: .apps, access: .low)
        narrowed.clearFilters()
        XCTAssertEqual(narrowed, .init(order: .level))
    }

    /// "Last change" is about the filtering choice, not about any edit.
    func testOnlyALevelChangeMovesTheChangeDate() throws {
        let home = PurelineHousehold.sample()
        let person = try XCTUnwrap(home.members.first)
        let app = try XCTUnwrap(person.apps.first)
        home.update(app: app.id, of: person.id) { $0.type = .music; $0.access = app.access }
        XCTAssertEqual(home.member(person.id)?.apps.first?.changedAt, app.changedAt)
        home.update(app: app.id, of: person.id) { $0.access = .blocked }
        let changed = try XCTUnwrap(home.member(person.id)?.apps.first)
        XCTAssertGreaterThan(changed.changedAt, app.changedAt)
        XCTAssertEqual(changed.addedAt, app.addedAt)
    }

    /// A household without a service behind it must not appear by default.
    func testSampleHouseholdNeedsAnExplicitFlag() {
        XCTAssertNil(PurelineHousehold.launchSample())
    }
}
