import Foundation
import Observation
import Security

enum MacL10n {
    static func text(_ key: String) -> String {
        NSLocalizedString(key, tableName: "PurelineMac", bundle: .main, value: key, comment: "")
    }
}

/// What this Mac remembers about its membership. The token can read the level and
/// remove the device, so it lives in the keychain together with the rest.
struct MacMembership: Codable, Equatable {
    var token: String
    var certificate: String
    var device: PurelineJoinService.Device?
}

protocol MacMembershipStoring {
    func load() -> MacMembership?
    func save(_ value: MacMembership?) throws
}

struct MacKeychainMembership: MacMembershipStoring {
    private var query: [CFString: Any] {
        [kSecClass: kSecClassGenericPassword, kSecAttrService: "com.davidpovarsky.pureline.membership",
         kSecAttrAccount: "this-mac", kSecUseDataProtectionKeychain: true]
    }

    func load() -> MacMembership? {
        var result: CFTypeRef?
        guard SecItemCopyMatching(query.merging([kSecReturnData: true]) { $1 } as CFDictionary, &result) == errSecSuccess,
              let data = result as? Data else { return nil }
        return try? JSONDecoder().decode(MacMembership.self, from: data)
    }

    func save(_ value: MacMembership?) throws {
        SecItemDelete(query as CFDictionary)
        guard let value else { return }
        let item = query.merging([kSecValueData: try JSONEncoder().encode(value),
                                  kSecAttrAccessible: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly]) { $1 }
        let status = SecItemAdd(item as CFDictionary, nil)
        guard status == errSecSuccess else { throw PurelineWGKeychain.StorageError.failed(status) }
    }
}

@MainActor @Observable
final class MacDevice {
    private(set) var membership: MacMembership?
    private(set) var certificateTrusted = false
    private(set) var busy = false
    private(set) var removedElsewhere = false
    var error: String?

    private let coordinator: PurelineVPNCoordinator
    private let store: MacMembershipStoring
    private let service: () throws -> PurelineJoinService
    private var lastLevelRead = Date.distantPast

    init(coordinator: PurelineVPNCoordinator, store: MacMembershipStoring = MacKeychainMembership(),
         service: @escaping () throws -> PurelineJoinService = PurelineJoinService.configured) {
        self.coordinator = coordinator
        self.store = store
        self.service = service
        membership = store.load()
        checkCertificate()
    }

    var device: PurelineJoinService.Device? { membership?.device }

    func checkCertificate() {
        certificateTrusted = membership.flatMap { PurelineCertificate.read(pem: $0.certificate) }
            .map(PurelineCertificate.isTrusted) ?? false
    }

    func join(code: String) async {
        await work {
            let service = try self.service()
            let (joined, profile) = try await service.join(code: code, name: Host.current().localizedName ?? "Mac")
            do {
                guard PurelineCertificate.read(pem: joined.certificate) != nil else { throw PurelineJoinService.Failure.rejected }
                await self.coordinator.installRemote(profile)
                if let error = self.coordinator.error { throw PurelineVPNFailure.message(error) }
                let member = MacMembership(token: joined.token, certificate: joined.certificate,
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

    func trustCertificate() async {
        guard let certificate = membership.flatMap({ PurelineCertificate.read(pem: $0.certificate) }) else { return }
        await work {
            try await Task.detached { try PurelineCertificate.trust(certificate) }.value
            self.checkCertificate()
        }
    }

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
            if let certificate = PurelineCertificate.read(pem: membership.certificate) { PurelineCertificate.remove(certificate) }
            try self.store.save(nil)
            self.membership = nil
            self.certificateTrusted = false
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
            guard membership?.token == current.token, device != current.device else { return }
            membership?.device = device
            try store.save(membership)
        } catch PurelineJoinService.Failure.removed {
            removedElsewhere = true
        } catch {}  // offline: the last known level stays on screen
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
        membership = level.map { MacMembership(token: "preview", certificate: "",
                                               device: .init(name: "Mac", person: "דנה", level: $0)) }
        certificateTrusted = trusted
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
