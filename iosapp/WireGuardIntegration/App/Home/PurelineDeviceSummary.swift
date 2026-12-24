import Foundation

/// The one plain-language statement the home screen makes about this device.
/// "On" is reserved for fresh evidence that images are checked: a connected VPN
/// alone must never be presented as working filtering.
struct PurelineDeviceSummary: Equatable {
    enum State: Equatable {
        case on, checking, unconfirmed, connecting, disconnecting, failed, off, needsSetup
    }

    let state: State
    let detail: String

    init(state: State, detail: String) {
        self.state = state
        self.detail = detail
    }

    init(phase: PurelineConnectionPhase, filtering: PurelineFilteringState,
         mode: PurelineVPNMode, hasProfile: Bool, error: String? = nil) {
        switch phase {
        case .connected:
            switch filtering {
            case .remoteReady, .localPolicyApplied:
                state = .on
                detail = PurelineL10n.text("Images on websites are checked before they appear.")
            case .off, .checking:
                state = .checking
                detail = PurelineL10n.text("The connection is up. Waiting for the filter to answer.")
            case .unavailable:
                state = .unconfirmed
                detail = PurelineL10n.text("The connection is up, but the filtering server did not answer.")
            case .localPending(let reason):
                state = .unconfirmed
                detail = reason
            }
        case .connecting, .reconnecting:
            state = .connecting
            detail = PurelineL10n.text("This usually takes a few seconds.")
        case .disconnecting:
            state = .disconnecting
            detail = PurelineL10n.text("This usually takes a few seconds.")
        case .failed:
            state = .failed
            detail = error ?? PurelineL10n.text("Images are not being checked now.")
        case .disconnected:
            // Only remote mode depends on an imported profile here. Local mode
            // runs its own certificate and profile checks when it is turned on.
            if mode == .remote, !hasProfile {
                state = .needsSetup
                detail = PurelineL10n.text("Add the connection file you received to start filtering.")
            } else {
                state = .off
                detail = error ?? PurelineL10n.text("Images are not being checked now.")
            }
        }
    }

    var title: String {
        switch state {
        case .on: PurelineL10n.text("Filtering is on")
        case .checking: PurelineL10n.text("Checking the filter…")
        case .unconfirmed: PurelineL10n.text("Filtering is not confirmed")
        case .connecting: PurelineL10n.text("Connecting…")
        case .disconnecting: PurelineL10n.text("Disconnecting…")
        case .failed: PurelineL10n.text("Could not connect")
        case .off: PurelineL10n.text("Filtering is off")
        case .needsSetup: PurelineL10n.text("This device is not set up")
        }
    }

    var symbol: String {
        switch state {
        case .on: "checkmark"
        case .checking, .connecting, .disconnecting: "ellipsis"
        case .unconfirmed, .failed: "exclamationmark"
        case .off: "power"
        case .needsSetup: "plus"
        }
    }
}

extension PurelineVPNCoordinator {
    var deviceSummary: PurelineDeviceSummary {
        PurelineDeviceSummary(phase: phase, filtering: filtering, mode: selectedMode,
                              hasProfile: remoteProfile != nil, error: error)
    }
}
