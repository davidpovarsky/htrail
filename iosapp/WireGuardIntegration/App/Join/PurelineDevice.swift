import Foundation
import NetworkExtension
import Observation
import Security
#if os(iOS)
import UIKit
#if PURELINE_SCREEN_TIME
import FamilyControls
import ManagedSettings
#endif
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
    func load() throws -> PurelineMembership?
    func loadLock() throws -> PurelineCodeLock?
    func saveLock(_ lock: PurelineCodeLock?) throws
    func save(_ value: PurelineMembership?) throws
}

struct PurelineKeychainMembership: PurelineMembershipStoring {
    #if os(macOS)
    private let account = "this-mac"
    #else
    private let account = "this-device"
    #endif

    func load() throws -> PurelineMembership? { try read("membership") }
    func save(_ value: PurelineMembership?) throws { try write(value, "membership") }
    func loadLock() throws -> PurelineCodeLock? { try read("lock") }
    func saveLock(_ lock: PurelineCodeLock?) throws { try write(lock, "lock") }

    private func query(_ service: String) -> [CFString: Any] {
        [kSecClass: kSecClassGenericPassword, kSecAttrService: "com.davidpovarsky.pureline." + service,
         kSecAttrAccount: account, kSecUseDataProtectionKeychain: true]
    }

    private func read<T: Decodable>(_ service: String) throws -> T? {
        var result: CFTypeRef?
        let request = query(service).merging([kSecReturnData: true]) { $1 }
        let status = SecItemCopyMatching(request as CFDictionary, &result)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let data = result as? Data else { throw PurelineCodeLock.Failure.storage }
        return try JSONDecoder().decode(T.self, from: data)
    }

    private func write<T: Encodable>(_ value: T?, _ service: String) throws {
        let key = query(service)
        guard let value else {
            let status = SecItemDelete(key as CFDictionary)
            guard status == errSecSuccess || status == errSecItemNotFound else { throw PurelineCodeLock.Failure.storage }
            return
        }
        // A failed replacement must leave the old lock and attempt count intact.
        let data: [CFString: Any] = [kSecValueData: try JSONEncoder().encode(value)]
        var status = SecItemUpdate(key as CFDictionary, data as CFDictionary)
        if status == errSecItemNotFound {
            var item = key.merging(data) { $1 }
            item[kSecAttrAccessible] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
            status = SecItemAdd(item as CFDictionary, nil)
        }
        guard status == errSecSuccess else { throw PurelineCodeLock.Failure.storage }
    }
}

#if DEBUG && os(iOS)
private final class PurelinePreviewMembership: PurelineMembershipStoring {
    private var member: PurelineMembership?
    private var lock: PurelineCodeLock?
    func load() -> PurelineMembership? { member }
    func save(_ value: PurelineMembership?) { member = value }
    func loadLock() -> PurelineCodeLock? { lock }
    func saveLock(_ lock: PurelineCodeLock?) { self.lock = lock }
}
#endif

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
        let coordinator = PurelineVPNCoordinator()
        #if DEBUG
        // A preview may not read or change what this device really remembers.
        let preview = coordinator.previewName != nil
        let device = PurelineDevice(coordinator: coordinator, store: preview ? PurelinePreviewMembership() : PurelineKeychainMembership())
        let settings = UserDefaults.standard
        if preview {
            device.preview(level: settings.string(forKey: "purelinePreviewLevel"), trusted: !settings.bool(forKey: "purelinePreviewUntrusted"),
                           locked: settings.bool(forKey: "purelinePreviewLocked"))
        }
        #else
        let device = PurelineDevice(coordinator: coordinator)
        #endif
        return device
    }()
    private var probing = false
    #endif
    #if DEBUG
    private var previewApps: PurelineJoinService.AppList?
    #endif

    let coordinator: PurelineVPNCoordinator
    private var held: PurelineCodeLock?
    private var storageFailed = false
    var locked: Bool { storageFailed || held != nil }
    private let now: () -> Date
    private var monitor: Task<Void, Never>?
    #if os(iOS) && PURELINE_SCREEN_TIME
    static let blocksRemovalOfAllApps = true
    private let removal = ManagedSettingsStore(named: .init("pureline.removal"))
    #endif
    private let store: PurelineMembershipStoring
    private let service: () throws -> PurelineJoinService
    private var lastLevelRead = Date.distantPast

    init(coordinator: PurelineVPNCoordinator, store: PurelineMembershipStoring = PurelineKeychainMembership(),
         now: @escaping () -> Date = { Date() },
         service: @escaping () throws -> PurelineJoinService = PurelineJoinService.configured) {
        self.coordinator = coordinator
        self.store = store
        self.service = service
        self.now = now
        restore()
    }

    private func restore() {
        do {
            let member = try store.load()
            let saved = try store.loadLock()
            // After reinstall, only a confirmed missing membership makes the lock an orphan.
            if member == nil, saved != nil { try store.saveLock(nil) }
            if member != nil { try saved?.validate() }
            membership = member
            checkCertificate()
            storageFailed = false
            error = nil
            setLock(member == nil ? nil : saved)
            #if os(iOS) && PURELINE_SCREEN_TIME
            if let held {
                Task {
                    do {
                        try await AuthorizationCenter.shared.requestAuthorization(for: .child)
                        if self.held?.salt == held.salt { removal.application.denyAppRemoval = true }
                    } catch {
                        if self.held?.salt == held.salt { self.error = error.localizedDescription }
                    }
                }
            }
            #endif
        } catch {
            storageFailed = true
            self.error = PurelineCodeLock.Failure.storage.localizedDescription
            coordinator.lockFailure = PurelineCodeLock.Failure.storage
            watch()
        }
    }

    private func setLock(_ value: PurelineCodeLock?) {
        held = value
        coordinator.lockFailure = value == nil ? nil : PurelineCodeLock.Failure.held
        #if os(iOS) && PURELINE_SCREEN_TIME
        if value == nil { removal.application.denyAppRemoval = nil }
        #endif
        if locked { watch() }
        else { monitor?.cancel(); monitor = nil }
    }

    private func saveLock(_ value: PurelineCodeLock?) throws {
        do { try store.saveLock(value) }
        catch { throw PurelineCodeLock.Failure.storage }
        setLock(value)
    }

    // The Mac menu can outlive the window. Preference changes need not send a VPN status event.
    private func watch() {
        guard monitor == nil else { return }
        monitor = Task { [weak self] in
            while !Task.isCancelled {
                do { try await Task.sleep(for: .seconds(5)) } catch { return }
                guard self != nil else { return }
                await self?.keepOn()
                // Waiting for an unreachable account service must not stall repair.
                if self?.held != nil { Task { [weak self] in await self?.refreshLevel() } }
            }
        }
    }

    func keepOn() async {
        if storageFailed { restore() }
        guard held != nil, !coordinator.busy else { return }
        await coordinator.refresh()
        guard held != nil, !coordinator.busy else { return }
        guard let remote = coordinator.remoteProfile else { return }
        if [.disconnected, .invalid].contains(remote.status) || (remote.status == .connected && !remote.onDemand) {
            coordinator.requestConnection(.remote)
        }
    }

    private func needsUnlocked() throws {
        if let failure = coordinator.lockFailure { throw failure }
    }

    func lock(code: String) async {
        await work {
            try self.needsUnlocked()
            try self.checkReady()
            let made = try await Task.detached { try PurelineCodeLock.create(code: code) }.value
            #if os(iOS) && PURELINE_SCREEN_TIME
            try await AuthorizationCenter.shared.requestAuthorization(for: .child)
            #endif
            #if os(iOS)
            await self.probeCertificate()
            #endif
            await self.coordinator.refresh()
            try self.checkReady()
            try self.saveLock(made)
            #if os(iOS) && PURELINE_SCREEN_TIME
            self.removal.application.denyAppRemoval = true
            #endif
        }
    }

    private func checkReady() throws {
        checkCertificate()
        guard membership != nil, !removedElsewhere, certificateTrusted, !coordinator.busy,
              coordinator.phase == .connected, coordinator.remoteProfile?.status == .connected else {
            throw PurelineCodeLock.Failure.notReady
        }
    }

    func unlock(code: String) async {
        await work {
            if self.storageFailed { throw PurelineCodeLock.Failure.storage }
            guard let current = self.held else { return }
            if let waiting = current.waiting(at: self.now()) {
                if waiting != current { try self.saveLock(waiting) }
                throw PurelineCodeLock.Failure.wait
            }
            let opens = try await Task.detached { try current.opens(code) }.value
            guard self.held == current else { return }  // a 401 may have arrived meanwhile
            try self.saveLock(opens ? nil : current.afterWrong(at: self.now()))
            if !opens { throw PurelineCodeLock.Failure.wrong }
        }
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
            try self.needsUnlocked()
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
        do {
            let list = try await service().apps(token: membership.token)
            if self.membership?.token == membership.token { offersApps = true }
            return list
        } catch PurelineJoinService.Failure.removed { removed(token: membership.token) } catch {}
        return nil
    }

    /// The list as it is afterwards, and whether the choice was kept. The list is always read again:
    /// saving closes this device's connections, so the answer to it can get lost.
    func choose(_ choice: String, app: String) async -> (PurelineJoinService.AppList?, kept: Bool) {
        guard !busy else { return (nil, false) }
        if let failure = coordinator.lockFailure {
            error = failure.localizedDescription
            return (nil, false)
        }
        busy = true
        defer { busy = false }
        #if DEBUG
        if let index = previewApps?.apps.firstIndex(where: { $0.id == app }) {
            previewApps?.apps[index].choice = choice
            return (previewApps, true)
        }
        #endif
        guard let membership else { return (nil, false) }
        do { try await service().choose(choice, app: app, token: membership.token) }
        catch PurelineJoinService.Failure.removed { removed(token: membership.token) }
        catch {}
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
        await work {
            try self.needsUnlocked()
            guard let membership = self.membership else { return }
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
        guard let current = membership, !busy, now().timeIntervalSince(lastLevelRead) > 30 else { return }
        lastLevelRead = now()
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

    /// The server no longer filters or carries anything for this device: the lock opens, and a connection left open
    /// would only cut off its internet.
    private func removed(token: String) {
        guard membership?.token == token else { return }
        let news = !removedElsewhere
        removedElsewhere = true
        if held != nil {
            do { try saveLock(nil) } catch { self.error = error.localizedDescription; return }
            if coordinator.anyActive { coordinator.requestDisconnect() }
        } else if news, coordinator.anyActive {
            coordinator.requestDisconnect()
        }
    }

    private func work(_ operation: () async throws -> Void) async {
        guard !busy else { return }
        busy = true
        error = nil
        do { try await operation() } catch is CancellationError {} catch { self.error = error.localizedDescription }
        busy = false
    }

    #if DEBUG
    func preview(level: String?, trusted: Bool, locked: Bool = false) {
        held = locked ? try? PurelineCodeLock.create(code: "2468") : nil
        coordinator.lockFailure = locked ? PurelineCodeLock.Failure.held : nil
        membership = level.map { PurelineMembership(token: "preview", certificate: "",
                                               device: .init(name: "Preview", person: "דנה", level: $0)) }
        #if os(iOS)
        membership?.trusted = trusted  // locking reads it again
        #endif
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
        guard lockFailure == nil else { return false }
        requestDisconnect()
        for _ in 0..<50 where busy || anyActive {
            try? await Task.sleep(for: .milliseconds(200))
        }
        // When the system cannot be read, nothing counts as active although the tunnel may still run.
        return !anyActive && phase == .disconnected
    }
}
