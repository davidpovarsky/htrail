import StoreKit
import SwiftUI
import UIKit
import HTTrailCore

/// Hosts the product home. Pictures are checked on the server only; the engine
/// that checks them on the device stays in the app without an interface. The
/// inherited Capture/API workspace is not part of the product: only development
/// builds open it, with the `-htInitialTab` launch argument.
struct RootTabView: View {
    @EnvironmentObject private var model: AppModel
    @ObservedObject private var coordinator = PurelineVPNCoordinator.shared
    @State private var isTestFlight = false
    #if DEBUG
    @State private var showsDeveloperTools = false
    #endif

    var body: some View {
        PurelineHomeView(
            coordinator: coordinator,
            household: .launchSample(),
            onDisconnect: stopCapturePresentation,
            offersDemo: isTestFlight,
            tools: AnyView(ScreenCheckToolbarLink())
        ) {
            PurelineConnectionView(coordinator: coordinator)
        }
        #if DEBUG
        .sheet(isPresented: $showsDeveloperTools) { PurelineAdvancedToolsSheet() }
        #endif
        .task {
            while !Task.isCancelled {
                refreshLocalEvidence()
                leaveLocalMode()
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
            if tab > 0 { model.selectedTab = tab; showsDeveloperTools = true }
            #endif
        }
    }

    private func leaveLocalMode() {
        #if DEBUG
        // The developer workspace captures with the on-device tunnel.
        guard UserDefaults.standard.integer(forKey: "htInitialTab") == 0 else { return }
        #endif
        coordinator.leaveLocalMode()
    }

    private func stopCapturePresentation() {
        model.endCaptureSession()
        model.stopCaptureMonitor()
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
