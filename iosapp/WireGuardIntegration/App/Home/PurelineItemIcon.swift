import SwiftUI

/// The item's own icon, with a quiet placeholder while loading or offline.
struct PurelineItemIcon: View {
    let source: PurelineIconSource?
    let name: String
    @State private var image: UIImage?
    @ScaledMetric(relativeTo: .body) private var size = 32

    var body: some View {
        let side = min(size, 48)
        ZStack {
            if let image {
                Image(uiImage: image).resizable().scaledToFit()
            } else {
                Rectangle().fill(PurelineStyle.accent.opacity(0.14))
                if case .site = source {
                    Image(systemName: "globe").foregroundStyle(PurelineStyle.accent)
                } else {
                    Text(name.prefix(1)).font(.headline).foregroundStyle(PurelineStyle.accent)
                }
            }
        }
        .frame(width: side, height: side)
        .clipShape(.rect(cornerRadius: side * 0.225))
        .accessibilityHidden(true)
        .task(id: source) {
            image = nil
            if let source { image = await PurelineIconStore.shared.icon(for: source) }
        }
    }
}
