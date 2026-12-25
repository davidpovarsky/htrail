#if os(iOS)
import UIKit

extension AppOpeningArt {
    /// One line comes down both sides of the shield and closes, and then the mark is set in it.
    static var pureline: Self {
        .init(name: "Pureline", launch: .init(opening: 0x1aa6c1), paper: [.init(opening: 0x33d2d4), .init(opening: 0x0079ae)], seconds: 0.9) { canvas in
            let light = AppOpeningCanvas.Fill.gradient([.white, .init(opening: 0xb9e9fb)], from: .init(x: 0, y: 67), to: .init(x: 0, y: 453))
            canvas.group(around: .init(x: 261, y: 260), { .at(scale: 1 + 0.05 * sin(.pi * openingPart($0, 0.5, 0.72))) }) { shield in
                for side in ["M261 88C302 122 352 139 396 143Q411 145 411 160V246C411 338 344 398 261 434",
                             "M261 88C220 122 170 139 126 143Q111 145 111 160V246C111 338 178 398 261 434"] {
                    shield.line(.svg(side), light, width: 38) { openingEase(openingPart($0, 0, 0.56)) }
                }
            }
            canvas.line(.svg("M207 260L249 301L328 218"), light, width: 37) { openingEase(openingPart($0, 0.52, 0.78)) }
        }
    }
}

/// Only tells the opening what opened the app.
final class AppOpeningDelegate: NSObject, UIApplicationDelegate {
    func application(_ application: UIApplication, configurationForConnecting session: UISceneSession,
                     options: UIScene.ConnectionOptions) -> UISceneConfiguration {
        AppOpening.shared.connect(session, options)
    }
}
#endif
