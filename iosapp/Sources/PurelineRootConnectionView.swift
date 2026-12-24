import StoreKit
import SwiftUI
import UIKit
import HTTrailCore

/// Hosts the product home. The inherited Capture/API workspace is a sheet, while
/// certificate checks and local target preparation stay in AppModel.
struct RootTabView: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var vpn: VPNController
    @Environment(\.openURL) private var openURL
    @ObservedObject private var coordinator = PurelineVPNCoordinator.shared
    @State private var presented: Destination?
    @State private var checkingLocal = false
    @State private var localSetupMessage: String?
    @State private var isTestFlight = false

    private enum Destination: Identifiable {
        case advanced
        case localSetup(CaptureStartReadiness)

        var id: String {
            switch self {
            case .advanced: return "advanced"
            case .localSetup: return "localSetup"
            }
        }
    }

    var body: some View {
        PurelineHomeView(
            coordinator: coordinator,
            household: .launchSample(),
            onLocalConnect: { Task { await connectLocal() } },
            onDisconnect: stopCapturePresentation,
            localPreflightBusy: checkingLocal,
            offersDemo: isTestFlight,
            tools: AnyView(ScreenCheckToolbarLink())
        ) {
            // Profiles, certificates and on-device mode stay reachable, but as
            // settings of this device instead of being the product's first screen.
            PurelineConnectionView(
                coordinator: coordinator,
                onLocalConnect: { Task { await connectLocal() } },
                onLocalSetup: { Task { await checkLocalSetup() } },
                onLocalSettings: { openAdvanced(tab: 5) },
                onDisconnect: stopCapturePresentation,
                onAdvanced: advancedAction,
                localPreflightBusy: checkingLocal,
                title: PurelineL10n.text("Connection settings")
            )
        }
        .sheet(item: $presented) { destination in
            switch destination {
            case .advanced:
                PurelineAdvancedToolsSheet()
            case .localSetup(let readiness):
                PurelineLocalSetupSheet(
                    readiness: readiness, isChecking: checkingLocal,
                    isPreview: coordinator.previewName != nil,
                    onInstallProfile: {
                        if let url = model.captureProfileInstallURL() { openURL(url) }
                    },
                    onRecheck: { Task { await connectLocal() } },
                    onOpenSettings: {
                        if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                    }
                )
            }
        }
        .alert(PurelineL10n.text("Local filtering setup"), isPresented: Binding(
            get: { localSetupMessage != nil }, set: { if !$0 { localSetupMessage = nil } })) {
                Button(PurelineL10n.text("Open filter settings")) { localSetupMessage = nil; openAdvanced(tab: 5) }
                Button(PurelineL10n.text("Close"), role: .cancel) { localSetupMessage = nil }
        } message: { Text(localSetupMessage ?? "") }
        .task {
            while !Task.isCancelled {
                refreshLocalEvidence()
                do { try await Task.sleep(nanoseconds: 1_500_000_000) } catch { return }
            }
        }
        .task {
            // TestFlight runs in the App Store sandbox; customers' copies never do.
            if case .verified(let app)? = try? await AppTransaction.shared {
                isTestFlight = app.environment == .sandbox
            }
        }
        .onChange(of: coordinator.system.status(.local)) { _, status in
            if status == .disconnected || status == .invalid { stopCapturePresentation() }
        }
        .onAppear {
            #if DEBUG
            let tab = UserDefaults.standard.integer(forKey: "htInitialTab")
            if tab > 0 { openAdvanced(tab: tab) }
            #endif
        }
    }

    /// Capture and API tools are developer features. Customers never see them.
    private var advancedAction: (() -> Void)? {
        #if DEBUG
        return { openAdvanced(tab: 0) }
        #else
        return nil
        #endif
    }

    private func openAdvanced(tab: Int) {
        model.selectedTab = tab
        presented = .advanced
    }

    private func stopCapturePresentation() {
        model.endCaptureSession()
        model.stopCaptureMonitor()
    }

    @MainActor
    private func checkLocalSetup() async {
        guard !checkingLocal else { return }
        #if DEBUG
        if coordinator.previewName != nil {
            presented = .localSetup(.evaluate(
                vpnConfigurationInstalled: false, certificateTrusted: false))
            return
        }
        #endif
        checkingLocal = true
        defer { checkingLocal = false }
        await vpn.reload()
        await model.checkCATrust()
        let readiness = CaptureStartReadiness.evaluate(
            vpnConfigurationInstalled: vpn.hasConfiguration,
            certificateTrusted: model.caTrusted)
        presented = .localSetup(readiness)
    }

    @MainActor
    private func connectLocal() async {
        #if PURELINE_REMOTE_BUILD
        localSetupMessage = PurelineL10n.text("Local models are unavailable in this Remote edition.")
        #else
        guard !checkingLocal else { return }
        checkingLocal = true
        defer { checkingLocal = false }
        await vpn.reload()
        await model.checkCATrust()
        let readiness = CaptureStartReadiness.evaluate(
            vpnConfigurationInstalled: vpn.hasConfiguration,
            certificateTrusted: model.caTrusted)
        guard readiness.canStart else {
            presented = .localSetup(readiness)
            return
        }
        do {
            let snapshot = try PurelineFilterConfigurationStore.shared.loadActive()
            guard snapshot.configuration.enabled else {
                localSetupMessage = PurelineL10n.text("The active policy disables local image filtering. Review it in Local filter settings before connecting.")
                return
            }
        } catch {
            localSetupMessage = PurelineL10n.text("The active local filtering policy could not be loaded. Review the configuration before connecting.")
            return
        }
        // This explicit product action opts into the existing Direct switch.
        // Starting Advanced Capture still preserves its prior opt-in behavior.
        DirectImageFilterSettings.isEnabled = true
        model.captureTarget = .thisDevice
        _ = await model.applyCaptureTargetForStart()
        presented = nil
        if await vpn.startCapture(port: model.proxyPort) {
            model.startCaptureMonitor(remote: nil)
            refreshLocalEvidence()
        }
        #endif
    }

    @MainActor
    private func refreshLocalEvidence() {
        guard coordinator.previewName == nil else { return }
        #if !PURELINE_REMOTE_BUILD
        model.refreshCaptureStatus()
        let store = PurelineFilterConfigurationStore.shared
        let snapshot = try? store.loadActive()
        let acknowledgement = store.loadAcknowledgement()
        let matching = snapshot != nil && acknowledgement != nil
            && acknowledgement?.hash == snapshot?.revision.hash
        // The extension reapplies on content-hash changes. Reimporting identical
        // content increments the document sequence without changing that policy.
        coordinator.setLocalEvidence(
            enabled: DirectImageFilterSettings.isEnabled && snapshot?.configuration.enabled == true,
            isLocalTarget: SharedConfigStore().load()?.remoteProxyHost == nil,
            revisionMatches: matching,
            acknowledgementAt: acknowledgement?.appliedAt,
            engineHeartbeat: model.captureEngineStatus?.updatedAt
        )
        #endif
    }
}

private struct PurelineAdvancedToolsSheet: View {
    @Environment(\.dismiss) private var dismiss
    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Label(PurelineL10n.text("Advanced tools"), systemImage: "wrench.and.screwdriver").font(.headline)
                Spacer()
                Button(PurelineL10n.text("Done")) { dismiss() }
                    .accessibilityIdentifier("pureline.advanced.done")
            }
            .padding()
            Divider()
            AdvancedToolsTabView()
        }
        .presentationDragIndicator(.visible)
        // These inherited screens are drawn for a dark background only.
        .preferredColorScheme(.dark)
        .tint(Theme.color.accent)
    }
}


private struct PurelineLocalSetupSheet: View {
    let readiness: CaptureStartReadiness
    let isChecking: Bool
    let isPreview: Bool
    let onInstallProfile: () -> Void
    let onRecheck: () -> Void
    let onOpenSettings: () -> Void

    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        NavigationStack {
            Form {
                if isPreview {
                    Section {
                        Label(PurelineL10n.text("Setup actions are unavailable in this UI preview."),
                              systemImage: "testtube.2").foregroundStyle(.orange)
                    }
                }
                Section(PurelineL10n.text("Before connecting")) {
                    requirement("Local VPN profile",
                                satisfied: !readiness.contains(.vpnProfileMissing),
                                detail: "Install and approve the local HTTrail VPN profile in Settings.",
                                success: "Installed")
                    if readiness.contains(.vpnProfileMissing) {
                        Button(PurelineL10n.text("Install local profile"), action: onInstallProfile)
                            .accessibilityIdentifier("pureline.local-setup.install")
                            .disabled(isChecking || isPreview)
                    }
                    requirement("Local certificate trust",
                                satisfied: !readiness.contains(.certificateUntrusted),
                                detail: "Enable full trust for the local HTTrail root certificate.",
                                success: "Trusted")
                    if readiness.contains(.certificateUntrusted) {
                        Button(PurelineL10n.text("Open Settings"), action: onOpenSettings)
                            .accessibilityIdentifier("pureline.local-setup.settings")
                            .disabled(isChecking || isPreview)
                    }
                }
                Section {
                    Text(PurelineL10n.text("After installing the local profile, approve it in Settings → General → VPN & Device Management. Then enable full trust in Settings → General → About → Certificate Trust Settings."))
                    Text(PurelineL10n.text("The local certificate is separate from the remote server certificate. Each filtering mode uses its own VPN profile."))
                        .foregroundStyle(.secondary)
                }
                Section {
                    Button(action: onRecheck) {
                        HStack {
                            if isChecking { ProgressView() }
                            Text(PurelineL10n.text(isChecking ? "Checking local requirements…" : "Re-check and connect"))
                        }
                    }
                    .disabled(isChecking || isPreview)
                    .accessibilityIdentifier("pureline.local-setup.recheck")
                } footer: {
                    Text(PurelineL10n.text("Local filtering handles HTTP/HTTPS traffic that follows the system proxy on this device. Starting this mode does not send images to the remote filtering server."))
                }
            }
            .navigationTitle(PurelineL10n.text("Local filtering setup"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(colorScheme, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(PurelineL10n.text("Done")) { dismiss() }
                }
            }
        }
    }

    private func requirement(_ title: String, satisfied: Bool, detail: String, success: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Label(PurelineL10n.text(title),
                  systemImage: satisfied ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                .foregroundStyle(satisfied ? Color.green : Color.orange)
                .font(.headline)
            Text(PurelineL10n.text(satisfied ? success : detail))
                .font(.subheadline).foregroundStyle(.secondary)
        }
        .padding(.vertical, 4)
    }
}
