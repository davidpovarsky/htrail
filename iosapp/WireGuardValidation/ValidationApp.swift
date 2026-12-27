import SwiftUI

@main
struct PurelineWireGuardValidationApp: App {
    var body: some Scene {
        WindowGroup {
            #if DEBUG
            if UserDefaults.standard.bool(forKey: "purelineLab") {
                NavigationStack { PurelineFilteringLabView() }
            } else {
                home
            }
            #else
            home
            #endif
        }
    }

    private var home: some View {
        PurelineHomeView(coordinator: .shared, household: .launchSample(),
                         offersDemo: UserDefaults.standard.bool(forKey: "purelineDemo")) {
            PurelineConnectionView()
        }
    }
}
