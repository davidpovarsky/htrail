#if DEBUG
import CoreML
import CoreVideo
import Foundation
@testable import ImageFilterCore
import XCTest

@MainActor
final class PurelineNativeDiagnosticRecorderTests: XCTestCase {
    func testInactiveObserverDoesNotEvaluateOrRetainInput() throws {
        let recorder = PurelineNativeDiagnosticRecorder()
        var called = false
        recorder.record("unused") { called = true; return ["value": 1] }
        XCTAssertFalse(called)
    }

    func testRunAndCaseOwnershipCannotResetForeignRunOrRepeatCase() throws {
        let recorder = PurelineNativeDiagnosticRecorder()
        let actual = try recorder.begin(cases: ["one"])
        defer { recorder.finish(token: actual) }
        XCTAssertThrowsError(try recorder.begin(cases: ["two"]))
        recorder.finish(token: UUID())
        try recorder.beginCase("one", token: actual)
        recorder.record("value") { ["value": 1] }
        XCTAssertThrowsError(try recorder.beginCase("one", token: actual))
        let captured = try recorder.endCase(token: actual)
        XCTAssertEqual(captured.events.count, 1)
        XCTAssertThrowsError(try recorder.beginCase("one", token: actual))
        XCTAssertThrowsError(try recorder.snapshot(token: UUID()))
    }

    func testContextRestoresAndStaleTokenCannotPolluteAnotherRun() throws {
        let recorder = PurelineNativeDiagnosticRecorder()
        let first = try recorder.begin(cases: ["first"])
        try recorder.beginCase("first", token: first)
        let stale = recorder.pushContext(["scope": "old"])
        recorder.finish(token: first)
        let current = try recorder.begin(cases: ["current"])
        defer { recorder.finish(token: current) }
        try recorder.beginCase("current", token: current)
        let outer = recorder.pushContext(["scope": "outer"])
        let inner = recorder.pushContext(["scope": "inner"])
        recorder.record("inner")
        recorder.popContext(inner)
        recorder.popContext(stale)
        recorder.record("outer")
        recorder.popContext(outer)
        let result = try recorder.endCase(token: current)
        let values = try result.events.map { try JSONSerialization.jsonObject(with: $0) as! [String: Any] }
        XCTAssertEqual((values[0]["context"] as? [String: String])?["scope"], "inner")
        XCTAssertEqual((values[1]["context"] as? [String: String])?["scope"], "outer")
        XCTAssertTrue(try recorder.snapshot(token: current).errors.isEmpty)
    }

    func testObservationFailureIsRetainedWithoutThrowingIntoProduct() throws {
        let recorder = PurelineNativeDiagnosticRecorder()
        let token = try recorder.begin(cases: ["invalid"])
        defer { recorder.finish(token: token) }
        try recorder.beginCase("invalid", token: token)
        recorder.record("nonfinite") { ["score": Double.nan] }
        let result = try recorder.endCase(token: token)
        XCTAssertTrue(result.events.isEmpty)
        XCTAssertEqual(result.errors.count, 1)
        XCTAssertEqual(try recorder.snapshot(token: token).errors.count, 1)
    }

    func testRecordCapacityIsBoundedAndFailsObservationGate() throws {
        let recorder = PurelineNativeDiagnosticRecorder()
        let token = try recorder.begin(cases: ["bound"])
        defer { recorder.finish(token: token) }
        try recorder.beginCase("bound", token: token)
        for index in 0..<300 { recorder.record("bounded") { ["index": index] } }
        let result = try recorder.endCase(token: token)
        XCTAssertEqual(result.events.count, 256)
        XCTAssertFalse(result.errors.isEmpty)
        XCTAssertLessThanOrEqual(try recorder.snapshot(token: token).bytes, 16 * 1024 * 1024)
    }

    func testPixelHashIgnoresPaddingButDetectsMeaningfulPixelChange() throws {
        var value: CVPixelBuffer?
        XCTAssertEqual(CVPixelBufferCreate(kCFAllocatorDefault, 3, 2, kCVPixelFormatType_32BGRA,
            [kCVPixelBufferBytesPerRowAlignmentKey: 64] as CFDictionary, &value), kCVReturnSuccess)
        let buffer = try XCTUnwrap(value)
        func fill(padding: UInt8, firstPixel: UInt8) throws {
            XCTAssertEqual(CVPixelBufferLockBaseAddress(buffer, []), kCVReturnSuccess)
            defer { CVPixelBufferUnlockBaseAddress(buffer, []) }
            let base = try XCTUnwrap(CVPixelBufferGetBaseAddress(buffer))
            let stride = CVPixelBufferGetBytesPerRow(buffer)
            XCTAssertGreaterThan(stride, 12)
            memset(base, Int32(padding), stride * 2)
            for row in 0..<2 { memset(base.advanced(by: row * stride), 1, 12) }
            base.storeBytes(of: firstPixel, as: UInt8.self)
        }
        try fill(padding: 9, firstPixel: 1)
        let first = try PurelineNativeDiagnosticRecorder.pixelBuffer(buffer)
        try fill(padding: 21, firstPixel: 1)
        let padding = try PurelineNativeDiagnosticRecorder.pixelBuffer(buffer)
        try fill(padding: 21, firstPixel: 2)
        let changed = try PurelineNativeDiagnosticRecorder.pixelBuffer(buffer)
        XCTAssertEqual(first["sha256PackedRows"] as? String, padding["sha256PackedRows"] as? String)
        XCTAssertNotEqual(first["sha256PackedRows"] as? String, changed["sha256PackedRows"] as? String)
        XCTAssertEqual(first["hashedMeaningfulBytes"] as? Int, 24)
    }

    func testTensorHashUsesActualContiguousFloat32Storage() throws {
        let tensor = try MLMultiArray(shape: [1, 3, 416, 416], dataType: .float32)
        tensor.dataPointer.initializeMemory(as: Float.self, repeating: 0, count: tensor.count)
        let first = try PurelineNativeDiagnosticRecorder.tensor(tensor)
        tensor[tensor.count - 1] = 1
        let changed = try PurelineNativeDiagnosticRecorder.tensor(tensor)
        XCTAssertNotEqual(first["sha256COrder"] as? String, changed["sha256COrder"] as? String)
        XCTAssertEqual(first["bytes"] as? Int, 3 * 416 * 416 * 4)
        let wrong = try MLMultiArray(shape: [1, 3, 2, 2], dataType: .float32)
        XCTAssertThrowsError(try PurelineNativeDiagnosticRecorder.tensor(wrong))
    }
}
#endif
