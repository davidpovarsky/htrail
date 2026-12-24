import Foundation
import Observation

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

/// What happens to a video that contains forbidden parts. The share or number of
/// frames behind each choice belongs to the server, not to this screen.
enum PurelineVideoRule: String, CaseIterable, Identifiable {
    case hideParts, blockAfterSeveral, blockAtFirst
    var id: Self { self }
    var title: String {
        switch self {
        case .hideParts: PurelineL10n.text("Hide only those parts")
        case .blockAfterSeveral: PurelineL10n.text("Block after several parts")
        case .blockAtFirst: PurelineL10n.text("Block at the first part")
        }
    }
}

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

struct PurelineManagedApp: Identifiable, Equatable {
    let name: String
    var access: PurelineAppAccess
    var id: String { name }
}

struct PurelineHouseholdMember: Identifiable, Equatable {
    let id: UUID
    var name: String
    var devices: [String]
    var level: PurelineFilterLevel
    var videoRule = PurelineVideoRule.hideParts
    var apps: [PurelineManagedApp]
}

struct PurelineAppRequest: Identifiable, Equatable {
    let id: UUID
    let memberID: UUID
    let app: String
}

/// People, levels and app choices. The filtering server has one policy for
/// everybody today, so a choice made here would change nothing. Until a customer
/// service exists the household stays nil in shipped builds and the home screen
/// shows this device only; DEBUG builds can load sample data to review the design.
@MainActor @Observable
final class PurelineHousehold {
    var members: [PurelineHouseholdMember]
    private(set) var requests: [PurelineAppRequest]

    init(members: [PurelineHouseholdMember], requests: [PurelineAppRequest] = []) {
        self.members = members
        self.requests = requests
    }

    func member(_ id: UUID) -> PurelineHouseholdMember? { members.first { $0.id == id } }

    func resolve(_ request: PurelineAppRequest, approved: Bool) {
        requests.removeAll { $0.id == request.id }
        guard approved, let member = members.firstIndex(where: { $0.id == request.memberID }) else { return }
        if let app = members[member].apps.firstIndex(where: { $0.name == request.app }) {
            members[member].apps[app].access = .unfiltered
        } else {
            members[member].apps.append(PurelineManagedApp(name: request.app, access: .unfiltered))
        }
    }

    func addMember(named name: String) {
        let name = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty else { return }
        // A new person starts at the strictest level; loosening is a choice.
        members.append(PurelineHouseholdMember(id: UUID(), name: name, devices: [], level: .high, apps: []))
    }

    static func launchSample() -> PurelineHousehold? {
        #if DEBUG
        return UserDefaults.standard.bool(forKey: "purelineHouseholdSample") ? sample() : nil
        #else
        return nil
        #endif
    }

    #if DEBUG
    static func sample() -> PurelineHousehold {
        func apps(_ web: PurelineAppAccess, _ whatsApp: PurelineAppAccess) -> [PurelineManagedApp] {
            [.init(name: "Safari", access: web), .init(name: "Chrome", access: web),
             .init(name: "Mail", access: .unfiltered), .init(name: "WhatsApp", access: whatsApp)]
        }
        let yosef = UUID()
        return PurelineHousehold(members: [
            .init(id: UUID(), name: "אבא", devices: ["iPhone", "Mac"], level: .high, apps: apps(.high, .unfiltered)),
            .init(id: UUID(), name: "אמא", devices: ["iPhone"], level: .medium, apps: apps(.medium, .low)),
            .init(id: yosef, name: "יוסף", devices: ["iPad"], level: .high, apps: apps(.high, .blocked)),
            .init(id: UUID(), name: "שרה", devices: ["PC"], level: .high, apps: apps(.high, .blocked)),
        ], requests: [.init(id: UUID(), memberID: yosef, app: "WhatsApp")])
    }
    #endif
}
