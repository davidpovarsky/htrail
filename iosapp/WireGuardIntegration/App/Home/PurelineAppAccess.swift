import Foundation

/// What one app may do: a level of its own, no filtering at all, or blocked.
enum PurelineAppAccess: String, CaseIterable, Identifiable {
    case high, medium, low, unfiltered, blocked
    var id: Self { self }
    var title: String {
        switch self {
        case .high: PurelineL10n.text("High")
        case .medium: PurelineL10n.text("Medium")
        case .low: PurelineL10n.text("Low")
        case .unfiltered: PurelineL10n.text("No filtering")
        case .blocked: PurelineL10n.text("Blocked")
        }
    }
}
