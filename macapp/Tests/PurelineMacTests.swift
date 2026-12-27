import AppKit
import Foundation
import SwiftUI
import Testing
@testable import Pureline

private final class Memory: PurelineMembershipStoring {
    var value: PurelineMembership?
    var lock: PurelineCodeLock?
    var unreadable = false, lockUnreadable = false, writeFails = false
    func load() throws -> PurelineMembership? {
        if unreadable { throw PurelineCodeLock.Failure.storage }
        return value
    }
    func loadLock() throws -> PurelineCodeLock? {
        if lockUnreadable { throw PurelineCodeLock.Failure.storage }
        return lock
    }
    func saveLock(_ lock: PurelineCodeLock?) throws {
        if writeFails { throw PurelineCodeLock.Failure.storage }
        self.lock = try lock.map { try JSONDecoder().decode(PurelineCodeLock.self, from: JSONEncoder().encode($0)) }
    }
    func save(_ value: PurelineMembership?) throws { self.value = value }
}

@MainActor
private final class FakeVPN: PurelineVPNManaging {
    var onChange: (() -> Void)?
    var state = PurelineVPNSystemState()
    var installed: String?
    var refuses = false
    var unreadable = false
    var removed = false
    var removalReply: (() -> Void)?
    var removedFromAccount = false
    func checkRemoval(token: String, confirmed: @escaping () -> Void) {
        removalReply = confirmed
        if removedFromAccount { confirmed() }
    }
    func removeRemote() async throws { removed = true; state.profiles = [] }
    func load() async throws -> PurelineVPNSystemState {
        if unreadable { throw PurelineVPNFailure.message("unreadable") }
        return state
    }
    func disableOnDemand() async throws {}
    func stop(profileIDs: [String]) {
        state.profiles = [.init(id: "test", mode: .remote, status: .disconnected, selected: true)]
        onChange?()
    }
    func start(_ mode: PurelineVPNMode, whileCurrent: () -> Bool) async throws {
        state.profiles = [.init(id: "test", mode: mode, status: .connected, selected: true)]
        onChange?()  // as the system does; without it the coordinator waits for its deadline and reports a failure
    }
    func installRemote(_ source: String) async throws {
        if refuses { throw PurelineVPNFailure.message("refused") }
        _ = try PurelineWGProfile.parse(source)
        installed = source
    }
    func installLocal(port: Int) async throws {}
    func requestStatistics(_ reply: @escaping (Data?) -> Void) throws { reply(nil) }
}

private final class AccountReply: URLProtocol {
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func stopLoading() {}
    override func startLoading() {
        let url = request.url!
        guard let status = Int(url.pathComponents[1]) else {
            client?.urlProtocol(self, didFailWithError: URLError(.timedOut))
            return
        }
        let response = HTTPURLResponse(url: status == 302 ? url.appendingPathComponent("login") : url,
                                       statusCode: status == 302 ? 401 : status, httpVersion: nil, headerFields: nil)!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data("{}".utf8))
        client?.urlProtocolDidFinishLoading(self)
    }
}

@MainActor
struct LockTests {
    private func owner(_ vpn: FakeVPN) -> PurelineVPNCoordinator {
        PurelineVPNCoordinator(backend: vpn, supportsTunnel: true, initialMode: .remote, useLaunchPreview: false)
    }

    @Test func matchesWindows() throws {
        #expect(throws: PurelineCodeLock.Failure.short) { try PurelineCodeLock.create(code: "🔐a") }
        #expect(throws: PurelineCodeLock.Failure.short) { try PurelineCodeLock.create(code: String(repeating: "🔐", count: 32) + "a") }
        let short = try PurelineCodeLock.create(code: "🔐🔐")
        let long = try PurelineCodeLock.create(code: String(repeating: "🔐", count: 32))
        #expect(short.salt.count == 16 && long.hash.count == 32 && short.salt != long.salt)
        // Independent PBKDF2 vector including a surrogate pair and an embedded zero.
        let vector = PurelineCodeLock(salt: Data(0..<16), hash: Data(base64Encoded: "b0IAZJSXLkFv3aIryTkSj0O6ZcCtK7JioLsAJfzjuRI=")!)
        #expect(try vector.opens("🔐a\0é"))
        #expect(try !vector.opens("🔐a\0e"))
        var lock = short
        let now = Date()
        for minutes in [0, 0, 0, 0, 1, 2, 4, 8, 16, 32, 60, 60] {
            lock = lock.afterWrong(at: now)
            #expect(lock.until == (minutes == 0 ? nil : now.addingTimeInterval(Double(minutes * 60))))
        }
    }

    @Test func wrongAnswersSurviveRestartAndClockRollback() async throws {
        let memory = Memory()
        memory.value = .init(token: "token", certificate: "", device: nil)
        memory.lock = try PurelineCodeLock.create(code: "1234")
        var now = Date(timeIntervalSince1970: 10_000)
        func restart() -> PurelineDevice {
            PurelineDevice(coordinator: owner(FakeVPN()), store: memory, now: { now })
        }
        for count in 1...5 {
            let device = restart()
            await device.unlock(code: "0000")
            #expect(device.error == PurelineCodeLock.Failure.wrong.localizedDescription)
            #expect(memory.lock?.wrong == count)
        }
        let device = restart()
        for second in [8_000, 10_059] {
            now = Date(timeIntervalSince1970: Double(second))
            await device.unlock(code: "1234")
            #expect(device.locked && device.error == PurelineCodeLock.Failure.wait.localizedDescription)
            #expect(memory.lock?.wrong == 5)
        }
        now.addTimeInterval(1)
        await device.unlock(code: "0000")
        #expect(memory.lock?.until == now.addingTimeInterval(120))
        now.addTimeInterval(120)
        memory.writeFails = true
        await device.unlock(code: "0000")
        #expect(device.error == PurelineCodeLock.Failure.storage.localizedDescription)
        await device.unlock(code: "1234")
        #expect(device.locked && memory.lock != nil)
        memory.writeFails = false
        await device.unlock(code: "1234")
        #expect(!device.locked && !restart().locked)
    }

    @Test func aWrongClockCostsAtMostAnHour() async throws {
        let memory = Memory()
        memory.value = .init(token: "token", certificate: "", device: nil)
        var now = Date(timeIntervalSince1970: 3_000_000)
        var lock = try PurelineCodeLock.create(code: "1234")
        for _ in 1...5 { lock = lock.afterWrong(at: now) }
        memory.lock = lock
        now = Date(timeIntervalSince1970: 1_000)  // the clock was a month ahead, or somebody moves it back to guess freely
        let device = PurelineDevice(coordinator: owner(FakeVPN()), store: memory, now: { now })
        await device.unlock(code: "1234")
        #expect(device.locked && memory.lock?.until == now.addingTimeInterval(3600))
        now.addTimeInterval(3600)
        await device.unlock(code: "1234")
        #expect(!device.locked && memory.lock == nil)
    }

    @Test func keychainFailureIsNotAnEmptyKeychain() async throws {
        let memory = Memory(), vpn = FakeVPN()
        let coordinator = owner(vpn)
        memory.lock = try PurelineCodeLock.create(code: "1234")
        memory.unreadable = true
        let device = PurelineDevice(coordinator: coordinator, store: memory)
        #expect(device.locked && device.error != nil && memory.lock != nil)
        coordinator.requestDisconnect()
        await device.join(code: "ABCD")
        #expect(!coordinator.busy && device.error == PurelineCodeLock.Failure.storage.localizedDescription)
        memory.unreadable = false
        memory.lockUnreadable = true
        await device.keepOn()
        #expect(device.locked && memory.lock != nil)
        memory.lockUnreadable = false
        await device.keepOn()
        #expect(!device.locked && memory.lock == nil)
    }

    @Test func onlyTheAccountCanReleaseTheLock() async throws {
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [AccountReply.self]
        let session = URLSession(configuration: config)
        defer { session.invalidateAndCancel() }
        let memory = Memory()
        memory.value = .init(token: "token", certificate: "", device: nil)
        memory.lock = try PurelineCodeLock.create(code: "1234")
        var reply = "500"
        var now = Date()
        let device = PurelineDevice(coordinator: owner(FakeVPN()), store: memory, now: { now }) {
            try PurelineJoinService(address: "https://example.invalid/" + reply, session: session)
        }
        for answer in ["500", "timeout", "403", "200", "302", "401"] {
            reply = answer
            let check = PurelineRemovalCheck(token: "token")
            let result = await check.answer(base: "https://example.invalid/" + reply, session: session)
            #expect(result == (reply == "401" ? PurelineRemovalCheck.confirmed : nil))
            await device.refreshLevel()
            #expect(device.removedElsewhere == (reply == "401"))
            #expect(device.locked == (reply != "401"))
            #expect((memory.lock != nil) == device.locked)
            now.addTimeInterval(31)
        }
    }

    @Test func aDeadTunnelCanReceiveConfirmationFromItsProvider() async throws {
        let memory = Memory(), vpn = FakeVPN()
        memory.value = .init(token: "token", certificate: "", device: nil)
        memory.lock = try PurelineCodeLock.create(code: "1234")
        let device = PurelineDevice(coordinator: owner(vpn), store: memory, service: {
            throw PurelineJoinService.Failure.unreachable
        })
        await device.refreshLevel()
        #expect(device.locked && !device.removedElsewhere)
        let confirmed = try #require(vpn.removalReply)
        confirmed()
        for _ in 0..<20 where device.locked { await Task.yield() }
        #expect(device.removedElsewhere && !device.locked && memory.lock == nil)
    }

    @Test func lockedDeviceRefusesChangesBeforeCallingTheService() async throws {
        let memory = Memory(), vpn = FakeVPN()
        memory.value = .init(token: "token", certificate: "", device: nil)
        memory.lock = try PurelineCodeLock.create(code: "1234")
        let coordinator = owner(vpn)
        var called = false
        let device = PurelineDevice(coordinator: coordinator, store: memory, service: {
            called = true
            throw PurelineJoinService.Failure.unreachable
        })
        let held = PurelineCodeLock.Failure.held.localizedDescription
        await device.lock(code: "5678")
        #expect(device.error == held)
        await device.join(code: "ABCD")
        #expect(device.error == held)
        await device.leave()
        #expect(device.error == held)
        let choice = await device.choose("open", app: "whatsapp")
        #expect(!choice.kept && !called && device.error == held)
        await coordinator.removeRemote()
        #expect(!vpn.removed && coordinator.error == held && device.membership != nil)
    }
}

struct JoinTests {
    static let key = Data(repeating: 7, count: 32).base64EncodedString()
    static let joined = PurelineJoinService.Joined(address: "10.64.0.5", token: "t", dns: "10.0.0.53", endpoint: "192.0.2.1:51821",
                                                   server_public_key: key, certificate: "", allowed_ips: ["0.0.0.0/0", "::/0"])

    @Test func answerBecomesAFullProfile() throws {
        let profile = try PurelineWGProfile.parse(PurelineJoinService.profile(Self.joined, privateKey: Self.key))
        #expect(profile.endpoint == "192.0.2.1:51821")
        #expect(profile.routesIPv6)
        // A home network of 10.0.0.x must not take the name lookups away from the filter.
        #expect(profile.tunnel.peers[0].allowedIPs.contains { $0.stringRepresentation == "10.0.0.53/32" })
    }

    @Test(arguments: [nil, "", "http://example.com", "ftp://example.com", "https://"])
    func onlySecureAddresses(address: String?) {
        #expect(throws: PurelineJoinService.Failure.notOpen) { try PurelineJoinService(address: address) }
    }

    @Test func codeAndNameAreCleaned() {
        #expect(PurelineJoinService.clean(code: " abcd-efg 234\u{200f}") == "ABCDEFG234")
        #expect(PurelineJoinService.clean(name: "\u{7}\n") == "Mac")
        #expect(PurelineJoinService.clean(name: String(repeating: "א", count: 80)).count == 60)
    }

    @Test func unknownLevelIsNotGuessed() {
        #expect(PurelineJoinService.Device(name: "", person: "", level: "medium").access == nil)
    }
}

struct StatusTests {
    private func summary(_ state: PurelineDeviceSummary.State) -> PurelineDeviceSummary { .init(state: state, detail: "x") }

    @Test func onlyRealFilteringIsShownAsOn() {
        #expect(PurelineDeviceStatus(summary: summary(.on), access: .high, trusted: true).summary.state == .on)
        for (access, trusted, removed) in [(PurelineAppAccess.unfiltered, true, false), (.blocked, true, false),
                                           (.high, false, false), (.high, true, true)] {
            #expect(PurelineDeviceStatus(summary: summary(.on), access: access, trusted: trusted, removed: removed).summary.state != .on)
        }
    }

    @Test func levelDoesNotHideADisconnection() {
        #expect(PurelineDeviceStatus(summary: summary(.failed), access: .unfiltered, trusted: true).summary.state == .failed)
    }

    @Test(arguments: ["PurelineMac", "PurelineApps"]) func everyTextIsTranslated(table: String) throws {
        func keys(_ language: String) throws -> [String: String] {
            let url = try #require(Bundle.main.url(forResource: table, withExtension: "strings", subdirectory: nil, localization: language))
            return try #require(NSDictionary(contentsOf: url) as? [String: String])
        }
        let hebrew = try keys("he"), english = try keys("en")
        #expect(Set(hebrew.keys) == Set(english.keys))
        if table == "PurelineMac" { for key in ["status.removed", "status.unfiltered", "status.blocked", "status.approval"] {
            #expect(hebrew[key + ".title"] != nil && hebrew[key + ".detail"] != nil)
        } }
    }
}

@MainActor
struct LeaveTests {
    @Test func leavingSpeaksToTheServerOutsideTheTunnelAndFilteringReturnsIfItFails() async throws {
        let vpn = FakeVPN(), memory = Memory()
        memory.value = PurelineMembership(token: "t", certificate: "", device: nil)
        try await vpn.start(.remote, whileCurrent: { true })
        let coordinator = PurelineVPNCoordinator(backend: vpn, supportsTunnel: true, initialMode: .remote, useLaunchPreview: false)
        await coordinator.refresh()
        #expect(coordinator.anyActive)
        var during: [Bool] = []
        let device = PurelineDevice(coordinator: coordinator, store: memory, service: {
            during.append(!vpn.state.active.isEmpty)
            return try PurelineJoinService(address: "https://127.0.0.1:1")
        })
        await device.leave()
        #expect(!during.isEmpty && !during.contains(true))
        #expect(device.error == PurelineJoinService.Failure.unreachable.errorDescription)
        #expect(device.membership != nil && coordinator.anyActive)
        #expect(coordinator.phase == .connected && coordinator.error == nil)
    }

    @Test func theServerIsNotToldWhileTheTunnelCannotBeRead() async throws {
        let vpn = FakeVPN(), memory = Memory()
        memory.value = PurelineMembership(token: "t", certificate: "", device: nil)
        try await vpn.start(.remote, whileCurrent: { true })
        let coordinator = PurelineVPNCoordinator(backend: vpn, supportsTunnel: true, initialMode: .remote, useLaunchPreview: false)
        await coordinator.refresh()
        #expect(coordinator.anyActive)
        var asked = false
        let device = PurelineDevice(coordinator: coordinator, store: memory, service: {
            asked = true
            return try PurelineJoinService(address: "https://127.0.0.1:1")
        })
        vpn.unreadable = true
        await device.leave()
        #expect(!asked && device.membership != nil)
        #expect(device.error == PurelineJoinService.Failure.unreachable.errorDescription)
    }

    @Test(arguments: [true, false])
    func onlyAConfirmedRemovalGivesTheInternetBack(removed: Bool) async throws {
        let vpn = FakeVPN(), memory = Memory()
        memory.value = PurelineMembership(token: "t", certificate: "", device: nil)
        vpn.removedFromAccount = removed
        try await vpn.start(.remote, whileCurrent: { true })
        let coordinator = PurelineVPNCoordinator(backend: vpn, supportsTunnel: true, initialMode: .remote, useLaunchPreview: false)
        await coordinator.refresh()
        let device = PurelineDevice(coordinator: coordinator, store: memory, service: { try PurelineJoinService(address: "https://127.0.0.1:1") })
        await device.refreshLevel()
        for _ in 0..<50 where removed && coordinator.anyActive { try await Task.sleep(for: .milliseconds(100)) }
        #expect(device.removedElsewhere == removed && coordinator.anyActive == !removed)
        #expect(device.membership != nil)  // the certificate is still here to clean up
    }
}

struct RemovalCheckTests {
    @Test(arguments: [nil, "", "http://127.0.0.1:1", "https://127.0.0.1:1"])
    func noAnswerIsNoRemoval(base: String?) async {
        #expect(await PurelineRemovalCheck(token: "t").answer(base: base, session: .shared) == nil)
    }
}

/// Against the real service, started beside the tests; the runner writes its address and codes.
@MainActor
@Suite(.serialized, .enabled(if: FileManager.default.fileExists(atPath: "/tmp/pureline-join-test.json")))
struct RealServiceTests {
    struct Setup: Decodable { let url: String; let codes: [String] }
    let setup = try! JSONDecoder().decode(Setup.self, from: Data(contentsOf: URL(filePath: "/tmp/pureline-join-test.json")))

    private func make(_ vpn: FakeVPN, _ memory: Memory) -> PurelineDevice {
        let coordinator = PurelineVPNCoordinator(backend: vpn, supportsTunnel: true, initialMode: .remote, useLaunchPreview: false)
        return PurelineDevice(coordinator: coordinator, store: memory, service: { try PurelineJoinService(address: setup.url) })
    }

    @Test func joinReadLevelAndLeave() async throws {
        let vpn = FakeVPN(), memory = Memory(), device = make(vpn, memory)
        await device.join(code: setup.codes[0].lowercased())
        #expect(device.error == nil)
        #expect(device.device?.access == .high)
        #expect(vpn.installed?.contains("10.64.0.") == true)
        #expect(memory.value?.token.isEmpty == false)
        #expect(!device.certificateTrusted)
        await device.join(code: setup.codes[0])
        #expect(device.error == PurelineJoinService.Failure.badCode.errorDescription)

        // A new device starts with the apps that cannot be filtered blocked, until somebody chooses.
        #expect(!device.offersApps)  // the window shows the row only after the server really gave the list
        let list = try #require(await device.apps())
        #expect(device.offersApps)
        #expect(list.undecided == "block" && list.apps.count > 50 && list.apps.allSatisfy { $0.choice == nil && !$0.managed })
        for choice in ["open", "block"] {
            let (now, kept) = await device.choose(choice, app: "whatsapp")
            #expect(kept && now?.apps.first { $0.id == "whatsapp" }?.choice == choice)
        }
        #expect(await !device.choose("open", app: "no-such-app").kept)

        await device.leave()
        #expect(device.error == nil && device.membership == nil && memory.value == nil && !device.offersApps)
        #expect(vpn.removed)  // or the window keeps the dead connection and has no place for a new code
        #expect(await device.apps() == nil)
    }

    @Test func theServiceSaysThatADeviceWasRemoved() async {
        let vpn = FakeVPN(), memory = Memory()
        memory.value = PurelineMembership(token: "no-such-device-token-000000", certificate: "", device: nil)
        let device = make(vpn, memory)
        await device.refreshLevel()
        #expect(device.removedElsewhere)
    }

    @Test func failedInstallLeavesNoDeviceBehind() async throws {
        let vpn = FakeVPN(), memory = Memory()
        vpn.refuses = true
        let device = make(vpn, memory)
        await device.join(code: setup.codes[1])
        #expect(device.error != nil && device.membership == nil && memory.value == nil)
        let (data, _) = try await URLSession.shared.data(from: URL(string: setup.url + "/count")!)
        #expect(String(decoding: data, as: UTF8.self) == "0")
    }
}

/// Draws the real window content to pictures, for a person to look at. Runs only when
/// the folder exists, because the result is not checked by the test itself.
@MainActor
@Suite(.serialized, .enabled(if: FileManager.default.fileExists(atPath: "/tmp/pureline-mac-shots")))
struct Pictures {
    @Test(arguments: [("join", nil, true), ("on", "high", true), ("approval", "high", false), ("unfiltered", "none", true), ("apps", "high", true), ("locked", "high", true), ("lock", "high", true), ("unlock", "high", true)])
    func draw(name: String, level: String?, trusted: Bool) async throws {
        for dark in [false, true] {
            let vpn = FakeVPN()
            UserDefaults.standard.set(level == nil ? nil : "connected", forKey: "purelineConnectionPreview")
            let coordinator = PurelineVPNCoordinator(backend: vpn, supportsTunnel: true, initialMode: .remote, useLaunchPreview: true)
            let device = PurelineDevice(coordinator: coordinator, store: Memory())
            device.preview(level: level, trusted: trusted, locked: name.hasSuffix("locked") || name == "unlock")
            let content = name == "apps" ? AnyView(PurelineUnfilteredAppsView(device: device).frame(width: 460, height: 560))
                : name.hasSuffix("lock") ? AnyView(PurelineLockView(device: device, opening: name == "unlock"))
                : AnyView(MacHomeView(coordinator: coordinator, device: device).frame(width: 420).fixedSize(horizontal: false, vertical: true))
            let view = NSHostingView(rootView: content
                .background(Color(nsColor: .windowBackgroundColor))
                .environment(\.locale, Locale(identifier: "he")).environment(\.layoutDirection, .rightToLeft))
            let window = NSWindow(contentRect: .init(origin: .zero, size: view.fittingSize), styleMask: [.titled], backing: .buffered, defer: false)
            window.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
            window.contentView = view
            view.layoutSubtreeIfNeeded()
            try await Task.sleep(for: .milliseconds(400))
            let size = view.bounds.size
            let image = try #require(NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(size.width * 2), pixelsHigh: Int(size.height * 2),
                                                     bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                                                     colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0))
            image.size = size
            view.cacheDisplay(in: view.bounds, to: image)
            try image.representation(using: .png, properties: [:])?
                .write(to: URL(filePath: "/tmp/pureline-mac-shots/\(name)-\(dark ? "dark" : "light").png"))
        }
        UserDefaults.standard.removeObject(forKey: "purelineConnectionPreview")
    }
}
