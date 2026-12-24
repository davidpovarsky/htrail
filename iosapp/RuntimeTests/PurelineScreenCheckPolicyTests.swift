import Foundation
import ImageFilterCore
import XCTest

final class PurelineScreenCheckPolicyTests: XCTestCase {
    private var directory: URL!

    override func setUpWithError() throws {
        directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
    }
    override func tearDownWithError() throws { try? FileManager.default.removeItem(at: directory) }

    /// The failure seen on the iPad with build 1006: a policy saved by an older
    /// build fails today's rules, so the store cannot load or replace it.
    func testOutdatedSavedPolicyFallsBackWithoutChangingIt() throws {
        let store = PurelineFilterConfigurationStore(directory: directory)
        var old = PurelineFilterConfiguration.builtIn
        old.failurePolicy.classifierError = .failOpen
        let data = try old.normalizedData()
        try data.write(to: store.activeURL)
        try data.write(to: store.lastGoodURL)
        XCTAssertThrowsError(try store.loadActive())

        let policy = PurelineScreenCheckPolicy.resolve(from: store)
        XCTAssertTrue(policy.usesBuiltIn)
        XCTAssertEqual(policy.configuration, .builtIn)
        XCTAssertNotNil(policy.reason)
        XCTAssertEqual(try Data(contentsOf: store.lastGoodURL), data)
    }

    func testCustomPolicyIsKeptAndSwitchedOnForTheCheck() {
        var saved = PurelineFilterConfiguration.builtIn
        saved.name = "custom"; saved.enabled = false
        saved.mobileCLIP2Policy.womanMinScore = 0.6
        let policy = PurelineScreenCheckPolicy.resolve(saved: saved)
        XCTAssertFalse(policy.usesBuiltIn)
        XCTAssertTrue(policy.configuration.enabled)
        XCTAssertEqual(policy.configuration.mobileCLIP2Policy.womanMinScore, 0.6)
    }

    func testPolicyWithoutModelsIsNotUsed() {
        var saved = PurelineFilterConfiguration.builtIn
        saved.models.mobileCLIP2 = false; saved.models.nudeNet = false
        XCTAssertTrue(PurelineScreenCheckPolicy.resolve(saved: saved).usesBuiltIn)
    }
}
