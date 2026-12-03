import CoreGraphics
import Foundation
@testable import ImageFilterCore
import XCTest

final class PurelineNudeNetDecoderTests: XCTestCase {
    private let box = CGRect(x: 0.2, y: 0.3, width: 0.4, height: 0.5)

    func testMeasuredBirdVisionConfidenceRecoversDirectCoreMLScore() throws {
        let value = try decode(0.3297079801559448, labelConfidence: 0.9929774403572083)
        XCTAssertEqual(value.confidence, 0.327392578125, accuracy: 0.00000002)
        let rawPolicy = PurelineNudeNetEvidence(label: value.label, confidence: value.confidence)
        XCTAssertEqual(PurelineFilterConfiguration.builtIn.nudeNet.thresholds[value.label], 0.30)
        XCTAssertTrue(PurelineImageSafetyPolicy.nudeNetBlocks(rawPolicy,
            thresholds: PurelineFilterConfiguration.builtIn.nudeNet.thresholds),
            "Correct calibration does not excuse this fixture from the unchanged 0.30 policy threshold")
        XCTAssertTrue(PurelineImageSafetyPolicy.nudeNetBlocks(.init(label: value.label, confidence: 0.9929774403572083),
            thresholds: PurelineFilterConfiguration.builtIn.nudeNet.thresholds),
            "The prior score was inflated, but this fixture remains a false positive under the unchanged policy")
    }

    func testConditionalLabelAloneCannotCrossAnExplicitBoundaryFixture() throws {
        let value = try decode(0.3, labelConfidence: 1)
        let fixtureThresholds = [value.label: 0.5]
        XCTAssertFalse(PurelineImageSafetyPolicy.nudeNetBlocks(.init(label: value.label, confidence: value.confidence),
            thresholds: fixtureThresholds))
        XCTAssertTrue(PurelineImageSafetyPolicy.nudeNetBlocks(.init(label: value.label, confidence: 1),
            thresholds: fixtureThresholds))
    }

    func testUnnormalizedObservationAboveOneIsNotClippedOrRejected() throws {
        let value = try decode(1.5, labelConfidence: 0.6)
        XCTAssertEqual(value.confidence, 0.9, accuracy: 0.0000000001)
    }

    func testExistingHighConfidencePositiveStillBlocks() throws {
        let value = try decode(0.98, labelConfidence: 0.95)
        XCTAssertEqual(value.confidence, 0.931, accuracy: 0.0000000001)
        XCTAssertTrue(PurelineImageSafetyPolicy.nudeNetBlocks(.init(label: value.label, confidence: value.confidence),
            thresholds: PurelineFilterConfiguration.builtIn.nudeNet.thresholds))
    }

    func testZeroConditionalScoreAndExactUnitScoreAreRepresented() throws {
        XCTAssertEqual(try decode(0.7, labelConfidence: 0).confidence, 0)
        XCTAssertEqual(try decode(1, labelConfidence: 1).confidence, 1)
    }

    func testNonFiniteNegativeOrImpossibleScoresRejectEvidence() {
        for (observation, label) in [(Double.nan, 0.5), (Double.infinity, 0.5), (-0.1, 0.5),
            (0.0, 0.5), (0.8, Double.nan), (0.8, Double.infinity), (0.8, -0.1), (0.8, 1.1), (2.0, 0.8)] {
            XCTAssertThrowsError(try decode(observation, labelConfidence: label))
        }
    }

    func testUnknownTopLabelCannotSilentlyDisappearFromTheRequiredStage() {
        XCTAssertThrowsError(try PurelineNudeNetDecoder.detection(observationConfidence: 0.8,
            label: "18", labelConfidence: 1, boundingBox: box))
    }

    func testFinitePartialBoxKeepsOnlyVisibleSourceRegion() throws {
        let value = try PurelineNudeNetDecoder.detection(observationConfidence: 0.8,
            label: "FACE_MALE", labelConfidence: 0.5,
            boundingBox: CGRect(x: -0.1, y: 0.8, width: 0.3, height: 0.3))
        XCTAssertEqual(value.boundingBox.x, 0)
        XCTAssertEqual(value.boundingBox.y, 0.8)
        XCTAssertEqual(value.boundingBox.width, 0.2, accuracy: 0.0000001)
        XCTAssertEqual(value.boundingBox.height, 0.2, accuracy: 0.0000001)
    }

    func testDegenerateOutsideAndNonFiniteBoxesRejectEvidence() {
        for invalid in [CGRect(x: 2, y: 2, width: 0.2, height: 0.2),
            CGRect(x: 0, y: 0, width: 0, height: 1), CGRect(x: CGFloat.nan, y: 0, width: 1, height: 1)] {
            XCTAssertThrowsError(try PurelineNudeNetDecoder.detection(observationConfidence: 0.8,
                label: "FACE_FEMALE", labelConfidence: 0.7, boundingBox: invalid))
        }
    }

    private func decode(_ observation: Double, labelConfidence: Double) throws -> NudeDetection {
        try PurelineNudeNetDecoder.detection(observationConfidence: observation,
            label: "MALE_GENITALIA_EXPOSED", labelConfidence: labelConfidence, boundingBox: box)
    }
}
