import SwiftUI

/// Joins this iPhone or iPad with a one-time code. A connection file still works, in the connection settings.
struct PurelineJoinView: View {
    @ObservedObject var coordinator: PurelineVPNCoordinator
    @Bindable var device: PurelineDevice
    @Environment(\.dismiss) private var dismiss
    @State private var code = ""
    @State private var confirmingReplace = false
    @FocusState private var typing: Bool

    private var ready: Bool { PurelineJoinService.clean(code: code).count == 10 && !device.busy && !coordinator.anyActive }

    var body: some View {
        Form {
            Section {
                TextField(PurelineJoinL10n.text("join.code"), text: $code)
                    .font(code.isEmpty ? .title3 : .title3.monospaced())
                    .textInputAutocapitalization(.characters)
                    .autocorrectionDisabled()
                    .keyboardType(.asciiCapable)
                    .submitLabel(.join)
                    .focused($typing)
                    // Codes are Latin letters and digits also in a right-to-left window.
                    .environment(\.layoutDirection, .leftToRight)
                    .onSubmit(submit)
                    .accessibilityIdentifier("pureline.join.code")
            } footer: {
                Text(PurelineJoinL10n.text(coordinator.anyActive ? "join.disconnect" : "join.detail"))
            }
            Section {
                Button(action: submit) {
                    HStack {
                        Text(PurelineJoinL10n.text("join.action")).bold()
                        if device.busy { Spacer(); ProgressView() }
                    }
                }
                .disabled(!ready)
                .accessibilityIdentifier("pureline.join.action")
                .confirmationDialog(PurelineJoinL10n.text("join.replace"), isPresented: $confirmingReplace, titleVisibility: .visible) {
                    Button(PurelineJoinL10n.text("join.action")) { join() }
                } message: { Text(PurelineJoinL10n.text("join.replaceDetail")) }
            } footer: {
                if let error = device.error { Text(error).foregroundStyle(.orange).accessibilityIdentifier("pureline.join.error") }
            }
        }
        .navigationTitle(PurelineJoinL10n.text("join.title"))
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { device.error = nil; typing = true }
    }

    private func submit() {
        guard ready else { return }
        // An imported connection keeps working until the person agrees to give it up.
        if coordinator.remoteProfile != nil { confirmingReplace = true } else { join() }
    }

    private func join() {
        Task {
            await device.join(code: code)
            if device.membership != nil { dismiss() }
        }
    }
}
