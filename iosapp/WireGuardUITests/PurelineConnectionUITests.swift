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
        let delayed = app.staticTexts["Waiting or stale"]
        for _ in 0..<3 where !delayed.isHittable { app.swipeUp() }
        XCTAssertTrue(delayed.exists)
        screenshot("Pureline-delayed-counters-UI-preview")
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
