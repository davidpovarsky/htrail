import SwiftUI

struct PurelineDeviceView<Settings: View>: View {
    @ObservedObject private var coordinator: PurelineVPNCoordinator
    private let onLocalConnect: (() -> Void)?
    private let onDisconnect: (() -> Void)?
    private let localPreflightBusy: Bool
    private let tools: AnyView?
    private let settings: () -> Settings
    @State private var confirmingOff = false

    init(coordinator: PurelineVPNCoordinator, onLocalConnect: (() -> Void)?,
         onDisconnect: (() -> Void)?, localPreflightBusy: Bool, tools: AnyView? = nil,
         @ViewBuilder settings: @escaping () -> Settings) {
        self.coordinator = coordinator
        self.onLocalConnect = onLocalConnect
        self.onDisconnect = onDisconnect
        self.localPreflightBusy = localPreflightBusy
        self.tools = tools
        self.settings = settings
    }

    var body: some View {
        let summary = coordinator.deviceSummary
        Form {
            Section {
                VStack(alignment: .leading, spacing: 12) {
                    PurelineStatusMark(summary: summary, size: 64)
                    Text(summary.title)
                        .font(.largeTitle.weight(.semibold))
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("pureline.device.status")
                    Text(summary.detail)
                        .font(.body).foregroundStyle(.secondary)
                        .accessibilityIdentifier("pureline.device.detail")
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .listRowBackground(Color.clear)
                .listRowInsets(EdgeInsets(top: 8, leading: 4, bottom: 8, trailing: 4))
            }

            Section { action(summary) } footer: {
                if coordinator.previewName != nil {
                    Text(PurelineL10n.text("No VPN is running in this preview."))
                        .accessibilityIdentifier("pureline.device.preview")
                } else if !PurelineVPNCoordinator.supportsTunnel {
                    Text(PurelineL10n.text("A physical iPhone or iPad is required to run the VPN."))
                }
            }

            if coordinator.phase == .connected {
                Section {
                    LabeledContent(PurelineL10n.text("Connection"), value: PurelineL10n.text("Connected"))
                    LabeledContent(PurelineL10n.text("Filter"), value: filterAnswer)
                    if let date = checkedAt {
                        LabeledContent(PurelineL10n.text("Last checked")) {
                            Text(date, format: .dateTime.hour().minute().second())
                        }
                    }
                } footer: {
                    if coordinator.selectedMode == .remote {
                        Text(PurelineL10n.text("Some apps, such as WhatsApp and Mail, work without picture filtering."))
                    }
                }
            }

            Section {
                tools
                NavigationLink(PurelineL10n.text("Something not working?")) {
                    PurelineConnectionDiagnosticsView(coordinator: coordinator)
                }
                .accessibilityIdentifier("pureline.device.diagnostics")
                NavigationLink(PurelineL10n.text("Connection settings"), destination: settings)
                    .accessibilityIdentifier("pureline.device.settings")
            }
        }
        .navigationTitle(PurelineL10n.text("This device"))
        .navigationBarTitleDisplayMode(.inline)
    }

    @ViewBuilder
    private func action(_ summary: PurelineDeviceSummary) -> some View {
        if summary.state == .needsSetup {
            NavigationLink(PurelineL10n.text("Set up this device"), destination: settings)
                .accessibilityIdentifier("pureline.device.setup")
        } else if coordinator.anyActive || coordinator.busy {
            Button(PurelineL10n.text(summary.state == .connecting ? "Cancel connection" : "Turn filtering off")) {
                // Stopping an attempt exposes nothing new, so only turning off
                // a live connection asks first.
                if summary.state == .connecting { disconnect() } else { confirmingOff = true }
            }
            .disabled(coordinator.phase == .disconnecting)
            .accessibilityIdentifier("pureline.device.toggle")
            .confirmationDialog(PurelineL10n.text("Turn filtering off?"), isPresented: $confirmingOff,
                                titleVisibility: .visible) {
                Button(PurelineL10n.text("Turn filtering off"), role: .destructive, action: disconnect)
                    .accessibilityIdentifier("pureline.device.confirm-off")
            } message: {
                Text(PurelineL10n.text("Pictures will appear without being checked."))
            }
        } else {
            Button(PurelineL10n.text(summary.state == .failed ? "Try again" : "Turn filtering on"), action: connect)
                .bold()
                .disabled(!canConnect)
                .accessibilityIdentifier("pureline.device.toggle")
        }
        if localPreflightBusy { ProgressView(PurelineL10n.text("Checking local setup…")) }
    }

    private var canConnect: Bool {
        if coordinator.previewName != nil { return true }
        guard PurelineVPNCoordinator.supportsTunnel, !localPreflightBusy else { return false }
        return coordinator.selectedMode == .remote ? coordinator.remoteProfile != nil
            : PurelineVPNCoordinator.supportsLocalFiltering && onLocalConnect != nil
    }

    private func connect() {
        if coordinator.previewName != nil || coordinator.selectedMode == .remote {
            coordinator.requestConnection(coordinator.selectedMode)
        } else {
            onLocalConnect?()
        }
    }

    private func disconnect() {
        coordinator.requestDisconnect()
        onDisconnect?()
    }

    private var filterAnswer: String {
        switch coordinator.filtering {
        case .remoteReady, .localPolicyApplied: PurelineL10n.text("Answering")
        case .off, .checking: PurelineL10n.text("Checking")
        case .unavailable, .localPending: PurelineL10n.text("Not confirmed")
        }
    }

    private var checkedAt: Date? {
        switch coordinator.filtering {
        case .remoteReady(let date), .localPolicyApplied(let date): date
        default: nil
        }
    }
}
