import XCTest

/// The device page, its connection settings and "Something not working?". The
/// same assertions run in the focused host and in the full app.
@MainActor
class PurelineDevicePagesTestCase: XCTestCase {
    override func setUpWithError() throws { continueAfterFailure = false }

    func launch(_ state: String, hebrew: Bool = true, largeText: Bool = false, extra: [String] = []) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["-purelineConnectionPreview", state, "-purelinePreviewMode", "remote",
                               "-AppleLanguages", hebrew ? "(he)" : "(en)", "-AppleLocale", hebrew ? "he_IL" : "en_US"]
        if largeText { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
        app.launchArguments += extra
        app.launch()
        let status = app.staticTexts["pureline.device.status"]
        let home = app.staticTexts["pureline.home.status"]
        XCTAssertTrue(home.waitForExistence(timeout: 20))
        if !status.waitForExistence(timeout: 3) { home.tap() }
        XCTAssertTrue(status.waitForExistence(timeout: 5))
        return app
    }

    func reach(_ element: XCUIElement, in app: XCUIApplication) {
        // A row that only peeks in at the bottom counts as hittable, but the
        // tap lands on the edge of the screen and does nothing.
        let bottom = app.windows.firstMatch.frame.maxY - 60
        for _ in 0..<10 where !element.isHittable || element.frame.maxY > bottom { app.swipeUp() }
        XCTAssertTrue(element.isHittable, "\(element)")
    }

    func open(_ identifier: String, in app: XCUIApplication) {
        let link = app.buttons[identifier]
        reach(link, in: app)
        link.tap()
        XCTAssertTrue(link.waitForNonExistence(timeout: 5))
    }

    func capture(_ app: XCUIApplication, _ name: String) {
        let screen = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        screen.name = name; screen.lifetime = .keepAlways; add(screen)
    }
}

final class PurelineConnectionUITests: PurelineDevicePagesTestCase {
    func testTransitionStatesAreDistinctAndHaveOneCentralControl() {
        let states = [("disconnected", "Filtering is off"), ("connecting", "Connecting…"),
                      ("disconnecting", "Disconnecting…"), ("reconnecting", "Connecting…")]
        for (state, title) in states {
            let app = launch(state, hebrew: false)
            XCTAssertEqual(app.staticTexts["pureline.device.status"].label, title)
            XCTAssertEqual(app.buttons.matching(identifier: "pureline.device.toggle").count, 1)
            app.terminate()
        }
    }

    func testSuccessfulRetryClearsOldOperationError() {
        let app = launch("failed")
        defer { app.terminate() }
        let status = app.staticTexts["pureline.device.status"], detail = app.staticTexts["pureline.device.detail"]
        XCTAssertEqual(status.label, "החיבור לא הצליח")
        XCTAssertTrue(detail.label.contains("החיבור הקודם"))
        app.buttons["pureline.device.toggle"].tap()
        XCTAssertTrue(detail.waitForNonExistence(timeout: 5))
        XCTAssertEqual(status.label, "הסינון פועל")
    }

    /// The old pages had a second connect button, IPv6 rows and developer tools.
    func testSettingsHoldOnlyWhatACustomerNeeds() {
        let app = launch("disconnected")
        defer { app.terminate() }
        open("pureline.device.settings", in: app)
        XCTAssertTrue(app.navigationBars["הגדרות החיבור"].waitForExistence(timeout: 5))
        capture(app, "settings")
        XCTAssertTrue(app.staticTexts["תעודה"].exists)
        XCTAssertTrue(app.buttons["pureline.wg.import"].exists)
        for old in ["pureline.connection.toggle", "pureline.connection.advanced", "pureline.connection.local-settings", "pureline.wg.lab"] {
            XCTAssertFalse(app.buttons[old].exists, old)
        }
        XCTAssertFalse(app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "IPv")).firstMatch.exists)
        // Pictures are always checked on the server, so the app never asks where.
        XCTAssertFalse(app.staticTexts["איפה התמונות נבדקות"].exists)
        XCTAssertFalse(app.buttons["במכשיר הזה"].exists)
    }

    /// Replacing the file ends the connection, so it may not be possible while filtering is on.
    func testSettingsAreLockedWhileFilteringIsOn() {
        let app = launch("connected")
        defer { app.terminate() }
        open("pureline.device.settings", in: app)
        XCTAssertTrue(app.staticTexts["pureline.settings.locked"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.buttons["pureline.wg.import"].isEnabled)
        capture(app, "settings-locked")
    }

    func testHelpSaysWhatToTryAndWhatIsNotFiltered() {
        let app = launch("filter-unavailable")
        defer { app.terminate() }
        open("pureline.device.diagnostics", in: app)
        XCTAssertTrue(app.navigationBars["משהו לא עובד?"].waitForExistence(timeout: 5))
        XCTAssertEqual(app.staticTexts["pureline.help.status"].label, "לא בטוח שהסינון פועל")
        XCTAssertTrue(app.buttons["pureline.help.check"].isEnabled)
        capture(app, "help")
        let limits = app.staticTexts["pureline.help.limits"]
        reach(limits, in: app)
        XCTAssertTrue(limits.label.contains("לא בטוח שכל תמונה נבדקה"))
        open("pureline.help.technical", in: app)
        XCTAssertTrue(app.navigationBars["פרטים טכניים"].waitForExistence(timeout: 5))
        // The tunnel works although the filter did not answer; support needs both.
        XCTAssertTrue(app.staticTexts["pureline.technical.filter"].label.contains("לא בטוח"))
        capture(app, "technical")
    }

    func testDelayedStatisticsAreMarkedStale() {
        let app = launch("stale-statistics")
        defer { app.terminate() }
        open("pureline.device.diagnostics", in: app)
        open("pureline.help.technical", in: app)
        let stale = app.staticTexts["pureline.technical.stale"]
        reach(stale, in: app)
        XCTAssertTrue(stale.label.contains("לא התעדכנו"))
    }

    func testLargeTextKeepsHelpReadable() {
        let app = launch("connected", largeText: true)
        defer { app.terminate() }
        open("pureline.device.diagnostics", in: app)
        capture(app, "help-large-text")
        reach(app.staticTexts["pureline.help.limits"], in: app)
        open("pureline.help.technical", in: app)
        XCTAssertFalse(app.staticTexts["איפה התמונות נבדקות"].exists)
        capture(app, "technical-large-text")
    }
}

/// The filtering code, on a device that joined with a code. The preview keeps the lock in memory and starts with the code 2468.
final class PurelineLockUITests: PurelineDevicePagesTestCase {
    private let joined = ["-purelinePreviewLevel", "high"]

    func testLockingLeavesOnlyTheCode() {
        let app = launch("connected", extra: joined)
        defer { app.terminate() }
        let lock = app.buttons["pureline.device.lock"]
        reach(lock, in: app)
        lock.tap()
        let code = app.secureTextFields["pureline.lock.code"], again = app.secureTextFields["pureline.lock.again"]
        let action = app.buttons["pureline.lock.action"]
        XCTAssertTrue(code.waitForExistence(timeout: 5))
        capture(app, "lock")
        XCTAssertFalse(action.isEnabled)
        code.tap(); code.typeText("1357")
        again.tap(); again.typeText("1358")
        XCTAssertTrue(app.staticTexts["pureline.lock.problem"].waitForExistence(timeout: 5))
        XCTAssertFalse(action.isEnabled)
        capture(app, "lock-mismatch")
        again.typeText(XCUIKeyboardKey.delete.rawValue + "7")
        XCTAssertTrue(action.isEnabled)
        action.tap()
        XCTAssertTrue(code.waitForNonExistence(timeout: 10))
        assertLocked(app)
    }

    func testOnlyTheRightCodeOpens() {
        let app = launch("connected", extra: joined + ["-purelinePreviewLocked", "YES"])
        defer { app.terminate() }
        assertLocked(app)
        capture(app, "locked")
        let unlock = app.buttons["pureline.device.unlock"]
        reach(unlock, in: app)
        unlock.tap()
        let code = app.secureTextFields["pureline.lock.code"], action = app.buttons["pureline.lock.action"]
        XCTAssertTrue(code.waitForExistence(timeout: 5))
        capture(app, "unlock")
        code.tap(); code.typeText("1111")
        action.tap()
        let problem = app.staticTexts["pureline.lock.problem"]
        XCTAssertTrue(problem.waitForExistence(timeout: 10))
        XCTAssertEqual(problem.label, "הקוד לא נכון.")
        capture(app, "unlock-wrong")
        code.tap(); code.typeText("2468")
        action.tap()
        XCTAssertTrue(code.waitForNonExistence(timeout: 10))
        XCTAssertTrue(app.buttons["pureline.device.toggle"].waitForExistence(timeout: 5))
        reach(app.buttons["pureline.device.lock"], in: app)
        capture(app, "unlocked")
    }

    /// Nothing that turns filtering off, removes the device or changes the connection may stay on the page.
    private func assertLocked(_ app: XCUIApplication) {
        XCTAssertTrue(app.buttons["pureline.device.unlock"].waitForExistence(timeout: 5))
        for _ in 0..<4 { app.swipeUp() }
        for id in ["toggle", "lock", "leave", "settings", "apps"] { XCTAssertFalse(app.buttons["pureline.device." + id].exists, id) }
        for _ in 0..<4 { app.swipeDown() }
    }
}

/// A device that joined with a code, with sample data: its person, and the apps that cannot be filtered.
final class PurelineUnfilteredAppsUITests: XCTestCase {
    @MainActor
    func testChoosingWhatToDoWithAnApp() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["-purelineHome", "YES", "-purelineConnectionPreview", "connected", "-purelinePreviewMode", "remote",
                               "-purelinePreviewLevel", "high", "-AppleLanguages", "(he)", "-AppleLocale", "he_IL"]
        app.launch()
        func shot(_ name: String) {
            let attachment = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
            attachment.name = name; attachment.lifetime = .keepAlways
            add(attachment)
        }
        let row = app.descendants(matching: .any)["pureline.home.device"].firstMatch
        let apps = app.buttons["pureline.device.apps"]
        XCTAssertTrue(row.waitForExistence(timeout: 20))
        if !apps.waitForExistence(timeout: 3) { row.tap() }
        XCTAssertTrue(apps.waitForExistence(timeout: 5))
        shot("unfiltered-device")
        for _ in 0..<4 where !apps.isHittable { app.swipeUp() }
        apps.tap()
        let instagram = app.buttons["pureline.apps.instagram"]
        XCTAssertTrue(instagram.waitForExistence(timeout: 5))
        XCTAssertEqual(instagram.value as? String, "עוד לא נבחר")
        XCTAssertFalse(app.buttons["pureline.apps.maccabi"].exists, "Chosen elsewhere, so it is not a button")
        shot("unfiltered-list")
        instagram.tap()
        let block = app.buttons["לחסום"]
        XCTAssertTrue(block.waitForExistence(timeout: 5))
        shot("unfiltered-menu")
        block.tap()
        expectation(for: NSPredicate(format: "value == %@", "חסומה"), evaluatedWith: app.buttons["pureline.apps.instagram"])
        waitForExpectations(timeout: 30)
        shot("unfiltered-chosen")
        app.terminate()
    }
}
