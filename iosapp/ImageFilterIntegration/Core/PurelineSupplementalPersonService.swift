import CoreGraphics
import CoreML
import Foundation

/// One lazy model owner. The analyzer alone decides when supplementation is
/// eligible; this service never converts a load/prediction failure into empty.
nonisolated final class PurelineSupplementalPersonService: @unchecked Sendable {
    static let shared = PurelineSupplementalPersonService()
    struct Snapshot: Codable, Sendable {
        let loaded: Bool; let modelLoads: Int; let inferenceCalls: Int; let failures: Int
    }
    private let lock = NSLock()
    private var model: MLModel?
    private var modelLoads = 0, inferenceCalls = 0, failures = 0

    func snapshot() -> Snapshot {
        lock.lock(); defer { lock.unlock() }
        return .init(loaded: model != nil, modelLoads: modelLoads, inferenceCalls: inferenceCalls, failures: failures)
    }

    func detect(_ input: PurelineInferenceImage) throws -> [HumanDetection] {
        // Serializes preprocessing too, bounding temporary raster/tensor memory.
        lock.lock(); defer { lock.unlock() }
        do {
            try Task.checkCancellation()
            if model == nil {
                let assets = try PurelineNativeAssets.shared.verified()
                let configuration = MLModelConfiguration(); configuration.computeUnits = .cpuOnly
                let loaded = try MLModel(contentsOf: assets.model("PurelineYOLOXNanoDecoded416"), configuration: configuration)
                let inputs = loaded.modelDescription.inputDescriptionsByName, outputs = loaded.modelDescription.outputDescriptionsByName
                guard Set(inputs.keys) == ["images"], Set(outputs.keys) == ["output"],
                      let a = inputs["images"]?.multiArrayConstraint, let b = outputs["output"]?.multiArrayConstraint,
                      a.dataType == .float32, b.dataType == .float32,
                      a.shape.map(\.intValue) == [1, 3, 416, 416], b.shape.map(\.intValue) == [1, 3549, 85] else { throw PurelineYOLOXCore.Failure.modelContract }
                try Task.checkCancellation()
                model = loaded; modelLoads += 1
            }
            guard let model else { throw PurelineYOLOXCore.Failure.modelContract }
            let prepared = try PurelineYOLOXCore.prepare(input.image)
            let tensor = try PurelineYOLOXCore.inputArray(prepared.tensor)
            try Task.checkCancellation()
            let provider = try MLDictionaryFeatureProvider(dictionary: ["images": MLFeatureValue(multiArray: tensor)])
#if DEBUG
            let diagnosticContext = PurelineNativeDiagnosticRecorder.shared.pushContext(["stage": "supplemental-yolox"])
            defer { PurelineNativeDiagnosticRecorder.shared.popContext(diagnosticContext) }
            PurelineNativeDiagnosticRecorder.shared.record("yolox-input") {
                ["sourceImage": try PurelineNativeDiagnosticRecorder.image(input.image),
                 "input": try PurelineNativeDiagnosticRecorder.tensor(tensor),
                 "decodedWidth": prepared.width, "decodedHeight": prepared.height,
                 "resizedWidth": prepared.resizedWidth, "resizedHeight": prepared.resizedHeight, "scale": prepared.scale]
            }
#endif
            inferenceCalls += 1
            let prediction = try model.prediction(from: provider, options: MLPredictionOptions())
            try Task.checkCancellation()
            guard let value = prediction.featureValue(for: "output")?.multiArrayValue else { throw PurelineYOLOXCore.Failure.missingOutput }
            let detections = try PurelineYOLOXCore.decode(PurelineYOLOXCore.outputValues(value),
                width: prepared.width, height: prepared.height, scale: prepared.scale)
#if DEBUG
            PurelineNativeDiagnosticRecorder.shared.record("yolox-decoded") {
                guard detections.count <= 256 else { throw PurelineNativeDiagnosticRecorder.Failure.capacity }
                return ["coordinateConvention": "normalized-top-left", "detections": try JSONSerialization.jsonObject(with: JSONEncoder().encode(detections))]
            }
#endif
            return detections.map { HumanDetection(id: UUID(), confidence: Float($0.confidence),
                boundingBox: $0.visionBox, source: .humanRectangle) }
        } catch { failures += 1; throw error }
    }
}
