#if canImport(ScreenCaptureKit) && !PURELINE_REMOTE_BUILD
import SwiftUI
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
/// Shields the apps the person chose, for the cover period. iOS does not say
/// which app is on the screen, so the chosen apps are covered together and all
/// others stay free. Requires the com.apple.developer.family-controls entitlement.
@MainActor
final class ScreenTimeCover: ScreenCheckCover {
    private let store = ManagedSettingsStore(named: .init("pureline.screen-check"))
    let coversScreen = true

    // Authorization belongs to the app, even though the shield and the removal rule use separate stores.
    static func authorizeApps() async throws {
        try await AuthorizationCenter.shared.requestAuthorization(for: PurelineDevice.shared.locked ? .child : .individual)
    }

    func authorize() async throws {
        try await ScreenTimeCover.authorizeApps()
        // A crash while covered would otherwise leave every app shielded.
        hide()
    }

    func show() {
        let chosen = ScreenCheckCoveredApps.shared.selection
        store.shield.applications = chosen.applicationTokens
        store.shield.webDomains = chosen.webDomainTokens
        // Apple does not document what an empty category set covers, so no category
        // rule is set at all when only single apps were chosen.
        let categories = chosen.categoryTokens
        store.shield.applicationCategories = categories.isEmpty ? nil : .specific(categories)
        store.shield.webDomainCategories = categories.isEmpty ? nil : .specific(categories)
    }

    func hide() { store.clearAllSettings() }
}

/// The apps that may be covered. The system hands over opaque tokens, never names.
@MainActor
final class ScreenCheckCoveredApps: ObservableObject {
    static let shared = ScreenCheckCoveredApps()
    private static let key = "pureline.screen-check.covered-apps"

    @Published var selection: FamilyActivitySelection {
        didSet { UserDefaults.standard.set(try? JSONEncoder().encode(selection), forKey: Self.key) }
    }

    var isEmpty: Bool {
        selection.applicationTokens.isEmpty && selection.categoryTokens.isEmpty && selection.webDomainTokens.isEmpty
    }

    private init() {
        selection = UserDefaults.standard.data(forKey: Self.key)
            .flatMap { try? JSONDecoder().decode(FamilyActivitySelection.self, from: $0) } ?? FamilyActivitySelection()
    }
}

struct ScreenCheckCoveredAppsButton: View {
    @ObservedObject private var apps = ScreenCheckCoveredApps.shared
    @State private var isChoosing = false

    var body: some View {
        Button(PurelineL10n.text("Choose apps to cover"), systemImage: "square.grid.2x2") {
            Task {
                // The picker is empty without this permission.
                try? await ScreenTimeCover.authorizeApps()
                isChoosing = true
            }
        }
        .familyActivityPicker(isPresented: $isChoosing, selection: $apps.selection)
        if apps.isEmpty {
            Text(PurelineL10n.text("Choose at least one app before you start. Other apps are never covered."))
                .font(.footnote).foregroundStyle(.secondary)
        }
    }
}
#endif
#endif
