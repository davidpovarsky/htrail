import CoreGraphics
import CoreImage
import CoreML
import CoreVideo
import CryptoKit
import Foundation
@testable import ImageFilterCore

/// Test-target only. Neither the product loader nor its prompt identity is
/// changed. The active Vendor Mobile model must stay unloaded in this process.
nonisolated enum NativePromptExperiment {
    static let originalSHA = "8f411353a134d8c32fd9d6e309bc228481fce5b8dd46e867a864c0f4d139aedf"
    static let experimentalSHA = "98d2860be89003c83360874db4c507c02edcdcddc6d78b5b8f7701951e1b8d38"
    static let experimentalIdentity = "experimental-balanced-domain-bank-v1:sha256:228145ebd18dd243c245ff7a0d21634b99fc988baf34849480314e71b473f959:equal-domain-mean-v1"
    static let referenceSHA = "4cde2ddd1e8e1a72d88682ed2a7841a61f50e493a737de567b0b831f70d77ec1"
    static let configurationSHA = "846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f"
    static let challengeSHA = "8cd668879ea132a1a83a6500d5ef46df02971d6433e260bc8feff1a636c607d0"
    static let maximumScoreDifference = 0.00001 // Frozen before the first adapter run.
    static let classes = ["woman", "man", "uncertain", "notPerson"]
    static let referenceIDs: Set<String> = ["challenge-06", "challenge-13", "challenge-14", "challenge-15",
        "challenge-16", "challenge-30", "challenge-34", "challenge-35", "challenge-36", "challenge-39",
        "postfix-08", "randomuser-men-03"]

    enum Failure: Error { case marker, input, identity, vector, environment, resource, prediction, budget, duplicateModel }
    enum BankKind: String, Sendable { case original, experimental }
    struct Request: Decodable {
        let schema: Int; let enabled: Bool; let phase: String; let sourceCommit: String
    }
    struct PromptFile: Decodable {
        let model: String; let promptConfigurationHash: String; let embeddings: [String: [Float]]
        let experimental: Bool?
    }
    struct Bank: Sendable {
        let kind: BankKind; let sha256: String; let identity: String
        let categories: [PersonVisualClass: [Float]]
        init(data: Data, kind: BankKind) throws {
            let hash = NativePromptExperiment.sha(data)
            guard hash == (kind == .original ? NativePromptExperiment.originalSHA : NativePromptExperiment.experimentalSHA) else { throw Failure.identity }
            let file = try JSONDecoder().decode(PromptFile.self, from: data)
            guard file.model == "MobileCLIP2-S2", Set(file.embeddings.keys) == Set(NativePromptExperiment.classes),
                  PersonVisualClass.allCases.map(\.rawValue) == NativePromptExperiment.classes,
                  PersonClassifierConfiguration.default.logitScale == 100 else { throw Failure.identity }
            switch kind {
            case .original:
                guard file.promptConfigurationHash == MobileCLIPPromptConfiguration.configurationHash,
                      file.experimental != true else { throw Failure.identity }
            case .experimental:
                guard file.promptConfigurationHash == NativePromptExperiment.experimentalIdentity, file.experimental == true,
                      file.promptConfigurationHash != MobileCLIPPromptConfiguration.configurationHash else { throw Failure.identity }
            }
            var values: [PersonVisualClass: [Float]] = [:]
            for name in PersonVisualClass.allCases {
                guard let vector = file.embeddings[name.rawValue], vector.count == 512,
                      vector.allSatisfy(\.isFinite), let normalized = EmbeddingMath.normalize(vector) else { throw Failure.vector }
                values[name] = normalized
            }
            self.kind = kind; sha256 = hash; identity = file.promptConfigurationHash; categories = values
        }
    }
    struct Fixture: Decodable, Sendable {
        let id: String; let path: String; let sha256: String; let bytes: Int; let mime: String; let expected: String
    }
    struct Corpus: Decodable { let rows: [Fixture] }
    struct Crop: Codable, Equatable, Sendable {
        let source: String; let confidence: Float
        let sourceBox: [Double]; let expandedBox: [Double]; let pixelRect: [Double]
        let imageWidth: Int; let imageHeight: Int
        init(_ value: PersonCrop) {
            source = value.detectionSource.rawValue; confidence = value.detectionConfidence
            sourceBox = NativePromptExperiment.box(value.sourceBoundingBox); expandedBox = NativePromptExperiment.box(value.expandedBoundingBox)
            pixelRect = NativePromptExperiment.box(value.pixelRect); imageWidth = value.image.width; imageHeight = value.image.height
        }
    }
    struct Sample: Codable, Sendable {
        let crop: Crop; let inputSHA256: String; let scores: [Float]
        let predictedClass: String; let confidence: Float; let inferenceMs: Double
    }
    struct Resource: Codable, Equatable, Sendable {
        let resource: String; let file: String; let bytes: Int; let sha256: String
    }
    struct Reference: Decodable {
        struct Summary: Decodable {
            let configurationSHA256: String; let declaredSourceCommit: String
            let manifestSHA256: String; let modelResources: [Resource]; let osVersion: String
        }
        struct Row: Decodable {
            struct Event: Decodable {
                struct Input: Decodable { let sha256: String }
                let kind: String; let selectedComputeUnits: String?
                let crop: Crop?; let input: Input?; let predictedClass: String?; let scores: [String: Double]?
            }
            let id: String; let sourceSHA256: String; let expected: String
            let allowed: Bool; let risk: String; let confidence: Double; let personCount: Int
            let triggeredClass: String?; let coverageComplete: Bool; let coverageReasons: [String]
            let events: [Event]
        }
        let summary: Summary; let rows: [Row]
    }

    static func request(root: URL, phase: String) throws -> Request? {
        let url = root.appendingPathComponent("request.json")
        guard FileManager.default.fileExists(atPath: url.path) else { return nil }
        let value = try JSONDecoder().decode(Request.self, from: boundedData(url, maximum: 4096))
        guard value.schema == 1, value.enabled,
              ["baseline-parity", "candidate-replay"].contains(value.phase),
              value.sourceCommit.count == 40,
              value.sourceCommit.allSatisfy({ "0123456789abcdef".contains($0) }) else { throw Failure.marker }
        return value.phase == phase ? value : nil
    }
    static func reference(root: URL) throws -> Reference {
        let data = try boundedData(root.appendingPathComponent("vendor-reference.json"), maximum: 128 * 1024)
        guard sha(data) == referenceSHA else { throw Failure.identity }
        let value = try JSONDecoder().decode(Reference.self, from: data)
        guard value.summary.configurationSHA256 == configurationSHA, value.summary.manifestSHA256 == challengeSHA,
              value.summary.declaredSourceCommit == "748a92a4259ed07b246f2be8a9a541abb097245f",
              value.rows.count == 12, Set(value.rows.map(\.id)) == referenceIDs,
              value.rows.allSatisfy({ row in row.events.filter { $0.kind == "mobile-preparation" }
                .allSatisfy { $0.selectedComputeUnits == "cpuOnly" } }),
              value.rows.flatMap(\.events).filter({ $0.kind == "mobile-result" }).count == 14 else { throw Failure.identity }
        return value
    }
    static func verifyEnvironment(reference: Reference) throws -> [String: String] {
        #if !targetEnvironment(simulator) || !arch(arm64)
        throw Failure.environment
        #else
        let info = Bundle.main.infoDictionary ?? [:]
        let result = ["osVersion": ProcessInfo.processInfo.operatingSystemVersionString,
            "architecture": "arm64", "platform": "iOS Simulator",
            "xcodeBuild": info["DTXcodeBuild"] as? String ?? "missing",
            "sdkBuild": info["DTSDKBuild"] as? String ?? "missing"]
        guard result["osVersion"] == reference.summary.osVersion,
              result["osVersion"] == "Version 27.0 (Build 24A434)",
              result["xcodeBuild"] == "27A266a", result["sdkBuild"] == "24A430" else { throw Failure.environment }
        return result
        #endif
    }
    static func verifyResources(reference: Reference) throws -> [Resource] {
        var result: [Resource] = []; var total = 0
        for (name, ext) in [("MobileCLIP2S2ImageEncoder", "mlmodelc"), ("NudeNet320n", "mlmodelc"),
                            ("MobileCLIP2S2PromptEmbeddings", "json")] {
            guard let url = Bundle.main.url(forResource: name, withExtension: ext) else { throw Failure.resource }
            let files: [URL]
            if ext == "json" { files = [url] }
            else {
                guard let enumerator = FileManager.default.enumerator(at: url, includingPropertiesForKeys: [.isRegularFileKey]) else { throw Failure.resource }
                files = enumerator.compactMap { $0 as? URL }.filter { (try? $0.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true }
            }
            guard files.count <= 256 else { throw Failure.budget }
            for file in files.sorted(by: { $0.path < $1.path }) {
                let handle = try FileHandle(forReadingFrom: file); defer { try? handle.close() }
                var hasher = SHA256(); var bytes = 0
                while let data = try handle.read(upToCount: 64 * 1024), !data.isEmpty {
                    bytes += data.count; total += data.count
                    guard total <= 256 * 1024 * 1024 else { throw Failure.budget }
                    hasher.update(data: data)
                }
                result.append(.init(resource: name, file: ext == "json" ? file.lastPathComponent : String(file.path.dropFirst(url.path.count + 1)),
                    bytes: bytes, sha256: hasher.finalize().map { String(format: "%02x", $0) }.joined()))
            }
        }
        guard result == reference.summary.modelResources else { throw Failure.resource }
        return result
    }
    static func fixtureData(_ fixture: Fixture, root: URL) throws -> Data {
        let parts = fixture.path.split(separator: "/", omittingEmptySubsequences: false)
        guard parts.count == 2, parts[0] == "images", !parts[1].isEmpty,
              parts.allSatisfy({ $0 != "." && $0 != ".." }), fixture.bytes > 0,
              fixture.bytes <= PurelineFilterConfiguration.builtIn.pipeline.maximumImageBytes,
              ["allow", "block"].contains(fixture.expected) else { throw Failure.input }
        let value = try boundedData(root.appendingPathComponent(fixture.path), maximum: fixture.bytes)
        guard value.count == fixture.bytes, sha(value) == fixture.sha256 else { throw Failure.input }
        return value
    }
    static func boundedData(_ url: URL, maximum: Int) throws -> Data {
        let size = try url.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? -1
        guard size >= 0, size <= maximum else { throw Failure.budget }
        let result = try Data(contentsOf: url)
        guard result.count == size, result.count <= maximum else { throw Failure.budget }
        return result
    }
    static func sha(_ value: Data) -> String { SHA256.hash(data: value).map { String(format: "%02x", $0) }.joined() }
    static func box(_ value: CGRect) -> [Double] { [value.minX, value.minY, value.width, value.height].map(Double.init) }
    static func milliseconds(since start: ContinuousClock.Instant) -> Double {
        let elapsed = start.duration(to: .now)
        return Double(elapsed.components.seconds) * 1000 + Double(elapsed.components.attoseconds) / 1e15
    }
}

/// One owned CPU_ONLY image encoder. The preprocessing and scoring operations
/// match pinned Vendor MobileCLIPService; parity must establish actual agreement.
actor NativePromptTestClassifier {
    private let bank: NativePromptExperiment.Bank
    private let maximumCalls: Int
    private let context = CIContext(options: [.cacheIntermediates: false])
    private var model: MLModel?
    private var samples: [NativePromptExperiment.Sample] = []
    private(set) var modelLoadCount = 0
    private(set) var inferenceCount = 0
    private(set) var smokeTestCount = 0
    private(set) var budgetFailures = 0

    init(bank: NativePromptExperiment.Bank, maximumCalls: Int) { self.bank = bank; self.maximumCalls = maximumCalls }

    func prepare() throws {
        guard model == nil else { return }
        guard modelLoadCount == 0,
              let url = Bundle.main.url(forResource: "MobileCLIP2S2ImageEncoder", withExtension: "mlmodelc") else {
            throw NativePromptExperiment.Failure.duplicateModel
        }
        let configuration = MLModelConfiguration(); configuration.computeUnits = .cpuOnly
        let loaded = try MLModel(contentsOf: url, configuration: configuration)
        modelLoadCount += 1
        var buffer: CVPixelBuffer?
        guard CVPixelBufferCreate(kCFAllocatorDefault, 256, 256, kCVPixelFormatType_32BGRA, nil, &buffer) == kCVReturnSuccess,
              let buffer else { throw NativePromptExperiment.Failure.prediction }
        CVPixelBufferLockBaseAddress(buffer, [])
        if let base = CVPixelBufferGetBaseAddress(buffer) { memset(base, 0, CVPixelBufferGetDataSize(buffer)) }
        CVPixelBufferUnlockBaseAddress(buffer, [])
        _ = try embedding(model: loaded, buffer: buffer)
        smokeTestCount += 1; model = loaded
    }

    func classify(_ crop: PersonCrop) throws -> PersonClassification {
        try prepare()
        guard inferenceCount < maximumCalls, samples.count < 24 else {
            budgetFailures += 1; throw NativePromptExperiment.Failure.budget
        }
        guard let model else { throw NativePromptExperiment.Failure.prediction }
        let buffer = try pixelBuffer(from: crop.image)
        let inputHash = try rgbSHA(buffer)
        let start = ContinuousClock.now
        inferenceCount += 1
        let imageEmbedding = try embedding(model: model, buffer: buffer)
        let classes = PersonVisualClass.allCases
        let logits = try classes.map { name -> Float in
            guard let category = bank.categories[name],
                  let similarity = EmbeddingMath.cosineSimilarity(imageEmbedding, category) else { throw NativePromptExperiment.Failure.vector }
            return similarity * PersonClassifierConfiguration.default.logitScale
        }
        guard let probabilities = EmbeddingMath.softmax(logits), probabilities.count == 4,
              let winning = probabilities.indices.max(by: { probabilities[$0] < probabilities[$1] }) else {
            throw NativePromptExperiment.Failure.prediction
        }
        samples.append(.init(crop: .init(crop), inputSHA256: inputHash, scores: probabilities,
            predictedClass: classes[winning].rawValue, confidence: probabilities[winning],
            inferenceMs: NativePromptExperiment.milliseconds(since: start)))
        return PersonClassification(id: crop.id, detectionSource: crop.detectionSource,
            personDetectionConfidence: crop.detectionConfidence,
            boundingBox: NormalizedBoundingBox(x: Double(crop.sourceBoundingBox.minX), y: Double(crop.sourceBoundingBox.minY),
                width: Double(crop.sourceBoundingBox.width), height: Double(crop.sourceBoundingBox.height)),
            predictedClass: classes[winning], confidence: probabilities[winning],
            scores: PersonScores(woman: probabilities[0], man: probabilities[1], uncertain: probabilities[2], notPerson: probabilities[3]))
    }

    func takeSamples() -> [NativePromptExperiment.Sample] { defer { samples.removeAll(keepingCapacity: true) }; return samples }

    private func embedding(model: MLModel, buffer: CVPixelBuffer) throws -> [Float] {
        guard let input = model.modelDescription.inputDescriptionsByName.first(where: { $0.value.type == .image })?.key else {
            throw NativePromptExperiment.Failure.prediction
        }
        let provider = try MLDictionaryFeatureProvider(dictionary: [input: MLFeatureValue(pixelBuffer: buffer)])
        let output = try model.prediction(from: provider, options: MLPredictionOptions())
        guard let array = output.featureNames.lazy.compactMap({ output.featureValue(for: $0) })
            .first(where: { $0.type == .multiArray })?.multiArrayValue, array.count == 512,
              let normalized = EmbeddingMath.normalize((0..<array.count).map { array[$0].floatValue }) else {
            throw NativePromptExperiment.Failure.prediction
        }
        return normalized
    }

    private func pixelBuffer(from image: CGImage) throws -> CVPixelBuffer {
        var buffer: CVPixelBuffer?
        let attributes: [CFString: Any] = [kCVPixelBufferCGImageCompatibilityKey: true,
            kCVPixelBufferCGBitmapContextCompatibilityKey: true, kCVPixelBufferMetalCompatibilityKey: true]
        guard CVPixelBufferCreate(kCFAllocatorDefault, 256, 256, kCVPixelFormatType_32BGRA,
            attributes as CFDictionary, &buffer) == kCVReturnSuccess, let buffer else { throw NativePromptExperiment.Failure.prediction }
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

    private func rgbSHA(_ buffer: CVPixelBuffer) throws -> String {
        CVPixelBufferLockBaseAddress(buffer, .readOnly); defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }
        guard let base = CVPixelBufferGetBaseAddress(buffer)?.assumingMemoryBound(to: UInt8.self) else { throw NativePromptExperiment.Failure.prediction }
        let stride = CVPixelBufferGetBytesPerRow(buffer)
        var data = Data(count: 256 * 256 * 3)
        data.withUnsafeMutableBytes { memory in
            let output = memory.bindMemory(to: UInt8.self)
            for y in 0..<256 { for x in 0..<256 {
                let input = y * stride + x * 4, target = (y * 256 + x) * 3
                output[target] = base[input + 2]; output[target + 1] = base[input + 1]; output[target + 2] = base[input]
            } }
        }
        return NativePromptExperiment.sha(data)
    }
}
