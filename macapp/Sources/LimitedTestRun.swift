#if DEBUG && PURELINE_LIMITED_ROUTES
import Foundation

/// Drives the real join, connect and leave without a keyboard, for a remote Mac.
/// Launch arguments: `-purelineTestCode CODE` joins and connects, `-purelineTestLeave YES` leaves.
@MainActor
enum LimitedTestRun {
    static func start(_ coordinator: PurelineVPNCoordinator, _ device: PurelineDevice) {
        let settings = UserDefaults.standard
        Task {
            if let code = settings.string(forKey: "purelineTestCode") {
                await device.join(code: code)
                note("joined \(device.membership != nil) level \(device.device?.level ?? "-") error \(device.error ?? "-")")
                guard device.membership != nil else { return }
                note("connected \(await coordinator.connect(.remote)) error \(coordinator.error ?? "-")")
                for _ in 0..<6 {
                    try? await Task.sleep(for: .seconds(5))
                    note("on screen: \(PurelineDeviceStatus(coordinator: coordinator, device: device).title)")
                }
            } else if settings.bool(forKey: "purelineTestLeave") {
                await device.leave()
                note("left \(device.membership == nil) active \(coordinator.anyActive) error \(device.error ?? "-")")
            }
        }
    }

    private static func note(_ text: String) { print(text); fflush(stdout) }
}
#endif
