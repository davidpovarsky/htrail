import SwiftUI

/// Asks for the code: a new one twice, because nobody can read it back, or the one that opens the lock.
struct PurelineLockView: View {
    @Bindable var device: PurelineDevice
    let opening: Bool
    @Environment(\.dismiss) private var dismiss
    @State private var code = ""
    @State private var again = ""
    @FocusState private var typing: Field?
    private enum Field { case code, again }

    private var about: String { opening ? "unlock" : "lock" }
    private var ready: Bool { !device.busy && code.utf16.count >= 4 && (opening || code == again) }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            VStack(alignment: .leading, spacing: 8) {
                Text(PurelineJoinL10n.text(about + ".question")).font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
                Text(PurelineJoinL10n.text(about + ".message")).foregroundStyle(.secondary)
                if !opening { Text(PurelineJoinL10n.text("lock.limits")).foregroundStyle(.secondary) }
                #if os(iOS) && PURELINE_SCREEN_TIME
                if !opening { Text(PurelineJoinL10n.text("lock.allApps")).foregroundStyle(.secondary) }
                #endif
            }
            .fixedSize(horizontal: false, vertical: true)
            VStack(alignment: .leading, spacing: 10) {
                SecureField(PurelineJoinL10n.text(about + ".code"), text: $code)
                    .focused($typing, equals: .code)
                    .submitLabel(opening ? .done : .next)
                    .onSubmit { if opening { submit() } else { typing = .again } }
                    .accessibilityIdentifier("pureline.lock.code")
                if !opening {
                    SecureField(PurelineJoinL10n.text("lock.again"), text: $again)
                        .focused($typing, equals: .again)
                        .submitLabel(.done)
                        .onSubmit(submit)
                        .accessibilityIdentifier("pureline.lock.again")
                }
                if let problem {
                    Text(problem).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("pureline.lock.problem")
                }
            }
            .textFieldStyle(.roundedBorder)
            HStack {
                Button(PurelineL10n.text("Cancel"), role: .cancel) { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Spacer()
                Button(action: submit) {
                    if device.busy { ProgressView().controlSize(.small) } else { Text(PurelineJoinL10n.text(about + ".action")) }
                }
                .buttonStyle(.borderedProminent)
                .keyboardShortcut(.defaultAction)
                .disabled(!ready)
                .accessibilityIdentifier("pureline.lock.action")
            }
        }
        .controlSize(.large)
        .padding(24)
        .tint(PurelineStyle.accent)
        #if os(macOS)
        .frame(width: 380)
        #else
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .presentationDetents([.medium, .large])
        #endif
        .onAppear { device.error = nil; typing = .code }
    }

    private var problem: String? {
        // Only once the second code is as long as the first, so it does not complain while somebody still types.
        if !opening, code != again, again.count >= code.count, !again.isEmpty { return PurelineJoinL10n.text("lock.mismatch") }
        return device.error
    }

    private func submit() {
        guard ready else { return }
        Task {
            if opening { await device.unlock(code: code) } else { await device.lock(code: code) }
            if device.locked != opening { dismiss() } else { (code, again, typing) = ("", "", .code) }
        }
    }
}
