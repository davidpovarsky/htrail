import SwiftUI

/// One app or website with its icon and level. A menu picker draws its value as
/// plain text only, and a menu inside LabeledContent opens only on the tag, so
/// the whole row is the menu's label.
struct PurelineAccessRow: View {
    let name: String
    let icon: PurelineIconSource?
    @Binding var access: PurelineAppAccess
    let onRemove: () -> Void

    var body: some View {
        Menu {
            Picker(name, selection: $access) {
                ForEach(PurelineAppAccess.allCases) { Text($0.title).tag($0) }
            }
            Button(PurelineL10n.text("Remove from the list"), systemImage: "trash", role: .destructive, action: onRemove)
        } label: {
            HStack(spacing: 12) {
                PurelineItemIcon(source: icon, name: name)
                Text(name).foregroundStyle(Color(uiColor: .label)).multilineTextAlignment(.leading)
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
    }
}
