import SwiftUI

/// The apps that cannot be filtered, and the choice for each: block it or open it. Shared by Mac, iPhone and iPad.
struct PurelineUnfilteredAppsView: View {
    typealias App = PurelineJoinService.AppList.App

    let device: PurelineDevice
    @State private var list: PurelineJoinService.AppList?
    @State private var loading = true
    @State private var saving: String?
    @State private var notSaved = false
    @State private var search = ""

    var body: some View {
        Group {
            if let list { content(list) }
            else if loading { ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity) }
            else {
                ContentUnavailableView {
                    Text(PurelineJoinL10n.text("apps.failed"))
                } actions: {
                    Button(PurelineL10n.text("Try again")) { Task { await load() } }
                }
            }
        }
        .navigationTitle(PurelineJoinL10n.text("apps.title"))
        .tint(PurelineStyle.accent)
        .task { await load() }
        .alert(PurelineJoinL10n.text("apps.notSaved"), isPresented: $notSaved) {}
    }

    private func content(_ list: PurelineJoinService.AppList) -> some View {
        let wanted = search.trimmingCharacters(in: .whitespaces)
        let found = wanted.isEmpty ? list.apps : list.apps.filter { app in
            app.name.values.contains { $0.localizedStandardContains(wanted) }
        }
        return List {
            if wanted.isEmpty {
                Section {
                    Text(note(list)).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("pureline.apps.note")
                }
            }
            group("apps.toChoose", found.filter { $0.choice == nil })
            group("apps.chosen", found.filter { $0.choice != nil })
        }
        .searchable(text: $search, prompt: PurelineJoinL10n.text("apps.search"))
        .overlay {
            if found.isEmpty { ContentUnavailableView(PurelineJoinL10n.text("apps.nothing"), systemImage: "magnifyingglass") }
        }
        .refreshable { await load() }
    }

    private func note(_ list: PurelineJoinService.AppList) -> String {
        let note = PurelineJoinL10n.text("apps.note")
        guard list.apps.contains(where: { $0.choice == nil }) else { return note }
        return note + " " + PurelineJoinL10n.text(list.undecided == "block" ? "apps.untilBlocked" : "apps.untilToday")
    }

    @ViewBuilder
    private func group(_ title: String, _ apps: [App]) -> some View {
        if !apps.isEmpty {
            Section(PurelineJoinL10n.text(title)) {
                ForEach(apps) { app in
                    PurelineUnfilteredAppRow(app: app, saving: saving == app.id) { choice in
                        Task { await choose(choice, app) }
                    }
                    .disabled(saving != nil)
                }
            }
        }
    }

    private func load() async {
        loading = true
        if let fresh = await device.apps() { list = fresh }
        loading = false
    }

    private func choose(_ choice: String, _ app: App) async {
        guard saving == nil, choice != app.choice else { return }
        saving = app.id
        let (fresh, kept) = await device.choose(choice, app: app.id)
        if let fresh { list = fresh }
        notSaved = !kept
        saving = nil
    }
}

private struct PurelineUnfilteredAppRow: View {
    let app: PurelineJoinService.AppList.App
    let saving: Bool
    let choose: (String) -> Void

    /// The colour follows from the id, the same on every system (docs/PLATFORM_APPS.md).
    private static let colours: [UInt32] = [0xC13584, 0x1668D6, 0x1A7F45, 0x0F7F66, 0x4B6FD6, 0xB4232A, 0x8A5A00, 0x6B4FB3]

    private var name: String {
        let hebrew = ["he", "iw"].contains(String(Bundle.main.preferredLocalizations.first?.prefix(2) ?? ""))
        return app.name[hebrew ? "he" : "en"] ?? app.name["en"] ?? app.id
    }

    private var access: PurelineAppAccess? {
        switch app.choice {
        case "open": .unfiltered
        case "block": .blocked
        default: nil
        }
    }

    var body: some View {
        if app.managed {
            row.accessibilityElement(children: .combine)
        } else {
            Menu {
                Picker(name, selection: Binding(get: { app.choice }, set: { if let choice = $0 { choose(choice) } })) {
                    Text(PurelineJoinL10n.text("apps.block")).tag(Optional("block"))
                    Text(PurelineJoinL10n.text("apps.open")).tag(Optional("open"))
                }
                .pickerStyle(.inline)
                .labelsHidden()
            } label: { row }
            #if os(macOS)
            .menuStyle(.button)
            .menuIndicator(.hidden)
            #endif
            .buttonStyle(.plain)
            .accessibilityLabel(name)
            .accessibilityValue(access?.title ?? PurelineJoinL10n.text("apps.undecided"))
            .accessibilityIdentifier("pureline.apps." + app.id)
        }
    }

    private var row: some View {
        HStack(spacing: 12) {
            let colour = Self.colours[app.id.utf8.reduce(0) { $0 + Int($1) } % Self.colours.count]
            Text(name.prefix(1).uppercased())
                .font(.headline).foregroundStyle(.white)
                .frame(width: 32, height: 32)
                .background(Color(light: colour, dark: colour), in: .rect(cornerRadius: 7))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(name).foregroundStyle(.primary)
                if app.managed {
                    Text(PurelineJoinL10n.text("apps.managed")).font(.caption).foregroundStyle(.secondary)
                }
            }
            .multilineTextAlignment(.leading)
            Spacer(minLength: 8)
            if saving { ProgressView().controlSize(.small) }
            else if let access { PurelineLevelBadge(access) }
            else {
                Text(PurelineJoinL10n.text("apps.undecided"))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Color(light: 0x7A4300, dark: 0xFFCE8F))
                    .padding(.horizontal, 11).padding(.vertical, 4)
                    .background(Color(light: 0xFBE3C4, dark: 0x4F3511), in: .capsule)
            }
            if !app.managed {
                Image(systemName: "chevron.up.chevron.down")
                    .font(.caption2.weight(.semibold)).foregroundStyle(.secondary).accessibilityHidden(true)
            }
        }
        .padding(.vertical, 3)
        .contentShape(.rect)
    }
}
