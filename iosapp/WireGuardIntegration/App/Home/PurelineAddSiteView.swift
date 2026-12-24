import SwiftUI

struct PurelineAddSiteView: View {
    let existing: Set<String>
    let onAdd: (String, PurelineContentType) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var address = ""
    @State private var problem: String?
    @State private var type = PurelineContentType.other
    @FocusState private var focused: Bool

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField(PurelineL10n.text("Website address"), text: $address, prompt: Text(verbatim: "example.co.il"))
                        .keyboardType(.URL)
                        .textContentType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .submitLabel(.done)
                        .focused($focused)
                        .onSubmit(add)
                        .accessibilityIdentifier("pureline.add-site.address")
                } header: {
                    Text(PurelineL10n.text("Website address"))
                } footer: {
                    if let problem {
                        Text(problem).foregroundStyle(.red).accessibilityIdentifier("pureline.add-site.problem")
                    } else {
                        Text(PurelineL10n.text("You can also paste a link. The choice applies to the whole website."))
                    }
                }
                Section {
                    Picker(PurelineL10n.text("Type of content"), selection: $type) {
                        ForEach(PurelineContentType.allCases) { Text($0.title).tag($0) }
                    }
                }
            }
            .onChange(of: address) { problem = nil }
            .onAppear { focused = true }
            .navigationTitle(PurelineL10n.text("Add a website"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button(PurelineL10n.text("Cancel")) { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button(PurelineL10n.text("Add"), action: add).disabled(address.isEmpty)
                        .accessibilityIdentifier("pureline.add-site.add")
                }
            }
        }
        .tint(PurelineStyle.accent)
    }

    private func add() {
        guard let host = PurelineWebsite.host(from: address) else {
            problem = PurelineL10n.text("This is not a website address. For example: example.co.il")
            return
        }
        guard !existing.contains(host) else { problem = PurelineL10n.text("Already on the list"); return }
        onAdd(host, type)
        dismiss()
    }
}
