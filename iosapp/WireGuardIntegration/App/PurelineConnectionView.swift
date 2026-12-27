import SwiftUI
import UniformTypeIdentifiers

/// Settings of this device's connection: where pictures are checked, the
/// connection file and the certificate. Turning filtering on and off stays on
/// the device page, so there is one such button in the app.
@MainActor
struct PurelineConnectionView: View {
    @ObservedObject var coordinator: PurelineVPNCoordinator
    var onLocalSetup: (() -> Void)?
    @State private var importing = false
    @State private var importError: String?

    init(coordinator: PurelineVPNCoordinator? = nil, onLocalSetup: (() -> Void)? = nil) {
        self.coordinator = coordinator ?? .shared
        self.onLocalSetup = onLocalSetup
    }

    var body: some View {
        Form {
            if locked {
                Section {
                    Text(PurelineL10n.text("To change these settings, turn filtering off first."))
                        .foregroundStyle(.secondary)
                        .accessibilityIdentifier("pureline.settings.locked")
                }
            }
            if PurelineVPNCoordinator.supportsLocalFiltering { modes }
            if coordinator.selectedMode == .remote {
                connectionFile
                Section(PurelineL10n.text("Remote certificate")) {
                    Text(PurelineL10n.text("Install the CA supplied by your filtering server, then enable full trust in Settings → General → About → Certificate Trust Settings."))
                }
            } else if let onLocalSetup {
                Section {
                    Button(PurelineL10n.text("Set up local filtering"), action: onLocalSetup)
                        .disabled(locked)
                        .accessibilityIdentifier("pureline.settings.local-setup")
                }
            }
        }
        .navigationTitle(PurelineL10n.text("Connection settings"))
        .navigationBarTitleDisplayMode(.inline)
        .fileImporter(isPresented: $importing, allowedContentTypes: [.data, .plainText]) { install($0) }
    }

    /// Changing the mode or the file ends the connection, so it must never
    /// happen as a side effect while pictures are being checked.
    /// With a code on the device they wait for the code, also while the tunnel is down.
    private var locked: Bool { coordinator.anyActive || coordinator.busy || PurelineDevice.shared.locked }

    private var modes: some View {
        Section {
            Picker(PurelineL10n.text("Where images are checked"), selection: Binding(
                get: { coordinator.selectedMode },
                set: { importError = nil; coordinator.select($0) })) {
                Text(PurelineVPNMode.remote.title).tag(PurelineVPNMode.remote)
                Text(PurelineVPNMode.local.title).tag(PurelineVPNMode.local)
            }
            .pickerStyle(.inline)
            .labelsHidden()
            .disabled(locked)
            .accessibilityIdentifier("pureline.settings.mode")
        } header: {
            Text(PurelineL10n.text("Where images are checked"))
        } footer: {
            if coordinator.selectedMode == .local {
                Text(PurelineL10n.text("Local mode covers HTTP/HTTPS traffic that follows the system proxy. It does not route every IPv4 or IPv6 packet."))
            }
        }
    }

    private var connectionFile: some View {
        Section {
            let installed = coordinator.remoteProfile != nil
            if installed {
                Label(PurelineL10n.text("Installed"), systemImage: "checkmark.circle.fill")
                    .accessibilityIdentifier("pureline.settings.file")
            }
            Button(PurelineL10n.text(installed ? "Replace the connection file" : "Import WireGuard profile")) { importing = true }
                .disabled(locked || coordinator.previewName != nil || PurelineDevice.shared.membership != nil)
                .accessibilityIdentifier("pureline.wg.import")
        } header: {
            Text(PurelineL10n.text("Remote profile"))
        } footer: {
            if let importError {
                Text(importError).foregroundStyle(.orange)
                    .accessibilityIdentifier("pureline.settings.file-error")
            }
        }
    }

    private func install(_ result: Result<URL, Error>) {
        importError = nil
        do {
            let url = try result.get()
            let scoped = url.startAccessingSecurityScopedResource()
            defer { if scoped { url.stopAccessingSecurityScopedResource() } }
            guard (try url.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0) <= 65_536 else {
                throw PurelineVPNFailure.message(PurelineL10n.text("The profile is too large."))
            }
            let data = try Data(contentsOf: url, options: .mappedIfSafe)
            guard data.count <= 65_536, let source = String(data: data, encoding: .utf8) else {
                throw PurelineVPNFailure.message(PurelineL10n.text("Select a UTF-8 WireGuard .conf file."))
            }
            Task {
                await coordinator.installRemote(source)
                importError = coordinator.error
            }
        } catch { importError = error.localizedDescription }
    }
}
