import SwiftUI

@main
struct PurelineMacApp: App {
    @StateObject private var coordinator: PurelineVPNCoordinator
    @State private var device: PurelineDevice

    init() {
        let coordinator = PurelineVPNCoordinator.shared
        let device = PurelineDevice(coordinator: coordinator)
        #if DEBUG
        if coordinator.previewName != nil {
            let settings = UserDefaults.standard
            device.preview(level: settings.string(forKey: "purelinePreviewLevel"),
                           trusted: !settings.bool(forKey: "purelinePreviewUntrusted"),
                           locked: settings.bool(forKey: "purelinePreviewLocked"))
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
                .onChange(of: device.locked, initial: true) { _, locked in
                    if coordinator.previewName == nil { LoginItem.follow(locked: locked) }
                }
        }
        .windowResizability(.contentSize)
        .commands {
            CommandGroup(replacing: .newItem) {}
            // Only the running app brings back a connection somebody stopped.
            if device.locked { CommandGroup(replacing: .appTermination) {} }
        }

        Window(PurelineJoinL10n.text("apps.title"), id: "apps") {
            PurelineUnfilteredAppsView(device: device).frame(minWidth: 400, minHeight: 420)
        }
        .defaultSize(width: 460, height: 640)
        .commandsRemoved()  // it is opened from the main window, and only while it means something

        MenuBarExtra {
            MacMenu(coordinator: coordinator, device: device)
        } label: {
            let status = PurelineDeviceStatus(coordinator: coordinator, device: device)
            Image(systemName: status.summary.state == .on ? "checkmark.shield.fill"
                  : [.failed, .unconfirmed].contains(status.summary.state) ? "exclamationmark.shield" : "shield")
                .accessibilityLabel(status.title)
        }
    }
}

struct MacMenu: View {
    @ObservedObject var coordinator: PurelineVPNCoordinator
    let device: PurelineDevice
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        Text(PurelineDeviceStatus(coordinator: coordinator, device: device).title)
        Divider()
        // Turning off asks for confirmation, which belongs in the window.
        if !coordinator.anyActive, !coordinator.busy, coordinator.remoteProfile != nil {
            Button(PurelineL10n.text("Turn filtering on")) { coordinator.requestConnection(.remote) }
        }
        Button(PurelineJoinL10n.text("menu.open")) {
            openWindow(id: "main")
            NSApp.activate(ignoringOtherApps: true)
        }
        if !device.locked {
            Divider()
            // Quitting only closes this app; the system keeps the connection.
            Button(PurelineJoinL10n.text("menu.quit")) { NSApp.terminate(nil) }
        }
    }
}
