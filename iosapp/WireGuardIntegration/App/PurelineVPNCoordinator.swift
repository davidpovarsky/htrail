import Foundation
import NetworkExtension
import Combine

enum PurelineConnectionPhase: String, CaseIterable {
    case disconnected, connecting, connected, disconnecting, reconnecting, failed
    var title: String {
        switch self {
        case .disconnected: return PurelineL10n.text("Disconnected")
        case .connecting: return PurelineL10n.text("Connecting…")
        case .connected: return PurelineL10n.text("VPN connected")
        case .disconnecting: return PurelineL10n.text("Disconnecting…")
        case .reconnecting: return PurelineL10n.text("Reconnecting…")
        case .failed: return PurelineL10n.text("Connection needs attention")
        }
    }
}

/// One app-wide owner for both existing system profiles. User intent is
/// serialized; system status is always reloaded before a competing start.
@MainActor
final class PurelineVPNCoordinator: ObservableObject {
    #if os(iOS)
    // The capture tools can be opened before the home screen. Read the lock first.
    static var shared: PurelineVPNCoordinator { PurelineDevice.shared.coordinator }
    #else
    static let shared = PurelineVPNCoordinator()
    #endif
    static var supportsTunnel: Bool {
        #if targetEnvironment(simulator)
        false
        #else
        true
        #endif
    }

    @Published private(set) var selectedMode: PurelineVPNMode
    @Published private(set) var system = PurelineVPNSystemState()
    @Published private(set) var phase: PurelineConnectionPhase = .disconnected
    @Published private(set) var error: String?
    @Published private(set) var busy = false
    @Published private(set) var filtering: PurelineFilteringState = .off
    @Published private(set) var statistics = PurelineWGStatistics()
    @Published private(set) var statisticsAt: Date?
    @Published private(set) var statisticsMessage: String?
    @Published private(set) var remoteHealth: PurelineRemoteHealth?
    @Published private(set) var refreshedAt: Date?
    @Published private(set) var previewName: String?

    private struct Intent { let generation: UInt64; let target: PurelineVPNMode?; let deadline: Date }
    private let backend: PurelineVPNManaging
    private let tunnelSupported: Bool
    private let operationTimeout: TimeInterval
    private let statisticsTimeout: TimeInterval
    private let healthLoader: () async throws -> PurelineRemoteHealth
    private var generation: UInt64 = 0
    private var intent: Intent?
    private var preparedGeneration: UInt64?
    private var startedGeneration: UInt64?
    private var observedStarting = false
    private var reconcileTask: Task<Void, Never>?
    private var profileMutation = false
    private var needsRefresh = false
    private var eventRevision: UInt64 = 0
    private var eventWaiter: CheckedContinuation<Bool, Never>?
    private var eventWatchdog: Task<Void, Never>?
    private var refreshWaiters: [CheckedContinuation<Void, Never>] = []
    private var completions: [UInt64: [CheckedContinuation<Bool, Never>]] = [:]
    private var lastCompletion: (UInt64, Bool)?
    private var connectionEpoch: UInt64 = 0
    private var statisticsPending = false
    private var statisticsSequence: UInt64 = 0
    private var statisticsWatchdog: Task<Void, Never>?
    private var healthTask: Task<Void, Never>?
    private var minimumLocalHeartbeat: Date?
    private var triedLeavingLocalMode = false
    private var localEvidence: PurelineFilteringState = .localPending(PurelineL10n.text("Waiting for the local extension's status."))

    init(backend: PurelineVPNManaging? = nil,
         supportsTunnel: Bool? = nil,
         operationTimeout: TimeInterval = 45,
         statisticsTimeout: TimeInterval = 5,
         healthLoader: @escaping () async throws -> PurelineRemoteHealth = { try await PurelineRemoteHealth.fetch() },
         initialMode: PurelineVPNMode? = nil,
         useLaunchPreview: Bool = true,
         previewStateForTesting: String? = nil) {
        self.backend = backend ?? PurelineVPNSystem()
        self.tunnelSupported = supportsTunnel ?? Self.supportsTunnel
        self.operationTimeout = operationTimeout
        self.statisticsTimeout = max(0.01, min(statisticsTimeout, 30))
        self.healthLoader = healthLoader
        selectedMode = initialMode ?? PurelineVPNMode(rawValue: UserDefaults.standard.string(forKey: "purelineSelectedMode") ?? "remote") ?? .remote
        self.backend.onChange = { [weak self] in self?.systemChanged() }
        #if DEBUG
        if let value = previewStateForTesting ?? (useLaunchPreview
            ? UserDefaults.standard.string(forKey: "purelineConnectionPreview") : nil) {
            previewName = value
            selectedMode = PurelineVPNMode(rawValue: UserDefaults.standard.string(forKey: "purelinePreviewMode") ?? "remote") ?? .remote
            applyPreview(value)
        }
        #endif
    }

    var canRunTunnel: Bool { tunnelSupported && previewName == nil }
    var anyActive: Bool { !system.active.isEmpty }
    var remoteProfile: PurelineVPNProfileState? { system.selected(.remote) }
    var isStatisticsFresh: Bool { statisticsAt.map { Date().timeIntervalSince($0) <= 10 } ?? false }

    var lockFailure: (any LocalizedError)?

    func checkRemoval(token: String, confirmed: @escaping @MainActor () -> Void) {
        backend.checkRemoval(token: token) { Task { @MainActor in confirmed() } }
    }

    private var mayChange: Bool {
        guard let lockFailure else { return true }
        error = lockFailure.localizedDescription
        return false
    }

    func select(_ mode: PurelineVPNMode) {
        guard mode != selectedMode, mayChange else { return }
        let shouldSwitch = intent?.target != nil || anyActive
        selectedMode = mode
        UserDefaults.standard.set(mode.rawValue, forKey: "purelineSelectedMode")
        error = nil
        invalidateTelemetry()
        if previewName != nil { applyPreview("disconnected"); return }
        // Selecting a new mode first ends the old route. The central Connect
        // action then performs that mode's own setup/trust preflight.
        if shouldSwitch { requestDisconnect() }
    }

    /// Checking pictures on the device is not offered for now, so a device left
    /// in that mode by an earlier version would have no way out. If it is still
    /// filtering and there is no connection file, it is left alone: ending the
    /// only filtering unasked would show pictures unchecked.
    func leaveLocalMode() {
        guard previewName == nil, selectedMode == .local, refreshedAt != nil,
              intent == nil, !profileMutation else { return }
        if system.status(.local).purelineActive {
            // Once: a system that refuses to stop must not be asked in a loop.
            guard remoteProfile != nil, !triedLeavingLocalMode else { return }
            triedLeavingLocalMode = true
            requestConnection(.remote)
        } else {
            select(.remote)
        }
    }

    @discardableResult
    func requestConnection(_ mode: PurelineVPNMode) -> UInt64? {
        guard mode == .remote || mayChange else { return nil }
        selectedMode = mode
        UserDefaults.standard.set(mode.rawValue, forKey: "purelineSelectedMode")
        return request(target: mode)
    }

    func requestDisconnect() {
        guard mayChange else { return }
        _ = request(target: nil)
    }

    func connect(_ mode: PurelineVPNMode) async -> Bool {
        guard let token = requestConnection(mode) else { return false }
        if let lastCompletion, lastCompletion.0 == token { return lastCompletion.1 }
        return await withCheckedContinuation { completions[token, default: []].append($0) }
    }

    private func request(target: PurelineVPNMode?) -> UInt64 {
        if let old = intent { complete(old.generation, success: false) }
        generation &+= 1
        error = nil
        invalidateTelemetry()
        if previewName != nil {
            applyPreview(target == nil ? "disconnected" : "connected")
            complete(generation, success: target != nil)
            return generation
        }
        guard tunnelSupported else {
            error = PurelineL10n.text("A physical iPhone or iPad is required to run the VPN.")
            phase = .disconnected
            complete(generation, success: false)
            return generation
        }
        intent = Intent(generation: generation, target: target, deadline: Date().addingTimeInterval(operationTimeout))
        preparedGeneration = nil; startedGeneration = nil; observedStarting = false
        busy = true
        phase = target == nil || system.active.contains(where: { $0.mode != target }) ? .disconnecting : .connecting
        signalChange()
        scheduleReconciliation()
        return generation
    }

    /// Foreground/resume requests a fresh preference read without creating a
    /// new connection intent or restoring a deliberately disconnected VPN.
    func refresh() async {
        guard previewName == nil, tunnelSupported else { return }
        await withCheckedContinuation { continuation in
            refreshWaiters.append(continuation)
            needsRefresh = true
            signalChange()
            scheduleReconciliation()
        }
    }

    private func systemChanged() {
        guard previewName == nil else { return }
        needsRefresh = true
        signalChange()
        scheduleReconciliation()
    }

    private func signalChange() {
        eventRevision &+= 1
        eventWatchdog?.cancel(); eventWatchdog = nil
        let waiter = eventWaiter; eventWaiter = nil
        waiter?.resume(returning: true)
    }

    private func waitForChange(since revision: UInt64, until deadline: Date) async -> Bool {
        if revision != eventRevision { return true }
        let remaining = deadline.timeIntervalSinceNow
        guard remaining > 0 else { return false }
        return await withCheckedContinuation { continuation in
            eventWaiter = continuation
            eventWatchdog = Task { [weak self] in
                do { try await Task.sleep(nanoseconds: UInt64(remaining * 1_000_000_000)) }
                catch { return }
                guard let self else { return }
                let waiter = self.eventWaiter; self.eventWaiter = nil
                waiter?.resume(returning: false)
            }
        }
    }

    private func scheduleReconciliation() {
        guard reconcileTask == nil, !profileMutation else { return }
        reconcileTask = Task { [weak self] in
            guard let self else { return }
            await self.reconcile()
        }
    }

    private func reconcile() async {
        defer {
            reconcileTask = nil
            if needsRefresh || intent != nil { scheduleReconciliation() }
        }
        while !Task.isCancelled {
            let revision = eventRevision
            let token = intent?.generation
            needsRefresh = false
            var loaded = false
            do {
                let fresh = try await backend.load()
                loaded = true
                publish(fresh)
                finishRefresh()
                guard let current = intent else { return }
                guard token == current.generation else { continue }
                if current.deadline.timeIntervalSinceNow <= 0 {
                    throw PurelineVPNFailure.message(PurelineL10n.text("iOS has not completed the VPN transition. Its current state is shown below. Refresh or retry; the other mode has not been started over an active tunnel."))
                }
                if let target = current.target {
                    let chosen = fresh.selected(target)
                    let conflicts = fresh.active.filter { $0.id != chosen?.id }
                    if conflicts.isEmpty, chosen?.status == .connected {
                        // start also restores the reconnect rule when Settings left the tunnel running.
                        if (preparedGeneration == current.generation || (lockFailure != nil && chosen?.onDemand == false)),
                           startedGeneration != current.generation {
                            try await backend.start(target, whileCurrent: { self.intent?.generation == current.generation })
                            guard intent?.generation == current.generation else { continue }
                            startedGeneration = current.generation
                            continue
                        }
                        phase = .connected; error = nil
                        finish(current, success: true)
                        refreshTelemetry()
                        return
                    }
                    if preparedGeneration != current.generation {
                        if conflicts.isEmpty, let chosen,
                           [.connecting, .reasserting].contains(chosen.status) {
                            // Adopt a connection already starting/reasserting
                            // without disabling its own reconnect rule.
                        } else if lockFailure == nil {
                            try await backend.disableOnDemand()
                        }
                        guard intent?.generation == current.generation else { continue }
                        preparedGeneration = current.generation
                        continue // The save can change connection objects/statuses.
                    }
                    if !conflicts.isEmpty {
                        phase = .disconnecting
                        backend.stop(profileIDs: conflicts.map(\.id))
                    } else {
                        guard let chosen else {
                            throw PurelineVPNFailure.message(target == .remote
                                ? PurelineL10n.text("Import your WireGuard profile before connecting.")
                                : PurelineL10n.text("Install and approve the local VPN and certificate profile first."))
                        }
                        switch chosen.status {
                        case .invalid, .disconnected:
                            phase = .connecting
                            if startedGeneration != current.generation {
                                try await backend.start(target, whileCurrent: { self.intent?.generation == current.generation })
                                guard intent?.generation == current.generation else { continue }
                                startedGeneration = current.generation
                            } else if observedStarting {
                                throw PurelineVPNFailure.message(PurelineL10n.text("The system disconnected the VPN before the connection completed. Check the profile and network, then retry."))
                            }
                        case .connecting:
                            observedStarting = true; phase = .connecting
                        case .reasserting:
                            observedStarting = true; phase = .reconnecting
                        case .disconnecting:
                            phase = .disconnecting // Already stopping: await the event, do not race a start.
                        case .connected: break
                        @unknown default:
                            throw PurelineVPNFailure.message(PurelineL10n.text("iOS reported an unfamiliar VPN state. Refresh before connecting."))
                        }
                    }
                } else {
                    if preparedGeneration != current.generation {
                        try await backend.disableOnDemand()
                        guard intent?.generation == current.generation else { continue }
                        preparedGeneration = current.generation
                        continue
                    }
                    if fresh.active.isEmpty {
                        phase = .disconnected; error = nil
                        finish(current, success: true)
                        return
                    }
                    phase = .disconnecting
                    backend.stop(profileIDs: fresh.active.map(\.id))
                }
                _ = await waitForChange(since: revision, until: current.deadline)
            } catch {
                finishRefresh()
                // Errors belong to the operation that produced them. A later
                // tap or success must not inherit an obsolete stop/start error.
                guard token == intent?.generation else { continue }
                if !loaded { system = PurelineVPNSystemState(); invalidateTelemetry() }
                self.error = error.localizedDescription
                phase = .failed
                if let current = intent { finish(current, success: false) }
                return
            }
            if intent == nil && !needsRefresh { return }
        }
    }

    private func publish(_ fresh: PurelineVPNSystemState) {
        let oldRemote = system.selected(.remote)
        let oldLocal = system.selected(.local)
        let observedAt = Date()
        var fresh = fresh
        fresh.profiles = fresh.profiles.map { profile in
            guard profile.selected else { return profile }
            return profile.retainingIdentity(from: profile.mode == .remote ? oldRemote : oldLocal)
        }
        system = fresh
        refreshedAt = observedAt
        // Settings can select another profile or change its server while both
        // snapshots remain connected. Evidence and in-flight replies belong to
        // the observed profile, not merely to its NEVPNStatus.
        if !PurelineVPNProfileState.representsSameConnection(oldRemote, fresh.selected(.remote)) {
            invalidateTelemetry()
            // The tunnel is up and will be checked again; "not connected" next
            // to "VPN connected" would describe a state that does not exist.
            if fresh.status(.remote) == .connected, selectedMode == .remote { filtering = .checking }
        }
        if minimumLocalHeartbeat == nil
            || !PurelineVPNProfileState.representsSameConnection(oldLocal, fresh.selected(.local)) {
            // iOS can stop or reassert the tunnel without an app intent. A
            // still-recent heartbeat on disk can belong to the old session.
            localEvidence = .localPending(PurelineL10n.text("Waiting for the local extension's current status."))
            // The first preference load is also a new observation epoch. It
            // may follow an extension restart while the app was not running.
            minimumLocalHeartbeat = observedAt
        }
        if intent == nil {
            if fresh.active.count == 1 { selectedMode = fresh.active[0].mode }
            if fresh.active.count > 1 {
                phase = .failed
                error = PurelineL10n.text("Multiple Pureline profiles are active. Disconnect here before choosing one mode.")
            } else {
                switch fresh.status(selectedMode) {
                case .connected: phase = .connected; error = nil
                case .connecting: phase = .connecting
                case .reasserting: phase = .reconnecting
                case .disconnecting: phase = .disconnecting
                case .invalid, .disconnected: if error == nil { phase = .disconnected }
                @unknown default: phase = .failed
                }
            }
        }
        if selectedMode == .local {
            // Preference refresh may occur after the app was suspended while
            // the cached heartbeat aged. Revalidate before republishing it.
            if case .localPolicyApplied(let heartbeat) = localEvidence,
               !(0...6).contains(Date().timeIntervalSince(heartbeat)) {
                localEvidence = .localPending(PurelineL10n.text("The local engine heartbeat is delayed. Its current operation has not been verified."))
            }
            filtering = fresh.status(.local) == .connected ? localEvidence : .off
        } else if fresh.status(.remote) != .connected { filtering = .off }
    }

    private func finish(_ current: Intent, success: Bool) {
        guard intent?.generation == current.generation else { return }
        intent = nil; busy = false
        complete(current.generation, success: success)
    }

    private func complete(_ token: UInt64, success: Bool) {
        lastCompletion = (token, success)
        let waiting = completions.removeValue(forKey: token) ?? []
        waiting.forEach { $0.resume(returning: success) }
    }

    private func finishRefresh() {
        let waiting = refreshWaiters; refreshWaiters = []
        waiting.forEach { $0.resume() }
    }

    func installRemote(_ source: String) async {
        await installProfile { try await self.backend.installRemote(source) }
    }

    func removeRemote() async {
        await installProfile { try await self.backend.removeRemote() }
    }

    func installLocal(port: Int) async -> Bool {
        await installProfile { try await self.backend.installLocal(port: port) }
        return system.selected(.local) != nil && error == nil
    }

    private func installProfile(_ operation: () async throws -> Void) async {
        guard mayChange else { return }
        guard previewName == nil else {
            error = PurelineL10n.text("Profile installation is unavailable in a UI preview."); return
        }
        // Join an in-flight read before taking the preference mutation lease.
        // refresh() completes after that serialized read has been published.
        await refresh()
        guard mayChange else { return }
        guard !busy, !profileMutation, !anyActive else {
            error = PurelineL10n.text("Disconnect before changing a VPN profile."); return
        }
        guard tunnelSupported else { error = PurelineL10n.text("Install the profile on a physical iPhone or iPad."); return }
        generation &+= 1
        let token = generation
        profileMutation = true; busy = true; error = nil
        invalidateTelemetry()
        do {
            try await operation()
            let fresh = try await backend.load()
            if token == generation { publish(fresh) }
        } catch { if token == generation { self.error = error.localizedDescription } }
        profileMutation = false
        busy = intent != nil
        if needsRefresh || intent != nil { scheduleReconciliation() }
    }

    private func invalidateTelemetry() {
        connectionEpoch &+= 1
        statistics = PurelineWGStatistics(); statisticsAt = nil
        statisticsMessage = nil; statisticsPending = false
        statisticsSequence &+= 1
        statisticsWatchdog?.cancel(); statisticsWatchdog = nil
        healthTask?.cancel(); healthTask = nil
        remoteHealth = nil
        // Readiness belongs to the observed connection epoch, just like
        // remote health. A reconnect must obtain current local evidence.
        localEvidence = .localPending(PurelineL10n.text("Waiting for the local extension's current status."))
        filtering = .off
    }

    func pauseMonitoring() {
        guard previewName == nil else { return }
        invalidateTelemetry()
        // A complete reconnect may happen while observation is suspended.
        // The next preference read must establish a new heartbeat boundary,
        // even if its profile and status match the previous snapshot.
        minimumLocalHeartbeat = nil
    }

    func setLocalEvidence(enabled: Bool, isLocalTarget: Bool, revisionMatches: Bool,
                          acknowledgementAt: Date?, engineHeartbeat: Date?) {
        guard previewName == nil else { return }
        if !isLocalTarget {
            localEvidence = .localPending(PurelineL10n.text("Advanced capture is forwarding to a Mac proxy. The on-device image filter is not in that path."))
        } else if !enabled {
            localEvidence = .localPending(PurelineL10n.text("Local image filtering is turned off. Enable it in Local filter settings."))
        } else if !revisionMatches || acknowledgementAt == nil {
            localEvidence = .localPending(PurelineL10n.text("Waiting for the extension to acknowledge the current filtering policy."))
        } else if let heartbeat = engineHeartbeat,
                  minimumLocalHeartbeat.map({ heartbeat >= $0 }) ?? false,
                  (0...6).contains(Date().timeIntervalSince(heartbeat)) {
            localEvidence = .localPolicyApplied(heartbeat)
        } else {
            localEvidence = .localPending(PurelineL10n.text("The local engine heartbeat is delayed. Its current operation has not been verified."))
        }
        if selectedMode == .local, system.status(.local) == .connected { filtering = localEvidence }
    }

    func refreshTelemetry() {
        guard previewName == nil, selectedMode == .remote, system.status(.remote) == .connected,
              intent == nil else { return }
        let epoch = connectionEpoch
        if !statisticsPending {
            statisticsPending = true
            statisticsSequence &+= 1
            let request = statisticsSequence
            statisticsWatchdog = Task { [weak self] in
                guard let self else { return }
                do { try await Task.sleep(nanoseconds: UInt64(self.statisticsTimeout * 1_000_000_000)) } catch { return }
                guard self.connectionEpoch == epoch, self.statisticsSequence == request else { return }
                self.statisticsPending = false
                self.statisticsMessage = PurelineL10n.text("Tunnel counters are delayed; the displayed sample may be stale.")
            }
            do {
                try backend.requestStatistics { [weak self] data in
                    Task { @MainActor in
                        guard let self, self.connectionEpoch == epoch,
                              self.statisticsPending, self.statisticsSequence == request,
                              self.system.status(.remote) == .connected else { return }
                        self.statisticsWatchdog?.cancel()
                        self.statisticsPending = false
                        guard let data, data.count <= 2048,
                              let value = try? JSONDecoder().decode(PurelineWGStatistics.self, from: data),
                              value.latestHandshake.isFinite, value.latestHandshake >= 0,
                              value.latestHandshake <= Date().timeIntervalSince1970 + 5 else {
                            self.statisticsMessage = PurelineL10n.text("Tunnel counters are not available yet."); return
                        }
                        self.statistics = value; self.statisticsAt = Date(); self.statisticsMessage = nil
                    }
                }
            } catch {
                statisticsWatchdog?.cancel(); statisticsPending = false
                statisticsMessage = PurelineL10n.text("Tunnel counters are not available yet.")
            }
        }
        guard healthTask == nil else { return }
        if case .remoteReady(let verified) = filtering, Date().timeIntervalSince(verified) <= 8 { return }
        filtering = .checking
        healthTask = Task { [weak self] in
            guard let self else { return }
            do {
                let value = try await self.healthLoader()
                guard !Task.isCancelled, self.connectionEpoch == epoch,
                      self.system.status(.remote) == .connected else { return }
                self.remoteHealth = value
                self.filtering = .remoteReady(Date())
            } catch {
                guard !Task.isCancelled, self.connectionEpoch == epoch else { return }
                self.remoteHealth = nil
                self.filtering = .unavailable(PurelineL10n.text("The VPN is connected, but a fresh response from the filtering server was not received. Open diagnostics and retry verification."))
            }
            if self.connectionEpoch == epoch { self.healthTask = nil }
        }
    }

    #if DEBUG
    private func applyPreview(_ name: String) {
        previewName = name
        let status: NEVPNStatus
        switch name {
        case "connecting": phase = .connecting; status = .connecting
        case "connected", "filter-unavailable", "stale-statistics", "local-applied": phase = .connected; status = .connected
        case "disconnecting": phase = .disconnecting; status = .disconnecting
        case "reconnecting": phase = .reconnecting; status = .reasserting
        case "failed": phase = .failed; status = .disconnected
        default: phase = .disconnected; status = .disconnected
        }
        system = PurelineVPNSystemState(profiles: PurelineVPNMode.allCases.map {
            PurelineVPNProfileState(id: $0.rawValue, mode: $0,
                status: $0 == selectedMode ? status : .disconnected, selected: true,
                endpoint: $0 == .remote ? "192.0.2.1:51820" : PurelineL10n.text("On-device proxy"))
        })
        error = name == "failed" ? PurelineL10n.text("The previous VPN transition failed. Retry reads the current system state.") : nil
        busy = [.connecting, .disconnecting, .reconnecting].contains(phase)
        filtering = status == .connected ? (selectedMode == .local
            ? .localPolicyApplied(Date()) : .remoteReady(Date())) : .off
        if name == "filter-unavailable" { filtering = .unavailable(PurelineL10n.text("The simulated server did not reply. Tunnel connection alone does not confirm filtering.")) }
        statistics = status == .connected ? PurelineWGStatistics(receivedBytes: 3_145_728, sentBytes: 524_288, latestHandshake: Date().timeIntervalSince1970 - 24) : PurelineWGStatistics()
        statisticsAt = status == .connected ? Date().addingTimeInterval(name == "stale-statistics" ? -60 : 0) : nil
        statisticsMessage = name == "stale-statistics" ? PurelineL10n.text("Tunnel counters are delayed; the displayed sample may be stale.") : nil
        refreshedAt = Date()
    }
    #else
    private func applyPreview(_ name: String) {}
    #endif
}
