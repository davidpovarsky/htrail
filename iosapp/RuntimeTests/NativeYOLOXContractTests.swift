import CoreGraphics
import CoreML
import Foundation
import XCTest
@testable import ImageFilterCore

final class NativeYOLOXContractTests: XCTestCase {
    private func output(_ rows: [(Int, Float, Float, Float, Float, Float, Int)]) -> [Float] {
        var values = [Float](repeating: 0, count: NativeYOLOXCore.rows * NativeYOLOXCore.attributes)
        for (row, x, y, width, height, confidence, category) in rows {
            let start = row * 85
            values[start] = x; values[start + 1] = y; values[start + 2] = width; values[start + 3] = height
            values[start + 4] = confidence; values[start + 5 + category] = 1
        }
        return values
    }

    func testExactNMSBoundaryAndOtherClassIsolation() throws {
        // Nested boxes have exact 1/2 IoU: equality must suppress the lower score.
        let values = output([(0, 2, 1, 4, 2, 0.9, 0), (1, 1, 1, 2, 2, 0.8, 0),
                             (2, 2, 1, 4, 2, 0.99, 1)])
        let detections = try NativeYOLOXCore.decode(values, width: 4, height: 4, scale: 1)
        XCTAssertEqual(detections.map(\.row), [0])
    }

    func testClampsEdgesUsesBottomLeftAndRejectsSubpixelBoxes() throws {
        let values = output([(0, 1, 1, 4, 4, 0.9, 0), (1, 3, 3, 0.5, 0.5, 0.8, 0)])
        let detections = try NativeYOLOXCore.decode(values, width: 4, height: 8, scale: 1)
        XCTAssertEqual(detections.count, 1)
        let d = try XCTUnwrap(detections.first)
        XCTAssertEqual(d.x, 0); XCTAssertEqual(d.y, 0); XCTAssertEqual(d.width, 0.75); XCTAssertEqual(d.height, 0.375)
        XCTAssertEqual(d.visionBox, CGRect(x: 0, y: 0.625, width: 0.75, height: 0.375))
    }

    func testMalformedOutputAndConfidenceRemainFailures() {
        XCTAssertThrowsError(try NativeYOLOXCore.decode([], width: 4, height: 4, scale: 1))
        var values = output([]); values[7] = .nan
        XCTAssertThrowsError(try NativeYOLOXCore.decode(values, width: 4, height: 4, scale: 1))
        values = output([(0, 2, 2, 2, 2, 1.1, 0)])
        XCTAssertThrowsError(try NativeYOLOXCore.decode(values, width: 4, height: 4, scale: 1))
    }

    func testTopLeftPaddingAndBGRChannels() throws {
        // Uniform RGB(10,20,30) makes interpolation independent and exposes channel/padding mistakes.
        let p = try NativeYOLOXCore.prepareRGB([10, 20, 30, 10, 20, 30], width: 2, height: 1)
        XCTAssertEqual(p.resizedWidth, 416); XCTAssertEqual(p.resizedHeight, 208); XCTAssertEqual(p.scale, 208)
        XCTAssertEqual(p.tensor[0], 30); XCTAssertEqual(p.tensor[416 * 416], 20); XCTAssertEqual(p.tensor[2 * 416 * 416], 10)
        XCTAssertEqual(p.tensor[208 * 416], 114); XCTAssertEqual(p.tensor[3 * 416 * 416 - 1], 114)
    }

    func testPreparedTensorRoundTripAndOutputShapeChecks() throws {
        let p = try NativeYOLOXCore.prepareRGB([0, 128, 255], width: 1, height: 1)
        let input = try NativeYOLOXCore.inputArray(p.tensor)
        XCTAssertEqual(input.shape.map(\.intValue), [1, 3, 416, 416]); XCTAssertEqual(input.dataType, .float32)
        XCTAssertEqual(input[[0, 0, 0, 0]].floatValue, 255)
        XCTAssertThrowsError(try NativeYOLOXCore.outputValues(input))
        XCTAssertThrowsError(try NativeYOLOXCore.inputArray([.infinity]))
    }

    private func input() throws -> PurelineInferenceImage {
        let bytes = Data([UInt8](repeating: 255, count: 4 * 4 * 4))
        let provider = try XCTUnwrap(CGDataProvider(data: bytes as CFData))
        let image = try XCTUnwrap(CGImage(width: 4, height: 4, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: 16,
            space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipLast.rawValue),
            provider: provider, decode: nil, shouldInterpolate: false, intent: .defaultIntent))
        return PurelineInferenceImage(image: image)
    }

    func testSuccessfulNonemptyVisionNeverCallsSupplemental() throws {
        let person = HumanDetection(id: UUID(), confidence: 0.8, boundingBox: CGRect(x: 0, y: 0, width: 1, height: 1), source: .humanRectangle)
        var base = PurelineNativeInferenceDriver.live(); base.detectPeople = { _ in [person] }
        let trace = NativeYOLOXExperiment.Trace()
        let driver = NativeYOLOXExperiment.addingSupplementalDetector(to: base, trace: trace) { _ in XCTFail("Unexpected supplemental invocation"); throw TestFailure.unexpected }
        let actual = try driver.detectPeople(input())
        XCTAssertEqual(actual.map(\.id), [person.id]); XCTAssertEqual(trace.take().events.first?.stage, "vision_nonempty")
    }

    func testVisionThrowDoesNotBecomeEmptySuccess() throws {
        var base = PurelineNativeInferenceDriver.live(); base.detectPeople = { _ in throw TestFailure.primary }
        let trace = NativeYOLOXExperiment.Trace()
        let driver = NativeYOLOXExperiment.addingSupplementalDetector(to: base, trace: trace) { _ in XCTFail("Fallback after primary failure"); throw TestFailure.unexpected }
        XCTAssertThrowsError(try driver.detectPeople(input())) { XCTAssertEqual($0 as? TestFailure, .primary) }
        XCTAssertEqual(trace.take().events.first?.supplementalCalled, false)
    }

    func testSupplementalSeamMapsGeometryWithoutReplacingNativePasses() throws {
        var base = PurelineNativeInferenceDriver.live(); base.detectPeople = { _ in [] }
        let trace = NativeYOLOXExperiment.Trace()
        let d = NativeYOLOXCore.Detection(row: 42, confidence: 0.75, x: 0.1, y: 0.2, width: 0.3, height: 0.4)
        let driver = NativeYOLOXExperiment.addingSupplementalDetector(to: base, trace: trace) { _ in .init(detections: [d], inputTensorSHA256: nil) }
        XCTAssertTrue(try driver.detectPeople(input()).isEmpty)
        XCTAssertEqual(trace.take().events.first?.stage, "vision_empty")
        let supplemental = try XCTUnwrap(driver.detectSupplementalPeople)
        let actual = try supplemental(input())
        XCTAssertEqual(actual.count, 1); XCTAssertEqual(actual[0].boundingBox.minY, 0.4, accuracy: 1e-12)
        XCTAssertEqual(actual[0].source, .humanRectangle)
        let event = try XCTUnwrap(trace.take().events.first)
        XCTAssertEqual(event.backend, "experimentalYOLOXNano"); XCTAssertEqual(event.visionCount, 0); XCTAssertTrue(event.supplementalCalled)
    }

    func testSupplementalFailurePropagatesUnchanged() throws {
        var base = PurelineNativeInferenceDriver.live(); base.detectPeople = { _ in [] }
        let trace = NativeYOLOXExperiment.Trace()
        let driver = NativeYOLOXExperiment.addingSupplementalDetector(to: base, trace: trace) { _ in throw TestFailure.secondary }
        let supplemental = try XCTUnwrap(driver.detectSupplementalPeople)
        XCTAssertThrowsError(try supplemental(input())) { XCTAssertEqual($0 as? TestFailure, .secondary) }
        XCTAssertEqual(trace.take().events.first?.stage, "supplemental_failed")
    }

    func testNativeFaceResultIsPreservedAndTracedWithoutSupplemental() throws {
        let face = PurelineFaceObservation(id: UUID(), confidence: 0.9,
            boundingBox: CGRect(x: 0.2, y: 0.3, width: 0.1, height: 0.1))
        var base = PurelineNativeInferenceDriver.live(); base.detectFaces = { _ in [face] }
        let trace = NativeYOLOXExperiment.Trace()
        let driver = NativeYOLOXExperiment.addingSupplementalDetector(to: base, trace: trace) { _ in
            XCTFail("Native face pass must not run the supplemental detector"); throw TestFailure.unexpected
        }
        let actual = try driver.detectFaces(input())
        XCTAssertEqual(actual.map(\.id), [face.id])
        let event = try XCTUnwrap(trace.take().events.first)
        XCTAssertEqual(event.stage, "vision_faces_nonempty"); XCTAssertEqual(event.faceCount, 1)
        XCTAssertFalse(event.supplementalCalled)
    }

    func testNativeFaceFailureIsPreservedAndProductOwnsSupplementalModel() throws {
        var base = PurelineNativeInferenceDriver.live()
        XCTAssertNotNil(base.detectSupplementalPeople)
        XCTAssertEqual(base.supplementalModelName, "YOLOX-Nano")
        base.detectFaces = { _ in throw TestFailure.primary }
        let trace = NativeYOLOXExperiment.Trace()
        let driver = NativeYOLOXExperiment.addingSupplementalDetector(to: base, trace: trace) { _ in
            XCTFail("Native face failure must not run the supplemental detector"); throw TestFailure.unexpected
        }
        XCTAssertThrowsError(try driver.detectFaces(input())) { XCTAssertEqual($0 as? TestFailure, .primary) }
        XCTAssertEqual(trace.take().events.first?.stage, "vision_faces_failed")
    }

    private enum TestFailure: Error, Equatable { case primary, secondary, unexpected }
}
