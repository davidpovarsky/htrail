import XCTest

/// The full app opens on the home screen; the focused host opens directly on
/// the connection settings. The same assertions run in both.
@MainActor
func openConnectionSettings(_ app: XCUIApplication) {
    let settings = app.buttons["pureline.device.settings"]
    let preview = app.staticTexts["pureline.connection.preview"]
    let row = app.descendants(matching: .any)["pureline.home.device"].firstMatch
    XCTAssertTrue(row.waitForExistence(timeout: 8) || preview.exists)
    guard !preview.exists else { return }
    if !settings.exists { row.tap() }
    XCTAssertTrue(settings.waitForExistence(timeout: 5))
    for _ in 0..<4 where !settings.isHittable { app.swipeUp() }
    settings.tap()
}

final class PurelineConnectionUITests: XCTestCase {
    override func setUpWithError() throws { continueAfterFailure = false }

    @MainActor
    private func launch(_ state: String, mode: String = "remote") -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["-purelineConnectionPreview", state, "-purelinePreviewMode", mode]
        app.launch()
        openConnectionSettings(app)
        XCTAssertTrue(app.staticTexts["pureline.connection.preview"].waitForExistence(timeout: 20))
        XCTAssertTrue(app.staticTexts["No VPN is running in this preview."].exists)
        return app
    }

    @MainActor
    private func screenshot(_ name: String) {
        let attachment = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        attachment.name = name; attachment.lifetime = .keepAlways
        add(attachment)
    }

    @MainActor
    func testTransitionStatesAreDistinctAndHaveOneCentralControl() {
        let states = [("disconnected", "Disconnected"), ("connecting", "Connecting…"),
                      ("disconnecting", "Disconnecting…"), ("reconnecting", "Reconnecting…")]
        for (state, title) in states {
            let app = launch(state)
            XCTAssertEqual(app.staticTexts["pureline.connection.phase"].label, title)
            XCTAssertEqual(app.buttons.matching(identifier: "pureline.connection.toggle").count, 1)
            XCTAssertFalse(app.staticTexts["pureline.connection.error"].exists)
            screenshot("Pureline-\(state)-UI-preview")
            app.terminate()
        }
    }

    @MainActor
    func testSuccessfulRetryClearsOldOperationError() {
        let app = launch("failed")
        let error = app.staticTexts["pureline.connection.error"]
        if !error.isHittable { app.swipeUp() }
        XCTAssertTrue(error.exists)
        app.swipeDown()
        let toggle = app.buttons["pureline.connection.toggle"]
        XCTAssertTrue(toggle.isEnabled)
        toggle.tap()
        XCTAssertEqual(app.staticTexts["pureline.connection.phase"].label, "VPN connected")
        XCTAssertFalse(error.exists)
        XCTAssertTrue(app.staticTexts["pureline.connection.filter"].label.contains("Filter server ready"))
        screenshot("Pureline-retry-cleared-error-UI-preview")
        app.terminate()
    }

    @MainActor
    func testConnectedTunnelAndUnavailableFilterRemainSeparate() {
        let app = launch("filter-unavailable")
        XCTAssertEqual(app.staticTexts["pureline.connection.phase"].label, "VPN connected")
        XCTAssertTrue(app.staticTexts["pureline.connection.filter"].label.contains("could not be verified"))
        screenshot("Pureline-tunnel-without-filter-verification-UI-preview")
        app.buttons["pureline.connection.toggle"].tap()
        XCTAssertEqual(app.staticTexts["pureline.connection.phase"].label, "Disconnected")
        app.terminate()
    }

    @MainActor
    func testDelayedStatisticsAreMarkedStale() {
        let app = launch("stale-statistics")
        XCTAssertEqual(app.staticTexts["pureline.connection.phase"].label, "VPN connected")
        let rows = app.descendants(matching: .any).matching(identifier: "pureline.connection.traffic-freshness")
        let row = rows.firstMatch
        for _ in 0..<4 where !row.isHittable { app.swipeUp() }
        // LabeledContent may expose its value on the row or as a child. Query
        // the identified field and require the actual stale wording in either
        // representation; existence alone does not prove the displayed state.
        let fieldText = rows.allElementsBoundByIndex.flatMap { element in
            [element.label, element.value as? String ?? ""] + element.staticTexts.allElementsBoundByIndex.map(\.label)
        }.joined(separator: " | ")
        let accessibility = XCTAttachment(string: "Traffic field: \(fieldText)\n\(app.debugDescription)")
        accessibility.name = "Pureline-stale-traffic-accessibility"
        accessibility.lifetime = .keepAlways
        add(accessibility)
        screenshot("Pureline-delayed-counters-UI-preview")
        XCTAssertTrue(row.exists, "The identified traffic freshness field must be present")
        XCTAssertTrue(fieldText.contains("Waiting or stale"), "The traffic field must explicitly mark the counters stale: \(fieldText)")
        XCTAssertFalse(fieldText.contains("Current"), "Stale counters must not be labeled current")
        XCTAssertTrue(app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "Tunnel counters are delayed")).firstMatch.exists)
        app.terminate()
    }

    @MainActor
    func testLocalAppliedPolicyDoesNotClaimModelsAreReady() {
        let app = launch("local-applied", mode: "local")
        XCTAssertTrue(app.staticTexts["pureline.connection.filter"].label.contains("Local policy applied"))
        let qualification = app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "does not certify model readiness")).firstMatch
        XCTAssertTrue(qualification.exists)
        screenshot("Pureline-local-policy-status-UI-preview")
        app.terminate()
    }
}

final class PurelineFullAppConnectionUITests: XCTestCase {
    @MainActor
    func testAdvancedCaptureRemainsSeparateFromPrimaryConnection() throws {
        let app = XCUIApplication()
        app.launchArguments = ["-purelineConnectionPreview", "disconnected", "-purelinePreviewMode", "remote"]
        app.launch()
        defer { app.terminate() }
        openConnectionSettings(app)
        XCTAssertTrue(app.staticTexts["pureline.connection.preview"].waitForExistence(timeout: 20))
        let advanced = app.buttons["pureline.connection.advanced"]
        for _ in 0..<5 where !advanced.isHittable { app.swipeUp() }
        guard advanced.exists else { throw XCTSkip("This assertion requires the full application host.") }
        advanced.tap()
        let done = app.buttons["pureline.advanced.done"]
        XCTAssertTrue(done.waitForExistence(timeout: 10))
        XCTAssertTrue(app.buttons["Capture"].firstMatch.exists)
        XCTAssertTrue(app.buttons["Compose"].firstMatch.exists)
        let tools = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        tools.name = "Pureline-full-app-advanced-tools"; tools.lifetime = .keepAlways; add(tools)
        done.tap()
        let toggle = app.buttons["pureline.connection.toggle"]
        for _ in 0..<5 where !toggle.isHittable { app.swipeDown() }
        XCTAssertTrue(toggle.isHittable)
        XCTAssertEqual(app.buttons.matching(identifier: "pureline.connection.toggle").count, 1)
    }
}

final class PurelineHebrewConnectionUITests: XCTestCase {
    override func setUpWithError() throws { continueAfterFailure = false }

    @MainActor
    private func launch(_ state: String, mode: String = "remote", largeText: Bool = false) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(he)", "-AppleLocale", "he_IL",
                               "-purelineConnectionPreview", state, "-purelinePreviewMode", mode]
        if largeText { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
        app.launch()
        openConnectionSettings(app)
        XCTAssertTrue(app.staticTexts["pureline.connection.preview"].waitForExistence(timeout: 20))
        XCTAssertTrue(app.staticTexts["ה־VPN אינו פועל בתצוגת ההדגמה."].exists)
        return app
    }

    @MainActor
    private func capture(_ app: XCUIApplication, _ name: String) {
        let screen = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        screen.name = name; screen.lifetime = .keepAlways; add(screen)
        let tree = XCTAttachment(string: app.debugDescription)
        tree.name = name + "-accessibility"; tree.lifetime = .keepAlways; add(tree)
    }

    @MainActor
    func testHebrewConnectionUsesSystemRTLAndNativeNavigation() {
        let app = launch("disconnected")
        defer { app.terminate() }
        XCTAssertEqual(app.staticTexts["pureline.connection.phase"].label, "מנותק")
        let toggle = app.buttons["pureline.connection.toggle"]
        XCTAssertTrue(toggle.isHittable)
        XCTAssertTrue(toggle.label.contains("התחברות"))
        let local = app.segmentedControls.buttons["במכשיר"]
        let remote = app.segmentedControls.buttons["בשרת מרוחק"]
        XCTAssertTrue(local.exists); XCTAssertTrue(remote.exists)
        XCTAssertGreaterThan(local.frame.midX, remote.frame.midX, "Hebrew must use the system RTL segment order.")
        XCTAssertGreaterThanOrEqual(toggle.frame.minX, app.frame.minX)
        XCTAssertLessThanOrEqual(toggle.frame.maxX, app.frame.maxX)
        capture(app, "Pureline-Hebrew-RTL-home")
        let diagnostics = app.buttons["pureline.connection.diagnostics"]
        for _ in 0..<6 where !diagnostics.isHittable { app.swipeUp() }
        XCTAssertTrue(diagnostics.isHittable)
        diagnostics.tap()
        XCTAssertTrue(app.navigationBars["אבחון החיבור"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["רענון מצב החיבור"].exists)
        capture(app, "Pureline-Hebrew-diagnostics")
    }

    @MainActor
    func testHebrewRetryClearsErrorWithoutClaimingUniversalCoverage() {
        let app = launch("failed")
        defer { app.terminate() }
        XCTAssertEqual(app.staticTexts["pureline.connection.phase"].label, "נדרשת בדיקת החיבור")
        let error = app.staticTexts["pureline.connection.error"]
        for _ in 0..<4 where !error.isHittable { app.swipeUp() }
        XCTAssertTrue(error.exists)
        XCTAssertTrue(error.label.contains("המעבר הקודם"))
        capture(app, "Pureline-Hebrew-error")
        let toggle = app.buttons["pureline.connection.toggle"]
        for _ in 0..<5 where !toggle.isHittable { app.swipeDown() }
        XCTAssertTrue(toggle.isHittable)
        toggle.tap()
        XCTAssertEqual(app.staticTexts["pureline.connection.phase"].label, "ה־VPN מחובר")
        XCTAssertFalse(error.exists)
        XCTAssertTrue(app.staticTexts["pureline.connection.filter"].label.contains("שרת הסינון מוכן"))
        capture(app, "Pureline-Hebrew-recovered")
    }

    @MainActor
    func testHebrewLocalStatusAndLargeTextKeepSafetyDetailReachable() {
        let app = launch("local-applied", mode: "local", largeText: true)
        defer { app.terminate() }
        let status = app.staticTexts["pureline.connection.filter"]
        for _ in 0..<8 where !status.isHittable { app.swipeUp() }
        XCTAssertTrue(status.exists)
        XCTAssertTrue(status.label.contains("המדיניות המקומית הוחלה"))
        let detail = app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "מצב זה אינו מאמת את מוכנות המודלים")).firstMatch
        for _ in 0..<4 where !detail.isHittable { app.swipeUp() }
        XCTAssertTrue(detail.isHittable, "The full qualification must remain reachable at accessibility text sizes.")
        capture(app, "Pureline-Hebrew-large-text-local")
        let profiles = app.buttons["pureline.connection.profiles"]
        for _ in 0..<6 where !profiles.isHittable { app.swipeUp() }
        XCTAssertTrue(profiles.isHittable)
        profiles.tap()
        XCTAssertTrue(app.navigationBars["פרופילים ותעודות"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["פרופיל מרוחק"].exists)
        capture(app, "Pureline-Hebrew-large-text-profiles")
    }

    @MainActor
    func testHebrewLocalSetupExplainsCertificateAndVPNPrerequisites() throws {
        let app = launch("disconnected", mode: "local")
        defer { app.terminate() }
        let profiles = app.buttons["pureline.connection.profiles"]
        for _ in 0..<6 where !profiles.isHittable { app.swipeUp() }
        XCTAssertTrue(profiles.isHittable)
        profiles.tap()
        let setup = app.buttons["pureline.connection.local-setup"]
        for _ in 0..<8 where !setup.isHittable { app.swipeUp() }
        // Certificate setup lives in the full app; the focused host has no such button.
        guard setup.exists else { throw XCTSkip("This assertion requires the full application host.") }
        XCTAssertTrue(setup.isHittable)
        setup.tap()
        XCTAssertTrue(app.navigationBars["הגדרת סינון במכשיר"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["פרופיל VPN מקומי"].exists)
        XCTAssertTrue(app.staticTexts["אמון בתעודה המקומית"].exists)
        XCTAssertFalse(app.buttons["pureline.local-setup.install"].isEnabled)
        let distinction = app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "התעודה המקומית נפרדת מתעודת השרת המרוחק")).firstMatch
        for _ in 0..<5 where !distinction.isHittable { app.swipeUp() }
        XCTAssertTrue(distinction.isHittable)
        let recheck = app.buttons["pureline.local-setup.recheck"]
        for _ in 0..<4 where !recheck.isHittable { app.swipeUp() }
        XCTAssertFalse(recheck.isEnabled)
        capture(app, "Pureline-Hebrew-local-setup")
    }
}
