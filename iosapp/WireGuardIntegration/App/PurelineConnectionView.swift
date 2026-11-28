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
                    Label("UI preview · \(preview) · simulated data", systemImage: "testtube.2")
                        .foregroundStyle(.orange)
                        .accessibilityIdentifier("pureline.connection.preview")
                    Text("No VPN is running in this preview.").font(.footnote)
                }
            } else if !PurelineVPNCoordinator.supportsTunnel {
                Section {
                    Label("Physical device required for VPN", systemImage: "ipad.and.iphone")
                        .accessibilityIdentifier("pureline.connection.simulator")
                    Text("The simulator can verify this interface, but cannot run the packet tunnel.").font(.footnote)
                }
            }

            Section("Filtering mode") {
                Picker("Where images are checked", selection: Binding(
                    get: { coordinator.selectedMode },
                    set: { mode in
                        importError = nil
                        if coordinator.anyActive { onDisconnect?() }
                        coordinator.select(mode)
                    })) {
                    Text("On this device").tag(PurelineVPNMode.local)
                    Text("Remote server").tag(PurelineVPNMode.remote)
                }
                .pickerStyle(.segmented)
                .disabled(coordinator.busy || localPreflightBusy)
                .accessibilityIdentifier("pureline.connection.mode")
                Text(modeExplanation).font(.subheadline).foregroundStyle(.secondary)
            }

            connectionSection
            filteringSection

            if let message = coordinator.error ?? importError {
                Section("Connection issue") {
                    Label(message, systemImage: "exclamationmark.triangle")
                        .foregroundStyle(.red)
                        .accessibilityIdentifier("pureline.connection.error")
                }
            }

            Section("Setup and coverage") {
                NavigationLink {
                    profileDetails
                } label: {
                    Label("Profiles and certificates", systemImage: "person.badge.key")
                }
                .accessibilityIdentifier("pureline.connection.profiles")
                NavigationLink {
                    PurelineConnectionDiagnosticsView(coordinator: coordinator)
                } label: {
                    Label("Connection diagnostics", systemImage: "waveform.path.ecg")
                }
                .accessibilityIdentifier("pureline.connection.diagnostics")
                if coordinator.selectedMode == .local, let onLocalSettings {
                    Button("Local filter settings", systemImage: "slider.horizontal.3", action: onLocalSettings)
                        .accessibilityIdentifier("pureline.connection.local-settings")
                }
                coverageSummary
            }

            if let onAdvanced {
                Section {
                    Button("Advanced tools", systemImage: "wrench.and.screwdriver", action: onAdvanced)
                        .accessibilityIdentifier("pureline.connection.advanced")
                } footer: {
                    Text("Capture, saved sessions, API tools, and detailed setup remain available here.")
                }
            }

            #if DEBUG
            Section("Development verification") {
                NavigationLink("Open filtering test browser") { PurelineFilteringLabView() }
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
                    throw PurelineVPNFailure.message("The profile is too large.")
                }
                let data = try Data(contentsOf: url, options: .mappedIfSafe)
                guard data.count <= 65_536, let source = String(data: data, encoding: .utf8) else {
                    throw PurelineVPNFailure.message("Select a UTF-8 WireGuard .conf file.")
                }
                importError = nil
                Task { await coordinator.installRemote(source) }
            } catch { importError = error.localizedDescription }
        }
    }

    private var modeExplanation: String {
        if coordinator.selectedMode == .remote {
            return "Images are checked on your configured server through WireGuard. Your server's certificate must be installed and trusted."
        }
        if !PurelineVPNCoordinator.supportsLocalFiltering {
            return "On-device filtering is unavailable in this Remote edition. Use the full Pureline app for local models."
        }
        return "Images are checked by the on-device engine for apps that use the system HTTP proxy. This mode uses the local Pureline certificate."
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
                    Text("Waiting for iOS to release the current connection.").font(.footnote).foregroundStyle(.secondary)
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
                if localPreflightBusy { ProgressView("Checking local setup…") }
                if coordinator.selectedMode == .remote, coordinator.remoteProfile == nil {
                    Text("Import your WireGuard profile in Profiles and certificates to get started.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 12)
        }
    }

    private var primaryTitle: String {
        if coordinator.phase == .disconnecting { return "Disconnecting…" }
        if coordinator.phase == .connecting || coordinator.phase == .reconnecting { return "Cancel connection" }
        if coordinator.anyActive { return "Disconnect" }
        return coordinator.phase == .failed ? "Retry connection" : "Connect"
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
        Section("Filtering status") {
            Label(coordinator.filtering.title, systemImage: coordinator.filtering.symbol)
                .accessibilityIdentifier("pureline.connection.filter")
            Text(coordinator.filtering.detail).font(.footnote).foregroundStyle(.secondary)
            switch coordinator.filtering {
            case .remoteReady(let date):
                LabeledContent("Last server verification") { Text(date, style: .relative) }
                    .accessibilityIdentifier("pureline.connection.verified")
            case .localPolicyApplied(let date):
                LabeledContent("Last engine heartbeat") { Text(date, style: .relative) }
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
            LabeledContent("IPv4", value: coordinator.remoteProfile == nil ? "Profile needed" : "Default route configured")
            LabeledContent("IPv6", value: coordinator.remoteHealth?.coverage.ipv6 == "filtered"
                ? "Server reports support" : "Server route not verified")
            Text("This server currently has no verified IPv6 path. The app requests system traffic containment; IPv6-only connectivity may be unavailable. Device coverage must be checked on your network.")
                .font(.footnote).foregroundStyle(.secondary)
        } else {
            Text("Local mode covers HTTP/HTTPS traffic that follows the system proxy. It does not route every IPv4 or IPv6 packet.")
                .font(.footnote).foregroundStyle(.secondary)
        }
    }

    private var profileDetails: some View {
        Form {
            Section("Remote profile") {
                LabeledContent("Installed", value: coordinator.remoteProfile == nil ? "No" : "Yes")
                if let profile = coordinator.remoteProfile, !profile.endpoint.isEmpty {
                    LabeledContent("Server", value: profile.endpoint)
                    LabeledContent("Profile requests IPv6", value: profile.routesIPv6 ? "Yes" : "No")
                }
                Button("Import WireGuard profile", systemImage: "square.and.arrow.down") { importing = true }
                    .disabled(coordinator.busy || coordinator.anyActive || coordinator.previewName != nil)
                    .accessibilityIdentifier("pureline.wg.import")
                Text("Your private key stays in the existing shared Keychain. Disconnect before replacing a profile.")
                    .font(.footnote).foregroundStyle(.secondary)
            }
            Section("Remote certificate") {
                Text("Install the CA supplied by your filtering server, then enable full trust in Settings → General → About → Certificate Trust Settings.")
                Text("Server readiness does not confirm certificate trust in Safari or other apps. The server CA and the local HTTrail CA are separate.")
                    .font(.footnote).foregroundStyle(.secondary)
            }
            if let onLocalSetup {
                Section("Local certificate and profile") {
                    Button("Set up local filtering", systemImage: "doc.badge.gearshape", action: onLocalSetup)
                    Text("Approve the local VPN and CA profile in Settings, and enable full certificate trust before connecting.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
            Section("Coverage limits") {
                Text("Certificate-pinned apps, app caches, unsupported traffic, and apps that ignore proxy settings need separate checks. A connected tunnel or available server does not prove that every image was inspected.")
                    .font(.footnote)
            }
            if let importError { Section { Text(importError).foregroundStyle(.red) } }
        }
        .navigationTitle("Profiles and certificates")
    }
}

struct PurelineTrafficRows: View {
    @ObservedObject var coordinator: PurelineVPNCoordinator
    var body: some View {
        Group {
            LabeledContent("Received", value: ByteCountFormatter.string(fromByteCount: Int64(clamping: coordinator.statistics.receivedBytes), countStyle: .binary))
            LabeledContent("Sent", value: ByteCountFormatter.string(fromByteCount: Int64(clamping: coordinator.statistics.sentBytes), countStyle: .binary))
            if coordinator.statistics.latestHandshake > 0 {
                LabeledContent("Last handshake") { Text(Date(timeIntervalSince1970: coordinator.statistics.latestHandshake), style: .relative) }
            } else { LabeledContent("Handshake", value: "Not observed") }
            LabeledContent("Traffic sample", value: coordinator.isStatisticsFresh ? "Current" : "Waiting or stale")
                .accessibilityIdentifier("pureline.connection.traffic-freshness")
            if let date = coordinator.statisticsAt {
                LabeledContent("Counters received") { Text(date, style: .relative) }
            }
            if let message = coordinator.statisticsMessage { Text(message).font(.footnote).foregroundStyle(.secondary) }
        }
    }
}

struct PurelineConnectionDiagnosticsView: View {
    @ObservedObject var coordinator: PurelineVPNCoordinator
    var body: some View {
        Form {
            Section("System connection") {
                LabeledContent("Selected mode", value: coordinator.selectedMode.title)
                ForEach(PurelineVPNMode.allCases) { mode in
                    LabeledContent(mode.title, value: statusText(coordinator.system.status(mode)))
                }
                if let date = coordinator.refreshedAt { LabeledContent("Preferences refreshed") { Text(date, style: .relative) } }
                Button("Refresh connection status", systemImage: "arrow.clockwise") {
                    Task { await coordinator.refresh(); coordinator.refreshTelemetry() }
                }
            }
            Section("Filtering") {
                Text(coordinator.filtering.title)
                Text(coordinator.filtering.detail).font(.footnote)
                Button("Verify filtering server", systemImage: "checkmark.shield") { coordinator.refreshTelemetry() }
                    .disabled(coordinator.system.status(.remote) != .connected)
            }
            if coordinator.system.status(.remote) == .connected {
                Section("WireGuard traffic") { PurelineTrafficRows(coordinator: coordinator) }
            }
            Section("If browsing is slow or fails") {
                Text("Check the latest handshake and traffic sample, verify server readiness, and confirm full trust for the server CA. Try a normal page and an image page. A fresh server response confirms worker availability, not browser compatibility.")
                    .font(.footnote)
            }
        }
        .navigationTitle("Connection diagnostics")
    }

    private func statusText(_ status: NEVPNStatus) -> String {
        switch status {
        case .invalid: return "No valid profile"
        case .disconnected: return "Disconnected"
        case .connecting: return "Connecting"
        case .connected: return "Connected"
        case .reasserting: return "Reconnecting"
        case .disconnecting: return "Disconnecting"
        @unknown default: return "Unknown system state"
        }
    }
}
