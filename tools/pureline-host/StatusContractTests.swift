import Foundation

// Compile with PurelineSupportStatus.swift. This test never instantiates
// a system VPN manager or accesses the application preferences.
@main
struct StatusContractTests {
    static func main() {
        var checks = 0
        for enabled in [false, true] {
            for preview in [false, true] {
                for active in [false, true] {
                    let ages: [TimeInterval?] = [nil, -.infinity, -1, 0, 29.9, 30, 30.001, .infinity, .nan]
                    for (index, age) in ages.enumerated() {
                        let expected = enabled && !preview && active && [3, 4, 5].contains(index)
                        precondition(PurelineSupportStatus.permitsRead(
                            enabled: enabled, preview: preview, active: active, age: age) == expected)
                        checks += 1
                    }
                }
            }
        }
        let states: [PurelineSupportStatus] = [.disconnected, .transitioning, .connectedUnverified,
            .localPolicyApplied, .serverReady, .failed, .unavailable, .checking]
        precondition(Set(states.map(\.rawValue)).count == 8)
        for foreign in ["", "user", "credentials", "https://example.invalid", "server", "127.0.0.1"] {
            precondition(PurelineSupportStatus(rawValue: foreign) == nil)
        }
        print("PASS \(checks) consent/foreground/freshness cases, 8 states, 6 foreign values rejected")
    }
}
