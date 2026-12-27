import Foundation
import Observation
import Security
#if os(iOS)
import UIKit
#endif

/// These tables have short names as keys, so a language without a translation takes the English text.
enum PurelineJoinL10n {
    #if os(macOS)
    static let table = "PurelineMac"
    #else
    static let table = "PurelineJoin"
    #endif

    static func text(_ key: String) -> String {
        let table = key.hasPrefix("apps.") ? "PurelineApps" : table
        let found = Bundle.main.localizedString(forKey: key, value: nil, table: table)
        guard found == key, let english = Bundle.main.path(forResource: "en", ofType: "lproj").flatMap(Bundle.init(path:)) else { return found }
        return english.localizedString(forKey: key, value: nil, table: table)
    }
}

/// What this device remembers about its membership. The token can read the level and
/// remove the device, so it lives in the keychain together with the rest.
struct PurelineMembership: Codable, Equatable {
    var token: String
    var certificate: String
    var device: PurelineJoinService.Device?
    #if os(iOS)
    /// iOS does not tell which certificates are trusted, so the last real check is remembered.
    var trusted: Bool?
    #endif
}

protocol PurelineMembershipStoring {
    func load() -> PurelineMembership?
    func save(_ value: PurelineMembership?) throws
}

struct PurelineKeychainMembership: PurelineMembershipStoring {
    #if os(macOS)
    private let account = "this-mac"
    #else
    private let account = "this-device"
    #endif

    private var query: [CFString: Any] {
        [kSecClass: kSecClassGenericPassword, kSecAttrService: "com.davidpovarsky.pureline.membership",
         kSecAttrAccount: account, kSecUseDataProtectionKeychain: true]
    }

    func load() -> PurelineMembership? {
        var result: CFTypeRef?
        guard SecItemCopyMatching(query.merging([kSecReturnData: true]) { $1 } as CFDictionary, &result) == errSecSuccess,
              let data = result as? Data else { return nil }
        return try? JSONDecoder().decode(PurelineMembership.self, from: data)
    }

    func save(_ value: PurelineMembership?) throws {
        SecItemDelete(query as CFDictionary)
        guard let value else { return }
        let item = query.merging([kSecValueData: try JSONEncoder().encode(value),
                                  kSecAttrAccessible: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly]) { $1 }
        let status = SecItemAdd(item as CFDictionary, nil)
        guard status == errSecSuccess else { throw PurelineWGKeychain.StorageError.failed(status) }
    }
}

@MainActor @Observable
final class PurelineDevice {
    private(set) var membership: PurelineMembership?
    private(set) var certificateTrusted = false
    private(set) var busy = false
    private(set) var removedElsewhere = false
    /// Whether the server has the list of apps that cannot be filtered. An older one does not, and then no screen should lead to it.
    private(set) var offersApps = false
    var error: String?

    #if os(iOS)
    static let shared: PurelineDevice = {
        let device = PurelineDevice(coordinator: .shared)
        #if DEBUG
        let settings = UserDefaults.standard
        if PurelineVPNCoordinator.shared.previewName != nil {
            device.preview(level: settings.string(forKey: "purelinePreviewLevel"), trusted: !settings.bool(forKey: "purelinePreviewUntrusted"))
        }
        #endif
        return device
    }()
    private var probing = false
    #endif
    #if DEBUG
    private var previewApps: PurelineJoinService.AppList?
    #endif

    private let coordinator: PurelineVPNCoordinator
    private let store: PurelineMembershipStoring
    private let service: () throws -> PurelineJoinService
    private var lastLevelRead = Date.distantPast

    init(coordinator: PurelineVPNCoordinator, store: PurelineMembershipStoring = PurelineKeychainMembership(),
         service: @escaping () throws -> PurelineJoinService = PurelineJoinService.configured) {
        self.coordinator = coordinator
        self.store = store
        self.service = service
        membership = store.load()
        checkCertificate()
    }

    var device: PurelineJoinService.Device? { membership?.device }

    func checkCertificate() {
        #if os(macOS)
        certificateTrusted = membership.flatMap { PurelineCertificate.read(pem: $0.certificate) }
            .map(PurelineCertificate.isTrusted) ?? false
        #else
        certificateTrusted = membership?.trusted ?? false
        #endif
    }

    func join(code: String) async {
        await work {
            let service = try self.service()
            let (joined, profile) = try await service.join(code: code, name: Self.name)
            do {
                guard PurelineCertificate.read(pem: joined.certificate) != nil else { throw PurelineJoinService.Failure.rejected }
                await self.coordinator.installRemote(profile)
                if let error = self.coordinator.error { throw PurelineVPNFailure.message(error) }
                let member = PurelineMembership(token: joined.token, certificate: joined.certificate,
                                           device: try? await service.device(token: joined.token))
                try self.store.save(member)
                self.membership = member
                self.removedElsewhere = false
            } catch {
                // The code is spent, so a half-joined device must not stay on the server.
                try? await service.leave(token: joined.token)
                throw error
            }
            self.checkCertificate()
        }
    }

    private static var name: String {
        #if os(macOS)
        Host.current().localizedName ?? "Mac"
        #else
        UIDevice.current.name
        #endif
    }

    /// The apps that cannot be filtered, or nil when the list cannot be read now.
    func apps() async -> PurelineJoinService.AppList? {
        #if DEBUG
        if let previewApps { return previewApps }
        #endif
        guard let membership else { return nil }
        let list = try? await service().apps(token: membership.token)
        if list != nil, self.membership?.token == membership.token { offersApps = true }
        return list
    }

    /// The list as it is afterwards, and whether the choice was kept. The list is always read again:
    /// saving closes this device's connections, so the answer to it can get lost.
    func choose(_ choice: String, app: String) async -> (PurelineJoinService.AppList?, kept: Bool) {
        #if DEBUG
        if let index = previewApps?.apps.firstIndex(where: { $0.id == app }) {
            previewApps?.apps[index].choice = choice
            return (previewApps, true)
        }
        #endif
        guard let membership else { return (nil, false) }
        try? await service().choose(choice, app: app, token: membership.token)
        var list = await apps()
        if list == nil {  // the connection may need a moment to come back
            try? await Task.sleep(for: .seconds(1))
            list = await apps()
        }
        return (list, list?.apps.first { $0.id == app }?.choice == choice)
    }

    #if os(macOS)
    func trustCertificate() async {
        guard let certificate = membership.flatMap({ PurelineCertificate.read(pem: $0.certificate) }) else { return }
        await work {
            try await Task.detached { try PurelineCertificate.trust(certificate) }.value
            self.checkCertificate()
        }
    }

    #else
    /// The only certain sign that iOS trusts the certificate is a secure page that opens through the filter.
    func probeCertificate() async {
        guard membership != nil, device?.access == .high, coordinator.phase == .connected, !probing else { return }
        #if DEBUG
        if previewApps != nil { return }
        #endif
        probing = true
        defer { probing = false }
        let token = membership?.token
        let session = URLSession(configuration: .ephemeral)  // a remembered session would skip the check
        defer { session.invalidateAndCancel() }
        var request = URLRequest(url: URL(string: "https://example.com/")!, timeoutInterval: 10)
        request.httpMethod = "HEAD"
        let trusted: Bool
        do {
            _ = try await session.data(for: request)
            trusted = true
        } catch let error as URLError where [.serverCertificateUntrusted, .serverCertificateHasUnknownRoot].contains(error.code) {
            trusted = false
        } catch { return }  // no answer says nothing about the certificate
        guard coordinator.phase == .connected, membership?.token == token, membership?.trusted != trusted else { return }
        membership?.trusted = trusted
        certificateTrusted = trusted
        try? store.save(membership)
    }
    #endif

    /// Outside the tunnel: the server closes it while removing the device, so an answer through it never arrives.
    /// If the server cannot be told, filtering comes back, because a device it still knows could not join again cleanly.
    func leave() async {
        guard let membership else { return }
        await work {
            let connected = self.coordinator.anyActive
            do {
                if connected, await !self.coordinator.disconnectAndWait() { throw PurelineJoinService.Failure.unreachable }
                try await self.leaveOutside(token: membership.token)
            } catch PurelineJoinService.Failure.removed {
            } catch {
                if connected { _ = await self.coordinator.connect(.remote) }
                throw error
            }
            #if os(macOS)
            if let certificate = PurelineCertificate.read(pem: membership.certificate) { PurelineCertificate.remove(certificate) }
            #endif
            // Without this the dead connection stays, and hides the place to type a new code.
            await self.coordinator.removeRemote()
            try self.store.save(nil)
            self.membership = nil
            self.certificateTrusted = false
            self.offersApps = false
        }
    }

    private func leaveOutside(token: String) async throws {
        for _ in 0..<2 {  // the ordinary network may need a moment after the tunnel
            do { return try await service().leave(token: token) } catch PurelineJoinService.Failure.unreachable {}
            try await Task.sleep(for: .seconds(1))
        }
        try await service().leave(token: token)
    }

    /// The level is decided elsewhere, so it is read again now and then.
    func refreshLevel() async {
        guard let current = membership, !busy, Date.now.timeIntervalSince(lastLevelRead) > 30 else { return }
        lastLevelRead = .now
        do {
            let device = try await service().device(token: current.token)
            if !offersApps, device.access == .high { _ = await apps() }
            guard membership?.token == current.token, device != current.device else { return }
            membership?.device = device
            try store.save(membership)
            #if os(iOS)
            if certificateTrusted { await probeCertificate() }  // it can be removed in Settings, or be needed only now
            #endif
        } catch PurelineJoinService.Failure.removed {
            removed(token: current.token)
        } catch PurelineJoinService.Failure.unreachable {
            // The server carries nothing for a removed device, so its 401 never arrives through the tunnel.
            coordinator.checkRemoval(token: current.token) { [weak self] in self?.removed(token: current.token) }
        } catch {}  // offline: the last known level stays on screen
    }

    /// The server no longer filters or carries anything for this device, so a connection left open only cuts off its internet.
    private func removed(token: String) {
        guard membership?.token == token, !removedElsewhere else { return }
        removedElsewhere = true
        if coordinator.anyActive { coordinator.requestDisconnect() }
    }

    private func work(_ operation: () async throws -> Void) async {
        guard !busy else { return }
        busy = true
        error = nil
        do { try await operation() } catch is CancellationError {} catch { self.error = error.localizedDescription }
        busy = false
    }

    #if DEBUG
    func preview(level: String?, trusted: Bool) {
        membership = level.map { PurelineMembership(token: "preview", certificate: "",
                                               device: .init(name: "Preview", person: "דנה", level: $0)) }
        certificateTrusted = trusted
        previewApps = level == nil ? nil : .init(undecided: "block", apps: [
            .init(id: "instagram", name: ["he": "אינסטגרם", "en": "Instagram"], choice: nil, managed: false),
            .init(id: "facebook", name: ["he": "פייסבוק", "en": "Facebook"], choice: nil, managed: false),
            .init(id: "whatsapp", name: ["he": "וואטסאפ", "en": "WhatsApp"], choice: "open", managed: false),
            .init(id: "telegram", name: ["he": "טלגרם", "en": "Telegram"], choice: "block", managed: false),
            .init(id: "maccabi", name: ["he": "מכבי", "en": "Maccabi"], choice: "open", managed: true),
        ])
        offersApps = previewApps != nil
        lastLevelRead = .distantFuture
    }
    #endif
}

extension PurelineVPNCoordinator {
    func disconnectAndWait() async -> Bool {
        requestDisconnect()
        for _ in 0..<50 where busy || anyActive {
            try? await Task.sleep(for: .milliseconds(200))
        }
        // When the system cannot be read, nothing counts as active although the tunnel may still run.
        return !anyActive && phase == .disconnected
    }
}
