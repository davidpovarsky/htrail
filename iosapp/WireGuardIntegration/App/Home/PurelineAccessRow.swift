import SwiftUI

/// One app or website with its icon and level. A menu picker draws its value as
/// plain text only, and a menu inside LabeledContent opens only on the tag, so
/// the whole row is the menu's label.
struct PurelineAccessRow: View {
    let name: String
    let icon: PurelineIconSource?
    let detail: String
    @Binding var access: PurelineAppAccess
    @Binding var type: PurelineContentType
    let onRemove: () -> Void

    var body: some View {
        Menu {
            Picker(name, selection: $access) {
                ForEach(PurelineAppAccess.allCases) { Text($0.title).tag($0) }
            }
            Picker(PurelineL10n.text("Type of content"), selection: $type) {
                ForEach(PurelineContentType.allCases) { Text($0.title).tag($0) }
            }
            .pickerStyle(.menu)
            Button(PurelineL10n.text("Remove from the list"), systemImage: "trash", role: .destructive, action: onRemove)
        } label: {
            HStack(spacing: 12) {
                PurelineItemIcon(source: icon, name: name)
                VStack(alignment: .leading, spacing: 2) {
                    Text(name).foregroundStyle(Color(uiColor: .label))
                    Text(detail).font(.caption).foregroundStyle(Color(uiColor: .secondaryLabel))
                }
                .multilineTextAlignment(.leading)
                Spacer(minLength: 8)
                PurelineLevelBadge(access)
                Image(systemName: "chevron.up.chevron.down")
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(Color(uiColor: .secondaryLabel))
            }
            .contentShape(.rect)
        }
        .accessibilityLabel(name)
        .accessibilityValue(access.title)
        .accessibilityHint(detail)
    }
}
