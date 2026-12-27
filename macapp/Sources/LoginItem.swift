import ServiceManagement

/// While locked, Pureline also opens when the Mac starts, because only the running app brings filtering back.
enum LoginItem {
    static func follow(locked: Bool) {
        let service = SMAppService.mainApp
        // The person can refuse it in System Settings; the lock itself does not depend on it.
        if locked, service.status == .notRegistered { try? service.register() }
        if !locked, service.status == .enabled { try? service.unregister() }
    }
}
