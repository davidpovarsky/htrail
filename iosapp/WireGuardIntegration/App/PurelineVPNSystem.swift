import Foundation
import NetworkExtension

enum PurelineVPNMode: String, CaseIterable, Identifiable {
    case local, remote
    var id: String { rawValue }
    var title: String { self == .local ? PurelineL10n.text("On this device") : PurelineL10n.text("Remote server") }
}

extension NEVPNStatus {
    var purelineActive: Bool {
        switch self {
        case .connecting, .connected, .reasserting, .disconnecting: return true
        case .invalid, .disconnected: return false
        @unknown default: return true // An unknown system state is not safe to replace.
        }
    }
}

struct PurelineVPNProfileState: Equatable {
    let id: String
    let mode: PurelineVPNMode
    let status: NEVPNStatus
    let selected: Bool
    var endpoint = ""
    var routesIPv6 = false
    // Opaque keychain persistent reference, compared only in app memory.
    // Never load its key material, log it, or serialize it as diagnostics.
    // Legacy and local profiles may have no reference; no identity is invented.
    var configurationReference: Data? = nil
    // The system connection date distinguishes reconnects of the same saved
    // profile when intermediate statuses were not observed. Kept in app memory
    // only; a missing system value does not invent a session identifier.
    var connectedAt: Date? = nil
    var onDemand = false

    static func representsSameConnection(_ previous: Self?, _ current: Self?) -> Bool {
        guard let previous, let current else { return previous == nil && current == nil }
        let sameIdentity: Bool
        if previous.configurationReference != nil, current.configurationReference != nil {
            // Manager array order can change on a preference reload. The same
            // opaque reference is stronger evidence than the ordinal-based id.
            sameIdentity = previous.configurationReference == current.configurationReference
        } else {
            sameIdentity = previous.id == current.id
        }
        return sameIdentity && previous.mode == current.mode
            && previous.status == current.status && previous.selected == current.selected
            && previous.endpoint == current.endpoint && previous.routesIPv6 == current.routesIPv6
            && sameSession(previous.connectedAt, current.connectedAt)
    }

    /// Right after a preference load iOS can report no connection date yet, or
    /// the same date with a slightly different fraction. Only two known, clearly
    /// different dates prove a new session; reading a missing date as a reconnect
    /// kept erasing valid status although the VPN was working.
    private static func sameSession(_ previous: Date?, _ current: Date?) -> Bool {
        guard let previous, let current else { return true }
        return abs(previous.timeIntervalSince(current)) < 1
    }

    /// Keep known identity across a read that lacks it, so a real reconnect
    /// (old date, missing date, new date) is still detected afterwards.
    func retainingIdentity(from previous: Self?) -> Self {
        guard let previous, Self.representsSameConnection(previous, self) else { return self }
        var value = self
        if value.configurationReference == nil { value.configurationReference = previous.configurationReference }
        if value.connectedAt == nil { value.connectedAt = previous.connectedAt }
        return value
    }
}

struct PurelineVPNSystemState: Equatable {
    var profiles: [PurelineVPNProfileState] = []
    func selected(_ mode: PurelineVPNMode) -> PurelineVPNProfileState? {
        profiles.first { $0.mode == mode && $0.selected }
    }
    func status(_ mode: PurelineVPNMode) -> NEVPNStatus { selected(mode)?.status ?? .invalid }
    var active: [PurelineVPNProfileState] { profiles.filter { $0.status.purelineActive } }
}

enum PurelineVPNFailure: LocalizedError {
    case message(String)
    var errorDescription: String? { if case .message(let text) = self { return text }; return nil }
}

/// The coordinator is the only caller that mutates this backend. Tests inject a
/// deterministic backend and exercise the same reconciliation loop as the app.
@MainActor
protocol PurelineVPNManaging: AnyObject {
    var onChange: (() -> Void)? { get set }
    func load() async throws -> PurelineVPNSystemState
    func disableOnDemand() async throws
    func stop(profileIDs: [String])
    func start(_ mode: PurelineVPNMode, whileCurrent: () -> Bool) async throws
    func installRemote(_ source: String) async throws
    func removeRemote() async throws
    func installLocal(port: Int) async throws
    func checkRemoval(token: String, confirmed: @escaping () -> Void)
    func requestStatistics(_ reply: @escaping (Data?) -> Void) throws
}

extension PurelineVPNManaging {
    func checkRemoval(token: String, confirmed: @escaping () -> Void) {}
    func removeRemote() async throws {}
}

@MainActor
final class PurelineVPNSystem: PurelineVPNManaging {
    var onChange: (() -> Void)?
    private(set) var managers: [NETunnelProviderManager] = []
    private var indexed: [String: NETunnelProviderManager] = [:]
    private var selected: [PurelineVPNMode: NETunnelProviderManager] = [:]
    private let preferenceLoader: @MainActor () async throws -> [NETunnelProviderManager]
    private var observer: NSObjectProtocol?
    private var loadedStatuses: [ObjectIdentifier: NEVPNStatus] = [:]
    private var unknownConnectionCheck: Task<Void, Never>?

    init(preferenceLoader: @escaping @MainActor () async throws -> [NETunnelProviderManager] = {
        try await NETunnelProviderManager.loadAllFromPreferences()
    }) {
        self.preferenceLoader = preferenceLoader
        observer = NotificationCenter.default.addObserver(forName: .NEVPNStatusDidChange,
                                                          object: nil, queue: .main) { [weak self] notification in
            // Preferences reloads can replace NEVPNConnection objects. Observe
            // the event, then reconcile saved managers, rather than matching a
            // stale connection identity from before a save/relaunch.
            let connection = notification.object as? NEVPNConnection
            Task { @MainActor in self?.statusChanged(connection) }
        }
    }

    /// Loading preferences creates connection objects that announce their own
    /// initial status. Reloading for each announcement repeats forever and never
    /// leaves time for a status or traffic reply, so only news is forwarded.
    private func statusChanged(_ connection: NEVPNConnection?) {
        guard let connection else { onChange?(); return }
        if let known = loadedStatuses[ObjectIdentifier(connection)] {
            if known != connection.status { onChange?() }
            return
        }
        // The object may belong to a load that is still finishing, or to an
        // older one that is the only object reporting a real change.
        guard unknownConnectionCheck == nil else { return }
        unknownConnectionCheck = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 300_000_000)
            guard let self else { return }
            self.unknownConnectionCheck = nil
            if self.loadedStatuses[ObjectIdentifier(connection)] != connection.status { self.onChange?() }
        }
    }

    deinit { if let observer { NotificationCenter.default.removeObserver(observer) } }

    static func mode(of manager: NETunnelProviderManager) -> PurelineVPNMode? {
        guard let proto = manager.protocolConfiguration as? NETunnelProviderProtocol,
              proto.providerBundleIdentifier == PurelineWGContract.providerID else { return nil }
        return proto.providerConfiguration?[PurelineWGContract.modeKey] as? String
            == PurelineWGContract.remoteMode ? .remote : .local
    }

    func load() async throws -> PurelineVPNSystemState {
        do {
            managers = try await preferenceLoader().filter { Self.mode(of: $0) != nil }
            indexed = [:]; selected = [:]
            for mode in PurelineVPNMode.allCases {
                let candidates = managers.filter { Self.mode(of: $0) == mode }
                selected[mode] = candidates.first { $0.connection.status.purelineActive } ?? candidates.first
            }
            let profiles = managers.enumerated().map { index, manager -> PurelineVPNProfileState in
                let mode = Self.mode(of: manager)!
                let id = "\(mode.rawValue)-\(index)"
                indexed[id] = manager
                let proto = manager.protocolConfiguration as? NETunnelProviderProtocol
                return PurelineVPNProfileState(id: id, mode: mode, status: manager.connection.status,
                    selected: manager === selected[mode], endpoint: proto?.serverAddress ?? "",
                    routesIPv6: proto?.providerConfiguration?["routesIPv6"] as? Bool ?? false,
                    configurationReference: mode == .remote ? proto?.passwordReference : nil,
                    connectedAt: manager.connection.connectedDate,
                    onDemand: manager.isEnabled && manager.isOnDemandEnabled
                        && manager.onDemandRules?.first is NEOnDemandRuleConnect)
            }
            loadedStatuses = Dictionary(zip(managers, profiles).map { (ObjectIdentifier($0.connection), $1.status) },
                                        uniquingKeysWith: { _, last in last })
            return PurelineVPNSystemState(profiles: profiles)
        } catch {
            // Never let a failed preference read fall through to stale managers.
            managers = []; indexed = [:]; selected = [:]; loadedStatuses = [:]
            throw error
        }
    }

    func disableOnDemand() async throws {
        for manager in managers where manager.isOnDemandEnabled || !(manager.onDemandRules?.isEmpty ?? true) {
            manager.isOnDemandEnabled = false
            manager.onDemandRules = []
            // Failure is actionable: starting the competing tunnel anyway would
            // allow the old profile to reconnect over it.
            try await manager.saveToPreferences()
            try await manager.loadFromPreferences()
        }
    }

    func stop(profileIDs: [String]) {
        for id in profileIDs {
            guard let manager = indexed[id], manager.connection.status.purelineActive else { continue }
            if manager.connection.status != .disconnecting { manager.connection.stopVPNTunnel() }
        }
    }

    func start(_ mode: PurelineVPNMode, whileCurrent: () -> Bool) async throws {
        // Reload immediately before starting; another process/Settings may have
        // changed profiles since the coordinator's preceding status event.
        let state = try await load()
        guard whileCurrent() else { throw CancellationError() }
        guard let manager = selected[mode], let profile = state.selected(mode) else {
            throw PurelineVPNFailure.message(mode == .remote
                ? PurelineL10n.text("Import your WireGuard profile before connecting.")
                : PurelineL10n.text("Install and approve the local VPN and certificate profile first."))
        }
        guard state.active.allSatisfy({ $0.id == profile.id }),
              profile.status != .disconnecting else {
            throw PurelineVPNFailure.message(PurelineL10n.text("The previous VPN is still changing state. Refresh its status before connecting."))
        }
        try await manager.loadFromPreferences()
        guard whileCurrent() else { throw CancellationError() }
        if let proto = manager.protocolConfiguration as? NETunnelProviderProtocol {
            proto.disconnectOnSleep = false
            if mode == .remote {
                proto.includeAllNetworks = PurelineWGContainment.includesAllNetworks
                proto.excludeLocalNetworks = false
            }
            manager.protocolConfiguration = proto
        }
        manager.isEnabled = true
        manager.isOnDemandEnabled = true
        let rule = NEOnDemandRuleConnect(); rule.interfaceTypeMatch = .any
        manager.onDemandRules = [rule]
        try await manager.saveToPreferences()
        guard whileCurrent() else { throw CancellationError() }
        try await manager.loadFromPreferences()
        guard whileCurrent() else { throw CancellationError() }
        if mode == .remote { try Self.verifyRemoteContainment(manager.protocolConfiguration) }
        // Enabling on-demand may itself begin the connection. The extension also
        // validates the persisted flags, so an unsafe profile cannot start early.
        if [.invalid, .disconnected].contains(manager.connection.status) {
            try manager.connection.startVPNTunnel()
        }
    }

    func removeRemote() async throws {
        _ = try await load()
        guard let manager = selected[.remote] else { return }
        let reference = (manager.protocolConfiguration as? NETunnelProviderProtocol)?.passwordReference
        try await manager.removeFromPreferences()
        if let reference { PurelineWGKeychain.delete(reference) }
    }

    func installRemote(_ source: String) async throws {
        let profile = try PurelineWGProfile.parse(source)
        let state = try await load()
        guard state.active.isEmpty else {
            throw PurelineVPNFailure.message(PurelineL10n.text("Disconnect before replacing the remote profile."))
        }
        let manager = selected[.remote] ?? NETunnelProviderManager()
        let oldReference = (manager.protocolConfiguration as? NETunnelProviderProtocol)?.passwordReference
        let reference = try PurelineWGKeychain.save(profile.source)
        let proto = NETunnelProviderProtocol()
        proto.providerBundleIdentifier = PurelineWGContract.providerID
        proto.serverAddress = profile.endpoint
        proto.passwordReference = reference
        proto.disconnectOnSleep = false
        proto.includeAllNetworks = PurelineWGContainment.includesAllNetworks
        proto.excludeLocalNetworks = false
        proto.providerConfiguration = [PurelineWGContract.modeKey: PurelineWGContract.remoteMode,
                                       "routesIPv6": profile.routesIPv6]
        manager.protocolConfiguration = proto
        manager.localizedDescription = PurelineL10n.text("Pureline Remote · WireGuard")
        manager.isEnabled = true
        manager.isOnDemandEnabled = false
        manager.onDemandRules = []
        var persisted = false
        do {
            try await manager.saveToPreferences(); persisted = true
            try await manager.loadFromPreferences()
            try Self.verifyRemoteContainment(manager.protocolConfiguration)
            _ = try await load()
            if let oldReference { PurelineWGKeychain.delete(oldReference) }
        } catch {
            if !persisted { PurelineWGKeychain.delete(reference) }
            managers = []; indexed = [:]; selected = [:]
            throw error
        }
    }

    /// Check values returned by the system, not the object submitted to save.
    /// Remote callers only; the advanced/local proxy mode has a different scope.
    static func verifyRemoteContainment(_ configuration: NEVPNProtocol?) throws {
        guard let proto = configuration as? NETunnelProviderProtocol,
              proto.providerBundleIdentifier == PurelineWGContract.providerID,
              proto.providerConfiguration?[PurelineWGContract.modeKey] as? String == PurelineWGContract.remoteMode else {
            throw PurelineWGContainment.Failure.migrationRequired
        }
        try PurelineWGContainment.validate(includeAllNetworks: proto.includeAllNetworks,
                                           excludeLocalNetworks: proto.excludeLocalNetworks)
    }

    func installLocal(port: Int) async throws {
        let state = try await load()
        guard state.active.isEmpty else { throw PurelineVPNFailure.message(PurelineL10n.text("Disconnect before updating local setup.")) }
        let manager = selected[.local] ?? NETunnelProviderManager()
        let proto = NETunnelProviderProtocol()
        proto.providerBundleIdentifier = PurelineWGContract.providerID
        proto.serverAddress = "Pureline (on-device)"
        proto.providerConfiguration = ["port": port]
        // This existing mode is a system HTTP proxy, not an IP packet router.
        proto.includeAllNetworks = false
        proto.disconnectOnSleep = false
        manager.protocolConfiguration = proto
        manager.localizedDescription = PurelineL10n.text("Pureline Local · Capture")
        manager.isEnabled = true
        manager.isOnDemandEnabled = false
        manager.onDemandRules = []
        try await manager.saveToPreferences()
        try await manager.loadFromPreferences()
    }

    func checkRemoval(token: String, confirmed: @escaping () -> Void) {
        guard let message = try? JSONEncoder().encode(PurelineRemovalCheck(token: token)) else { return }
        try? send(message) { data in
            if data == PurelineRemovalCheck.confirmed { confirmed() }
        }
    }

    func requestStatistics(_ reply: @escaping (Data?) -> Void) throws {
        try send(PurelineWGContract.statisticsMessage, reply: reply)
    }

    private func send(_ message: Data, reply: @escaping (Data?) -> Void) throws {
        guard let session = selected[.remote]?.connection as? NETunnelProviderSession,
              session.status == .connected else { reply(nil); return }
        // A preference reload replaces the manager; keep this session alive until
        // it answers, otherwise the reply is lost and traffic stays at zero.
        try session.sendProviderMessage(message) { data in
            withExtendedLifetime(session) { reply(data) }
        }
    }
}
