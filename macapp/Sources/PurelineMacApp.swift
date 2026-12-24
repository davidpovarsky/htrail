import SwiftUI

@main
struct PurelineMacApp: App {
    @StateObject private var coordinator: PurelineVPNCoordinator
    @State private var device: MacDevice

    init() {
        let coordinator = PurelineVPNCoordinator.shared
        let device = MacDevice(coordinator: coordinator)
        #if DEBUG
        if coordinator.previewName != nil {
            let settings = UserDefaults.standard
            device.preview(level: settings.string(forKey: "purelinePreviewLevel"),
                           trusted: !settings.bool(forKey: "purelinePreviewUntrusted"))
        }
        #endif
        #if DEBUG && PURELINE_LIMITED_ROUTES
        LimitedTestRun.start(coordinator, device)
        #endif
        _coordinator = StateObject(wrappedValue: coordinator)
        _device = State(initialValue: device)
    }

    var body: some Scene {
        Window("Pureline", id: "main") {
            MacHomeView(coordinator: coordinator, device: device)
                .frame(width: 420)
                .fixedSize(horizontal: false, vertical: true)
        }
        .windowResizability(.contentSize)
        .commands { CommandGroup(replacing: .newItem) {} }

        MenuBarExtra {
            MacMenu(coordinator: coordinator, device: device)
        } label: {
            let status = MacStatus(coordinator: coordinator, device: device)
            Image(systemName: status.summary.state == .on ? "checkmark.shield.fill"
                  : [.failed, .unconfirmed].contains(status.summary.state) ? "exclamationmark.shield" : "shield")
                .accessibilityLabel(status.title)
        }
    }
}

extension MacStatus {
    @MainActor init(coordinator: PurelineVPNCoordinator, device: MacDevice) {
        self.init(summary: coordinator.deviceSummary, access: device.device?.access,
                  // A connection file has no certificate here; its approval is handled by hand.
                  trusted: device.certificateTrusted || device.membership == nil, removed: device.removedElsewhere)
    }
}

struct MacMenu: View {
    @ObservedObject var coordinator: PurelineVPNCoordinator
    let device: MacDevice
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        Text(MacStatus(coordinator: coordinator, device: device).title)
        Divider()
        // Turning off asks for confirmation, which belongs in the window.
        if !coordinator.anyActive, !coordinator.busy, coordinator.remoteProfile != nil {
            Button(PurelineL10n.text("Turn filtering on")) { coordinator.requestConnection(.remote) }
        }
        Button(MacL10n.text("menu.open")) {
            openWindow(id: "main")
            NSApp.activate(ignoringOtherApps: true)
        }
        Divider()
        // Quitting only closes this app; the system keeps the connection.
        Button(MacL10n.text("menu.quit")) { NSApp.terminate(nil) }
    }
}
