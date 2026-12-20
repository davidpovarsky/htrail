import AppIntents
import Core
import FeedbackUI
import Foundation
import SwiftUI
import UIKit
import iTorahShortcutsActions
import iTorahShortcutsKit

@MainActor
extension PurelineVPNCoordinator {
    var supportStatus: PurelineSupportStatus {
        guard previewName == nil, refreshedAt != nil else { return .unavailable }
        switch phase {
        case .failed: return .failed
        case .disconnected: return .disconnected
        case .connecting, .reconnecting, .disconnecting: return .transitioning
        case .connected:
            switch filtering {
            case .off: return .connectedUnverified
            case .checking: return .checking
            case .unavailable, .localPending: return .unavailable
            case .localPolicyApplied: return .localPolicyApplied
            case .remoteReady: return .serverReady
            }
        }
    }
}

@MainActor
final class PurelineHostKits: HostDiagnosticsAdapter {
    static let shared = PurelineHostKits()
    static let statusKey = "pureline.shortcuts.allowStatus"
    let privacy: DiagnosticsPrivacy
    private let build: UInt32

    private init() {
        let number = UInt32(Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "") ?? 0
        build = number
        #if DEBUG
        let environment = DiagnosticScope.Environment.debug
        #else
        let environment = DiagnosticScope.Environment.production
        #endif
        privacy = DiagnosticsPrivacy(scope: .init(application: .pureline, environment: environment, build: number))
    }

    func snapshot() -> HostDiagnosticsSnapshot {
        let os = ProcessInfo.processInfo.operatingSystemVersion
        return .init(os: .init(major: UInt16(clamping: os.majorVersion),
                               minor: UInt16(clamping: os.minorVersion),
                               patch: UInt16(clamping: os.patchVersion)), build: build,
                     sdkPins: [HostDiagnosticsSnapshot.SDKPin(sdk: .diagnosticsKit,
                         revision: "29335fb9fc8cb86fb0b56ba21c62a9b1415963a5")].compactMap { $0 })
    }

    func report(_ component: DiagnosticEvent.Component, as result: DiagnosticsPrivacy.OperationResult) {
        guard let operation = privacy.beginOperation(component) else { return }
        privacy.endOperation(operation, as: result)
    }
}

struct PurelineSupportSheet: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.locale) private var locale
    @AppStorage(PurelineHostKits.statusKey) private var allowStatus = false
    private let kits = PurelineHostKits.shared

    var body: some View {
        let he = locale.language.languageCode?.identifier == "he"
        NavigationStack {
            Form {
                Section { DiagnosticsControls(privacy: kits.privacy, hostAdapter: kits) }
                Section {
                    Toggle(he ? "קריאת מצב דרך קיצורים" : "Read status in Shortcuts", isOn: $allowStatus)
                        .accessibilityIdentifier("pureline.shortcuts.status")
                }
            }
            .navigationTitle(he ? "אבחון וקיצורים" : "Diagnostics and Shortcuts")
            .toolbar { Button(PurelineL10n.text("Done")) { dismiss() } }
        }
    }
}

/// No app-group access, profile refresh, networking or changes to the tunnel.
struct PurelineReadStatusIntent: AppIntent {
    static let title: LocalizedStringResource = "Read Pureline Status"
    static let authenticationPolicy: IntentAuthenticationPolicy = .requiresLocalDeviceAuthentication
    static var supportedModes: IntentModes { .foreground(.immediate) }

    @MainActor
    func perform() async throws -> some IntentResult & ReturnsValue<String> {
        let owner = PurelineVPNCoordinator.shared
        func allowed() -> Bool {
            PurelineSupportStatus.permitsRead(
                enabled: UserDefaults.standard.bool(forKey: PurelineHostKits.statusKey),
                preview: owner.previewName != nil, active: UIApplication.shared.applicationState == .active,
                age: owner.refreshedAt.map { -$0.timeIntervalSinceNow })
        }
        guard allowed() else { throw PurelineReadError.unavailable }
        try await requestConfirmation(actionName: .continue, dialog: "Share current Pureline status with Shortcuts?")
        try Task.checkCancellation()
        guard allowed() else { throw PurelineReadError.unavailable }
        let value = owner.supportStatus.rawValue
        let encoded = try JSONEncoder().encode(["type": "text", "text": value])
        let native = String(decoding: encoded, as: UTF8.self)
        let spec = try NativeValueSpec.parse(native)
        guard spec.count == 1, spec[0].text == value else { throw PurelineReadError.unavailable }
        var payload = BridgePayload()
        payload.text = value
        payload.json = native
        try payload.validate()
        return .result(value: String(decoding: try JSONEncoder().encode(payload), as: UTF8.self))
    }
}

private enum PurelineReadError: LocalizedError {
    case unavailable
    var errorDescription: String? { PurelineL10n.text("Status unavailable") }
}
