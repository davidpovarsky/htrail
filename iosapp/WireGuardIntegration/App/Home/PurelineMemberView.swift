import SwiftUI

struct PurelineMemberView: View {
    @Bindable var household: PurelineHousehold
    let memberID: UUID

    private enum Adding: String, Identifiable { case app, site; var id: Self { self } }
    @State private var adding: Adding?
    @State private var options = PurelineListOptions()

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
                let member = household.members[index]
                if !member.apps.isEmpty || !member.sites.isEmpty {
                    Section { PurelineListOptionsBar(options: $options) }
                }
                if options.kind != .sites { apps(member) }
                if options.kind != .apps { sites(member) }
            }
            .sheet(item: $adding) { kind in
                if let member = household.member(memberID) {
                switch kind {
                case .app:
                    PurelineAddAppView(existing: Set(member.apps.map(\.id)),
                                       onAdd: { household.add($0, to: memberID) }, access: member.level.access)
                case .site:
                    PurelineAddSiteView(existing: Set(member.sites.map(\.host))) { household.addSite($0, type: $1, to: memberID) }
                }
                }
            }
            .navigationTitle(household.members[index].name)
        }
    }

    private func apps(_ member: PurelineHouseholdMember) -> some View {
        let shown = options.apply(to: member.apps)
        return Section {
            ForEach(shown) { app in
                PurelineAccessRow(name: app.name, icon: app.icon, detail: detail(app),
                                  access: Binding { app.access } set: { new in
                                      household.update(app: app.id, of: memberID) { $0.access = new }
                                  },
                                  type: Binding { app.type } set: { new in
                                      household.update(app: app.id, of: memberID) { $0.type = new }
                                  }) {
                    household.remove(app: app.id, from: memberID)
                }
                .accessibilityIdentifier("pureline.person.app.\(app.name)")
            }
            if shown.isEmpty, !member.apps.isEmpty { noMatch }
            Button(PurelineL10n.text("Add an app"), systemImage: "plus") { adding = .app }
                .accessibilityIdentifier("pureline.person.add-app")
        } header: {
            Text(PurelineL10n.text("Apps"))
        } footer: {
            Text(PurelineL10n.text("No filtering: the app works, but pictures inside it are not checked."))
        }
    }

    private func sites(_ member: PurelineHouseholdMember) -> some View {
        let shown = options.apply(to: member.sites)
        return Section {
            ForEach(shown) { site in
                PurelineAccessRow(name: site.host, icon: site.icon, detail: detail(site),
                                  access: Binding { site.access } set: { new in
                                      household.update(site: site.id, of: memberID) { $0.access = new }
                                  },
                                  type: Binding { site.type } set: { new in
                                      household.update(site: site.id, of: memberID) { $0.type = new }
                                  }) {
                    household.remove(site: site.id, from: memberID)
                }
                .accessibilityIdentifier("pureline.person.site.\(site.host)")
            }
            if shown.isEmpty, !member.sites.isEmpty { noMatch }
            Button(PurelineL10n.text("Add a website"), systemImage: "plus") { adding = .site }
                .accessibilityIdentifier("pureline.person.add-site")
        } header: {
            Text(PurelineL10n.text("Websites"))
        } footer: {
            Text(PurelineL10n.text("Websites that are not listed use the filtering level chosen above."))
        }
    }

    private var noMatch: some View {
        Text(PurelineL10n.text("Nothing here matches your choice.")).foregroundStyle(.secondary)
    }

    /// One detail only, the one the list is ordered or narrowed by: with both the
    /// type and a date the rows grew to three lines on a phone.
    private func detail(_ item: some PurelineListedItem) -> String {
        let format: String, date: Date
        if options.order == .changed || options.changed != nil {
            (format, date) = ("Changed: %@", item.changedAt)
        } else if options.order == .added || options.added != nil {
            (format, date) = ("Added: %@", item.addedAt)
        } else {
            return item.type.title
        }
        // Older than a week: the date itself. The system's Hebrew wording for two
        // months reads "לפני חודשיים (2)".
        let recent = date > .now.addingTimeInterval(-7 * 86_400)
        let when = recent ? date.formatted(.relative(presentation: .named))
            : date.formatted(date: .abbreviated, time: .omitted)
        return String(format: PurelineL10n.text(format), when)
    }
}
