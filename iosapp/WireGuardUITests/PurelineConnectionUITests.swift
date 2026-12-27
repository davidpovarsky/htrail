import XCTest

/// The device page, its connection settings and "Something not working?". The
/// same assertions run in the focused host and in the full app.
@MainActor
class PurelineDevicePagesTestCase: XCTestCase {
    override func setUpWithError() throws { continueAfterFailure = false }

    func launch(_ state: String, mode: String = "remote", hebrew: Bool = true, largeText: Bool = false) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["-purelineConnectionPreview", state, "-purelinePreviewMode", mode,
                               "-AppleLanguages", hebrew ? "(he)" : "(en)", "-AppleLocale", hebrew ? "he_IL" : "en_US"]
        if largeText { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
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
        capture(app, "settings-server")
        XCTAssertTrue(app.staticTexts["תעודת השרת"].exists)
        XCTAssertTrue(app.buttons["pureline.wg.import"].exists)
        for old in ["pureline.connection.toggle", "pureline.connection.advanced", "pureline.connection.local-settings", "pureline.wg.lab"] {
            XCTAssertFalse(app.buttons[old].exists, old)
        }
        XCTAssertFalse(app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "IPv")).firstMatch.exists)
        let local = app.buttons["במכשיר הזה"].firstMatch
        XCTAssertTrue(local.isEnabled)
        local.tap()
        XCTAssertTrue(app.buttons["pureline.wg.import"].waitForNonExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["במצב הזה חלק מהאפליקציות לא מסוננות."].exists)
        capture(app, "settings-device")
    }

    /// Changing the mode or the file ends the connection, so neither may be possible while filtering is on.
    func testSettingsAreLockedWhileFilteringIsOn() {
        let app = launch("connected")
        defer { app.terminate() }
        open("pureline.device.settings", in: app)
        XCTAssertTrue(app.staticTexts["pureline.settings.locked"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.buttons["במכשיר הזה"].firstMatch.isEnabled)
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

    func testLocalAppliedPolicyDoesNotClaimEveryPictureIsChecked() {
        let app = launch("local-applied", mode: "local", largeText: true)
        defer { app.terminate() }
        open("pureline.device.diagnostics", in: app)
        capture(app, "help-large-text")
        open("pureline.help.technical", in: app)
        let detail = app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "לא מבטיח שכל תמונה")).firstMatch
        reach(detail, in: app)
        capture(app, "technical-large-text")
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
        waitForExpectations(timeout: 5)
        shot("unfiltered-chosen")
        app.terminate()
    }
}

/// Needs the full application; the focused host has no on-device setup.
final class PurelineFullAppConnectionUITests: PurelineDevicePagesTestCase {
    func testHebrewLocalSetupExplainsCertificateAndVPNPrerequisites() throws {
        let app = launch("disconnected", mode: "local")
        defer { app.terminate() }
        open("pureline.device.settings", in: app)
        let setup = app.buttons["pureline.settings.local-setup"]
        guard setup.waitForExistence(timeout: 5) else { throw XCTSkip("This assertion requires the full application host.") }
        setup.tap()
        XCTAssertTrue(app.navigationBars["הגדרת הסינון במכשיר"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["VPN לסינון במכשיר"].exists)
        XCTAssertTrue(app.staticTexts["תעודה לסינון במכשיר"].exists)
        XCTAssertFalse(app.buttons["pureline.local-setup.install"].isEnabled)
        capture(app, "local-setup")
        let distinction = app.staticTexts.containing(NSPredicate(format: "label CONTAINS %@", "זו תעודה אחרת מתעודת השרת")).firstMatch
        reach(distinction, in: app)
        let recheck = app.buttons["pureline.local-setup.recheck"]
        reach(recheck, in: app)
        XCTAssertFalse(recheck.isEnabled)
    }
}
