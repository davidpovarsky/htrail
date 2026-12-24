import SwiftUI

enum PurelineStyle {
    /// Deep green on light, lifted on dark so it keeps text contrast in both.
    static let accent = Color(uiColor: UIColor { traits in
        traits.userInterfaceStyle == .dark
            ? UIColor(red: 0.45, green: 0.78, blue: 0.65, alpha: 1)
            : UIColor(red: 0.122, green: 0.361, blue: 0.290, alpha: 1)
    })
}

/// Round status mark. Meaning is always repeated in the text beside it, so the
/// mark never relies on color alone and stays hidden from VoiceOver.
struct PurelineStatusMark: View {
    let summary: PurelineDeviceSummary
    private let base: CGFloat
    @ScaledMetric private var size: CGFloat

    init(summary: PurelineDeviceSummary, size: CGFloat) {
        self.summary = summary
        base = size
        _size = ScaledMetric(wrappedValue: size, relativeTo: .title)
    }

    var body: some View {
        // Capped: at accessibility sizes the mark must not push out the words.
        let side = min(size, base * 1.5)
        Image(systemName: summary.symbol)
            .font(.system(size: side * 0.45, weight: .semibold))
            .foregroundStyle(summary.state == .on ? Color(uiColor: .systemBackground) : foreground)
            .contentTransition(.symbolEffect(.replace))
            .frame(width: side, height: side)
            .background(summary.state == .on ? PurelineStyle.accent : foreground.opacity(0.16), in: .circle)
            .accessibilityHidden(true)
    }

    private var foreground: Color {
        switch summary.state {
        case .unconfirmed, .failed: .orange
        case .needsSetup, .on: PurelineStyle.accent
        default: .secondary
        }
    }
}

struct PurelineMemberMark: View {
    let name: String
    var body: some View {
        Text(name.prefix(1))
            .font(.headline)
            .foregroundStyle(PurelineStyle.accent)
            .frame(minWidth: 40, minHeight: 40)
            .background(PurelineStyle.accent.opacity(0.14), in: .circle)
            .accessibilityHidden(true)
    }
}
