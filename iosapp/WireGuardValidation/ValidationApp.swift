import SwiftUI

@main
struct PurelineWireGuardValidationApp: App {
    var body: some Scene {
        WindowGroup {
            #if DEBUG
            if UserDefaults.standard.bool(forKey: "purelineHome") {
                PurelineHomeView(coordinator: .shared, household: .launchSample(),
                                 offersDemo: UserDefaults.standard.bool(forKey: "purelineDemo")) {
                    PurelineConnectionView(title: PurelineL10n.text("Connection settings"))
                }
            } else {
                NavigationStack {
                    if UserDefaults.standard.bool(forKey: "purelineLab") {
                        PurelineFilteringLabView()
                    } else {
                        PurelineWireGuardView()
                    }
                }
            }
            #else
            NavigationStack { PurelineWireGuardView() }
            #endif
        }
    }
}
