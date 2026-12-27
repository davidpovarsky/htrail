import Foundation

/// The one sentence a joined device shows. It starts from the summary of the connection and
/// corrects it where the person's level or a missing approval changes what is true.
struct PurelineDeviceStatus: Equatable {
    let summary: PurelineDeviceSummary
    let title: String
    let detail: String

    init(summary: PurelineDeviceSummary, access: PurelineAppAccess?, trusted: Bool, removed: Bool = false) {
        func with(_ state: PurelineDeviceSummary.State, _ key: String) -> (PurelineDeviceSummary, String, String) {
            let detail = PurelineJoinL10n.text(key + ".detail")
            return (.init(state: state, detail: detail), PurelineJoinL10n.text(key + ".title"), detail)
        }
        let connected = [.on, .checking, .unconfirmed].contains(summary.state)
        let value: (PurelineDeviceSummary, String, String)
        if removed {
            value = with(.failed, "status.removed")
        } else if connected, access == .unfiltered {
            // The server answers here too, but it checks no pictures for this person.
            value = with(.off, "status.unfiltered")
        } else if connected, access == .blocked {
            value = with(.off, "status.blocked")
        } else if summary.state == .on, !trusted {
            // Without the approval, secure pages fail instead of being filtered.
            value = with(.unconfirmed, "status.approval")
        } else {
            value = (summary, summary.title, summary.detail)
        }
        (self.summary, title, detail) = value
    }
}

extension PurelineDeviceStatus {
    @MainActor init(coordinator: PurelineVPNCoordinator, device: PurelineDevice) {
        self.init(summary: coordinator.deviceSummary, access: device.device?.access,
                  // A connection file has no certificate here; its approval is handled by hand.
                  trusted: device.certificateTrusted || device.membership == nil, removed: device.removedElsewhere)
    }
}
