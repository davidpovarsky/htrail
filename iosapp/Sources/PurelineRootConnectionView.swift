import StoreKit
import SwiftUI
import UIKit
import HTTrailCore

/// Hosts the product home. Certificate checks and local target preparation stay
/// in AppModel. The inherited Capture/API workspace is not part of the product:
/// only development builds open it, with the `-htInitialTab` launch argument.
struct RootTabView: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var vpn: VPNController
    @Environment(\.openURL) private var openURL
    @ObservedObject private var coordinator = PurelineVPNCoordinator.shared
    @State private var presented: Destination?
    @State private var checkingLocal = false
    @State private var localSettingsProblem: String?
    @State private var isTestFlight = false

    private enum Destination: Identifiable {
        #if DEBUG
        case advanced
        #endif
        case localSetup(CaptureStartReadiness)

        var id: String {
            switch self {
            #if DEBUG
            case .advanced: return "advanced"
            #endif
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
            PurelineConnectionView(coordinator: coordinator,
                                   onLocalSetup: { Task { await checkLocalSetup() } })
        }
        .sheet(item: $presented) { destination in
            switch destination {
            #if DEBUG
            case .advanced:
                PurelineAdvancedToolsSheet()
            #endif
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
            get: { localSettingsProblem != nil }, set: { if !$0 { localSettingsProblem = nil } })) {
                #if !PURELINE_REMOTE_BUILD
                Button(PurelineL10n.text("Use the default settings")) { restoreLocalSettings() }
                #endif
                Button(PurelineL10n.text("Close"), role: .cancel) { localSettingsProblem = nil }
        } message: { Text(localSettingsProblem ?? "") }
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
            if tab > 0 { model.selectedTab = tab; presented = .advanced }
            #endif
        }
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

    #if !PURELINE_REMOTE_BUILD
    /// Only after the person chose it: an imported configuration is replaced.
    private func restoreLocalSettings() {
        localSettingsProblem = nil
        do {
            _ = try PurelineFilterConfigurationStore.shared.restoreDefault()
            Task { await connectLocal() }
        } catch { localSettingsProblem = error.localizedDescription }
    }
    #endif

    @MainActor
    private func connectLocal() async {
        #if PURELINE_REMOTE_BUILD
        localSettingsProblem = PurelineL10n.text("Local models are unavailable in this Remote edition.")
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
                localSettingsProblem = PurelineL10n.text("The active policy disables local image filtering. Review it in Local filter settings before connecting.")
                return
            }
        } catch {
            localSettingsProblem = PurelineL10n.text("The active local filtering policy could not be loaded. Review the configuration before connecting.")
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

#if DEBUG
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
#endif

private struct PurelineLocalSetupSheet: View {
    let readiness: CaptureStartReadiness
    let isChecking: Bool
    let isPreview: Bool
    let onInstallProfile: () -> Void
    let onRecheck: () -> Void
    let onOpenSettings: () -> Void

    @Environment(\.dismiss) private var dismiss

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
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(PurelineL10n.text("Done")) { dismiss() }
                }
            }
        }
        // A sheet does not take the tint of the screen it opens from.
        .tint(PurelineStyle.accent)
    }

    private func requirement(_ title: String, satisfied: Bool, detail: String, success: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Label(PurelineL10n.text(title),
                  systemImage: satisfied ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                .foregroundStyle(satisfied ? PurelineStyle.accent : Color.orange)
                .font(.headline)
            Text(PurelineL10n.text(satisfied ? success : detail))
                .font(.subheadline).foregroundStyle(.secondary)
        }
        .padding(.vertical, 4)
    }
}
