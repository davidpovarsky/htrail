import SwiftUI

/// "Something not working?": what the filter's state is, what to try, and what
/// is never filtered. Figures for support are one level deeper.
struct PurelineHelpView: View {
    @ObservedObject var coordinator: PurelineVPNCoordinator

    var body: some View {
        let summary = coordinator.deviceSummary
        Form {
            Section {
                HStack(spacing: 14) {
                    PurelineStatusMark(summary: summary, size: 44)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(summary.title).font(.headline)
                            .accessibilityIdentifier("pureline.help.status")
                        if !summary.detail.isEmpty {
                            Text(summary.detail).font(.subheadline).foregroundStyle(.secondary)
                        }
                    }
                }
                .padding(.vertical, 6)
                Button(PurelineL10n.text("Refresh connection status")) {
                    Task { await coordinator.refresh(); coordinator.refreshTelemetry() }
                }
                .accessibilityIdentifier("pureline.help.check")
            }
            Section(PurelineL10n.text("Worth trying")) {
                Text(PurelineL10n.text("Turn filtering off and on again."))
                if coordinator.selectedMode == .remote {
                    Text(PurelineL10n.text("Make sure the certificate is approved: Settings → General → About → Certificate Trust Settings."))
                }
                Text(PurelineL10n.text("Switch to another network, for example from Wi-Fi to cellular."))
            }
            Section(PurelineL10n.text("Coverage limits")) {
                Text(PurelineL10n.text("Certificate-pinned apps, app caches, unsupported traffic, and apps that ignore proxy settings need separate checks. A connected tunnel or available server does not prove that every image was inspected."))
                    .accessibilityIdentifier("pureline.help.limits")
            }
            Section {
                NavigationLink(PurelineL10n.text("Technical details")) { PurelineTechnicalDetailsView(coordinator: coordinator) }
                    .accessibilityIdentifier("pureline.help.technical")
            }
        }
        .navigationTitle(PurelineL10n.text("Something not working?"))
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// Read out to support. Nothing here is needed for everyday use.
struct PurelineTechnicalDetailsView: View {
    @ObservedObject var coordinator: PurelineVPNCoordinator

    var body: some View {
        Form {
            Section {
                row("Selected mode", coordinator.selectedMode.title)
                row("System connection", coordinator.phase.title)
                    .accessibilityIdentifier("pureline.technical.connection")
                if coordinator.selectedMode == .remote, let endpoint = coordinator.remoteProfile?.endpoint, !endpoint.isEmpty {
                    row("Server", endpoint)
                }
            }
            Section(PurelineL10n.text("Filtering")) {
                Text(coordinator.filtering.title)
                    .accessibilityIdentifier("pureline.technical.filter")
                if !coordinator.filtering.detail.isEmpty {
                    Text(coordinator.filtering.detail).foregroundStyle(.secondary)
                }
            }
            if coordinator.selectedMode == .remote, coordinator.system.status(.remote) == .connected { traffic }
        }
        .navigationTitle(PurelineL10n.text("Technical details"))
        .navigationBarTitleDisplayMode(.inline)
    }

    private var traffic: some View {
        Section {
            let sample = coordinator.statistics
            row("Received", bytes(sample.receivedBytes))
            row("Sent", bytes(sample.sentBytes))
            if sample.latestHandshake > 0 {
                LabeledContent(PurelineL10n.text("Last handshake")) {
                    Text(Date(timeIntervalSince1970: sample.latestHandshake), style: .relative)
                }
            } else {
                row("Last handshake", PurelineL10n.text("Not observed"))
            }
        } header: {
            Text(PurelineL10n.text("WireGuard traffic"))
        } footer: {
            // Old figures must never look current.
            if let message = coordinator.statisticsMessage {
                Text(message).accessibilityIdentifier("pureline.technical.stale")
            } else if !coordinator.isStatisticsFresh {
                Text(PurelineL10n.text("Tunnel counters are delayed; the displayed sample may be stale."))
                    .accessibilityIdentifier("pureline.technical.stale")
            }
        }
    }

    private func row(_ title: String, _ value: String) -> some View {
        LabeledContent(PurelineL10n.text(title), value: value)
    }

    private func bytes(_ count: UInt64) -> String {
        ByteCountFormatter.string(fromByteCount: Int64(clamping: count), countStyle: .binary)
    }
}
