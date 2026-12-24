import XCTest

final class PurelineHomeUITests: XCTestCase {
    override func setUpWithError() throws { continueAfterFailure = false }

    @MainActor
    private func launch(_ state: String, household: Bool = false, largeText: Bool = false) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(he)", "-AppleLocale", "he_IL", "-purelineHome", "YES",
                               "-purelineConnectionPreview", state, "-purelinePreviewMode", "remote"]
        if household { app.launchArguments += ["-purelineHouseholdSample", "YES"] }
        if largeText { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
        app.launch()
        XCTAssertTrue(app.staticTexts["pureline.home.status"].waitForExistence(timeout: 20))
        return app
    }

    @MainActor
    private func capture(_ app: XCUIApplication, _ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name; shot.lifetime = .keepAlways; add(shot)
    }

    @MainActor
    private func openDevice(_ app: XCUIApplication) {
        let status = app.staticTexts["pureline.device.status"]
        if !status.exists { app.staticTexts["pureline.home.status"].tap() }
        XCTAssertTrue(status.waitForExistence(timeout: 5))
    }

    @MainActor
    private func reach(_ element: XCUIElement, in app: XCUIApplication) {
        for _ in 0..<8 where !element.isHittable { app.swipeUp() }
        XCTAssertTrue(element.isHittable, "\(element)")
    }

    @MainActor
    func testTurningOffAsksFirstAndUpdatesHome() {
        let app = launch("connected")
        defer { app.terminate() }
        XCTAssertEqual(app.staticTexts["pureline.home.status"].label, "הסינון פועל")
        XCTAssertEqual(app.descendants(matching: .any).matching(identifier: "pureline.home.member").count, 0)
        capture(app, "home-this-device-only")
        openDevice(app)
        capture(app, "device-on")
        app.buttons["pureline.device.toggle"].tap()
        let confirm = app.buttons["pureline.device.confirm-off"].firstMatch
        XCTAssertTrue(confirm.waitForExistence(timeout: 5))
        XCTAssertEqual(app.staticTexts["pureline.device.status"].label, "הסינון פועל")
        confirm.tap()
        let off = XCTNSPredicateExpectation(predicate: NSPredicate(format: "label == %@", "הסינון כבוי"),
                                            object: app.staticTexts["pureline.device.status"])
        XCTAssertEqual(XCTWaiter.wait(for: [off], timeout: 5), .completed)
        capture(app, "device-off")
    }

    @MainActor
    func testUnverifiedFilterIsNotShownAsOn() {
        let app = launch("filter-unavailable")
        defer { app.terminate() }
        XCTAssertEqual(app.staticTexts["pureline.home.status"].label, "הסינון לא אומת")
        openDevice(app)
        XCTAssertTrue(app.staticTexts["pureline.device.detail"].label.contains("לא ענה"))
        capture(app, "device-unconfirmed")
    }

    @MainActor
    func testPersonLevelsAndRequest() {
        let app = launch("connected", household: true)
        defer { app.terminate() }
        capture(app, "home-household")
        let approve = app.buttons["pureline.home.approve"]
        reach(approve, in: app)
        capture(app, "home-request")
        approve.tap()
        XCTAssertTrue(approve.waitForNonExistence(timeout: 5))
        app.swipeDown()
        let person = app.staticTexts["יוסף"].firstMatch
        XCTAssertTrue(person.isHittable)
        person.tap()
        XCTAssertTrue(app.staticTexts["בינונית"].firstMatch.waitForExistence(timeout: 5))
        capture(app, "person")
        // A one-line picker row is exposed as a button, not as static text.
        let block = app.buttons["לחסום את הסרטון אחרי כמה קטעים"].firstMatch
        reach(block, in: app)
        XCTAssertFalse(block.isSelected)
        block.tap()
        XCTAssertTrue(block.isSelected)
        capture(app, "person-video")
        // The approved request must show as "no filtering", and a new choice must stick.
        let whatsApp = app.buttons["pureline.person.app.WhatsApp"].firstMatch
        reach(whatsApp, in: app)
        XCTAssertEqual(whatsApp.value as? String, "ללא סינון")
        whatsApp.tap()
        app.buttons["נמוכה"].firstMatch.tap()
        let low = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == %@", "נמוכה"), object: whatsApp)
        XCTAssertEqual(XCTWaiter.wait(for: [low], timeout: 5), .completed)
        capture(app, "person-apps")
    }

    @MainActor
    func testLargeTextKeepsSettingsReachable() {
        let app = launch("connected", largeText: true)
        defer { app.terminate() }
        capture(app, "home-large-text")
        openDevice(app)
        capture(app, "device-large-text")
        let settings = app.buttons["pureline.device.settings"]
        reach(settings, in: app)
        settings.tap()
        XCTAssertTrue(app.navigationBars["הגדרות החיבור"].waitForExistence(timeout: 5))
    }
}
