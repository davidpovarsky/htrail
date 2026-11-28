import SwiftUI

/// Existing advanced links and the small validation host reuse the same
/// connection surface and lifecycle owner as the primary product screen.
struct PurelineWireGuardView: View {
    var body: some View { PurelineConnectionView() }
}
