import Foundation
import NetworkExtension
import Combine
import HTTrailCore

/// Existing advanced Capture tools retain this small adapter. Both product
/// modes share the same lifecycle owner, so local on-demand cannot reconnect
/// over a requested remote session.
@MainActor
final class VPNController: ObservableObject {
    static let providerBundleID = PurelineWGContract.providerID
    let coordinator: PurelineVPNCoordinator
    private var observation: AnyCancellable?

    init(coordinator: PurelineVPNCoordinator? = nil) {
        let owner = coordinator ?? .shared
        self.coordinator = owner
        observation = owner.objectWillChange.sink { [weak self] _ in self?.objectWillChange.send() }
        Task { await owner.refresh() }
    }

    var status: NEVPNStatus { coordinator.system.status(.local) }
    var hasConfiguration: Bool { coordinator.system.selected(.local) != nil }
    var lastError: String? { coordinator.selectedMode == .local ? coordinator.error : nil }
    var isActive: Bool { status.purelineActive }
    var phase: VPNPhase {
        switch status {
        case .connected: return .connected
        case .connecting: return .connecting
        case .reasserting: return .reconnecting
        default: return .off
        }
    }
    var statusText: String {
        switch status {
        case .invalid: return "Not configured"
        case .disconnected: return "Disconnected"
        case .connecting: return "Connecting…"
        case .connected: return "Capturing (VPN on)"
        case .reasserting: return "Reconnecting…"
        case .disconnecting: return "Disconnecting…"
        @unknown default: return "Unknown"
        }
    }

    func reload() async { await coordinator.refresh() }

    @discardableResult
    func startCapture(port: Int) async -> Bool { await coordinator.connect(.local) }

    @discardableResult
    func enable(port: Int) async -> Bool {
        guard await coordinator.installLocal(port: port) else { return false }
        return await coordinator.connect(.local)
    }

    func disable() { coordinator.requestDisconnect() }
}
