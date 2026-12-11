import Foundation

/// The downstream connection interface uses its own table so upstream
/// translations and protocol identifiers remain unchanged. Bundle language
/// selection also gives SwiftUI the system's native Hebrew RTL behavior.
enum PurelineL10n {
    static func text(_ key: String) -> String {
        NSLocalizedString(key, tableName: "Pureline", bundle: .main,
                          value: key, comment: "")
    }
}
