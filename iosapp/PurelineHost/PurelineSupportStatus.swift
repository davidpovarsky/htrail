import Foundation

/// Public vocabulary for a single foreground query. No associated values,
/// profile names, timestamps, counters or transport details can cross the bridge.
enum PurelineSupportStatus: String, Equatable, Sendable {
    case disconnected, transitioning, connectedUnverified, localPolicyApplied
    case serverReady, failed, unavailable, checking

    static func permitsRead(enabled: Bool, preview: Bool, active: Bool,
                            age: TimeInterval?) -> Bool {
        guard enabled, !preview, active, let age else { return false }
        return (0...30).contains(age)
    }
}
