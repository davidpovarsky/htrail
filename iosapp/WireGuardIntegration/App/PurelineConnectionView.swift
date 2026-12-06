import SwiftUI
import NetworkExtension
import UniformTypeIdentifiers

/// Shared product surface used by the full app and the focused validation host.
/// Local setup remains in the full app's existing AppModel/certificate pipeline.
@MainActor
struct PurelineConnectionView: View {
    @ObservedObject var coordinator: PurelineVPNCoordinator
    var onLocalConnect: (() -> Void)?
    var onLocalSetup: (() -> Void)?
    var onLocalSettings: (() -> Void)?
    var onDisconnect: (() -> Void)?
    var onAdvanced: (() -> Void)?
    var localPreflightBusy = false
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.colorScheme) private var colorScheme
    @State private var importing = false
    @State private var importError: String?

    init(coordinator: PurelineVPNCoordinator? = nil,
         onLocalConnect: (() -> Void)? = nil, onLocalSetup: (() -> Void)? = nil,
         onLocalSettings: (() -> Void)? = nil, onDisconnect: (() -> Void)? = nil,
         onAdvanced: (() -> Void)? = nil, localPreflightBusy: Bool = false) {
        self.coordinator = coordinator ?? .shared
        self.onLocalConnect = onLocalConnect; self.onLocalSetup = onLocalSetup
        self.onLocalSettings = onLocalSettings; self.onDisconnect = onDisconnect
        self.onAdvanced = onAdvanced; self.localPreflightBusy = localPreflightBusy
    }

    var body: some View {
        Form {
            if let preview = coordinator.previewName {
                Section {
                    Label(String(format: PurelineL10n.text("UI preview · %@ · simulated data"), preview), systemImage: "testtube.2")
                        .foregroundStyle(.orange)
                        .accessibilityIdentifier("pureline.connection.preview")
                    Text(PurelineL10n.text("No VPN is running in this preview.")).font(.footnote)
                }
            } else if !PurelineVPNCoordinator.supportsTunnel {
                Section {
                    Label(PurelineL10n.text("Physical device required for VPN"), systemImage: "ipad.and.iphone")
                        .accessibilityIdentifier("pureline.connection.simulator")
                    Text(PurelineL10n.text("The simulator can verify this interface, but cannot run the packet tunnel.")).font(.footnote)
                }
            }

            Section(PurelineL10n.text("Filtering mode")) {
                Picker(PurelineL10n.text("Where images are checked"), selection: Binding(
                    get: { coordinator.selectedMode },
                    set: { mode in
                        importError = nil
                        if coordinator.anyActive { onDisconnect?() }
                        coordinator.select(mode)
                    })) {
                    Text(PurelineL10n.text("On this device")).tag(PurelineVPNMode.local)
                    Text(PurelineL10n.text("Remote server")).tag(PurelineVPNMode.remote)
                }
                .pickerStyle(.segmented)
                .disabled(coordinator.busy || localPreflightBusy)
                .accessibilityIdentifier("pureline.connection.mode")
                Text(modeExplanation).font(.subheadline).foregroundStyle(.secondary)
            }

            connectionSection
            filteringSection

            #if PURELINE_NATIVE_URL_FILTER
            Section(PurelineL10n.text("Apple URL filtering")) {
                NavigationLink {
                    PurelineURLFilterView()
                } label: {
                    Label(PurelineL10n.text("URL filtering"), systemImage: "shield.checkered")
                }
                .accessibilityIdentifier("pureline.connection.url-filter")
            }
            #endif

            if let message = coordinator.error ?? importError {
                Section(PurelineL10n.text("Connection issue")) {
                    Label(message, systemImage: "exclamationmark.triangle")
                        .foregroundStyle(.red)
                        .accessibilityIdentifier("pureline.connection.error")
                }
            }

            Section(PurelineL10n.text("Setup and coverage")) {
                NavigationLink {
                    profileDetails
                } label: {
                    Label(PurelineL10n.text("Profiles and certificates"), systemImage: "person.badge.key")
                }
                .accessibilityIdentifier("pureline.connection.profiles")
                NavigationLink {
                    PurelineConnectionDiagnosticsView(coordinator: coordinator)
                } label: {
                    Label(PurelineL10n.text("Connection diagnostics"), systemImage: "waveform.path.ecg")
                }
                .accessibilityIdentifier("pureline.connection.diagnostics")
                if coordinator.selectedMode == .local, let onLocalSettings {
                    Button(PurelineL10n.text("Local filter settings"), systemImage: "slider.horizontal.3", action: onLocalSettings)
                        .accessibilityIdentifier("pureline.connection.local-settings")
                }
                coverageSummary
            }

            if let onAdvanced {
                Section {
                    Button(PurelineL10n.text("Advanced tools"), systemImage: "wrench.and.screwdriver", action: onAdvanced)
                        .accessibilityIdentifier("pureline.connection.advanced")
                } footer: {
                    Text(PurelineL10n.text("Capture, saved sessions, API tools, and detailed setup remain available here."))
                }
            }

            #if DEBUG
            Section(PurelineL10n.text("Development verification")) {
                NavigationLink(PurelineL10n.text("Open filtering test browser")) { PurelineFilteringLabView() }
                    .accessibilityIdentifier("pureline.wg.lab")
            }
            #endif
        }
        .navigationTitle("Pureline")
        .toolbarColorScheme(colorScheme, for: .navigationBar)
        .task {
            while !Task.isCancelled {
                await coordinator.refresh()
                coordinator.refreshTelemetry()
                do { try await Task.sleep(nanoseconds: 3_000_000_000) } catch { return }
            }
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { Task { await coordinator.refresh(); coordinator.refreshTelemetry() } }
            else { coordinator.pauseMonitoring() }
        }
        .onChange(of: coordinator.phase) { _, phase in if phase == .connected { importError = nil } }
        .fileImporter(isPresented: $importing, allowedContentTypes: [.data, .plainText], allowsMultipleSelection: false) { result in
            do {
                guard let url = try result.get().first else { return }
                let scoped = url.startAccessingSecurityScopedResource()
                defer { if scoped { url.stopAccessingSecurityScopedResource() } }
                guard (try url.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0) <= 65_536 else {
                    throw PurelineVPNFailure.message(PurelineL10n.text("The profile is too large."))
                }
                let data = try Data(contentsOf: url, options: .mappedIfSafe)
                guard data.count <= 65_536, let source = String(data: data, encoding: .utf8) else {
                    throw PurelineVPNFailure.message(PurelineL10n.text("Select a UTF-8 WireGuard .conf file."))
                }
                importError = nil
                Task { await coordinator.installRemote(source) }
            } catch { importError = error.localizedDescription }
        }
    }

    private var modeExplanation: String {
        if coordinator.selectedMode == .remote {
            return PurelineL10n.text("Images are checked on your configured server through WireGuard. Your server's certificate must be installed and trusted.")
        }
        if !PurelineVPNCoordinator.supportsLocalFiltering {
            return PurelineL10n.text("On-device filtering is unavailable in this Remote edition. Use the full Pureline app for local models.")
        }
        return PurelineL10n.text("Images are checked by the on-device engine for apps that use the system HTTP proxy. This mode uses the local Pureline certificate.")
    }

    private var connectionSection: some View {
        Section {
            VStack(spacing: 16) {
                Image(systemName: coordinator.phase == .connected ? "network.badge.shield.half.filled" : "network")
                    .font(.system(size: 42, weight: .medium))
                    .foregroundStyle(coordinator.phase == .connected ? Color.accentColor : Color.secondary)
                    .accessibilityHidden(true)
                Text(coordinator.phase.title)
                    .font(.title2.weight(.semibold))
                    .accessibilityIdentifier("pureline.connection.phase")
                if coordinator.phase == .disconnecting {
                    Text(PurelineL10n.text("Waiting for iOS to release the current connection.")).font(.footnote).foregroundStyle(.secondary)
                }
                Button(action: primaryAction) {
                    Label(primaryTitle, systemImage: coordinator.anyActive || coordinator.busy ? "power" : "shield.lefthalf.filled")
                        .font(.headline)
                        .frame(maxWidth: .infinity, minHeight: 30)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled(primaryDisabled)
                .accessibilityIdentifier("pureline.connection.toggle")
                if localPreflightBusy { ProgressView(PurelineL10n.text("Checking local setup…")) }
                if coordinator.selectedMode == .remote, coordinator.remoteProfile == nil {
                    Text(PurelineL10n.text("Import your WireGuard profile in Profiles and certificates to get started."))
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 12)
        }
    }

    private var primaryTitle: String {
        if coordinator.phase == .disconnecting { return PurelineL10n.text("Disconnecting…") }
        if coordinator.phase == .connecting || coordinator.phase == .reconnecting { return PurelineL10n.text("Cancel connection") }
        if coordinator.anyActive { return PurelineL10n.text("Disconnect") }
        return coordinator.phase == .failed ? PurelineL10n.text("Retry connection") : PurelineL10n.text("Connect")
    }

    private var primaryDisabled: Bool {
        if coordinator.previewName != nil { return coordinator.phase == .disconnecting }
        if !PurelineVPNCoordinator.supportsTunnel || localPreflightBusy { return true }
        if coordinator.phase == .disconnecting { return true }
        if coordinator.anyActive || coordinator.busy { return false }
        return coordinator.selectedMode == .remote ? coordinator.remoteProfile == nil
            : (!PurelineVPNCoordinator.supportsLocalFiltering || onLocalConnect == nil)
    }

    private func primaryAction() {
        importError = nil
        if coordinator.anyActive || coordinator.busy {
            coordinator.requestDisconnect(); onDisconnect?()
        } else if coordinator.previewName != nil || coordinator.selectedMode == .remote {
            coordinator.requestConnection(coordinator.selectedMode)
        } else { onLocalConnect?() }
    }

    private var filteringSection: some View {
        Section(PurelineL10n.text("Filtering status")) {
            Label(coordinator.filtering.title, systemImage: coordinator.filtering.symbol)
                .accessibilityIdentifier("pureline.connection.filter")
            Text(coordinator.filtering.detail).font(.footnote).foregroundStyle(.secondary)
            switch coordinator.filtering {
            case .remoteReady(let date):
                LabeledContent(PurelineL10n.text("Last server verification")) { Text(date, style: .relative) }
                    .accessibilityIdentifier("pureline.connection.verified")
            case .localPolicyApplied(let date):
                LabeledContent(PurelineL10n.text("Last engine heartbeat")) { Text(date, style: .relative) }
            default: EmptyView()
            }
            if coordinator.selectedMode == .remote, coordinator.system.status(.remote) == .connected {
                PurelineTrafficRows(coordinator: coordinator)
            }
        }
    }

    @ViewBuilder
    private var coverageSummary: some View {
        if coordinator.selectedMode == .remote {
            LabeledContent("IPv4", value: coordinator.remoteProfile == nil ? PurelineL10n.text("Profile needed") : PurelineL10n.text("Default route configured"))
            LabeledContent("IPv6", value: coordinator.remoteHealth?.coverage.ipv6 == "filtered"
                ? PurelineL10n.text("Server reports support") : PurelineL10n.text("Server route not verified"))
            Text(PurelineL10n.text("This server currently has no verified IPv6 path. The app requests system traffic containment; IPv6-only connectivity may be unavailable. Device coverage must be checked on your network."))
                .font(.footnote).foregroundStyle(.secondary)
        } else {
            Text(PurelineL10n.text("Local mode covers HTTP/HTTPS traffic that follows the system proxy. It does not route every IPv4 or IPv6 packet."))
                .font(.footnote).foregroundStyle(.secondary)
        }
    }

    private var profileDetails: some View {
        Form {
            Section(PurelineL10n.text("Remote profile")) {
                LabeledContent(PurelineL10n.text("Installed"), value: coordinator.remoteProfile == nil ? PurelineL10n.text("No") : PurelineL10n.text("Yes"))
                if let profile = coordinator.remoteProfile, !profile.endpoint.isEmpty {
                    LabeledContent(PurelineL10n.text("Server"), value: profile.endpoint)
                    LabeledContent(PurelineL10n.text("Profile requests IPv6"), value: profile.routesIPv6 ? PurelineL10n.text("Yes") : PurelineL10n.text("No"))
                }
                Button(PurelineL10n.text("Import WireGuard profile"), systemImage: "square.and.arrow.down") { importing = true }
                    .disabled(coordinator.busy || coordinator.anyActive || coordinator.previewName != nil)
                    .accessibilityIdentifier("pureline.wg.import")
                Text(PurelineL10n.text("Your private key stays in the existing shared Keychain. Disconnect before replacing a profile."))
                    .font(.footnote).foregroundStyle(.secondary)
            }
            Section(PurelineL10n.text("Remote certificate")) {
                Text(PurelineL10n.text("Install the CA supplied by your filtering server, then enable full trust in Settings → General → About → Certificate Trust Settings."))
                Text(PurelineL10n.text("Server readiness does not confirm certificate trust in Safari or other apps. The server CA and the local HTTrail CA are separate."))
                    .font(.footnote).foregroundStyle(.secondary)
            }
            if let onLocalSetup {
                Section(PurelineL10n.text("Local certificate and profile")) {
                    Button(PurelineL10n.text("Set up local filtering"), systemImage: "doc.badge.gearshape", action: onLocalSetup)
                        .accessibilityIdentifier("pureline.connection.local-setup")
                    Text(PurelineL10n.text("Approve the local VPN and CA profile in Settings, and enable full certificate trust before connecting."))
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
            Section(PurelineL10n.text("Coverage limits")) {
                Text(PurelineL10n.text("Certificate-pinned apps, app caches, unsupported traffic, and apps that ignore proxy settings need separate checks. A connected tunnel or available server does not prove that every image was inspected."))
                    .font(.footnote)
            }
            if let importError { Section { Text(importError).foregroundStyle(.red) } }
        }
        .navigationTitle(PurelineL10n.text("Profiles and certificates"))
        .toolbarColorScheme(colorScheme, for: .navigationBar)
    }
}

struct PurelineTrafficRows: View {
    @ObservedObject var coordinator: PurelineVPNCoordinator
    var body: some View {
        Group {
            LabeledContent(PurelineL10n.text("Received"), value: ByteCountFormatter.string(fromByteCount: Int64(clamping: coordinator.statistics.receivedBytes), countStyle: .binary))
            LabeledContent(PurelineL10n.text("Sent"), value: ByteCountFormatter.string(fromByteCount: Int64(clamping: coordinator.statistics.sentBytes), countStyle: .binary))
            if coordinator.statistics.latestHandshake > 0 {
                LabeledContent(PurelineL10n.text("Last handshake")) { Text(Date(timeIntervalSince1970: coordinator.statistics.latestHandshake), style: .relative) }
            } else { LabeledContent(PurelineL10n.text("Handshake"), value: PurelineL10n.text("Not observed")) }
            LabeledContent(PurelineL10n.text("Traffic sample"), value: coordinator.isStatisticsFresh ? PurelineL10n.text("Current") : PurelineL10n.text("Waiting or stale"))
                .accessibilityIdentifier("pureline.connection.traffic-freshness")
            if let date = coordinator.statisticsAt {
                LabeledContent(PurelineL10n.text("Counters received")) { Text(date, style: .relative) }
            }
            if let message = coordinator.statisticsMessage { Text(message).font(.footnote).foregroundStyle(.secondary) }
        }
    }
}

struct PurelineConnectionDiagnosticsView: View {
    @ObservedObject var coordinator: PurelineVPNCoordinator
    @Environment(\.colorScheme) private var colorScheme
    var body: some View {
        Form {
            Section(PurelineL10n.text("System connection")) {
                LabeledContent(PurelineL10n.text("Selected mode"), value: coordinator.selectedMode.title)
                ForEach(PurelineVPNMode.allCases) { mode in
                    LabeledContent(mode.title, value: statusText(coordinator.system.status(mode)))
                }
                if let date = coordinator.refreshedAt { LabeledContent(PurelineL10n.text("Preferences refreshed")) { Text(date, style: .relative) } }
                Button(PurelineL10n.text("Refresh connection status"), systemImage: "arrow.clockwise") {
                    Task { await coordinator.refresh(); coordinator.refreshTelemetry() }
                }
            }
            Section(PurelineL10n.text("Filtering")) {
                Text(coordinator.filtering.title)
                Text(coordinator.filtering.detail).font(.footnote)
                Button(PurelineL10n.text("Verify filtering server"), systemImage: "checkmark.shield") { coordinator.refreshTelemetry() }
                    .disabled(coordinator.system.status(.remote) != .connected)
            }
            if coordinator.system.status(.remote) == .connected {
                Section(PurelineL10n.text("WireGuard traffic")) { PurelineTrafficRows(coordinator: coordinator) }
            }
            Section(PurelineL10n.text("If browsing is slow or fails")) {
                Text(PurelineL10n.text("Check the latest handshake and traffic sample, verify server readiness, and confirm full trust for the server CA. Try a normal page and an image page. A fresh server response confirms worker availability, not browser compatibility."))
                    .font(.footnote)
            }
        }
        .navigationTitle(PurelineL10n.text("Connection diagnostics"))
        .toolbarColorScheme(colorScheme, for: .navigationBar)
    }

    private func statusText(_ status: NEVPNStatus) -> String {
        switch status {
        case .invalid: return PurelineL10n.text("No valid profile")
        case .disconnected: return PurelineL10n.text("Disconnected")
        case .connecting: return PurelineL10n.text("Connecting")
        case .connected: return PurelineL10n.text("Connected")
        case .reasserting: return PurelineL10n.text("Reconnecting")
        case .disconnecting: return PurelineL10n.text("Disconnecting")
        @unknown default: return PurelineL10n.text("Unknown system state")
        }
    }
}
