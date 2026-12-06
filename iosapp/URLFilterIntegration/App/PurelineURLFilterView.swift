import Foundation
import NetworkExtension
import SwiftUI

@MainActor
final class PurelineURLFilterController: ObservableObject {
    enum State: Equatable { case checking, setupRequired, stopped, starting, running, stopping, unavailable }
    @Published private(set) var state: State = .checking
    @Published private(set) var busy = false
    @Published private(set) var error = false
    private let manager = NEURLFilterManager.shared
    private var providerID: String { (Bundle.main.bundleIdentifier ?? "") + ".URLFilter" }

    private func dataset() throws -> PurelineURLFilterDataset {
        // Use the actual embedded extension resource, not a different app-side copy.
        let extensionURL = Bundle.main.bundleURL.appendingPathComponent("Extensions/PurelineURLFilter.appex")
        guard let provider = Bundle(url: extensionURL), provider.bundleIdentifier == providerID else {
            throw PurelineURLFilterSetupError.missingExtension
        }
        #if PURELINE_URL_FILTER_LAB
        let result = try PurelineURLFilterDataset.load(from: provider, providerID: providerID, allowTest: true)
        #else
        let result = try PurelineURLFilterDataset.load(from: provider, providerID: providerID)
        #endif
        guard let config = Bundle.main.object(forInfoDictionaryKey: "NSPIRConfiguration") as? [String: Any],
              let server = config["PIRServerURL"] as? String,
              URL(string: server) == result.policy.pirServerURL,
              let issuer = config["PrivacyPassIssuerURL"] as? String,
              URL(string: issuer) == result.policy.privacyPassIssuerURL else {
            throw PurelineURLFilterSetupError.invalidPolicy
        }
        return result
    }

    func refresh() async {
        guard !busy else { return }
        await readSystem()
    }

    private func readSystem() async {
        #if targetEnvironment(simulator)
        state = .unavailable
        #else
        do {
            try await manager.loadFromPreferences()
            let status = await manager.status
            // An existing system configuration must remain stoppable even if a
            // later app update loses its matching policy.
            if manager.controlProviderBundleIdentifier == providerID && manager.isEnabled {
                switch status {
                case .running:
                    if let value = try? dataset(), manager.pirServerURL == value.policy.pirServerURL,
                       (manager.pirPrivacyPassIssuerURL ?? manager.pirServerURL) == value.policy.privacyPassIssuerURL {
                        state = .running
                    } else { state = .unavailable }
                case .starting: state = .starting
                case .stopping: state = .stopping
                default: state = .unavailable
                }
            } else {
                state = (try? dataset()) == nil ? .setupRequired : .stopped
            }
        } catch {
            // Missing entitlements or invalid preferences must never look active.
            state = .unavailable
        }
        #endif
    }

    func enable(token: String) async {
        guard !busy else { return }
        busy = true; error = false
        defer { busy = false }
        #if targetEnvironment(simulator)
        state = .unavailable
        #else
        do {
            let value = try dataset()
            guard !token.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
                  token.utf8.count <= 8192 else { throw PurelineURLFilterSetupError.missingToken }
            try await manager.loadFromPreferences()
            try manager.setConfiguration(pirServerURL: value.policy.pirServerURL,
                                         pirPrivacyPassIssuerURL: value.policy.privacyPassIssuerURL,
                                         pirAuthenticationToken: token,
                                         controlProviderBundleIdentifier: providerID)
            manager.localizedDescription = "Pureline URL Filter"
            manager.prefilterFetchInterval = 3600
            manager.shouldFailClosed = true
            manager.isEnabled = true
            do { try await manager.saveToPreferences() }
            catch NEURLFilterManager.Error.configurationUnchanged {}
            await readSystem()
        } catch { self.error = true; await readSystem() }
        #endif
    }

    func disable() async {
        guard !busy else { return }
        busy = true; error = false
        defer { busy = false }
        #if !targetEnvironment(simulator)
        do {
            try await manager.loadFromPreferences()
            guard manager.controlProviderBundleIdentifier == providerID else {
                await readSystem(); return
            }
            manager.isEnabled = false
            do { try await manager.saveToPreferences() }
            catch NEURLFilterManager.Error.configurationUnchanged {}
            await readSystem()
        } catch { self.error = true; await readSystem() }
        #endif
    }

    func observe() async {
        await refresh()
        #if !targetEnvironment(simulator)
        for await _ in manager.handleStatusChange() {
            if Task.isCancelled { break }
            await refresh()
        }
        #endif
    }
}

struct PurelineURLFilterView: View {
    @StateObject private var controller = PurelineURLFilterController()
    @State private var token = ""
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.locale) private var locale
    private func l(_ en: String, _ he: String) -> String {
        locale.language.languageCode?.identifier == "he" ? he : en
    }
    private var statusText: String {
        switch controller.state {
        case .checking: l("Checking system status…", "בודק את מצב המערכת…")
        case .setupRequired: l("Registered PIR service and policy required", "נדרשים שרת PIR רשום ומדיניות")
        case .stopped: l("Off", "כבוי")
        case .starting: l("Starting…", "מופעל…")
        case .running: l("System URL filter running", "מסנן הכתובות של המערכת פועל")
        case .stopping: l("Stopping…", "מופסק…")
        case .unavailable: l("URL filter could not be verified", "לא ניתן לאמת את מסנן הכתובות")
        }
    }
    var body: some View {
        Form {
            Section(l("Apple URL filtering", "סינון כתובות של Apple")) {
                Label(statusText, systemImage: controller.state == .running ? "checkmark.shield" : "shield")
                    .accessibilityIdentifier("pureline.urlfilter.status")
                Text(l("Blocks listed full URLs in supported networking APIs, without replacing HTTPS certificates.",
                       "חוסם כתובות מלאות ברשימה בממשקי הרשת הנתמכים, ללא החלפת תעודות HTTPS."))
                    .font(.footnote).foregroundStyle(.secondary)
            }
            if controller.state == .stopped {
                Section {
                    SecureField(l("PIR authentication token", "אסימון אימות PIR"), text: $token)
                        .textContentType(.password).autocorrectionDisabled()
                    Button(l("Enable URL filter", "הפעל סינון כתובות")) {
                        let value = token; token = ""
                        Task { await controller.enable(token: value) }
                    }
                    .disabled(controller.busy || token.isEmpty)
                } header: {
                    Text(l("Activation", "הפעלה"))
                } footer: {
                    Text(l("If the configured filter cannot decide, its fail-closed policy may block requests.", "אם המסנן אינו מצליח להכריע, מדיניות חסימה בעת כשל עשויה לחסום בקשות."))
                }
            }
            if controller.state == .running || controller.state == .starting || controller.state == .unavailable {
                Button(l("Disable URL filter", "כבה סינון כתובות"), role: .destructive) {
                    token = ""; Task { await controller.disable() }
                }.disabled(controller.busy)
            }
            if controller.error {
                Text(l("The system rejected the operation. Check signing, registration and service availability.", "המערכת דחתה את הפעולה. יש לבדוק חתימה, רישום וזמינות השרת."))
                    .foregroundStyle(.red)
            }
            Section(l("Coverage", "היקף הסינון")) {
                Text(l("URL filtering is separate from AI image inspection and does not decrypt or blur images. Apps with custom networking may not participate. The existing VPN is unchanged.", "סינון כתובות נפרד מסינון התמונות באמצעות AI, ואינו מפענח או מטשטש תמונות. אפליקציות עם מנגנון רשת עצמאי עשויות שלא להשתתף. ה־VPN הקיים אינו משתנה."))
                    .font(.footnote)
                Button(l("Refresh status", "רענן מצב")) { Task { await controller.refresh() } }
                    .disabled(controller.busy)
            }
        }
        .navigationTitle(l("URL filtering", "סינון כתובות"))
        .task { await controller.observe() }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { Task { await controller.refresh() } }
        }
        .onDisappear { token = "" }
    }
}
