import SwiftUI
import UniformTypeIdentifiers

struct MacHomeView: View {
    @ObservedObject var coordinator: PurelineVPNCoordinator
    @Bindable var device: PurelineDevice
    @State private var code = ""
    @State private var confirmingOff = false
    @State private var confirmingLeave = false
    @State private var importing = false
    @State private var askingCode = false
    @Environment(\.openWindow) private var openWindow

    private var hasConnection: Bool { coordinator.remoteProfile != nil && (device.membership != nil || coordinator.previewName == nil) }

    var body: some View {
        let status = PurelineDeviceStatus(coordinator: coordinator, device: device)
        VStack(alignment: .leading, spacing: 22) {
            if hasConnection { connection(status) } else { join }
            if let error = device.error {
                Label(error, systemImage: "exclamationmark.triangle")
                    .foregroundStyle(.orange)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("pureline.mac.error")
            }
        }
        .padding(28)
        .frame(maxWidth: .infinity, alignment: .leading)
        .tint(PurelineStyle.accent)
        .disabled(device.busy)
        .task {
            while !Task.isCancelled {
                await coordinator.refresh()
                coordinator.refreshTelemetry()
                await device.refreshLevel()
                do { try await Task.sleep(for: .seconds(3)) } catch { return }
            }
        }
        .fileImporter(isPresented: $importing, allowedContentTypes: [UTType(filenameExtension: "conf") ?? .data, .plainText]) { result in
            guard case .success(let url) = result else { return }
            let open = url.startAccessingSecurityScopedResource()
            defer { if open { url.stopAccessingSecurityScopedResource() } }
            guard let text = try? String(contentsOf: url, encoding: .utf8) else {
                device.error = PurelineJoinL10n.text("join.badFile"); return
            }
            Task { await coordinator.installRemote(text); device.error = coordinator.error }
        }
    }

    // MARK: Joining

    private var join: some View {
        VStack(alignment: .leading, spacing: 18) {
            heading(mark: PurelineDeviceSummary(state: .needsSetup, detail: ""),
                    title: PurelineJoinL10n.text("join.title"), detail: PurelineJoinL10n.text("join.detail"))
            TextField(PurelineJoinL10n.text("join.code"), text: $code)
                .textFieldStyle(.roundedBorder)
                .font(code.isEmpty ? .title3 : .title3.monospaced())
                .autocorrectionDisabled()
                // Codes are Latin letters and digits also in a right-to-left window.
                .environment(\.layoutDirection, .leftToRight)
                .onSubmit(submit)
                .accessibilityIdentifier("pureline.mac.code")
            HStack {
                Button(action: submit) {
                    if device.busy { ProgressView().controlSize(.small) } else { Text(PurelineJoinL10n.text("join.action")) }
                }
                .buttonStyle(.borderedProminent)
                .keyboardShortcut(.defaultAction)
                .disabled(PurelineJoinService.clean(code: code).count != 10)
                .accessibilityIdentifier("pureline.mac.join")
                Spacer()
                Button(PurelineJoinL10n.text("join.file")) { importing = true }.buttonStyle(.link).foregroundStyle(PurelineStyle.accent)
            }
            .controlSize(.large)
        }
    }

    private func submit() {
        guard PurelineJoinService.clean(code: code).count == 10 else { return }
        Task {
            await device.join(code: code)
            if device.membership != nil { code = "" }
        }
    }

    // MARK: Connected device

    @ViewBuilder
    private func connection(_ status: PurelineDeviceStatus) -> some View {
        heading(mark: status.summary, title: status.title, detail: status.detail)
        if device.membership != nil, !device.certificateTrusted, !device.removedElsewhere { approval }
        if let person = device.device {
            HStack(spacing: 12) {
                PurelineMemberMark(name: person.person)
                VStack(alignment: .leading, spacing: 2) {
                    Text(person.person).font(.headline)
                    Text(PurelineJoinL10n.text("person.level")).font(.subheadline).foregroundStyle(.secondary)
                }
                Spacer()
                if let access = person.access { PurelineLevelBadge(access) }
            }
            .padding(14)
            .background(.quaternary.opacity(0.5), in: .rect(cornerRadius: 14))
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("pureline.mac.person")
        }
        if device.offersApps, device.device?.access == .high, !device.removedElsewhere, !device.locked {
            Button { openWindow(id: "apps") } label: {
                HStack {
                    Text(PurelineJoinL10n.text("apps.title")).font(.headline)
                    Spacer()
                    Image(systemName: "chevron.forward").foregroundStyle(.secondary).accessibilityHidden(true)
                }
                .padding(14)
                .background(.quaternary.opacity(0.5), in: .rect(cornerRadius: 14))
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("pureline.mac.apps")
        }
        if device.locked {
            Label(PurelineJoinL10n.text("lock.on"), systemImage: "lock.fill").foregroundStyle(.secondary)
        }
        HStack(spacing: 16) {
            if device.locked {
                Button(PurelineJoinL10n.text("unlock.action")) { askingCode = true }
                    .accessibilityIdentifier("pureline.mac.unlock")
            } else if !device.removedElsewhere { toggle(status) }
            Spacer()
            if !device.locked, device.certificateTrusted, !device.removedElsewhere, coordinator.phase == .connected {
                Button(PurelineJoinL10n.text("lock.action")) { askingCode = true }
                    .buttonStyle(.link).foregroundStyle(PurelineStyle.accent)
                    .accessibilityIdentifier("pureline.mac.lock")
            }
            if device.membership != nil, !device.locked {
                Button(PurelineJoinL10n.text("leave.action")) { confirmingLeave = true }
                    .buttonStyle(.link).foregroundStyle(PurelineStyle.accent)
                    .accessibilityIdentifier("pureline.mac.leave")
            }
        }
        .controlSize(.large)
        .sheet(isPresented: $askingCode) { PurelineLockView(device: device, opening: device.locked) }
        .confirmationDialog(PurelineJoinL10n.text("leave.question"), isPresented: $confirmingLeave) {
            Button(PurelineJoinL10n.text("leave.action"), role: .destructive) { Task { await device.leave() } }
        } message: { Text(PurelineJoinL10n.text("leave.message")) }
    }

    @ViewBuilder
    private func toggle(_ status: PurelineDeviceStatus) -> some View {
        if coordinator.anyActive || coordinator.busy {
            // Without filtering there is nothing to turn off, only a connection to end.
            let filters = ![.unfiltered, .blocked].contains(device.device?.access)
            let nothingExposed = coordinator.phase == .connecting || device.device?.access == .unfiltered
            Button(coordinator.phase == .connecting ? PurelineL10n.text("Cancel connection")
                   : filters ? PurelineL10n.text("Turn filtering off") : PurelineJoinL10n.text("disconnect.action")) {
                if nothingExposed { coordinator.requestDisconnect() } else { confirmingOff = true }
            }
            .disabled(coordinator.phase == .disconnecting)
            .accessibilityIdentifier("pureline.mac.toggle")
            .confirmationDialog(PurelineL10n.text("Turn filtering off?"), isPresented: $confirmingOff) {
                Button(PurelineL10n.text("Turn filtering off"), role: .destructive) { coordinator.requestDisconnect() }
            } message: { Text(PurelineL10n.text("Pictures will appear without being checked.")) }
        } else {
            Button(PurelineL10n.text(status.summary.state == .failed ? "Try again" : "Turn filtering on")) {
                coordinator.requestConnection(.remote)
            }
            .buttonStyle(.borderedProminent)
            .accessibilityIdentifier("pureline.mac.toggle")
        }
    }

    private var approval: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(PurelineJoinL10n.text("approval.title")).font(.headline)
            Text(PurelineJoinL10n.text("approval.detail")).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            Button(PurelineJoinL10n.text("approval.action")) { Task { await device.trustCertificate() } }
                .accessibilityIdentifier("pureline.mac.approve")
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.orange.opacity(0.12), in: .rect(cornerRadius: 14))
    }

    private func heading(mark: PurelineDeviceSummary, title: String, detail: String) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            PurelineStatusMark(summary: mark, size: 56)
            Text(title).font(.title.weight(.semibold))
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("pureline.mac.status")
            if !detail.isEmpty {
                Text(detail).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}
