import CoreGraphics
import Foundation
@testable import ImageFilterCore
import XCTest

final class PurelinePersonRegionPlannerTests: XCTestCase {
    func testSingleFaceRequiresBothRawBodyAndActualCropOwnership() {
        let body = human(CGRect(x: 0.3, y: 0.2, width: 0.4, height: 0.6))
        let inside = face(CGRect(x: 0.45, y: 0.65, width: 0.1, height: 0.1))
        var config = PurelineFilterConfiguration.builtIn.personDetection
        config.horizontalCropPadding = 0.5
        config.verticalCropPadding = 0
        XCTAssertTrue(PurelinePersonRegionPlanner.requiredNativeFaces(bodies: [body], faces: [inside],
            configuration: config, width: 1000, height: 1000).isEmpty)
        let paddingOnly = face(CGRect(x: 0.13, y: 0.65, width: 0.1, height: 0.1))
        XCTAssertEqual(PurelinePersonRegionPlanner.requiredNativeFaces(bodies: [body], faces: [paddingOnly],
            configuration: config, width: 1000, height: 1000).map(\.id), [paddingOnly.id])
    }

    func testMixedBodyCannotOwnTwoIndependentKnownFaces() {
        let body = human(CGRect(x: 0, y: 0, width: 1, height: 1))
        let faces = [face(CGRect(x: 0.2, y: 0.7, width: 0.1, height: 0.1)),
                     face(CGRect(x: 0.7, y: 0.7, width: 0.1, height: 0.1))]
        XCTAssertEqual(PurelinePersonRegionPlanner.requiredNativeFaces(bodies: [body], faces: faces,
            configuration: PurelineFilterConfiguration.builtIn.personDetection,
            width: 1000, height: 1000).map(\.id), faces.map(\.id))
    }

    func testPartialSecondFaceIntersectionPreventsMixedBodyOwnership() {
        let body = human(CGRect(x: 0.2, y: 0.1, width: 0.4, height: 0.8))
        let first = face(CGRect(x: 0.3, y: 0.65, width: 0.1, height: 0.1))
        let second = face(CGRect(x: 0.61, y: 0.65, width: 0.1, height: 0.1))
        var config = PurelineFilterConfiguration.builtIn.personDetection
        config.horizontalCropPadding = 0.15
        config.verticalCropPadding = 0
        let required = PurelinePersonRegionPlanner.requiredNativeFaces(bodies: [body], faces: [first, second],
            configuration: config, width: 1000, height: 1000)
        XCTAssertEqual(required.map(\.id), [first.id, second.id])
    }

    func testCrossDetectorDuplicateUsesExistingInclusiveIoUBoundary() {
        let body = human(CGRect(x: 0, y: 0, width: 1, height: 1))
        let duplicateAtBoundary = human(CGRect(x: 0, y: 0, width: 0.5, height: 1))
        let distinctBelowBoundary = human(CGRect(x: 0, y: 0, width: 0.499, height: 1))
        XCTAssertEqual(PurelineYOLOXCore.iouThreshold, 0.5)
        XCTAssertEqual(PurelinePersonRegionPlanner.additionalBodies(native: [body],
            supplemental: [duplicateAtBoundary, distinctBelowBoundary], faces: []).map(\.id),
            [distinctBelowBoundary.id])
    }

    func testHighIoUProposalWithNewKnownFaceCannotBeSuppressed() {
        let body = human(CGRect(x: 0, y: 0, width: 0.75, height: 1))
        let supplemental = human(CGRect(x: 0.1, y: 0, width: 0.75, height: 1))
        let newFace = face(CGRect(x: 0.78, y: 0.7, width: 0.04, height: 0.1))
        XCTAssertEqual(PurelinePersonRegionPlanner.additionalBodies(native: [body],
            supplemental: [supplemental], faces: [newFace]).map(\.id), [supplemental.id])
    }

    func testSmallContainedFacelessProposalIsNotAssumedToBeDuplicate() {
        // Retained remote fourth-05 shows a separately standing background
        // person inside the expanded foreground crop. Area alone proves no identity.
        let body = human(CGRect(x: 0, y: 0, width: 1, height: 1))
        let background = human(CGRect(x: 0.01, y: 0.4, width: 0.12, height: 0.4))
        XCTAssertEqual(PurelinePersonRegionPlanner.additionalBodies(native: [body],
            supplemental: [background], faces: []).map(\.id), [background.id])
    }

    func testExistingFaceFallbackIsNotACompetingBodyProposal() {
        let face = face(CGRect(x: 0.4, y: 0.7, width: 0.1, height: 0.1))
        let supplemental = human(face.personFallback.boundingBox)
        XCTAssertEqual(PurelinePersonRegionPlanner.additionalBodies(native: [face.personFallback],
            supplemental: [supplemental], faces: [face]).map(\.id), [supplemental.id])
    }

    private func human(_ box: CGRect) -> HumanDetection {
        HumanDetection(id: UUID(), confidence: 0.9, boundingBox: box, source: .humanRectangle)
    }

    private func face(_ box: CGRect) -> PurelineFaceObservation {
        PurelineFaceObservation(id: UUID(), confidence: 0.9, boundingBox: box)
    }
}
