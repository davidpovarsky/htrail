import CoreGraphics
import Foundation
@testable import ImageFilterCore

/// Test-target only. No product construction path calls this adapter.
/// DetectionSource.humanRectangle is reused solely as the existing person-policy
/// category; the mandatory trace identifies supplemental observations as YOLOX.
nonisolated enum NativeYOLOXExperiment {
    struct SupplementalResult: Sendable {
        let detections: [NativeYOLOXCore.Detection]
        let inputTensorSHA256: String?
    }
    struct Event: Codable, Sendable {
        let stage: String
        let visionCount: Int?
        let faceCount: Int?
        let supplementalCalled: Bool
        let backend: String
        let policySourceCategory: String
        let inputTensorSHA256: String?
        let detections: [NativeYOLOXCore.Detection]
        let elapsedMilliseconds: Double
    }
    final class Trace: @unchecked Sendable {
        private let lock = NSLock()
        private var events: [Event] = []
        private var overflow = false
        func append(_ event: Event) {
            lock.lock(); defer { lock.unlock() }
            if events.count < 512 { events.append(event) } else { overflow = true }
        }
        func take() -> (events: [Event], overflow: Bool) {
            lock.lock(); defer { lock.unlock() }
            let result = (events, overflow)
            events.removeAll(keepingCapacity: true); overflow = false
            return result
        }
    }

    static func driver(base: PurelineNativeInferenceDriver, model: NativeYOLOXExperimentalModel, trace: Trace) -> PurelineNativeInferenceDriver {
        addingSupplementalDetector(to: base, trace: trace) { input in
            let (prepared, detections) = try model.detect(input.image)
            let hash = prepared.tensor.withUnsafeBytes { NativeYOLOXCore.sha256(Data($0)) }
            return SupplementalResult(detections: detections, inputTensorSHA256: hash)
        }
    }

    static func addingSupplementalDetector(to base: PurelineNativeInferenceDriver, trace: Trace,
        supplemental: @escaping @Sendable (PurelineInferenceImage) throws -> SupplementalResult) -> PurelineNativeInferenceDriver {
        var result = base
        let primary = base.detectPeople, nativeFaces = base.detectFaces
        // These wrappers record the existing native passes without changing
        // their return values or calling another detector. Ordering belongs to
        // DirectImageSafetyAnalyzer's per-inspection state, not this adapter.
        result.detectPeople = { input in
            let started = ProcessInfo.processInfo.systemUptime
            do {
                let people = try primary(input)
                trace.append(Event(stage: people.isEmpty ? "vision_empty" : "vision_nonempty",
                    visionCount: people.count, faceCount: nil, supplementalCalled: false, backend: "Vision",
                    policySourceCategory: "unchanged", inputTensorSHA256: nil, detections: [],
                    elapsedMilliseconds: (ProcessInfo.processInfo.systemUptime - started) * 1000))
                return people
            } catch {
                trace.append(Event(stage: "vision_failed", visionCount: nil, faceCount: nil,
                    supplementalCalled: false, backend: "Vision", policySourceCategory: "unchanged",
                    inputTensorSHA256: nil, detections: [],
                    elapsedMilliseconds: (ProcessInfo.processInfo.systemUptime - started) * 1000))
                throw error
            }
        }
        result.detectFaces = { input in
            let started = ProcessInfo.processInfo.systemUptime
            do {
                let faces = try nativeFaces(input)
                trace.append(Event(stage: faces.isEmpty ? "vision_faces_empty" : "vision_faces_nonempty",
                    visionCount: nil, faceCount: faces.count, supplementalCalled: false, backend: "Vision",
                    policySourceCategory: "unchanged", inputTensorSHA256: nil, detections: [],
                    elapsedMilliseconds: (ProcessInfo.processInfo.systemUptime - started) * 1000))
                return faces
            } catch {
                trace.append(Event(stage: "vision_faces_failed", visionCount: nil, faceCount: nil,
                    supplementalCalled: false, backend: "Vision", policySourceCategory: "unchanged",
                    inputTensorSHA256: nil, detections: [],
                    elapsedMilliseconds: (ProcessInfo.processInfo.systemUptime - started) * 1000))
                throw error
            }
        }
        result.detectSupplementalPeople = { input in
            let started = ProcessInfo.processInfo.systemUptime
            var supplementalCalled = false
            do {
                try Task.checkCancellation()
                supplementalCalled = true
                let extra = try supplemental(input)
                try Task.checkCancellation()
                trace.append(Event(stage: "supplemental_complete", visionCount: 0, faceCount: 0,
                    supplementalCalled: true, backend: "experimentalYOLOXNano",
                    policySourceCategory: "humanRectangle", inputTensorSHA256: extra.inputTensorSHA256, detections: extra.detections,
                    elapsedMilliseconds: (ProcessInfo.processInfo.systemUptime - started) * 1000))
                return extra.detections.map { HumanDetection(id: UUID(), confidence: Float($0.confidence),
                    boundingBox: $0.visionBox, source: .humanRectangle) }
            } catch {
                trace.append(Event(stage: supplementalCalled ? "supplemental_failed" : "cancelled_before_supplemental",
                    visionCount: 0, faceCount: 0, supplementalCalled: supplementalCalled, backend: "experimentalYOLOXNano",
                    policySourceCategory: "humanRectangle", inputTensorSHA256: nil, detections: [],
                    elapsedMilliseconds: (ProcessInfo.processInfo.systemUptime - started) * 1000))
                throw error // The analyzer retains incomplete evidence; no failure becomes empty success.
            }
        }
        // Crop, model preparation, MobileCLIP and NudeNet remain copied unchanged.
        return result
    }
}
