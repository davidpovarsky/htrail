import SwiftUI

struct PurelineDeviceView<Settings: View>: View {
    @ObservedObject private var coordinator: PurelineVPNCoordinator
    private let onLocalConnect: (() -> Void)?
    private let onDisconnect: (() -> Void)?
    private let localPreflightBusy: Bool
    private let tools: AnyView?
    private let settings: () -> Settings
    @State private var confirmingOff = false
    @State private var confirmingLeave = false
    @State private var askingCode = false
    private let device = PurelineDevice.shared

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
        let status = PurelineDeviceStatus(coordinator: coordinator, device: device)
        let summary = status.summary
        Form {
            Section {
                VStack(alignment: .leading, spacing: 12) {
                    PurelineStatusMark(summary: summary, size: 64)
                    Text(status.title)
                        .font(.largeTitle.weight(.semibold))
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("pureline.device.status")
                    if !status.detail.isEmpty {
                        Text(status.detail)
                            .font(.body).foregroundStyle(.secondary)
                            .accessibilityIdentifier("pureline.device.detail")
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .listRowBackground(Color.clear)
                .listRowInsets(EdgeInsets(top: 8, leading: 4, bottom: 8, trailing: 4))
            }

            if device.membership != nil { joined }

            Section { action(summary) } footer: {
                if device.locked {
                    Text(PurelineJoinL10n.text("lock.on"))
                } else if coordinator.previewName != nil {
                    Text(PurelineL10n.text("No VPN is running in this preview."))
                        .accessibilityIdentifier("pureline.device.preview")
                } else if !PurelineVPNCoordinator.supportsTunnel {
                    Text(PurelineL10n.text("A physical iPhone or iPad is required to run the VPN."))
                }
            }

            if coordinator.phase == .connected {
                Section {
                    if let date = checkedAt {
                        LabeledContent(PurelineL10n.text("Last checked")) {
                            Text(date, format: .dateTime.hour().minute().second())
                        }
                    }
                } footer: {
                    if coordinator.selectedMode == .remote, device.membership == nil {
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
                if !device.locked {
                    NavigationLink(PurelineL10n.text("Connection settings"), destination: settings)
                        .accessibilityIdentifier("pureline.device.settings")
                }
                if device.membership == nil, summary.state != .needsSetup, coordinator.selectedMode == .remote { joinLink("join.title") }
            }

            if device.membership != nil, !device.locked {
                Section {
                    if device.certificateTrusted, !device.removedElsewhere, coordinator.phase == .connected {
                        Button(PurelineJoinL10n.text("lock.action")) { askingCode = true }
                            .disabled(device.busy)
                            .accessibilityIdentifier("pureline.device.lock")
                    }
                    Button(PurelineJoinL10n.text("leave.action"), role: .destructive) { confirmingLeave = true }
                        .disabled(device.busy)
                        .accessibilityIdentifier("pureline.device.leave")
                        .confirmationDialog(PurelineJoinL10n.text("leave.question"), isPresented: $confirmingLeave, titleVisibility: .visible) {
                            Button(PurelineJoinL10n.text("leave.action"), role: .destructive) { Task { await device.leave() } }
                        } message: { Text(PurelineJoinL10n.text("leave.message")) }
                } footer: {
                    if let error = device.error { Text(error).foregroundStyle(.orange) }
                }
            }
        }
        .sheet(isPresented: $askingCode) { PurelineLockView(device: device, opening: device.locked) }
        .navigationTitle(PurelineL10n.text("This device"))
        .navigationBarTitleDisplayMode(.inline)
    }

    private func joinLink(_ key: String) -> some View {
        NavigationLink(PurelineJoinL10n.text(key)) { PurelineJoinView(coordinator: coordinator, device: device) }
            .accessibilityIdentifier("pureline.device.join")
    }

    /// What only a device that joined with a code knows: its person, the missing approval and the apps to choose.
    @ViewBuilder
    private var joined: some View {
        if device.device?.access == .high, !device.certificateTrusted, !device.removedElsewhere {
            Section {
                NavigationLink {
                    PurelineApprovalView(device: device)
                } label: {
                    Label(PurelineJoinL10n.text("approval.title"), systemImage: "exclamationmark.triangle").foregroundStyle(.orange)
                }
                .accessibilityIdentifier("pureline.device.approval")
            } footer: { Text(PurelineJoinL10n.text("approval.detail")) }
        }
        if let person = device.device {
            Section {
                HStack(spacing: 14) {
                    PurelineMemberMark(name: person.person)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(person.person).font(.headline)
                        Text(PurelineJoinL10n.text("person.level")).font(.subheadline).foregroundStyle(.secondary)
                    }
                    Spacer(minLength: 8)
                    if let access = person.access { PurelineLevelBadge(access) }
                }
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier("pureline.device.person")
                if person.access == .high, !device.removedElsewhere, !device.locked {
                    NavigationLink(PurelineJoinL10n.text("apps.title")) { PurelineUnfilteredAppsView(device: device) }
                        .accessibilityIdentifier("pureline.device.apps")
                }
            } footer: {
                if person.access == .high, !device.locked { Text(PurelineJoinL10n.text("apps.note")) }
            }
        }
    }

    @ViewBuilder
    private func action(_ summary: PurelineDeviceSummary) -> some View {
        if device.locked {
            Button(PurelineJoinL10n.text("unlock.action")) { askingCode = true }
                .accessibilityIdentifier("pureline.device.unlock")
        } else if device.removedElsewhere {
            EmptyView()
        } else if summary.state == .needsSetup {
            joinLink("join.withCode")
            NavigationLink(PurelineL10n.text("Set up this device"), destination: settings)
                .accessibilityIdentifier("pureline.device.setup")
        } else if coordinator.anyActive || coordinator.busy {
            // Without filtering there is nothing to turn off, only a connection to end.
            Button(PurelineL10n.text(summary.state == .connecting ? "Cancel connection" : summary.state == .off ? "Disconnect" : "Turn filtering off")) {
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

    private var checkedAt: Date? {
        switch coordinator.filtering {
        case .remoteReady(let date), .localPolicyApplied(let date): date
        default: nil
        }
    }
}
