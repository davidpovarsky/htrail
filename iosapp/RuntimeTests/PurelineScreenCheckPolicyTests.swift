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
        var expected = PurelineFilterConfiguration.builtIn
        expected.personDetection.useWholeImageFallback = false
        XCTAssertEqual(policy.configuration, expected)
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
        XCTAssertFalse(policy.configuration.personDetection.useWholeImageFallback, "A screen without people must not be guessed at")
        XCTAssertEqual(policy.configuration.mobileCLIP2Policy.womanMinScore, 0.6)
    }

    func testPolicyWithoutModelsIsNotUsed() {
        var saved = PurelineFilterConfiguration.builtIn
        saved.models.mobileCLIP2 = false; saved.models.nudeNet = false
        XCTAssertTrue(PurelineScreenCheckPolicy.resolve(saved: saved).usesBuiltIn)
    }

    /// The step after the policy: the simulator has no screen capture, so this is
    /// the furthest the start of a check can be followed without a device.
    func testFallbackPolicyLoadsTheModelsAndChecksAScreenshot() async throws {
        let store = PurelineFilterConfigurationStore(directory: directory)
        var old = PurelineFilterConfiguration.builtIn
        old.failurePolicy.classifierError = .failOpen
        try old.normalizedData().write(to: store.lastGoodURL)
        let policy = PurelineScreenCheckPolicy.resolve(from: store)

        let analyzer = DirectImageSafetyAnalyzer()
        await analyzer.apply(configuration: policy.configuration, revisionHash: "test")
        let prepared = try await analyzer.prepareIfNeeded()
        XCTAssertTrue(prepared)

        let url = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "ClassificationImageSelected", withExtension: "png"))
        let decision = try await analyzer.classify(imageData: Data(contentsOf: url), mimeType: "image/png")
        XCTAssertTrue(decision.modelsRun.contains("NudeNet320n"), "\(decision)")
        // This screenshot shows no person. Asking "woman or man?" about it blocked
        // ordinary screens on the iPad, so that model must stay out of it.
        XCTAssertEqual(decision.personCount, 0, "\(decision)")
        XCTAssertFalse(decision.modelsRun.contains("MobileCLIP2-S2"), "\(decision)")
        XCTAssertTrue(decision.allowed, "\(decision)")
    }
}
