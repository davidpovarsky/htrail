import SwiftUI

enum PurelineStyle {
    /// Deep green on light, lifted on dark so it keeps text contrast in both.
    static let accent = Color(light: 0x1F5C4A, dark: 0x73C7A6)
    /// Drawn on top of the accent color.
    static let onAccent = Color(light: 0xFFFFFF, dark: 0x000000)
}

extension Color {
    init(light: UInt32, dark: UInt32) {
        func parts(_ hex: UInt32) -> (CGFloat, CGFloat, CGFloat) {
            (CGFloat(hex >> 16 & 0xFF) / 255, CGFloat(hex >> 8 & 0xFF) / 255, CGFloat(hex & 0xFF) / 255)
        }
        #if canImport(UIKit)
        self.init(uiColor: UIColor { traits in
            let (r, g, b) = parts(traits.userInterfaceStyle == .dark ? dark : light)
            return UIColor(red: r, green: g, blue: b, alpha: 1)
        })
        #else
        self.init(nsColor: NSColor(name: nil) { appearance in
            let (r, g, b) = parts(appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua ? dark : light)
            return NSColor(srgbRed: r, green: g, blue: b, alpha: 1)
        })
        #endif
    }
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
            .foregroundStyle(summary.state == .on ? PurelineStyle.onAccent : foreground)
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
