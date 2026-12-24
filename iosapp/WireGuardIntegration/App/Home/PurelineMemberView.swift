import SwiftUI

struct PurelineMemberView: View {
    @Bindable var household: PurelineHousehold
    let memberID: UUID

    var body: some View {
        // Looked up by id on every pass: an index captured earlier could point
        // at another person after the list changes.
        if let index = household.members.firstIndex(where: { $0.id == memberID }) {
            Form {
                Section(PurelineL10n.text("Filtering level")) {
                    Picker(PurelineL10n.text("Filtering level"), selection: $household.members[index].level) {
                        ForEach(PurelineFilterLevel.allCases) { level in
                            VStack(alignment: .leading, spacing: 2) {
                                Text(level.title)
                                Text(level.detail).font(.subheadline).foregroundStyle(.secondary)
                            }
                            .tag(level)
                        }
                    }
                    .pickerStyle(.inline)
                    .labelsHidden()
                }
                Section {
                    Picker(PurelineL10n.text("When a video has forbidden parts"),
                           selection: $household.members[index].videoRule) {
                        ForEach(PurelineVideoRule.allCases) { Text($0.title).tag($0) }
                    }
                    .pickerStyle(.inline)
                    .labelsHidden()
                } header: {
                    Text(PurelineL10n.text("When a video has forbidden parts"))
                } footer: {
                    Text(PurelineL10n.text("Blocking stops the whole video, including its permitted parts."))
                }
                Section {
                    if household.members[index].apps.isEmpty {
                        Text(PurelineL10n.text("Apps appear here after a device is connected."))
                            .foregroundStyle(.secondary)
                    }
                    ForEach($household.members[index].apps) { $app in
                        Picker(app.name, selection: $app.access) {
                            ForEach(PurelineAppAccess.allCases) { Text($0.title).tag($0) }
                        }
                    }
                } header: {
                    Text(PurelineL10n.text("Apps"))
                } footer: {
                    Text(PurelineL10n.text("Open: the app works, but pictures inside it are not checked."))
                }
            }
            .navigationTitle(household.members[index].name)
        }
    }
}
