import XCTest

final class PurelineConnectionUITests: XCTestCase {
    override func setUpWithError() throws { continueAfterFailure = false }

    @MainActor
    private func launch(_ state: String, mode: String = "remote") -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["-purelineConnectionPreview", state, "-purelinePreviewMode", mode]
        app.launch()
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
