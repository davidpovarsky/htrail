import Foundation

protocol PurelineListedItem {
    var name: String { get }
    var access: PurelineAppAccess { get }
    var type: PurelineContentType { get }
    var addedAt: Date { get }
    var changedAt: Date { get }
}

/// How the lists of apps and websites are ordered and narrowed.
struct PurelineListOptions: Equatable {
    enum Order: String, CaseIterable, Identifiable {
        case added, changed, level, type, name
        var id: Self { self }
        var title: String {
            switch self {
            case .added: PurelineL10n.text("Date added")
            case .changed: PurelineL10n.text("Last change")
            case .level: PurelineL10n.text("Filtering level")
            case .type: PurelineL10n.text("Type of content")
            case .name: PurelineL10n.text("Name")
            }
        }
    }

    enum Kind: String, CaseIterable, Identifiable {
        case apps, sites
        var id: Self { self }
        var title: String { PurelineL10n.text(self == .apps ? "Apps" : "Websites") }
    }

    enum Period: Int, CaseIterable, Identifiable {
        case day = 1, week = 7, month = 30
        var id: Self { self }
        var title: String {
            switch self {
            case .day: PurelineL10n.text("In the last day")
            case .week: PurelineL10n.text("In the last week")
            case .month: PurelineL10n.text("In the last month")
            }
        }
    }

    var order = Order.added
    var kind: Kind?
    var type: PurelineContentType?
    var access: PurelineAppAccess?
    var added: Period?
    var changed: Period?

    var isFiltering: Bool { kind != nil || type != nil || access != nil || added != nil || changed != nil }

    /// The active filters in words, so a short list never looks like the whole list.
    var summary: String {
        [kind?.title, type?.title, access?.title,
         added.map { String(format: PurelineL10n.text("Added: %@"), $0.title) },
         changed.map { String(format: PurelineL10n.text("Changed: %@"), $0.title) }]
            .compactMap(\.self).joined(separator: ", ")
    }

    mutating func clearFilters() { self = PurelineListOptions(order: order) }

    func apply<Item: PurelineListedItem>(to items: [Item], now: Date = .now) -> [Item] {
        func within(_ period: Period?, _ date: Date) -> Bool {
            guard let period else { return true }
            return date >= now.addingTimeInterval(-Double(period.rawValue) * 86_400)
        }
        func rank<Value: CaseIterable & Equatable>(_ value: Value) -> Int {
            Array(Value.allCases).firstIndex(of: value) ?? 0
        }
        return items.filter {
            (type == nil || $0.type == type) && (access == nil || $0.access == access)
                && within(added, $0.addedAt) && within(changed, $0.changedAt)
        }
        .sorted { a, b in
            switch order {
            case .added where a.addedAt != b.addedAt: return a.addedAt > b.addedAt
            case .changed where a.changedAt != b.changedAt: return a.changedAt > b.changedAt
            // The least filtered first: that is what a parent looks for.
            case .level where a.access != b.access: return a.access.openness > b.access.openness
            case .type where a.type != b.type: return rank(a.type) < rank(b.type)
            default: return a.name.localizedStandardCompare(b.name) == .orderedAscending
            }
        }
    }
}
