#if canImport(ScreenCaptureKit) && !PURELINE_REMOTE_BUILD
import Foundation
import UserNotifications
#if PURELINE_SCREEN_TIME
import FamilyControls
import ManagedSettings
#endif

/// What happens when a check finds a picture. An iOS app cannot draw over
/// another app, so the only real cover is a Screen Time shield.
@MainActor
protocol ScreenCheckCover {
    var coversScreen: Bool { get }
    func authorize() async throws
    func show()
    func hide()
}

@MainActor
enum ScreenCheckCoverFactory {
    static func make() -> any ScreenCheckCover {
        #if PURELINE_SCREEN_TIME
        return ScreenTimeCover()
        #else
        return NotificationCover()
        #endif
    }

    /// The shield outlives the app. If the app ended while covering, opening it
    /// again must free the other apps.
    static func removeLeftoverCover() {
        #if PURELINE_SCREEN_TIME
        ScreenTimeCover().hide()
        #endif
    }
}

/// Reports a finding without hiding it. Used until Apple grants the Family
/// Controls distribution entitlement, which a TestFlight build needs before it
/// may shield apps.
@MainActor
final class NotificationCover: ScreenCheckCover {
    private static let identifier = "pureline.screen-check.finding"
    let coversScreen = false

    func authorize() async throws {
        // Declining only removes the banner; the measurements still work.
        _ = try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert])
    }

    func show() {
        let content = UNMutableNotificationContent()
        content.title = PurelineL10n.text("Screen check")
        content.body = PurelineL10n.text("A picture that should be filtered is on the screen.")
        UNUserNotificationCenter.current().add(
            UNNotificationRequest(identifier: Self.identifier, content: content, trigger: nil))
    }

    func hide() {
        UNUserNotificationCenter.current().removeDeliveredNotifications(withIdentifiers: [Self.identifier])
    }
}

#if PURELINE_SCREEN_TIME
/// Shields every app category for the cover period. Requires the
/// com.apple.developer.family-controls entitlement.
@MainActor
final class ScreenTimeCover: ScreenCheckCover {
    private let store = ManagedSettingsStore(named: .init("pureline.screen-check"))
    let coversScreen = true

    func authorize() async throws {
        try await AuthorizationCenter.shared.requestAuthorization(for: .individual)
        // A crash while covered would otherwise leave every app shielded.
        hide()
    }

    func show() {
        store.shield.applicationCategories = .all()
        store.shield.webDomainCategories = .all()
    }

    func hide() { store.clearAllSettings() }
}
#endif
#endif
