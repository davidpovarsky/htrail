import Foundation
import ImageFilterCore

/// Policy for the screen check. It follows the saved on-device policy when that
/// policy can judge a picture, and otherwise uses the built-in one: starting the
/// check is an explicit choice, separate from the on-device VPN filter, so a
/// missing, outdated or switched-off VPN policy must not stop it. Nothing saved
/// is changed here.
nonisolated struct PurelineScreenCheckPolicy: Equatable, Sendable {
    let configuration: PurelineFilterConfiguration
    let usesBuiltIn: Bool
    /// Why the saved policy was not used; technical, for diagnostics only.
    let reason: String?

    static func resolve(from store: PurelineFilterConfigurationStore) -> Self {
        do { return resolve(saved: try store.loadActive().configuration) }
        catch { return builtIn(because: String(describing: error)) }
    }

    static func resolve(saved: PurelineFilterConfiguration) -> Self {
        var configuration = saved
        configuration.enabled = true
        // Older builds could save rules that an enabled policy no longer allows.
        if let error = PurelineFilterConfigurationValidator.validate(configuration).first {
            return builtIn(because: error.description)
        }
        // With no model the classifier approves everything without looking.
        guard configuration.models.mobileCLIP2 || configuration.models.nudeNet else {
            return builtIn(because: "models: none enabled")
        }
        return Self(configuration: forScreens(configuration), usesBuiltIn: false, reason: nil)
    }

    private static func builtIn(because reason: String) -> Self {
        Self(configuration: forScreens(.builtIn), usesBuiltIn: true, reason: reason)
    }

    /// The whole-image fallback asks "woman or man?" even when no person was
    /// found. On text and icons the model is rightly unsure, and being unsure
    /// (`uncertainMinScore`) blocks, so ordinary screens were blocked.
    private static func forScreens(_ configuration: PurelineFilterConfiguration) -> PurelineFilterConfiguration {
        var configuration = configuration
        configuration.personDetection.useWholeImageFallback = false
        return configuration
    }
}
