import SwiftUI

struct PurelineMemberView: View {
    @Bindable var household: PurelineHousehold
    let memberID: UUID

    private enum Adding: String, Identifiable { case app, site; var id: Self { self } }
    @State private var adding: Adding?

    var body: some View {
        // Looked up by id on every pass: an index captured earlier could point
        // at another person after the list changes.
        if let index = household.members.firstIndex(where: { $0.id == memberID }) {
            Form {
                Section(PurelineL10n.text("Filtering level")) {
                    Picker(PurelineL10n.text("Filtering level"), selection: $household.members[index].level) {
                        ForEach(PurelineFilterLevel.allCases) { level in
                            VStack(alignment: .leading, spacing: 4) {
                                PurelineLevelBadge(level)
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
                    ForEach($household.members[index].apps) { $app in
                        PurelineAccessRow(name: app.name, icon: app.icon, access: $app.access) {
                            household.remove(app: app.id, from: memberID)
                        }
                        .accessibilityIdentifier("pureline.person.app.\(app.name)")
                    }
                    Button(PurelineL10n.text("Add an app"), systemImage: "plus") { adding = .app }
                        .accessibilityIdentifier("pureline.person.add-app")
                } header: {
                    Text(PurelineL10n.text("Apps"))
                } footer: {
                    Text(PurelineL10n.text("No filtering: the app works, but pictures inside it are not checked."))
                }
                Section {
                    ForEach($household.members[index].sites) { $site in
                        PurelineAccessRow(name: site.host, icon: site.icon, access: $site.access) {
                            household.remove(site: site.id, from: memberID)
                        }
                        .accessibilityIdentifier("pureline.person.site.\(site.host)")
                    }
                    Button(PurelineL10n.text("Add a website"), systemImage: "plus") { adding = .site }
                        .accessibilityIdentifier("pureline.person.add-site")
                } header: {
                    Text(PurelineL10n.text("Websites"))
                } footer: {
                    Text(PurelineL10n.text("Websites that are not listed use the filtering level chosen above."))
                }
            }
            .sheet(item: $adding) { kind in
                if let member = household.member(memberID) {
                switch kind {
                case .app:
                    PurelineAddAppView(existing: Set(member.apps.map(\.id)),
                                       onAdd: { household.add($0, to: memberID) }, access: member.level.access)
                case .site:
                    PurelineAddSiteView(existing: Set(member.sites.map(\.host))) { household.addSite($0, to: memberID) }
                }
                }
            }
            .navigationTitle(household.members[index].name)
        }
    }
}
