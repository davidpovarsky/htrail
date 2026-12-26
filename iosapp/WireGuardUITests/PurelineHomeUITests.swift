import XCTest

final class PurelineHomeUITests: XCTestCase {
    override func setUpWithError() throws { continueAfterFailure = false }

    @MainActor
    private func launch(_ state: String, household: Bool = false, demo: Bool = false, largeText: Bool = false) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(he)", "-AppleLocale", "he_IL", "-purelineHome", "YES",
                               "-purelineConnectionPreview", state, "-purelinePreviewMode", "remote"]
        if household { app.launchArguments += ["-purelineHouseholdSample", "YES"] }
        if demo { app.launchArguments += ["-purelineDemo", "YES"] }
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
        // A row that only peeks in at the bottom counts as hittable, but the tap
        // lands on the edge of the screen and does nothing.
        let bottom = app.windows.firstMatch.frame.maxY - 60
        for _ in 0..<8 where !element.isHittable || element.frame.maxY > bottom { app.swipeUp() }
        XCTAssertTrue(element.isHittable, "\(element)")
    }

    /// Scrolls back up. A control under the translucent top bar also counts as
    /// hittable, but the tap reaches the bar.
    @MainActor
    private func reachUp(_ element: XCUIElement, in app: XCUIApplication) {
        let top = app.navigationBars.firstMatch.frame.maxY
        for _ in 0..<4 where !element.isHittable || element.frame.minY < top { app.swipeDown() }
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
        XCTAssertEqual(app.staticTexts["pureline.home.status"].label, "לא בטוח שהסינון פועל")
        openDevice(app)
        XCTAssertTrue(app.staticTexts["pureline.device.detail"].label.contains("לא עונה"))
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
        let block = app.buttons["לחסום את כל הסרטון אחרי כמה קטעים"].firstMatch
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
    func testDemoOpensAndCloses() {
        let app = launch("connected", demo: true)
        defer { app.terminate() }
        let people = app.descendants(matching: .any).matching(identifier: "pureline.home.member")
        XCTAssertEqual(people.count, 0)
        let demo = app.buttons["pureline.home.demo"]
        capture(app, "home-demo-offer")
        demo.tap()
        XCTAssertTrue(people.firstMatch.waitForExistence(timeout: 5))
        capture(app, "home-demo")
        reach(demo, in: app)
        demo.tap()
        XCTAssertTrue(people.firstMatch.waitForNonExistence(timeout: 5))
    }

    @MainActor
    private func openYosef(_ app: XCUIApplication) {
        let person = app.staticTexts["יוסף"].firstMatch
        reach(person, in: app)
        person.tap()
        XCTAssertTrue(app.staticTexts["בינונית"].firstMatch.waitForExistence(timeout: 5))
    }

    @MainActor
    func testSortingAndNarrowingTheList() {
        let app = launch("connected", household: true)
        defer { app.terminate() }
        openYosef(app)
        let sort = app.buttons["pureline.list.sort"].firstMatch
        reach(sort, in: app)
        sort.tap()
        app.buttons["רמת הסינון"].firstMatch.tap()
        let mail = app.buttons["pureline.person.app.Mail"].firstMatch
        let whatsApp = app.buttons["pureline.person.app.WhatsApp"].firstMatch
        reach(whatsApp, in: app)
        XCTAssertLessThan(mail.frame.minY, whatsApp.frame.minY)
        capture(app, "list-sorted")
        let filter = app.buttons["pureline.list.filter"].firstMatch
        reachUp(filter, in: app)
        filter.tap()
        capture(app, "list-filter-menu")
        app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "סוג התוכן")).firstMatch.tap()
        app.buttons["הודעות ורשתות חברתיות"].firstMatch.tap()
        XCTAssertTrue(app.buttons["pureline.list.clear"].firstMatch.waitForExistence(timeout: 5))
        XCTAssertTrue(mail.waitForNonExistence(timeout: 5))
        reach(whatsApp, in: app)
        capture(app, "list-narrowed")
        let clear = app.buttons["pureline.list.clear"].firstMatch
        reachUp(clear, in: app)
        clear.tap()
        XCTAssertTrue(mail.waitForExistence(timeout: 5))
    }

    @MainActor
    func testAddingAWebsiteByHand() {
        let app = launch("connected", household: true)
        defer { app.terminate() }
        openYosef(app)
        let add = app.buttons["pureline.person.add-site"]
        reach(add, in: app)
        add.tap()
        let field = app.textFields["pureline.add-site.address"]
        XCTAssertTrue(field.waitForExistence(timeout: 5))
        field.tap()
        field.typeText("example")
        app.buttons["pureline.add-site.add"].tap()
        XCTAssertTrue(app.staticTexts["pureline.add-site.problem"].waitForExistence(timeout: 5))
        capture(app, "add-site-problem")
        field.typeText(".com/page")
        app.buttons["pureline.add-site.add"].tap()
        let row = app.buttons["pureline.person.site.example.com"].firstMatch
        XCTAssertTrue(row.waitForExistence(timeout: 5))
        XCTAssertEqual(row.value as? String, "גבוהה")
        reach(row, in: app)
        capture(app, "person-sites")
        row.tap()
        app.buttons["הסרה מהרשימה"].firstMatch.tap()
        XCTAssertTrue(row.waitForNonExistence(timeout: 5))
    }

    /// Uses the real App Store search, so it is skipped without internet.
    @MainActor
    func testAddingAnAppFromTheStoreAndByName() throws {
        let app = launch("connected", household: true)
        defer { app.terminate() }
        openYosef(app)
        let add = app.buttons["pureline.person.add-app"]
        reach(add, in: app)
        add.tap()
        let search = app.searchFields.firstMatch
        XCTAssertTrue(search.waitForExistence(timeout: 5))
        search.tap()
        search.typeText("Spotify")
        let result = app.buttons["pureline.add-app.com.spotify.client"].firstMatch
        let found = result.waitForExistence(timeout: 20)
        if !found, app.staticTexts["החיפוש ב־App Store לא עבד. כדאי לבדוק את החיבור לאינטרנט."].exists {
            throw XCTSkip("The App Store search is not reachable from this machine.")
        }
        XCTAssertTrue(found)
        capture(app, "add-app")
        result.tap()
        let stored = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "pureline.person.app.Spotify")).firstMatch
        XCTAssertTrue(stored.waitForExistence(timeout: 5))
        reach(add, in: app)
        capture(app, "person-app-added")
        add.tap()
        XCTAssertTrue(search.waitForExistence(timeout: 5))
        search.tap()
        search.typeText("Notepad X")
        app.buttons["pureline.add-app.by-name"].firstMatch.tap()
        let byName = app.buttons["pureline.person.app.Notepad X"].firstMatch
        for _ in 0..<4 where !byName.waitForExistence(timeout: 2) { app.swipeDown() }
        XCTAssertTrue(byName.exists)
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
