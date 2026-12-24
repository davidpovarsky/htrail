import SwiftUI
import HTTrailCore

/// Entry point that compiles in every edition and SDK. It adds nothing where
/// the system or the edition cannot check the screen.
struct ScreenCheckToolbarLink: View {
    var body: some View {
        #if canImport(ScreenCaptureKit) && !PURELINE_REMOTE_BUILD
        if #available(iOS 27.0, *) {
            NavigationLink { ScreenCheckView() } label: {
                Label(PurelineL10n.text("Screen check"), systemImage: "rectangle.dashed.badge.record")
            }
            .accessibilityIdentifier("pureline.screen-check.open")
        }
        #endif
    }
}

#if canImport(ScreenCaptureKit) && !PURELINE_REMOTE_BUILD
@available(iOS 27.0, *)
struct ScreenCheckView: View {
    @ObservedObject private var controller = ScreenCheckController.shared
    #if PURELINE_SCREEN_TIME
    @ObservedObject private var coveredApps = ScreenCheckCoveredApps.shared
    private var canStart: Bool { !coveredApps.isEmpty }
    #else
    private let canStart = true
    #endif

    var body: some View {
        Form {
            Section {
                switch controller.phase {
                case .idle, .failed:
                    #if PURELINE_SCREEN_TIME
                    ScreenCheckCoveredAppsButton()
                    #endif
                    Button(PurelineL10n.text("Start screen check"), systemImage: "play.fill") {
                        Task { await controller.start() }
                    }
                    .disabled(!canStart)
                    .accessibilityIdentifier("pureline.screen-check.start")
                case .preparing, .choosing:
                    HStack { ProgressView(); Text(PurelineL10n.text("Preparing…")) }
                case .running:
                    Button(PurelineL10n.text("Stop screen check"), systemImage: "stop.fill", role: .destructive) {
                        controller.stop()
                    }
                    .accessibilityIdentifier("pureline.screen-check.stop")
                }
                if case .failed(let failure) = controller.phase {
                    Label(failure.message, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.red)
                    DisclosureGroup(PurelineL10n.text("Technical details")) {
                        Text(failure.detail).font(.footnote).textSelection(.enabled)
                    }
                }
            } header: {
                Text(PurelineL10n.text("Experimental"))
            } footer: {
                VStack(alignment: .leading, spacing: 6) {
                    Text(PurelineL10n.text("Checks the pictures you see in other apps, on this device only. The screen is not recorded, saved or sent."))
                    if controller.usesBuiltInPolicy {
                        Text(PurelineL10n.text("The saved filter settings do not fit this version, so the default settings are used."))
                    }
                    if !controller.coversScreen {
                        Text(PurelineL10n.text("This version only notifies you and measures. It does not hide the picture yet."))
                    }
                }
            }

            if let session = controller.session {
                Section(PurelineL10n.text("Measurements")) {
                    row("Running time", Duration.seconds(controller.elapsed).formatted(.time(pattern: .hourMinuteSecond)))
                    row("Screens checked", session.checked.formatted())
                    row("Pictures found", session.blocked.formatted())
                    row("Found only in a closer look", session.blockedInDetail.formatted())
                    row("Checks that did not finish", session.incomplete.formatted())
                    row("Unchanged screens skipped", session.skippedUnchanged.formatted())
                    row("Typical time to decide", seconds(session.medianDelay))
                    row("Slow time to decide", seconds(session.slowDelay))
                    row("Battery use per hour", controller.batteryPerHour.map {
                        ($0 / 100).formatted(.percent.precision(.fractionLength(0...1)))
                    } ?? PurelineL10n.text("After 10 minutes, not charging"))
                    if let finding = controller.lastFinding {
                        row("Last finding", finding)
                    }
                    if !controller.lastReasons.isEmpty {
                        row("Last unfinished check", controller.lastReasons.joined(separator: ", "))
                    }
                }
            }
        }
        .navigationTitle(PurelineL10n.text("Screen check"))
        .navigationBarTitleDisplayMode(.inline)
    }

    private func row(_ title: String, _ value: String) -> some View {
        LabeledContent(PurelineL10n.text(title), value: value)
    }

    private func seconds(_ value: TimeInterval?) -> String {
        guard let value else { return "—" }
        return Duration.seconds(value).formatted(.units(allowed: [.seconds], width: .abbreviated, fractionalPart: .show(length: 1)))
    }
}
#endif
