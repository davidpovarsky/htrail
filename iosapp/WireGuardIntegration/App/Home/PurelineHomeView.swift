import SwiftUI

/// Product home: this device first, then the people in the household.
/// A split view gives iPhone a pushed list and iPad a sidebar from one source.
struct PurelineHomeView<Settings: View>: View {
    private enum Route: Hashable { case thisDevice, member(UUID) }

    @ObservedObject private var coordinator: PurelineVPNCoordinator
    @State private var household: PurelineHousehold?
    private let device = PurelineDevice.shared
    private let onLocalConnect: (() -> Void)?
    private let onDisconnect: (() -> Void)?
    private let localPreflightBusy: Bool
    private let offersDemo: Bool
    private let tools: AnyView?
    private let settings: () -> Settings

    @Environment(\.horizontalSizeClass) private var sizeClass
    @Environment(\.scenePhase) private var scenePhase
    @State private var route: Route?
    @State private var addingMember = false
    @State private var newName = ""

    init(coordinator: PurelineVPNCoordinator, household: PurelineHousehold?,
         onLocalConnect: (() -> Void)? = nil, onDisconnect: (() -> Void)? = nil,
         localPreflightBusy: Bool = false, offersDemo: Bool = false, tools: AnyView? = nil,
         @ViewBuilder settings: @escaping () -> Settings) {
        self.coordinator = coordinator
        _household = State(initialValue: household)
        self.onLocalConnect = onLocalConnect
        self.onDisconnect = onDisconnect
        self.localPreflightBusy = localPreflightBusy
        self.offersDemo = offersDemo
        self.tools = tools
        self.settings = settings
    }

    var body: some View {
        NavigationSplitView {
            List(selection: $route) {
                Section {
                    NavigationLink(value: Route.thisDevice) { deviceRow }
                        .listRowBackground(selection(.thisDevice))
                        .accessibilityIdentifier("pureline.home.device")
                }
                if let household { people(household) }
                if offersDemo { demo }
            }
            .navigationTitle(household == nil ? "Pureline" : PurelineL10n.text("Our home"))
            .toolbar {
                if household != nil {
                    Button(PurelineL10n.text("Add a person"), systemImage: "plus") { addingMember = true }
                        .accessibilityIdentifier("pureline.home.add")
                }
            }
        } detail: {
            NavigationStack { detail }
                // A pushed settings page belongs to the row it was opened from.
                .id(route)
        }
        .tint(PurelineStyle.accent)
        .alert(PurelineL10n.text("Add a person"), isPresented: $addingMember) {
            TextField(PurelineL10n.text("Name"), text: $newName)
            Button(PurelineL10n.text("Add")) { household?.addMember(named: newName); newName = "" }
            Button(PurelineL10n.text("Cancel"), role: .cancel) { newName = "" }
        }
        // iPad shows both columns, so an empty detail would look broken.
        // On iPhone a preselected row would skip the home screen.
        .onChange(of: sizeClass, initial: true) { _, new in
            if new == .regular, route == nil { route = .thisDevice }
        }
        .task {
            while !Task.isCancelled {
                await coordinator.refresh()
                coordinator.refreshTelemetry()
                await device.refreshLevel()
                if !device.certificateTrusted { await device.probeCertificate() }
                do { try await Task.sleep(for: .seconds(3)) } catch { return }
            }
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active {
                Task { await coordinator.refresh(); coordinator.refreshTelemetry() }
            } else if phase == .background {
                // An inactive iPad window can still be fully visible; only
                // leaving the screen ends monitoring.
                coordinator.pauseMonitoring()
            }
        }
    }

    /// The system fills a selected sidebar row with the accent color and turns
    /// its text white, which hides the green status mark. A light fill with
    /// fixed label colors keeps the status readable while selected.
    @ViewBuilder
    private func selection(_ row: Route) -> some View {
        if sizeClass == .regular {
            RoundedRectangle(cornerRadius: 14)
                .fill(route == row ? PurelineStyle.accent.opacity(0.16) : .clear)
        } else {
            Color(uiColor: .secondarySystemGroupedBackground)
        }
    }

    private var demo: some View {
        Section {
            Button(PurelineL10n.text(household == nil ? "Try family management" : "Close the demo")) {
                // A person's page must not stay open after the demo data is gone.
                route = sizeClass == .regular ? .thisDevice : nil
                household = household == nil ? .sample() : nil
            }
            .foregroundStyle(PurelineStyle.accent)
            .accessibilityIdentifier("pureline.home.demo")
        } footer: {
            if household == nil {
                Text(PurelineL10n.text("A demo with sample people, only in this test version. It does not change the filtering."))
            }
        }
    }

    private var deviceRow: some View {
        let status = PurelineDeviceStatus(coordinator: coordinator, device: device)
        return HStack(spacing: 14) {
            PurelineStatusMark(summary: status.summary, size: 44)
            VStack(alignment: .leading, spacing: 2) {
                Text(status.title).font(.headline).foregroundStyle(Color(uiColor: .label))
                    .accessibilityIdentifier("pureline.home.status")
                Text(PurelineL10n.text("This device")).font(.subheadline).foregroundStyle(Color(uiColor: .secondaryLabel))
            }
        }
        .padding(.vertical, 6)
    }

    @ViewBuilder
    private func people(_ household: PurelineHousehold) -> some View {
        Section {
            ForEach(household.members) { member in
                NavigationLink(value: Route.member(member.id)) {
                    HStack(spacing: 14) {
                        PurelineMemberMark(name: member.name)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(member.name).font(.headline).foregroundStyle(Color(uiColor: .label))
                            Text(member.devices.isEmpty ? PurelineL10n.text("No devices yet")
                                 : member.devices.formatted(.list(type: .and)))
                                .font(.subheadline).foregroundStyle(Color(uiColor: .secondaryLabel))
                        }
                        Spacer(minLength: 8)
                        PurelineLevelBadge(member.level)
                    }
                }
                .listRowBackground(selection(.member(member.id)))
                .accessibilityIdentifier("pureline.home.member")
            }
        } header: {
            Text(PurelineL10n.text("People"))
        } footer: {
            Text(PurelineL10n.text("Sample data. These choices do not change the filtering."))
        }
        ForEach(household.requests) { request in
            Section {
                HStack(alignment: .top, spacing: 12) {
                    PurelineItemIcon(source: request.bundleID.map { .app(bundleID: $0) }, name: request.app)
                    VStack(alignment: .leading, spacing: 4) {
                    Text(String(format: PurelineL10n.text("%1$@ asks to open %2$@"),
                                household.member(request.memberID)?.name ?? "", request.app))
                        .font(.headline)
                    Text(String(format: PurelineL10n.text("Pictures inside %@ are not filtered."), request.app))
                        .font(.subheadline).foregroundStyle(Color(uiColor: .secondaryLabel))
                    }
                }
                Button(PurelineL10n.text("Approve")) { household.resolve(request, approved: true) }
                    // Sidebar lists draw plain buttons in the label color.
                    .foregroundStyle(PurelineStyle.accent)
                    .accessibilityIdentifier("pureline.home.approve")
                Button(PurelineL10n.text("Do not approve"), role: .destructive) {
                    household.resolve(request, approved: false)
                }
            }
        }
    }

    @ViewBuilder
    private var detail: some View {
        switch route {
        case .member(let id):
            if let household { PurelineMemberView(household: household, memberID: id) }
        case .thisDevice, nil:
            PurelineDeviceView(coordinator: coordinator, onLocalConnect: onLocalConnect,
                               onDisconnect: onDisconnect, localPreflightBusy: localPreflightBusy, tools: tools,
                               settings: settings)
        }
    }
}
