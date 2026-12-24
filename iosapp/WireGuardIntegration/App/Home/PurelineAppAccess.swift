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

enum PurelineFilterLevel: String, CaseIterable, Identifiable {
    case low, medium, high
    var id: Self { self }
    var access: PurelineAppAccess {
        switch self {
        case .low: .low
        case .medium: .medium
        case .high: .high
        }
    }
    var title: String { access.title }
    var detail: String {
        switch self {
        case .low: PurelineL10n.text("Hides exposed content")
        case .medium: PurelineL10n.text("Also hides immodest clothing")
        case .high: PurelineL10n.text("Hides every picture of a woman")
        }
    }
}
