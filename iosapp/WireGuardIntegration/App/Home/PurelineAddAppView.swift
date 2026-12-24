import SwiftUI

struct PurelineAddAppView: View {
    private enum Phase { case idle, searching, done, failed }

    let existing: Set<String>
    let onAdd: (PurelineManagedApp) -> Void
    let access: PurelineAppAccess

    @Environment(\.dismiss) private var dismiss
    @State private var term = ""
    @State private var results: [PurelineCatalogApp] = []
    @State private var phase = Phase.idle

    private var name: String { term.trimmingCharacters(in: .whitespacesAndNewlines) }

    var body: some View {
        NavigationStack {
            List {
                // Above the results: below them it moved when an answer arrived, and a tap
                // meant for it could add a store app instead.
                Section {
                    if !name.isEmpty {
                        Button(String(format: PurelineL10n.text("Add “%@” by name"), name)) {
                            add(.init(name: name, access: access))
                        }
                        .disabled(existing.contains(name))
                        .accessibilityIdentifier("pureline.add-app.by-name")
                    }
                } footer: {
                    Text(PurelineL10n.text("An app that is not in the App Store, such as one on a computer, can be added by name."))
                }
                if !results.isEmpty {
                    Section("App Store") {
                        ForEach(results) { app in
                            let listed = existing.contains(app.bundleID)
                            Button {
                                add(.init(name: app.name, bundleID: app.bundleID, access: access,
                                          type: PurelineContentType(storeGenre: app.genre)))
                            } label: {
                                HStack(spacing: 12) {
                                    PurelineItemIcon(source: .app(bundleID: app.bundleID), name: app.name)
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(app.name).foregroundStyle(Color(uiColor: .label)).lineLimit(2)
                                        Text(listed ? PurelineL10n.text("Already on the list") : app.publisher)
                                            .font(.subheadline).foregroundStyle(Color(uiColor: .secondaryLabel)).lineLimit(1)
                                    }
                                }
                            }
                            .disabled(listed)
                            .accessibilityIdentifier("pureline.add-app.\(app.bundleID)")
                        }
                    }
                }
                switch phase {
                case .searching: ProgressView().frame(maxWidth: .infinity)
                case .failed: Text(PurelineL10n.text("The App Store search did not work. Check the internet connection."))
                        .foregroundStyle(.secondary)
                case .done where results.isEmpty: Text(PurelineL10n.text("No such app was found.")).foregroundStyle(.secondary)
                default: EmptyView()
                }
            }
            .searchable(text: $term, placement: .navigationBarDrawer(displayMode: .always),
                        prompt: PurelineL10n.text("App name"))
            .autocorrectionDisabled()
            .navigationTitle(PurelineL10n.text("Add an app"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button(PurelineL10n.text("Cancel")) { dismiss() } }
            }
            .task(id: name) { await search() }
        }
        .tint(PurelineStyle.accent)
    }

    private func search() async {
        guard name.count > 1 else { results = []; phase = .idle; return }
        phase = .searching
        do {
            // Waits for a pause in typing; a newer term cancels this task.
            try await Task.sleep(for: .milliseconds(400))
            let found = try await PurelineAppCatalog.search(name)
            try Task.checkCancellation()
            await PurelineIconStore.shared.remember(found)
            results = found
            phase = .done
        } catch {
            guard !Task.isCancelled else { return }
            results = []
            phase = .failed
        }
    }

    private func add(_ app: PurelineManagedApp) { onAdd(app); dismiss() }
}
