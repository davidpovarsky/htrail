import Foundation
import Testing
@testable import Pureline

private final class Memory: MacMembershipStoring {
    var value: MacMembership?
    func load() -> MacMembership? { value }
    func save(_ value: MacMembership?) throws { self.value = value }
}

@MainActor
private final class FakeVPN: PurelineVPNManaging {
    var onChange: (() -> Void)?
    var state = PurelineVPNSystemState()
    var installed: String?
    var refuses = false
    func load() async throws -> PurelineVPNSystemState { state }
    func disableOnDemand() async throws {}
    func stop(profileIDs: [String]) { state.profiles = [] }
    func start(_ mode: PurelineVPNMode, whileCurrent: () -> Bool) async throws {}
    func installRemote(_ source: String) async throws {
        if refuses { throw PurelineVPNFailure.message("refused") }
        _ = try PurelineWGProfile.parse(source)
        installed = source
    }
    func installLocal(port: Int) async throws {}
    func requestStatistics(_ reply: @escaping (Data?) -> Void) throws { reply(nil) }
}

struct JoinTests {
    static let key = Data(repeating: 7, count: 32).base64EncodedString()
    static let joined = PurelineJoinService.Joined(address: "10.64.0.5", token: "t", dns: "10.0.0.53", endpoint: "192.0.2.1:51821",
                                                   server_public_key: key, certificate: "", allowed_ips: ["0.0.0.0/0", "::/0"])

    @Test func answerBecomesAFullProfile() throws {
        let profile = try PurelineWGProfile.parse(PurelineJoinService.profile(Self.joined, privateKey: Self.key))
        #expect(profile.endpoint == "192.0.2.1:51821")
        #expect(profile.routesIPv6)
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
        #expect(MacStatus(summary: summary(.on), access: .high, trusted: true).summary.state == .on)
        for (access, trusted, removed) in [(PurelineAppAccess.unfiltered, true, false), (.blocked, true, false),
                                           (.high, false, false), (.high, true, true)] {
            #expect(MacStatus(summary: summary(.on), access: access, trusted: trusted, removed: removed).summary.state != .on)
        }
    }

    @Test func levelDoesNotHideADisconnection() {
        #expect(MacStatus(summary: summary(.failed), access: .unfiltered, trusted: true).summary.state == .failed)
    }

    @Test func everyTextIsTranslated() throws {
        func keys(_ language: String) throws -> [String: String] {
            let url = try #require(Bundle.main.url(forResource: "PurelineMac", withExtension: "strings", subdirectory: nil, localization: language))
            return try #require(NSDictionary(contentsOf: url) as? [String: String])
        }
        let hebrew = try keys("he"), english = try keys("en")
        #expect(Set(hebrew.keys) == Set(english.keys))
        for key in ["status.removed", "status.unfiltered", "status.blocked", "status.approval"] {
            #expect(hebrew[key + ".title"] != nil && hebrew[key + ".detail"] != nil)
        }
    }
}

/// Against the real service, started beside the tests; the runner writes its address and codes.
@MainActor
@Suite(.serialized, .enabled(if: FileManager.default.fileExists(atPath: "/tmp/pureline-join-test.json")))
struct RealServiceTests {
    struct Setup: Decodable { let url: String; let codes: [String] }
    let setup = try! JSONDecoder().decode(Setup.self, from: Data(contentsOf: URL(filePath: "/tmp/pureline-join-test.json")))

    private func make(_ vpn: FakeVPN, _ memory: Memory) -> MacDevice {
        let coordinator = PurelineVPNCoordinator(backend: vpn, supportsTunnel: true, initialMode: .remote, useLaunchPreview: false)
        return MacDevice(coordinator: coordinator, store: memory, service: { try PurelineJoinService(address: setup.url) })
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
        await device.leave()
        #expect(device.error == nil && device.membership == nil && memory.value == nil)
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
