import Foundation
import NetworkExtension
import Combine

/// Compatibility surface for the existing WireGuard tools. It observes the
/// app-wide coordinator; it never independently starts, stops, or saves a VPN.
@MainActor
final class PurelineWGController: ObservableObject {
    let coordinator: PurelineVPNCoordinator
    private var observation: AnyCancellable?

    init(coordinator: PurelineVPNCoordinator? = nil) {
        let owner = coordinator ?? .shared
        self.coordinator = owner
        observation = owner.objectWillChange.sink { [weak self] _ in self?.objectWillChange.send() }
    }

    static var supportsTunnel: Bool { PurelineVPNCoordinator.supportsTunnel }
    var status: NEVPNStatus { coordinator.system.status(.remote) }
    var endpoint: String { coordinator.remoteProfile?.endpoint ?? "" }
    var routesIPv6: Bool { coordinator.remoteProfile?.routesIPv6 ?? false }
    var hasProfile: Bool { coordinator.remoteProfile != nil }
    var busy: Bool { coordinator.busy }
    var statistics: PurelineWGStatistics { coordinator.statistics }
    var error: String? { coordinator.error }
    var isActive: Bool { status.purelineActive }
    var statusLabel: String {
        Self.supportsTunnel ? coordinator.phase.title : "Physical device required for VPN"
    }

    func reload() async { await coordinator.refresh() }
    func install(_ source: String) async { await coordinator.installRemote(source) }
    func connect() async { _ = await coordinator.connect(.remote) }
    func disconnect() async { coordinator.requestDisconnect() }
    func refreshStatistics() { coordinator.refreshTelemetry() }
}
