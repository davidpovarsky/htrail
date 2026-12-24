import SwiftUI

/// Two plain menus, one to sort and one to filter, above the lists they change.
struct PurelineListOptionsBar: View {
    @Binding var options: PurelineListOptions

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 10) { sortMenu; filterMenu; Spacer(minLength: 0) }
            VStack(alignment: .leading, spacing: 10) { sortMenu; filterMenu }
        }
        // Otherwise a tap anywhere in the row would open both menus.
        .buttonStyle(.borderless)
        if options.isFiltering {
            HStack {
                Text(String(format: PurelineL10n.text("Showing only: %@"), options.summary))
                    .font(.subheadline).foregroundStyle(.secondary)
                    .accessibilityIdentifier("pureline.list.summary")
                Spacer(minLength: 8)
                Button(PurelineL10n.text("Show everything")) { options.clearFilters() }
                    .buttonStyle(.borderless)
                    .accessibilityIdentifier("pureline.list.clear")
            }
        }
    }

    private var sortMenu: some View {
        Menu {
            Picker(PurelineL10n.text("Sort by"), selection: $options.order) {
                ForEach(PurelineListOptions.Order.allCases) { Text($0.title).tag($0) }
            }
        } label: {
            chip("arrow.up.arrow.down", options.order.title, active: false)
        }
        .accessibilityLabel(String(format: PurelineL10n.text("Sort: %@"), options.order.title))
        .accessibilityIdentifier("pureline.list.sort")
    }

    private var filterMenu: some View {
        Menu {
            choice("Apps or websites", $options.kind, PurelineListOptions.Kind.allCases, \.title)
            choice("Type of content", $options.type, PurelineContentType.allCases, \.title)
            choice("Filtering level", $options.access, PurelineAppAccess.allCases, \.title)
            choice("Date added", $options.added, PurelineListOptions.Period.allCases, \.title)
            choice("Last change", $options.changed, PurelineListOptions.Period.allCases, \.title)
        } label: {
            chip("line.3.horizontal.decrease", PurelineL10n.text("Show only…"), active: options.isFiltering)
        }
        .accessibilityIdentifier("pureline.list.filter")
    }

    private func choice<Value: Hashable>(_ title: String, _ selection: Binding<Value?>, _ values: [Value],
                                         _ name: KeyPath<Value, String>) -> some View {
        Picker(PurelineL10n.text(title), selection: selection) {
            Text(PurelineL10n.text("Everything")).tag(Value?.none)
            ForEach(values, id: \.self) { Text($0[keyPath: name]).tag(Value?.some($0)) }
        }
        .pickerStyle(.menu)
    }

    private func chip(_ symbol: String, _ title: String, active: Bool) -> some View {
        Label(title, systemImage: symbol)
            .font(.subheadline.weight(.medium))
            .lineLimit(1)
            .foregroundStyle(active ? Color(uiColor: .systemBackground) : PurelineStyle.accent)
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            .background(active ? PurelineStyle.accent : PurelineStyle.accent.opacity(0.14), in: .capsule)
    }
}
