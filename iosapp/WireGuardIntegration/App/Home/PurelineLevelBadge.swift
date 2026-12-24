import SwiftUI

/// Colored tag for a filtering level. The word is always shown, so the color
/// only speeds up recognition and is never the sole carrier of meaning.
struct PurelineLevelBadge: View {
    let access: PurelineAppAccess

    init(_ access: PurelineAppAccess) { self.access = access }
    init(_ level: PurelineFilterLevel) { access = level.access }

    var body: some View {
        Text(access.title)
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(Self.color(access, fill: false))
            .padding(.horizontal, 11)
            .padding(.vertical, 4)
            .background(Self.color(access, fill: true), in: .capsule)
    }

    private static func color(_ access: PurelineAppAccess, fill: Bool) -> Color {
        // (light fill, light text, dark fill, dark text)
        let shades: (UInt32, UInt32, UInt32, UInt32) = switch access {
        case .unfiltered: (0xE1E4E6, 0x454B50, 0x3A3D40, 0xD3D7DA)
        case .low: (0xFFE0B8, 0x7A4300, 0x4F3312, 0xFFC788)
        case .medium: (0xEBEDA6, 0x505400, 0x40430F, 0xDDE27E)
        case .high: (0xBFE6CF, 0x0F5134, 0x174630, 0x93E0B6)
        case .blocked: (0xF9D3CF, 0x8E1F17, 0x54211D, 0xFFB0A8)
        }
        return Color(uiColor: UIColor { traits in
            let dark = traits.userInterfaceStyle == .dark
            let hex = fill ? (dark ? shades.2 : shades.0) : (dark ? shades.3 : shades.1)
            return UIColor(red: CGFloat(hex >> 16 & 0xFF) / 255, green: CGFloat(hex >> 8 & 0xFF) / 255,
                           blue: CGFloat(hex & 0xFF) / 255, alpha: 1)
        })
    }
}
