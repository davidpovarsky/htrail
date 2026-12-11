import CoreGraphics
import Foundation
import ImageIO
@testable import ImageFilterCore
import XCTest

@MainActor
final class PurelineNativeCoverageTests: XCTestCase {
    nonisolated private enum InjectedFailure: Error { case failed }
    private actor Calls {
        var mobileIDs: [UUID] = []
        var mobileSizes: [[Int]] = []
        var mobileSources: [DetectionSource] = []
        var nudeSizes: [[Int]] = []
        func mobile(_ crop: PersonCrop) {
            mobileIDs.append(crop.id); mobileSizes.append([crop.image.width, crop.image.height])
            mobileSources.append(crop.detectionSource)
        }
        func nude(_ image: PurelineInferenceImage) { nudeSizes.append([image.image.width, image.image.height]) }
    }
    nonisolated private final class DetectionCalls: @unchecked Sendable {
        private let lock = NSLock()
        private var values: [String] = []
        func record(_ stage: String) { lock.lock(); values.append(stage); lock.unlock() }
        func snapshot() -> [String] { lock.lock(); defer { lock.unlock() }; return values }
    }

    func testCompleteBenignInputAllowsOnlyAfterEveryConfiguredStage() async throws {
        let calls = Calls(), people = Self.people(2)
        var driver = Self.driver(people: people)
        driver.classifyMobile = { crop in await calls.mobile(crop); return Self.classification(crop) }
        driver.classifyNude = { image in await calls.nude(image); return Self.emptyNude }
        let result = try await classify(driver)
        XCTAssertTrue(result.allowed)
        XCTAssertTrue(result.coverage.complete)
        XCTAssertTrue(result.coverage.allowEvidenceComplete)
        XCTAssertFalse(result.coverage.blockEvidenceSufficient)
        XCTAssertEqual(result.coverage.mobileClassifiedPersonCount, 2)
        XCTAssertEqual(result.coverage.nudeClassifiedPersonCount, 2)
        XCTAssertTrue(result.coverage.fullImageNudeNetComplete)
        XCTAssertTrue(result.coverage.reasons.isEmpty)
        let count = await calls.nudeSizes.count
        XCTAssertEqual(count, 3, "Two original crops plus one full-image stage, with no repeated geometry inference")
    }

    func testThirteenthUninspectedPersonCannotBecomeAllow() async throws {
        let people = Self.people(13), calls = Calls()
        let thirteenth = people[12].id
        var driver = Self.driver(people: people)
        driver.classifyMobile = { crop in
            await calls.mobile(crop)
            return Self.classification(crop, blocks: crop.id == thirteenth)
        }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.risk, "incomplete-evidence")
        XCTAssertEqual(result.coverage.personCount, 13)
        XCTAssertEqual(result.coverage.selectedPersonCount, 12)
        XCTAssertEqual(result.coverage.mobileClassifiedPersonCount, 12)
        XCTAssertFalse(result.coverage.allowEvidenceComplete)
        XCTAssertFalse(result.coverage.blockEvidenceSufficient)
        XCTAssertTrue(result.coverage.reasons.contains("person-limit-exceeded"))
        let ids = await calls.mobileIDs
        XCTAssertEqual(ids.count, 12)
        XCTAssertFalse(ids.contains(thirteenth))
    }

    func testValidPositiveCanDenyAnOverflowWithoutClaimingCompleteCoverage() async throws {
        var driver = Self.driver(people: Self.people(13))
        driver.classifyMobile = { Self.classification($0, blocks: true) }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.risk, "person-policy")
        XCTAssertFalse(result.coverage.complete)
        XCTAssertTrue(result.coverage.blockEvidenceSufficient)
        XCTAssertEqual(result.coverage.mobileClassifiedPersonCount, 1)
    }

    func testMissingCropCannotAllowEvenWithConfiguredFailOpen() async throws {
        var driver = Self.driver(people: Self.people(1))
        driver.crop = { _, _, _ in nil }
        var configuration = PurelineFilterConfiguration.builtIn
        configuration.failurePolicy.classifierError = .failOpen
        let result = try await classify(driver, configuration: configuration)
        XCTAssertFalse(result.allowed, "Return an incomplete denied result, not an error routed to configurable failOpen")
        XCTAssertEqual(result.risk, "incomplete-evidence")
        XCTAssertEqual(result.coverage.validCropCount, 0)
        XCTAssertTrue(result.coverage.reasons.contains("crop-failed"))
    }

    func testZeroConfiguredCropBudgetDoesNotApproveKnownPeople() async throws {
        var configuration = Self.mobileOnly
        configuration.personDetection.maximumPersonCrops = 0
        let result = try await classify(Self.driver(people: Self.people(1)), configuration: configuration)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.coverage.personCount, 1)
        XCTAssertEqual(result.coverage.mobileClassifiedPersonCount, 0)
    }

    func testFiniteVisionEdgeBoxUsesVisibleCropAndPreservesIdentity() async throws {
        let detection = HumanDetection(id: UUID(), confidence: 0.9,
            boundingBox: CGRect(x: -0.02, y: -0.03, width: 1.04, height: 1.06), source: .humanRectangle)
        let calls = Calls()
        var driver = Self.driver(people: [detection])
        driver.classifyMobile = { crop in await calls.mobile(crop); return Self.classification(crop) }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertTrue(result.allowed)
        XCTAssertTrue(result.coverage.complete)
        XCTAssertEqual(result.coverage.validCropCount, 1)
        let ids = await calls.mobileIDs
        XCTAssertEqual(ids, [detection.id])
        XCTAssertFalse(result.coverage.reasons.contains("invalid-detection"))
    }

    func testEntirelyOutsideDegenerateAndNonFiniteBoxesRemainIncomplete() async throws {
        let boxes = [CGRect(x: 1.1, y: 0.1, width: 0.2, height: 0.2),
                     CGRect(x: 0.1, y: 0.1, width: 0, height: 0.2),
                     CGRect(x: CGFloat.nan, y: 0.1, width: 0.2, height: 0.2),
                     CGRect(x: 0, y: 0, width: CGFloat.infinity, height: 0.2)]
        for box in boxes {
            let detection = HumanDetection(id: UUID(), confidence: 0.9, boundingBox: box, source: .humanRectangle)
            let result = try await classify(Self.driver(people: [detection]), configuration: Self.mobileOnly)
            XCTAssertFalse(result.allowed)
            XCTAssertEqual(result.coverage.validCropCount, 0)
            XCTAssertTrue(result.coverage.reasons.contains("invalid-detection"))
        }
    }

    func testPartiallyOffImageFaceUsesItsVisibleSourceRegion() async throws {
        var driver = Self.driver(people: Self.people(1))
        driver.detectFaces = { _ in [PurelineFaceObservation(id: UUID(), confidence: 0.8,
            boundingBox: CGRect(x: -0.1, y: 0.3, width: 0.3, height: 0.3))] }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertTrue(result.allowed)
        XCTAssertTrue(result.coverage.faceGeometryComplete)
        XCTAssertEqual(result.coverage.uncoveredFaceCount, 0)
    }

    func testMismatchedClassificationIdentityIsNotPositiveProof() async throws {
        var driver = Self.driver(people: Self.people(1))
        driver.classifyMobile = { crop in Self.classification(crop, blocks: true, id: UUID()) }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.risk, "incomplete-evidence")
        XCTAssertFalse(result.coverage.blockEvidenceSufficient)
        XCTAssertTrue(result.coverage.reasons.contains("mobileclip-evidence-invalid"))
    }

    func testNonFiniteScoresCannotBecomeAllowOrPositiveProof() async throws {
        var driver = Self.driver(people: Self.people(1))
        driver.classifyMobile = { crop in Self.classification(crop, woman: .nan) }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.risk, "incomplete-evidence")
        XCTAssertNil(result.highestWomanScore)
        XCTAssertFalse(result.coverage.blockEvidenceSufficient)
    }

    func testPerCropModelFailureDeniesWithoutThrowingThroughFailOpen() async throws {
        var driver = Self.driver(people: Self.people(1))
        driver.classifyMobile = { _ in throw InjectedFailure.failed }
        var configuration = Self.mobileOnly
        configuration.failurePolicy.classifierError = .failOpen
        let result = try await classify(driver, configuration: configuration)
        XCTAssertFalse(result.allowed)
        XCTAssertTrue(result.coverage.reasons.contains("mobileclip-inference-failed"))
    }

    func testUnavailableModelDoesNotAllowAZeroEvidenceDecision() async throws {
        var driver = Self.driver(people: Self.people(1))
        driver.prepareMobile = { throw InjectedFailure.failed }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.coverage.mobileClassifiedPersonCount, 0)
        XCTAssertTrue(result.coverage.reasons.contains("mobileclip-unavailable"))
    }

    func testRequiredNudeCropFailurePreventsAllow() async throws {
        var driver = Self.driver(people: Self.people(1))
        driver.classifyNude = { _ in throw InjectedFailure.failed }
        let result = try await classify(driver)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.coverage.mobileClassifiedPersonCount, 1)
        XCTAssertTrue(result.coverage.reasons.contains("nudenet-crop-failed"))
        XCTAssertTrue(result.coverage.reasons.contains("nudenet-full-image-failed"))
    }

    func testValidMobilePositiveSurvivesOtherModelFailureAsPartialBlock() async throws {
        var driver = Self.driver(people: Self.people(1))
        driver.classifyMobile = { Self.classification($0, blocks: true) }
        driver.classifyNude = { _ in throw InjectedFailure.failed }
        var configuration = PurelineFilterConfiguration.builtIn
        configuration.pipeline.shortCircuitOnBlock = false
        let result = try await classify(driver, configuration: configuration)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.risk, "person-policy")
        XCTAssertFalse(result.coverage.complete)
        XCTAssertTrue(result.coverage.blockEvidenceSufficient)
    }

    func testValidNudePositiveSurvivesMissingPersonCrop() async throws {
        var driver = Self.driver(people: Self.people(1))
        driver.crop = { _, _, _ in nil }
        driver.classifyNude = { _ in Self.nudeBatch(label: "FEMALE_BREAST_EXPOSED", confidence: 0.9) }
        let result = try await classify(driver)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.risk, "nudity")
        XCTAssertFalse(result.coverage.complete)
        XCTAssertTrue(result.coverage.blockEvidenceSufficient)
    }

    func testInvalidNudeDetectionCannotSupplyPositiveProof() async throws {
        var driver = Self.driver(people: Self.people(1))
        driver.classifyNude = { _ in Self.nudeBatch(label: "FEMALE_BREAST_EXPOSED", confidence: .nan) }
        let result = try await classify(driver)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.risk, "incomplete-evidence")
        XCTAssertFalse(result.coverage.blockEvidenceSufficient)
        XCTAssertTrue(result.coverage.reasons.contains("nudenet-evidence-invalid"))
    }

    func testDetectionFailureCannotBeErasedByWholeImageFallback() async throws {
        var driver = Self.driver(people: [])
        driver.detectPeople = { _ in throw InjectedFailure.failed }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertFalse(result.allowed)
        XCTAssertFalse(result.coverage.personDetectionComplete)
        XCTAssertTrue(result.coverage.reasons.contains("person-detection-failed"))
    }

    func testFaceGeometryFailureCannotApproveATallCrop() async throws {
        var driver = Self.driver(people: Self.people(1))
        driver.detectFaces = { _ in throw InjectedFailure.failed }
        let result = try await classify(driver, configuration: Self.mobileOnly, width: 80, height: 240)
        XCTAssertFalse(result.allowed)
        XCTAssertFalse(result.coverage.faceGeometryComplete)
        XCTAssertTrue(result.coverage.reasons.contains("face-geometry-failed"))
    }

    func testUncoveredFaceCannotBeHiddenByAnOtherwiseValidSquarePersonCrop() async throws {
        let person = HumanDetection(id: UUID(), confidence: 0.9,
            boundingBox: CGRect(x: 0, y: 0, width: 0.25, height: 0.25), source: .humanRectangle)
        var driver = Self.driver(people: [person])
        driver.detectFaces = { _ in [Self.uncoveredFace] }
        var configuration = Self.mobileOnly
        configuration.personDetection.horizontalCropPadding = 0
        configuration.personDetection.verticalCropPadding = 0
        configuration.personDetection.maximumPersonCrops = 1
        let result = try await classify(driver, configuration: configuration, width: 200, height: 200)
        XCTAssertFalse(result.allowed, "Square crops still require face discovery; a full crop budget cannot authorize an omitted face")
        XCTAssertEqual(result.coverage.uncoveredFaceCount, 1)
        XCTAssertEqual(result.coverage.mobileClassifiedPersonCount, 1)
        XCTAssertTrue(result.coverage.reasons.contains("known-face-without-independent-inspection"))
        XCTAssertTrue(result.coverage.reasons.contains("person-limit-exceeded"))
        XCTAssertEqual(result.coverage.selectedPersonCount, 1)
    }

    func testUncoveredFaceIsActuallyInspectedWithinTheExistingCropBudget() async throws {
        let person = HumanDetection(id: UUID(), confidence: 0.9,
            boundingBox: CGRect(x: 0, y: 0, width: 0.25, height: 0.25), source: .humanRectangle)
        let calls = Calls()
        var driver = Self.driver(people: [person])
        driver.detectFaces = { _ in [Self.uncoveredFace] }
        driver.classifyMobile = { crop in await calls.mobile(crop); return Self.classification(crop) }
        var configuration = Self.mobileOnly
        configuration.personDetection.horizontalCropPadding = 0
        configuration.personDetection.verticalCropPadding = 0
        let result = try await classify(driver, configuration: configuration, width: 200, height: 200)
        XCTAssertTrue(result.allowed)
        XCTAssertTrue(result.coverage.complete)
        XCTAssertEqual(result.coverage.personCount, 2)
        XCTAssertEqual(result.coverage.selectedPersonCount, 2)
        XCTAssertEqual(result.coverage.mobileClassifiedPersonCount, 2)
        XCTAssertEqual(result.coverage.supplementalFaceRegionCount, 1)
        XCTAssertEqual(result.coverage.uncoveredFaceCount, 0)
        let sources = await calls.mobileSources
        XCTAssertEqual(sources, [.humanRectangle, .faceFallback], "The existing source-specific face policy remains in use")
    }

    func testSupplementalFaceCropFailureStillPreventsAllow() async throws {
        let person = HumanDetection(id: UUID(), confidence: 0.9,
            boundingBox: CGRect(x: 0, y: 0, width: 0.25, height: 0.25), source: .humanRectangle)
        var driver = Self.driver(people: [person])
        driver.detectFaces = { _ in [Self.uncoveredFace] }
        let original = driver.crop
        driver.crop = { input, detection, configuration in
            detection.source == .faceFallback ? nil : original(input, detection, configuration)
        }
        let result = try await classify(driver, configuration: Self.mobileOnly, width: 200, height: 200)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.coverage.validCropCount, 1)
        XCTAssertEqual(result.coverage.personCount, 2)
        XCTAssertEqual(result.coverage.uncoveredFaceCount, 1)
        XCTAssertTrue(result.coverage.reasons.contains("crop-failed"))
    }

    func testDisabledFaceFallbackKeepsIncompleteGuardWithoutForcingExtraInference() async throws {
        let person = HumanDetection(id: UUID(), confidence: 0.9,
            boundingBox: CGRect(x: 0, y: 0, width: 0.25, height: 0.25), source: .humanRectangle)
        var driver = Self.driver(people: [person])
        driver.detectFaces = { _ in [Self.uncoveredFace] }
        var configuration = Self.mobileOnly
        configuration.personDetection.useFaceFallback = false
        let result = try await classify(driver, configuration: configuration, width: 200, height: 200)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.coverage.supplementalFaceRegionCount, 0)
        XCTAssertEqual(result.coverage.mobileClassifiedPersonCount, 1)
        XCTAssertEqual(result.coverage.uncoveredFaceCount, 1)
    }

    func testSupplementalFaceModelFailureCannotBeHiddenByItsSuccessfulCrop() async throws {
        let person = HumanDetection(id: UUID(), confidence: 0.9,
            boundingBox: CGRect(x: 0, y: 0, width: 0.25, height: 0.25), source: .humanRectangle)
        var driver = Self.driver(people: [person])
        driver.detectFaces = { _ in [Self.uncoveredFace] }
        driver.classifyMobile = { crop in
            if crop.detectionSource == .faceFallback { throw InjectedFailure.failed }
            return Self.classification(crop)
        }
        let result = try await classify(driver, configuration: Self.mobileOnly, width: 200, height: 200)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.coverage.validCropCount, 2)
        XCTAssertEqual(result.coverage.mobileClassifiedPersonCount, 1)
        XCTAssertEqual(result.coverage.uncoveredFaceCount, 0)
        XCTAssertTrue(result.coverage.reasons.contains("mobileclip-inference-failed"))
    }

    func testUncoveredFaceDoesNotInvalidateARealPositiveDenial() async throws {
        let person = HumanDetection(id: UUID(), confidence: 0.9,
            boundingBox: CGRect(x: 0, y: 0, width: 0.25, height: 0.25), source: .humanRectangle)
        var driver = Self.driver(people: [person])
        driver.detectFaces = { _ in [Self.uncoveredFace] }
        driver.classifyMobile = { Self.classification($0, blocks: true) }
        let result = try await classify(driver, configuration: Self.mobileOnly, width: 200, height: 200)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.risk, "person-policy")
        XCTAssertFalse(result.coverage.complete)
        XCTAssertTrue(result.coverage.blockEvidenceSufficient)
        XCTAssertEqual(result.coverage.uncoveredFaceCount, 0)
        XCTAssertEqual(result.coverage.supplementalFaceRegionCount, 1)
    }

    func testFaceCoveredByAnotherInspectedCropDoesNotForcePaddingOrDenial() async throws {
        let edge = HumanDetection(id: UUID(), confidence: 0.9,
            boundingBox: CGRect(x: 0, y: 0, width: 0.1, height: 0.3), source: .humanRectangle)
        var driver = Self.driver(people: Self.people(1) + [edge])
        driver.detectFaces = { _ in [Self.uncoveredFace] }
        var configuration = Self.mobileOnly
        configuration.personDetection.horizontalCropPadding = 0
        configuration.personDetection.verticalCropPadding = 0
        let result = try await classify(driver, configuration: configuration, width: 200, height: 200)
        XCTAssertTrue(result.allowed)
        XCTAssertTrue(result.coverage.complete)
        XCTAssertEqual(result.coverage.uncoveredFaceCount, 0)
        XCTAssertEqual(result.coverage.facePreservingCropCount, 0)
    }

    func testCropMetadataMustCorrespondToTheSelectedDetection() async throws {
        let person = HumanDetection(id: UUID(), confidence: 0.9,
            boundingBox: CGRect(x: 0.2, y: 0.2, width: 0.4, height: 0.4), source: .humanRectangle)
        var driver = Self.driver(people: [person])
        let original = driver.crop
        driver.crop = { input, detection, configuration in
            guard let crop = original(input, detection, configuration) else { return nil }
            return PersonCrop(id: crop.id, image: crop.image,
                sourceBoundingBox: CGRect(x: 0, y: 0, width: 1, height: 1),
                expandedBoundingBox: crop.expandedBoundingBox, pixelRect: crop.pixelRect,
                detectionConfidence: crop.detectionConfidence, detectionSource: crop.detectionSource)
        }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.coverage.validCropCount, 0)
        XCTAssertTrue(result.coverage.reasons.contains("crop-identity-mismatch"))
    }

    func testClassificationBoxMustCorrespondToItsLinkedCrop() async throws {
        var driver = Self.driver(people: Self.people(1))
        driver.classifyMobile = { crop in
            Self.classification(crop, blocks: true,
                box: NormalizedBoundingBox(x: 0.1, y: 0.1, width: 0.5, height: 0.5))
        }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.risk, "incomplete-evidence")
        XCTAssertFalse(result.coverage.blockEvidenceSufficient)
        XCTAssertTrue(result.coverage.reasons.contains("mobileclip-evidence-invalid"))
    }

    func testBothNudeNetFaceLabelsTriggerSameGeometryWithoutExtraInference() async throws {
        for label in ["FACE_MALE", "FACE_FEMALE"] {
            let calls = Calls()
            var driver = Self.driver(people: Self.people(1))
            driver.classifyMobile = { crop in await calls.mobile(crop); return Self.classification(crop) }
            driver.classifyNude = { image in
                await calls.nude(image)
                return Self.nudeBatch(label: label, confidence: 0.8,
                    box: NormalizedBoundingBox(x: 0.2, y: 0.8, width: 0.5, height: 0.15))
            }
            var configuration = PurelineFilterConfiguration.builtIn
            configuration.nudeNet.runFullImage = false
            let result = try await classify(driver, configuration: configuration, width: 80, height: 240)
            XCTAssertTrue(result.allowed, "Face labels supply geometry, not a new block policy")
            XCTAssertEqual(result.coverage.facePreservingCropCount, 1)
            XCTAssertEqual(result.coverage.faceShiftedCropCount, 1)
            let mobile = await calls.mobileSizes, nude = await calls.nudeSizes
            XCTAssertEqual(mobile, [[80, 80]], "The unchanged encoder does its usual resize after the smallest necessary source shift")
            XCTAssertEqual(nude, [[80, 240]], "NudeNet must receive the unchanged crop exactly once")
        }
    }

    func testOffSemanticsSkipAllDecodeAndInference() async throws {
        var driver = Self.driver(people: Self.people(1))
        driver.prepareMobile = { throw InjectedFailure.failed }
        driver.prepareNude = { throw InjectedFailure.failed }
        let analyzer = DirectImageSafetyAnalyzer(driver: driver)
        var configuration = PurelineFilterConfiguration.builtIn
        configuration.enabled = false
        await analyzer.apply(configuration: configuration, revisionHash: "test-off")
        let result = try await analyzer.classify(imageData: Data([0]), mimeType: "image/jpeg")
        XCTAssertTrue(result.allowed)
        XCTAssertEqual(result.risk, "disabled")
        XCTAssertEqual(result.coverage.reasons, ["filter-disabled"])
        let attempts = await analyzer.preparationAttemptCount()
        XCTAssertEqual(attempts, 0)
    }

    func testCancelledInspectionProducesAnIncompleteDenial() async throws {
        let analyzer = DirectImageSafetyAnalyzer(driver: Self.driver(people: Self.people(1)))
        let data = try Self.imageData(width: 80, height: 80)
        let task = Task { try await analyzer.classify(imageData: data, mimeType: "image/png") }
        task.cancel()
        let result = try await task.value
        XCTAssertFalse(result.allowed)
        XCTAssertTrue(result.coverage.reasons.contains("inspection-cancelled"))
    }

    func testWholeImageFallbackPassesTheFullFrameAndReportsItsOwnCounter() async throws {
        let calls = Calls()
        var driver = Self.driver(people: [])
        driver.classifyMobile = { crop in await calls.mobile(crop); return Self.classification(crop) }
        let result = try await classify(driver, configuration: Self.mobileOnly, width: 120, height: 40)
        XCTAssertTrue(result.allowed)
        XCTAssertTrue(result.coverage.complete)
        XCTAssertEqual(result.coverage.wholeImagePreservingCropCount, 1)
        XCTAssertEqual(result.coverage.facePreservingCropCount, 0)
        let sizes = await calls.mobileSizes, sources = await calls.mobileSources
        XCTAssertEqual(sizes, [[256, 256]])
        XCTAssertEqual(sources, [.wholeImageFallback])
    }

    func testSupplementalFailureCannotBeHiddenBySuccessfulNativeBody() async throws {
        let detectionCalls = DetectionCalls(), calls = Calls(), people = Self.people(1)
        var driver = Self.driver(people: people)
        driver.detectPeople = { _ in detectionCalls.record("people"); return people }
        driver.detectFaces = { _ in detectionCalls.record("faces"); return [] }
        driver.detectSupplementalPeople = { _ in detectionCalls.record("supplemental"); throw InjectedFailure.failed }
        driver.classifyMobile = { crop in await calls.mobile(crop); return Self.classification(crop) }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertFalse(result.allowed); XCTAssertFalse(result.coverage.complete)
        XCTAssertFalse(result.coverage.personDetectionComplete)
        XCTAssertTrue(result.coverage.reasons.contains("person-detection-failed"))
        XCTAssertEqual(detectionCalls.snapshot(), ["people", "faces", "supplemental"])
        let sources = await calls.mobileSources
        XCTAssertEqual(sources, [.humanRectangle], "A failed supplemental stage cannot discard the existing native region")
    }

    func testSupplementalDetectorCannotDisplaceExistingFacePolicy() async throws {
        let detectionCalls = DetectionCalls(), calls = Calls()
        var driver = Self.driver(people: [])
        driver.detectPeople = { _ in detectionCalls.record("people"); return [] }
        driver.detectFaces = { _ in detectionCalls.record("faces"); return [Self.uncoveredFace] }
        driver.detectSupplementalPeople = { _ in detectionCalls.record("supplemental"); return Self.people(1) }
        driver.classifyMobile = { crop in
            await calls.mobile(crop)
            // The existing native face threshold and source category remain in use.
            return Self.classification(crop, blocks: true, woman: 0.49)
        }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertFalse(result.allowed); XCTAssertTrue(result.coverage.blockEvidenceSufficient)
        XCTAssertEqual(detectionCalls.snapshot(), ["people", "faces", "supplemental"])
        let sources = await calls.mobileSources
        XCTAssertEqual(sources, [.faceFallback], "The native face retains source-specific policy and can short-circuit before the extra body")
        XCTAssertEqual(result.coverage.personCount, 2)
    }

    func testSupplementalDetectorRunsAfterBothSuccessfulEmptyPassesOnlyOncePerImage() async throws {
        let detectionCalls = DetectionCalls(), calls = Calls()
        var driver = Self.driver(people: [])
        driver.detectPeople = { _ in detectionCalls.record("people"); return [] }
        driver.detectFaces = { _ in detectionCalls.record("faces"); return [] }
        driver.detectSupplementalPeople = { _ in detectionCalls.record("supplemental"); return Self.people(1) }
        driver.classifyMobile = { crop in await calls.mobile(crop); return Self.classification(crop) }
        let analyzer = DirectImageSafetyAnalyzer(driver: driver)
        await analyzer.apply(configuration: Self.mobileOnly, revisionHash: "supplemental-order-test")
        for _ in 0..<2 {
            let result = try await analyzer.classify(imageData: Self.imageData(width: 80, height: 80), mimeType: "image/png")
            XCTAssertTrue(result.allowed); XCTAssertTrue(result.coverage.complete)
        }
        XCTAssertEqual(detectionCalls.snapshot(), ["people", "faces", "supplemental", "people", "faces", "supplemental"])
        let sources = await calls.mobileSources
        XCTAssertEqual(sources, [.humanRectangle, .humanRectangle])
    }

    func testEmptySupplementalResultPreservesWholeImageFallback() async throws {
        let detectionCalls = DetectionCalls(), calls = Calls()
        var driver = Self.driver(people: [])
        driver.detectFaces = { _ in detectionCalls.record("faces"); return [] }
        driver.detectSupplementalPeople = { _ in detectionCalls.record("supplemental"); return [] }
        driver.classifyMobile = { crop in await calls.mobile(crop); return Self.classification(crop) }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertTrue(result.allowed); XCTAssertTrue(result.coverage.complete)
        XCTAssertEqual(detectionCalls.snapshot(), ["faces", "supplemental"])
        let sources = await calls.mobileSources
        XCTAssertEqual(sources, [.wholeImageFallback])
    }

    func testFailedNativeBodyNeverEntersSupplementalDetector() async throws {
        let detectionCalls = DetectionCalls()
        var driver = Self.driver(people: [])
        driver.detectPeople = { _ in throw InjectedFailure.failed }
        driver.detectFaces = { _ in detectionCalls.record("faces"); return [] }
        driver.detectSupplementalPeople = { _ in detectionCalls.record("supplemental"); return Self.people(1) }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertFalse(result.allowed); XCTAssertFalse(result.coverage.personDetectionComplete)
        XCTAssertTrue(result.coverage.reasons.contains("person-detection-failed"))
        XCTAssertEqual(detectionCalls.snapshot(), ["faces"])
    }

    func testFailedOrInvalidNativeFacesNeverEnterSupplementalDetector() async throws {
        for invalidGeometry in [false, true] {
            let detectionCalls = DetectionCalls()
            var driver = Self.driver(people: [])
            driver.detectFaces = { _ in
                detectionCalls.record("faces")
                if invalidGeometry {
                    return [.init(id: UUID(), confidence: .nan, boundingBox: CGRect(x: 0, y: 0, width: 1, height: 1))]
                }
                throw InjectedFailure.failed
            }
            driver.detectSupplementalPeople = { _ in detectionCalls.record("supplemental"); return Self.people(1) }
            let result = try await classify(driver, configuration: Self.mobileOnly)
            XCTAssertFalse(result.allowed); XCTAssertFalse(result.coverage.faceGeometryComplete)
            XCTAssertFalse(result.coverage.personDetectionComplete)
            XCTAssertEqual(detectionCalls.snapshot(), ["faces"])
        }
    }

    func testDisabledNativeFaceFallbackDoesNotAuthorizeSupplementalDetection() async throws {
        let detectionCalls = DetectionCalls()
        var driver = Self.driver(people: [])
        driver.detectFaces = { _ in detectionCalls.record("faces"); return [] }
        driver.detectSupplementalPeople = { _ in detectionCalls.record("supplemental"); return Self.people(1) }
        var configuration = Self.mobileOnly
        configuration.personDetection.useFaceFallback = false
        let result = try await classify(driver, configuration: configuration)
        XCTAssertTrue(result.allowed); XCTAssertTrue(result.coverage.complete)
        XCTAssertEqual(detectionCalls.snapshot(), ["faces"], "Face coverage is still checked without enabling disabled supplemental inference")
    }

    func testSupplementalFailureCannotBeErasedByWholeImageFallback() async throws {
        let detectionCalls = DetectionCalls()
        var driver = Self.driver(people: [])
        driver.detectFaces = { _ in detectionCalls.record("faces"); return [] }
        driver.detectSupplementalPeople = { _ in detectionCalls.record("supplemental"); throw InjectedFailure.failed }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertFalse(result.allowed); XCTAssertFalse(result.coverage.personDetectionComplete)
        XCTAssertTrue(result.coverage.reasons.contains("person-detection-failed"))
        XCTAssertEqual(detectionCalls.snapshot(), ["faces", "supplemental"])
    }

    func testRetainedThreeFaceGeometryGetsThreeIndependentlyLinkedInputs() async throws {
        // Geometry from the preserved six-ID observation, fourth-29. The first
        // expanded face crop contained the second face and previously skipped
        // its own linked input. These synthetic classifiers make no quality claim.
        let body = HumanDetection(id: UUID(), confidence: 0.5534451007843018,
            boundingBox: CGRect(x: 0.5413410230002834, y: 0.0014730095863342285,
                width: 0.2876677704654502, height: 0.8824556618928909), source: .humanRectangle)
        let faces: [PurelineFaceObservation] = [
            .init(id: UUID(), confidence: 0.8195444345474243,
                boundingBox: CGRect(x: 0.38378506898880005, y: 0.5357725024223328,
                    width: 0.08492612838745117, height: 0.10987746715545654)),
            .init(id: UUID(), confidence: 0.7674842476844788,
                boundingBox: CGRect(x: 0.3173005282878876, y: 0.665530264377594,
                    width: 0.06742818653583527, height: 0.0872386172413826)),
            .init(id: UUID(), confidence: 0.713216245174408,
                boundingBox: CGRect(x: 0.5603005886077881, y: 0.728743314743042,
                    width: 0.06648078560829163, height: 0.08601287752389908))
        ]
        let calls = Calls()
        var driver = Self.driver(people: [body])
        driver.detectFaces = { _ in faces }
        driver.classifyMobile = { crop in await calls.mobile(crop); return Self.classification(crop) }
        let result = try await classify(driver, configuration: Self.mobileOnly, width: 960, height: 742)
        XCTAssertTrue(result.allowed); XCTAssertTrue(result.coverage.complete)
        XCTAssertEqual(result.coverage.personCount, 3)
        XCTAssertEqual(result.coverage.supplementalFaceRegionCount, 2)
        XCTAssertEqual(result.coverage.uncoveredFaceCount, 0)
        let ids = await calls.mobileIDs, sources = await calls.mobileSources
        XCTAssertEqual(ids, [body.id, faces[0].id, faces[1].id])
        XCTAssertEqual(sources, [.humanRectangle, .faceFallback, .faceFallback])
    }

    func testTwoFacesInsideOneMixedBodyStillRequireTheirOwnBudget() async throws {
        let body = Self.people(1)[0]
        let faces: [PurelineFaceObservation] = [
            .init(id: UUID(), confidence: 0.9, boundingBox: CGRect(x: 0.2, y: 0.7, width: 0.1, height: 0.1)),
            .init(id: UUID(), confidence: 0.9, boundingBox: CGRect(x: 0.7, y: 0.7, width: 0.1, height: 0.1))
        ]
        var driver = Self.driver(people: [body])
        driver.detectFaces = { _ in faces }
        var configuration = Self.mobileOnly
        configuration.personDetection.maximumPersonCrops = 1
        let result = try await classify(driver, configuration: configuration, width: 200, height: 200)
        XCTAssertFalse(result.allowed); XCTAssertFalse(result.coverage.allowEvidenceComplete)
        XCTAssertEqual(result.coverage.personCount, 3)
        XCTAssertEqual(result.coverage.selectedPersonCount, 1)
        XCTAssertEqual(result.coverage.mobileClassifiedPersonCount, 1)
        XCTAssertEqual(result.coverage.uncoveredFaceCount, 2)
        XCTAssertTrue(result.coverage.reasons.contains("person-limit-exceeded"))
        XCTAssertTrue(result.coverage.reasons.contains("known-face-without-independent-inspection"))
    }

    func testSuccessfulPartialNativeCoverageAddsSupplementalBodyWithoutReplacingFace() async throws {
        let native = HumanDetection(id: UUID(), confidence: 0.9,
            boundingBox: CGRect(x: 0, y: 0, width: 0.3, height: 0.5), source: .humanRectangle)
        let extra = HumanDetection(id: UUID(), confidence: 0.8,
            boundingBox: CGRect(x: 0.6, y: 0.1, width: 0.3, height: 0.8), source: .humanRectangle)
        let face = PurelineFaceObservation(id: UUID(), confidence: 0.9,
            boundingBox: CGRect(x: 0.7, y: 0.7, width: 0.1, height: 0.1))
        let calls = Calls(), detectionCalls = DetectionCalls()
        var driver = Self.driver(people: [native])
        driver.detectPeople = { _ in detectionCalls.record("people"); return [native] }
        driver.detectFaces = { _ in detectionCalls.record("faces"); return [face] }
        driver.detectSupplementalPeople = { _ in detectionCalls.record("supplemental"); return [extra] }
        driver.classifyMobile = { crop in await calls.mobile(crop); return Self.classification(crop) }
        let result = try await classify(driver, configuration: Self.mobileOnly, width: 200, height: 200)
        XCTAssertTrue(result.allowed); XCTAssertTrue(result.coverage.complete)
        XCTAssertEqual(detectionCalls.snapshot(), ["people", "faces", "supplemental"])
        let ids = await calls.mobileIDs, sources = await calls.mobileSources
        XCTAssertEqual(ids, [native.id, face.id, extra.id])
        XCTAssertEqual(sources, [.humanRectangle, .faceFallback, .humanRectangle])
        XCTAssertEqual(result.coverage.personCount, 3)
        XCTAssertEqual(result.coverage.uncoveredFaceCount, 0)
    }

    func testNewLargeSupplementalBodyCannotEvictNativeFaceFromExistingBudget() async throws {
        let face = PurelineFaceObservation(id: UUID(), confidence: 0.9,
            boundingBox: CGRect(x: 0.4, y: 0.7, width: 0.1, height: 0.1))
        let calls = Calls()
        var driver = Self.driver(people: [])
        driver.detectFaces = { _ in [face] }
        driver.detectSupplementalPeople = { _ in Self.people(1) }
        driver.classifyMobile = { crop in await calls.mobile(crop); return Self.classification(crop) }
        var configuration = Self.mobileOnly
        configuration.personDetection.maximumPersonCrops = 1
        let result = try await classify(driver, configuration: configuration)
        XCTAssertFalse(result.allowed)
        XCTAssertEqual(result.coverage.personCount, 2)
        XCTAssertEqual(result.coverage.selectedPersonCount, 1)
        XCTAssertEqual(result.coverage.uncoveredFaceCount, 0)
        XCTAssertTrue(result.coverage.reasons.contains("person-limit-exceeded"))
        let ids = await calls.mobileIDs
        XCTAssertEqual(ids, [face.id])
    }

    func testFacelessBodyPreservesMobileFrameAndOriginalNudeInput() async throws {
        let calls = Calls()
        var driver = Self.driver(people: Self.people(1))
        driver.classifyMobile = { crop in await calls.mobile(crop); return Self.classification(crop) }
        driver.classifyNude = { input in await calls.nude(input); return Self.emptyNude }
        let result = try await classify(driver, width: 80, height: 240)
        XCTAssertTrue(result.allowed); XCTAssertTrue(result.coverage.complete)
        XCTAssertEqual(result.coverage.bodyPreservingCropCount, 1)
        XCTAssertEqual(result.coverage.facePreservingCropCount, 0)
        XCTAssertEqual(result.coverage.wholeImagePreservingCropCount, 0)
        let mobile = await calls.mobileSizes, nude = await calls.nudeSizes
        XCTAssertEqual(mobile, [[256, 256]])
        XCTAssertEqual(nude, [[80, 240], [80, 240]], "Original crop plus full frame, no extra NudeNet call")
    }

    func testMalformedSupplementalOutputCannotHideBehindBenignNativeBody() async throws {
        var driver = Self.driver(people: Self.people(1))
        driver.detectSupplementalPeople = { _ in
            [HumanDetection(id: UUID(), confidence: .nan,
                boundingBox: CGRect(x: 0, y: 0, width: 1, height: 1), source: .humanRectangle)]
        }
        let result = try await classify(driver, configuration: Self.mobileOnly)
        XCTAssertFalse(result.allowed); XCTAssertFalse(result.coverage.personDetectionComplete)
        XCTAssertEqual(result.coverage.mobileClassifiedPersonCount, 1)
        XCTAssertTrue(result.coverage.reasons.contains("invalid-detection"))
    }

    private func classify(_ driver: PurelineNativeInferenceDriver,
                          configuration: PurelineFilterConfiguration = .builtIn,
                          width: Int = 80, height: Int = 80) async throws -> DirectImageSafetyDecision {
        let analyzer = DirectImageSafetyAnalyzer(driver: driver)
        await analyzer.apply(configuration: configuration, revisionHash: "native-coverage-test")
        return try await analyzer.classify(imageData: Self.imageData(width: width, height: height), mimeType: "image/png")
    }

    nonisolated private static var mobileOnly: PurelineFilterConfiguration {
        var configuration = PurelineFilterConfiguration.builtIn
        configuration.models.nudeNet = false
        return configuration
    }

    nonisolated private static var emptyNude: NudeDetectionBatch { .init(detections: [], inferenceDurationMs: 0) }

    nonisolated private static var uncoveredFace: PurelineFaceObservation {
        .init(id: UUID(), confidence: 0.9, boundingBox: CGRect(x: 0.7, y: 0.7, width: 0.1, height: 0.1))
    }

    nonisolated private static func people(_ count: Int) -> [HumanDetection] {
        (0..<count).map { index in
            // Strictly decreasing area makes selection deterministic: the 13th
            // detection is definitely outside the existing largest-12 budget.
            let inset = Double(index) * 0.001
            return HumanDetection(id: UUID(), confidence: 0.9,
                boundingBox: CGRect(x: inset, y: inset, width: 1 - 2 * inset, height: 1 - 2 * inset), source: .humanRectangle)
        }
    }

    nonisolated private static func driver(people: [HumanDetection]) -> PurelineNativeInferenceDriver {
        PurelineNativeInferenceDriver(
            detectPeople: { _ in people }, detectFaces: { _ in [] },
            crop: { image, detection, configuration in
                PersonCropService(horizontalPaddingFraction: CGFloat(configuration.horizontalCropPadding),
                    verticalPaddingFraction: CGFloat(configuration.verticalCropPadding))
                    .crop(image: image.image, detection: detection)
            }, prepareMobile: {}, classifyMobile: { classification($0) },
            prepareNude: {}, classifyNude: { _ in emptyNude }
        )
    }

    nonisolated private static func classification(_ crop: PersonCrop, blocks: Bool = false,
                                                   id: UUID? = nil, woman: Float? = nil,
                                                   box: NormalizedBoundingBox? = nil) -> PersonClassification {
        PersonClassification(id: id ?? crop.id, detectionSource: crop.detectionSource,
            personDetectionConfidence: crop.detectionConfidence,
            boundingBox: box ?? NormalizedBoundingBox(x: Double(crop.sourceBoundingBox.minX), y: Double(crop.sourceBoundingBox.minY),
                width: Double(crop.sourceBoundingBox.width), height: Double(crop.sourceBoundingBox.height)),
            predictedClass: blocks ? .woman : .man, confidence: 0.95,
            scores: PersonScores(woman: woman ?? (blocks ? 0.95 : 0.01), man: blocks ? 0.01 : 0.95,
                uncertain: 0.02, notPerson: 0.02))
    }

    nonisolated private static func nudeBatch(label: String, confidence: Double,
                                             box: NormalizedBoundingBox = .init(x: 0.1, y: 0.1, width: 0.5, height: 0.5)) -> NudeDetectionBatch {
        NudeDetectionBatch(detections: [NudeDetection(classId: NudeNetLabels.classId(for: label)!,
            label: label, confidence: confidence, boundingBox: box)], inferenceDurationMs: 0)
    }

    nonisolated private static func imageData(width: Int, height: Int) throws -> Data {
        let context = try XCTUnwrap(CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
            bytesPerRow: width * 4, space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue))
        context.setFillColor(CGColor(gray: 0.5, alpha: 1))
        context.fill(CGRect(x: 0, y: 0, width: width, height: height))
        let image = try XCTUnwrap(context.makeImage())
        let data = NSMutableData()
        let destination = try XCTUnwrap(CGImageDestinationCreateWithData(data, "public.png" as CFString, 1, nil))
        CGImageDestinationAddImage(destination, image, nil)
        XCTAssertTrue(CGImageDestinationFinalize(destination))
        return data as Data
    }
}
