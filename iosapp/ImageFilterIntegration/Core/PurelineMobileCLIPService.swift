import CoreGraphics
import CoreImage
import CoreML
import CoreVideo
import Foundation

/// Pureline owns this qualified prompt bank; Vendor's independent bank/loader
/// and embedded UI remain unchanged. No image, input hash or crop is retained.
actor PurelineMobileCLIPService {
    static let shared = PurelineMobileCLIPService()
    struct Snapshot: Codable, Sendable {
        let ready: Bool; let modelLoads: Int; let smokeTests: Int; let inferenceCalls: Int; let failures: Int
    }
    enum Failure: Error { case identity, vector, prediction }
    private struct PromptFile: Decodable {
        let model: String; let promptConfigurationHash: String
        let embeddings: [String: [Float]]; let experimental: Bool?
    }
    private let context = CIContext(options: [.cacheIntermediates: false])
    private var model: MLModel?
    private var categories: [PersonVisualClass: [Float]] = [:]
    private var modelLoads = 0, smokeTests = 0, inferenceCalls = 0, failures = 0

    nonisolated static func decodeBank(_ data: Data) throws -> [PersonVisualClass: [Float]] {
        guard PurelineNativeAssets.sha256(data) == PurelineNativeAssets.bankSHA256 else { throw Failure.identity }
        let file = try JSONDecoder().decode(PromptFile.self, from: data)
        let names = ["woman", "man", "uncertain", "notPerson"]
        guard file.model == "MobileCLIP2-S2", file.experimental == true,
              file.promptConfigurationHash == PurelineNativeAssets.bankIdentity,
              file.promptConfigurationHash != MobileCLIPPromptConfiguration.configurationHash,
              Set(file.embeddings.keys) == Set(names), PersonVisualClass.allCases.map(\.rawValue) == names,
              PersonClassifierConfiguration.default.logitScale == 100 else { throw Failure.identity }
        var result: [PersonVisualClass: [Float]] = [:]
        for name in PersonVisualClass.allCases {
            guard let vector = file.embeddings[name.rawValue], vector.count == 512,
                  vector.allSatisfy(\.isFinite), let normalized = EmbeddingMath.normalize(vector) else { throw Failure.vector }
            result[name] = normalized
        }
        return result
    }

    func prepare() throws {
        guard model == nil else { return }
        do {
            try Task.checkCancellation()
            let assets = try PurelineNativeAssets.shared.verified()
            let bank = try Self.decodeBank(assets.bankData)
            let configuration = MLModelConfiguration(); configuration.computeUnits = .cpuOnly
            let loaded = try MLModel(contentsOf: assets.model("MobileCLIP2S2ImageEncoder"), configuration: configuration)
            modelLoads += 1
            var buffer: CVPixelBuffer?
            guard CVPixelBufferCreate(kCFAllocatorDefault, 256, 256, kCVPixelFormatType_32BGRA, nil, &buffer) == kCVReturnSuccess,
                  let buffer else { throw Failure.prediction }
            CVPixelBufferLockBaseAddress(buffer, [])
            if let base = CVPixelBufferGetBaseAddress(buffer) { memset(base, 0, CVPixelBufferGetDataSize(buffer)) }
            CVPixelBufferUnlockBaseAddress(buffer, [])
#if DEBUG
            PurelineNativeDiagnosticRecorder.shared.record("mobileclip-input") {
                ["purpose": "warmup", "feature": try PurelineNativeDiagnosticRecorder.pixelBuffer(buffer)]
            }
#endif
            _ = try embedding(model: loaded, buffer: buffer)
            smokeTests += 1
            try Task.checkCancellation()
            categories = bank; model = loaded
        } catch { failures += 1; throw error }
    }

    func classify(_ crop: PersonCrop) throws -> PersonClassification {
        try prepare()
        do {
            try Task.checkCancellation()
            guard let model else { throw Failure.prediction }
            let buffer = try pixelBuffer(from: crop.image)
#if DEBUG
            let diagnosticContext = PurelineNativeDiagnosticRecorder.shared.pushContext([
                "stage": "mobileclip-person-crop", "cropID": crop.id.uuidString, "source": crop.detectionSource.rawValue])
            defer { PurelineNativeDiagnosticRecorder.shared.popContext(diagnosticContext) }
            PurelineNativeDiagnosticRecorder.shared.record("mobileclip-input") {
                ["purpose": "classification", "crop": PurelineNativeDiagnosticRecorder.crop(crop),
                 "feature": try PurelineNativeDiagnosticRecorder.pixelBuffer(buffer)]
            }
#endif
            inferenceCalls += 1
            let imageEmbedding = try embedding(model: model, buffer: buffer)
            try Task.checkCancellation()
            let classes = PersonVisualClass.allCases
            let logits = try classes.map { name -> Float in
                guard let category = categories[name], let similarity = EmbeddingMath.cosineSimilarity(imageEmbedding, category) else { throw Failure.vector }
                return similarity * PersonClassifierConfiguration.default.logitScale
            }
            guard let probabilities = EmbeddingMath.softmax(logits), probabilities.count == 4,
                  let winning = probabilities.indices.max(by: { probabilities[$0] < probabilities[$1] }) else { throw Failure.prediction }
#if DEBUG
            PurelineNativeDiagnosticRecorder.shared.record("mobileclip-output") {
                ["cropID": crop.id.uuidString, "source": crop.detectionSource.rawValue,
                 "predictedClass": classes[winning].rawValue,
                 "scores": Dictionary(uniqueKeysWithValues: zip(classes.map(\.rawValue), probabilities.map(Double.init)))]
            }
#endif
            return PersonClassification(id: crop.id, detectionSource: crop.detectionSource,
                personDetectionConfidence: crop.detectionConfidence,
                boundingBox: NormalizedBoundingBox(x: Double(crop.sourceBoundingBox.minX), y: Double(crop.sourceBoundingBox.minY),
                    width: Double(crop.sourceBoundingBox.width), height: Double(crop.sourceBoundingBox.height)),
                predictedClass: classes[winning], confidence: probabilities[winning],
                scores: PersonScores(woman: probabilities[0], man: probabilities[1], uncertain: probabilities[2], notPerson: probabilities[3]))
        } catch { failures += 1; throw error }
    }

    func snapshot() -> Snapshot { .init(ready: model != nil, modelLoads: modelLoads,
        smokeTests: smokeTests, inferenceCalls: inferenceCalls, failures: failures) }

    private func embedding(model: MLModel, buffer: CVPixelBuffer) throws -> [Float] {
        guard let input = model.modelDescription.inputDescriptionsByName.first(where: { $0.value.type == .image })?.key else { throw Failure.prediction }
        let provider = try MLDictionaryFeatureProvider(dictionary: [input: MLFeatureValue(pixelBuffer: buffer)])
        let output = try model.prediction(from: provider, options: MLPredictionOptions())
        guard let array = output.featureNames.lazy.compactMap({ output.featureValue(for: $0) })
            .first(where: { $0.type == .multiArray })?.multiArrayValue, array.count == 512,
              let normalized = EmbeddingMath.normalize((0..<array.count).map { array[$0].floatValue }) else { throw Failure.prediction }
        return normalized
    }

    // Exact center-square, DeviceRGB/CIContext input contract qualified by the
    // frozen 281-image V2 replay; crop protection remains in the analyzer.
    private func pixelBuffer(from image: CGImage) throws -> CVPixelBuffer {
        var buffer: CVPixelBuffer?
        let attributes: [CFString: Any] = [kCVPixelBufferCGImageCompatibilityKey: true,
            kCVPixelBufferCGBitmapContextCompatibilityKey: true, kCVPixelBufferMetalCompatibilityKey: true]
        guard CVPixelBufferCreate(kCFAllocatorDefault, 256, 256, kCVPixelFormatType_32BGRA,
            attributes as CFDictionary, &buffer) == kCVReturnSuccess, let buffer else { throw Failure.prediction }
        let source = CIImage(cgImage: image)
        let side = min(source.extent.width, source.extent.height)
        let square = source.cropped(to: CGRect(x: source.extent.midX - side / 2,
            y: source.extent.midY - side / 2, width: side, height: side))
        let resized = square.transformed(by: CGAffineTransform(translationX: -square.extent.minX, y: -square.extent.minY))
            .transformed(by: CGAffineTransform(scaleX: 256 / side, y: 256 / side))
        context.render(resized, to: buffer, bounds: CGRect(x: 0, y: 0, width: 256, height: 256),
            colorSpace: CGColorSpaceCreateDeviceRGB())
        return buffer
    }
}
