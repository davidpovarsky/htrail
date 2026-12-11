import CoreGraphics
import ImageIO
import Foundation
import UIKit

public nonisolated struct PurelineMobileCLIPEvidence: Equatable, Sendable {
    public let source: String
    public let woman: Double
    public let man: Double
    public let uncertain: Double
    public init(source: String, woman: Double, man: Double, uncertain: Double) {
        self.source = source; self.woman = woman; self.man = man; self.uncertain = uncertain
    }
}

public nonisolated struct PurelineNudeNetEvidence: Equatable, Sendable {
    public let label: String
    public let confidence: Double
    public init(label: String, confidence: Double) { self.label = label; self.confidence = confidence }
}

public nonisolated enum PurelineImageSafetyPolicy {
    public static func mobileCLIPBlocks(_ evidence: PurelineMobileCLIPEvidence, policy: PurelineFilterConfiguration.MobileCLIP2Policy) -> Bool {
        let threshold: Double
        switch evidence.source {
        case "faceFallback": threshold = policy.faceFallbackWomanMinScore
        case "wholeImageFallback": threshold = policy.wholeImageFallbackWomanMinScore
        default: threshold = policy.womanMinScore
        }
        return evidence.woman >= policy.blockWomanWithoutMarginIfScoreAtLeast
            || (evidence.woman >= threshold && evidence.woman - evidence.man >= policy.womanMinMarginOverMan)
            || evidence.uncertain >= policy.uncertainMinScore
    }

    public static func nudeNetBlocks(_ evidence: PurelineNudeNetEvidence, thresholds: [String: Double]) -> Bool {
        guard let threshold = thresholds[evidence.label] else { return false }
        return evidence.confidence >= threshold
    }

    public static func blocks(mobileCLIP: [PurelineMobileCLIPEvidence], nudeNet: [PurelineNudeNetEvidence], configuration: PurelineFilterConfiguration) -> Bool {
        mobileCLIP.contains { mobileCLIPBlocks($0, policy: configuration.mobileCLIP2Policy) }
            || nudeNet.contains { nudeNetBlocks($0, thresholds: configuration.nudeNet.thresholds) }
    }
}

/// A cancellation-safe, retryable single-flight gate for expensive model load.
public actor PurelineModelLifecycle {
    public enum State: String, Sendable { case unloaded, preparing, ready }
    private let operation: @Sendable () async throws -> Void
    private var task: Task<Void, Error>?
    private var state: State = .unloaded
    private var attempts = 0
    private var completions = 0

    public init(operation: @escaping @Sendable () async throws -> Void) { self.operation = operation }

    @discardableResult
    public func prepareIfNeeded() async throws -> Bool {
        if state == .ready { return false }
        if let task { try await task.value; return false }
        attempts += 1
        state = .preparing
        let operation = self.operation
        let created = Task { try await operation() }
        task = created
        do {
            try await created.value
            task = nil; state = .ready; completions += 1
            return true
        } catch {
            task = nil; state = .unloaded
            throw error
        }
    }

    public func snapshot() -> (state: State, attempts: Int, completions: Int) { (state, attempts, completions) }
}

public nonisolated enum DirectImageSafetyError: Error {
    case invalidImage
    case unsupportedImage
    case modelUnavailable(String)
}

public nonisolated struct DirectImageSafetyDecision: Sendable {
    public let allowed: Bool
    public let risk: String
    public let confidence: Double
    public let triggeredClass: String?
    public let personCount: Int
    public let highestWomanScore: Float?
    public let modelsRun: [String]
    public let modelsPrepared: [String]
    public let coverage: PurelineImageSafetyCoverage

    public init(allowed: Bool, risk: String, confidence: Double, triggeredClass: String?, personCount: Int,
                 highestWomanScore: Float?, modelsRun: [String] = [], modelsPrepared: [String] = [],
                 coverage: PurelineImageSafetyCoverage? = nil) {
        self.allowed = allowed; self.risk = risk; self.confidence = confidence
        self.triggeredClass = triggeredClass; self.personCount = personCount
        self.highestWomanScore = highestWomanScore; self.modelsRun = modelsRun; self.modelsPrepared = modelsPrepared
        self.coverage = coverage ?? .disabled
    }
}

/// Decode directly into the configured raster budget. Resizing a UIImage after
/// decoding it can already have allocated the entire original inside the tunnel.
nonisolated enum PurelineImageDecoder {
    static func frameCount(_ data: Data) -> Int {
        guard let source = CGImageSourceCreateWithData(data as CFData,
            [kCGImageSourceShouldCache: false] as CFDictionary) else { return 0 }
        return CGImageSourceGetCount(source)
    }

    static func decode(_ data: Data, pipeline: PurelineFilterConfiguration.Pipeline) -> CGImage? {
        guard !data.isEmpty, data.count <= pipeline.maximumImageBytes,
              pipeline.maximumPixelDimension > 0, pipeline.maximumTotalPixels > 0,
              let source = CGImageSourceCreateWithData(data as CFData,
                  [kCGImageSourceShouldCache: false] as CFDictionary),
              CGImageSourceGetCount(source) == 1,
              let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
              let widthValue = properties[kCGImagePropertyPixelWidth] as? NSNumber,
              let heightValue = properties[kCGImagePropertyPixelHeight] as? NSNumber else { return nil }
        let width = widthValue.doubleValue, height = heightValue.doubleValue
        guard width.isFinite, height.isFinite, width > 0, height > 0 else { return nil }
        let longestSide = max(width, height)
        let dimensionScale = min(1, Double(pipeline.maximumPixelDimension) / longestSide)
        let pixelScale = min(1, sqrt(Double(pipeline.maximumTotalPixels) / (width * height)))
        let thumbnailSize = max(1, Int((longestSide * min(dimensionScale, pixelScale)).rounded(.down)))
        let options: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceThumbnailMaxPixelSize: thumbnailSize,
            kCGImageSourceShouldCacheImmediately: true,
            kCGImageSourceShouldAllowFloat: false
        ]
        guard let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary),
              max(image.width, image.height) <= pipeline.maximumPixelDimension,
              image.width <= pipeline.maximumTotalPixels / max(1, image.height) else { return nil }
        return image
    }
}

/// Pureline-owned bounded facade over vendor detector/model services. The vendor
/// evidence pipeline and UI remain unchanged; PacketTunnel opts into this policy.
public actor DirectImageSafetyAnalyzer {
    public static let shared = DirectImageSafetyAnalyzer()
    public nonisolated static let packetTunnelUsesMobileCLIP = true
    public nonisolated static let packetTunnelUsesNudeNet = true

    private let driver: PurelineNativeInferenceDriver
    private let mobileLifecycle: PurelineModelLifecycle
    private let nudeLifecycle: PurelineModelLifecycle
    private var configuration = PurelineFilterConfiguration.builtIn
    private var revisionHash = "built-in"

    public init() {
        let driver = PurelineNativeInferenceDriver.live()
        self.driver = driver
        mobileLifecycle = PurelineModelLifecycle(operation: driver.prepareMobile)
        nudeLifecycle = PurelineModelLifecycle(operation: driver.prepareNude)
    }

    init(driver: PurelineNativeInferenceDriver) {
        self.driver = driver
        mobileLifecycle = PurelineModelLifecycle(operation: driver.prepareMobile)
        nudeLifecycle = PurelineModelLifecycle(operation: driver.prepareNude)
    }

    public func apply(configuration: PurelineFilterConfiguration, revisionHash: String) {
        self.configuration = configuration
        self.revisionHash = revisionHash
    }

    public func activeRevisionHash() -> String { revisionHash }

    /// Signed asset identity only; contains no browsing or image information.
    public func nativeRuntimeIdentity() throws -> PurelineNativeRuntimeIdentity {
        try PurelineNativeAssets.shared.verified().identity
    }

    public func prepare() async { _ = try? await prepareIfNeeded() }

    @discardableResult
    public func prepareIfNeeded() async throws -> Bool {
        var prepared = false
        if configuration.enabled && configuration.models.mobileCLIP2 {
            prepared = try await mobileLifecycle.prepareIfNeeded() || prepared
        }
        if configuration.enabled && configuration.models.nudeNet {
            prepared = try await nudeLifecycle.prepareIfNeeded() || prepared
        }
        return prepared
    }

    public func preparationAttemptCount() async -> Int {
        let mobile = await mobileLifecycle.snapshot()
        let nude = await nudeLifecycle.snapshot()
        return mobile.attempts + nude.attempts
    }

    public func modelLifecycleSnapshots() async -> (mobileCLIP: (PurelineModelLifecycle.State, Int, Int), nudeNet: (PurelineModelLifecycle.State, Int, Int)) {
        let mobile = await mobileLifecycle.snapshot(), nude = await nudeLifecycle.snapshot()
        return ((mobile.state, mobile.attempts, mobile.completions), (nude.state, nude.attempts, nude.completions))
    }

    public func classify(imageData: Data, mimeType: String) async throws -> DirectImageSafetyDecision {
        _ = mimeType
        let config = configuration
        guard config.enabled, config.models.mobileCLIP2 || config.models.nudeNet else {
            return DirectImageSafetyDecision(allowed: true, risk: "disabled", confidence: 0,
                                             triggeredClass: nil, personCount: 0, highestWomanScore: nil)
        }
        var proof = PurelineInspectionEvidence(configuration: config)
        guard PurelineFilterConfigurationValidator.validate(config).isEmpty else {
            proof.record(.invalidConfiguration)
            return decision(mobileEvidence: [], nudeEvidence: [], proof: proof,
                            modelsRun: [], modelsPrepared: [], config: config)
        }
        guard imageData.count <= config.pipeline.maximumImageBytes else { throw DirectImageSafetyError.invalidImage }
        // The local runtime has no all-frame classifier. Approving frame zero
        // would expose uninspected animation frames to the browser.
        guard PurelineImageDecoder.frameCount(imageData) <= 1 else { throw DirectImageSafetyError.unsupportedImage }
        guard let decoded = PurelineImageDecoder.decode(imageData, pipeline: config.pipeline) else {
            throw DirectImageSafetyError.invalidImage
        }

        let input = PurelineInferenceImage(image: decoded)
#if DEBUG
        PurelineNativeDiagnosticRecorder.shared.record("decoded-image") {
            ["source": try PurelineNativeDiagnosticRecorder.source(imageData),
             "decoded": try PurelineNativeDiagnosticRecorder.image(decoded)]
        }
#endif
        var faces: [PurelineFaceObservation] = []
        var facePassAttempted = false, facePassSucceeded = false
        func loadFaceGeometry() {
            guard !facePassAttempted else { return }
            facePassAttempted = true
#if DEBUG
            PurelineNativeDiagnosticRecorder.shared.record("vision-face-start")
#endif
            do {
                let observations = try driver.detectFaces(input)
#if DEBUG
                PurelineNativeDiagnosticRecorder.shared.record("vision-face-result") {
                    guard observations.count <= 256 else { throw PurelineNativeDiagnosticRecorder.Failure.capacity }
                    return ["observations": observations.map(PurelineNativeDiagnosticRecorder.face)]
                }
#endif
                if observations.count > 256 { proof.record(.faceGeometryLimit) }
                faces = Array(observations.prefix(256)).filter {
                    $0.confidence.isFinite && (0...1).contains($0.confidence)
                        && PurelineInspectionEvidence.visibleImageRect($0.boundingBox) != nil
                }
                facePassSucceeded = observations.count <= 256 && faces.count == observations.count
                proof.recordFaceGeometry(complete: facePassSucceeded)
            } catch { proof.recordFaceGeometry(complete: false) }
        }

        var crops: [PersonCrop] = []
        var nativeBodies: [HumanDetection] = []
        var supplementalModelRun: String?
        let requiresPersonCrops = config.personDetection.enabled
            && (config.models.mobileCLIP2 || (config.models.nudeNet && config.nudeNet.runPersonCrops))
        if requiresPersonCrops {
            var detectionComplete = true
#if DEBUG
            PurelineNativeDiagnosticRecorder.shared.record("vision-body-start")
#endif
            do { nativeBodies = try driver.detectPeople(input) }
            catch { proof.record(.personDetectionFailed); detectionComplete = false }
            if nativeBodies.count > 256 {
                proof.record(.personLimitExceeded); detectionComplete = false
                nativeBodies = Array(nativeBodies.prefix(256))
            }
            if !nativeBodies.allSatisfy(PurelineInspectionEvidence.validDetection) {
                proof.record(.invalidDetection); detectionComplete = false
            }
#if DEBUG
            PurelineNativeDiagnosticRecorder.shared.record("vision-body-result") {
                ["complete": detectionComplete, "detections": nativeBodies.map(PurelineNativeDiagnosticRecorder.detection)]
            }
#endif
            // Discover faces once before fusion. A partial native body result
            // cannot establish that other independently visible faces were seen.
            loadFaceGeometry()
            detectionComplete = detectionComplete && facePassSucceeded
            let requiredFaces = config.personDetection.useFaceFallback
                ? PurelinePersonRegionPlanner.requiredNativeFaces(bodies: nativeBodies, faces: faces,
                    configuration: config.personDetection, width: decoded.width, height: decoded.height) : []
            var nativeRegions = nativeBodies + requiredFaces.map(\.personFallback)
            proof.recordIndependentFaceRegions(nativeBodies.isEmpty ? 0 : requiredFaces.count)

            var supplementalBodies: [HumanDetection] = []
            // Retain the existing native bodies and face-owned regions. A second
            // detector may add partial-coverage regions; neither detector's
            // successful emptiness can erase a failure in the other native pass.
            if detectionComplete, facePassSucceeded, config.personDetection.useFaceFallback,
               let supplemental = driver.detectSupplementalPeople {
                do {
                    try Task.checkCancellation()
                    let observed = try supplemental(input)
                    supplementalModelRun = driver.supplementalModelName
                    let valid = observed.filter {
                        $0.source == .humanRectangle && PurelineInspectionEvidence.validDetection($0)
                    }
                    if valid.count != observed.count { proof.record(.invalidDetection); detectionComplete = false }
                    if observed.count > 256 { proof.record(.personLimitExceeded); detectionComplete = false }
                    supplementalBodies = PurelinePersonRegionPlanner.additionalBodies(native: nativeBodies,
                        supplemental: Array(valid.prefix(256)), faces: faces)
#if DEBUG
                    PurelineNativeDiagnosticRecorder.shared.record("supplemental-result") {
                        ["detections": observed.prefix(256).map(PurelineNativeDiagnosticRecorder.detection),
                         "retainedAdditionalBodies": supplementalBodies.map(PurelineNativeDiagnosticRecorder.detection),
                         "complete": detectionComplete]
                    }
#endif
                    try Task.checkCancellation()
                } catch is CancellationError {
                    proof.record(.cancelled); detectionComplete = false
                } catch {
                    proof.record(.personDetectionFailed); detectionComplete = false
                }
            }
            if nativeRegions.isEmpty && supplementalBodies.isEmpty && config.personDetection.useWholeImageFallback {
                nativeRegions = [HumanDetection(id: UUID(), confidence: 0,
                    boundingBox: CGRect(x: 0, y: 0, width: 1, height: 1), source: .wholeImageFallback)]
            }
            // Keep the original native-body order, then the independently
            // required native faces, before additional YOLOX proposals. New
            // detections cannot displace existing native policy regions. Each
            // group retains stable area order and omissions still prevent ALLOW.
            func orderedValid(_ values: [HumanDetection]) -> [HumanDetection] {
                values.enumerated().filter { PurelineInspectionEvidence.validDetection($0.element) }
                    .sorted { left, right in
                        let a = left.element.boundingBox.width * left.element.boundingBox.height
                        let b = right.element.boundingBox.width * right.element.boundingBox.height
                        return a == b ? left.offset < right.offset : a > b
                    }.map(\.element)
            }
            let detections = nativeRegions + supplementalBodies
            let valid = orderedValid(nativeBodies)
                + orderedValid(Array(nativeRegions.dropFirst(nativeBodies.count)))
                + orderedValid(supplementalBodies)
            if valid.count != detections.count { proof.record(.invalidDetection) }
            let selected = Array(valid.prefix(config.personDetection.maximumPersonCrops))
            proof.recordDetections(total: detections.count, selected: selected, complete: detectionComplete)
#if DEBUG
            PurelineNativeDiagnosticRecorder.shared.record("selected-detections") {
                ["total": detections.count, "valid": valid.count, "selected": selected.map(PurelineNativeDiagnosticRecorder.detection),
                 "complete": detectionComplete, "maximum": config.personDetection.maximumPersonCrops]
            }
#endif
            let imageBounds = CGRect(x: 0, y: 0, width: decoded.width, height: decoded.height)
            for detection in selected {
                guard let crop = driver.crop(input, detection, config.personDetection),
                      imageBounds.contains(crop.pixelRect),
                      crop.pixelRect.width == CGFloat(crop.image.width),
                      crop.pixelRect.height == CGFloat(crop.image.height) else {
                    proof.record(.cropFailed); continue
                }
                if proof.recordCrop(crop, imageWidth: decoded.width, imageHeight: decoded.height) { crops.append(crop) }
            }
        }
        let faceGeometry = faces.compactMap { face -> (PurelineFaceObservation, CGRect)? in
            guard let rect = PurelinePersonCropPreprocessor.pixelFace(visionBox: face.boundingBox,
                width: decoded.width, height: decoded.height) else { return nil }
            return (face, rect)
        }
        let sourceFaces = faceGeometry.map { $0.1 }
        if sourceFaces.count != faces.count { proof.recordFaceGeometry(complete: false) }
        proof.recordUncoveredFaces(faceGeometry.filter { face, pixels in
            !PurelinePersonRegionPlanner.independentlyCovered(face, pixels: pixels, by: crops,
                nativeBodies: nativeBodies, allFacePixels: sourceFaces, width: decoded.width, height: decoded.height)
        }.count)

        var modelsRun: [String] = supplementalModelRun.map { [$0] } ?? [], modelsPrepared: [String] = []
#if DEBUG
        PurelineNativeDiagnosticRecorder.shared.record("crop-geometry") {
            ["rawFaces": faces.map(PurelineNativeDiagnosticRecorder.face),
             "sourceFacePixelsTopLeftXYWH": sourceFaces.map(PurelineNativeDiagnosticRecorder.rect),
             "crops": crops.map(PurelineNativeDiagnosticRecorder.crop),
             "facePassAttempted": facePassAttempted, "facePassSucceeded": facePassSucceeded]
        }
#endif
        var mobileEvidence: [PurelineMobileCLIPEvidence] = [], nudeEvidence: [PurelineNudeNetEvidence] = []
        var mobileReady = false, nudeReady = false
        if Task.isCancelled { proof.record(.cancelled) }
        if config.models.mobileCLIP2, !Task.isCancelled {
            do {
                if try await mobileLifecycle.prepareIfNeeded() { modelsPrepared.append("MobileCLIP2-S2") }
                mobileReady = true
            } catch { proof.record(.mobileUnavailable) }
        }
        if config.models.nudeNet, !Task.isCancelled {
            do {
                if try await nudeLifecycle.prepareIfNeeded() { modelsPrepared.append("NudeNet320n") }
                nudeReady = true
            } catch { proof.record(.nudeUnavailable) }
        }

        for crop in crops {
            if Task.isCancelled { proof.record(.cancelled); break }
            var cropFaces: [CGRect] = []
            // Run the configured NudeNet crop stage exactly once. Its face
            // rectangles can protect painted faces missed by native Vision.
            // Policy evidence is retained, so no repeated NudeNet call follows.
            if nudeReady && config.nudeNet.runPersonCrops {
                if !modelsRun.contains("NudeNet320n") { modelsRun.append("NudeNet320n") }
                do {
#if DEBUG
                    let diagnosticContext = PurelineNativeDiagnosticRecorder.shared.pushContext([
                        "stage": "nudenet-person-crop", "cropID": crop.id.uuidString, "source": crop.detectionSource.rawValue])
                    defer { PurelineNativeDiagnosticRecorder.shared.popContext(diagnosticContext) }
#endif
                    let batch = try await driver.classifyNude(PurelineInferenceImage(image: crop.image))
                    let valid = proof.recordNude(batch, cropID: crop.id)
#if DEBUG
                    PurelineNativeDiagnosticRecorder.shared.record("nudenet-crop-evidence") {
                        ["crop": PurelineNativeDiagnosticRecorder.crop(crop),
                         "validDetections": valid.map(PurelineNativeDiagnosticRecorder.nude)]
                    }
#endif
                    nudeEvidence.append(contentsOf: valid.map { .init(label: $0.label, confidence: $0.confidence) })
                    cropFaces = valid.filter { $0.label == "FACE_FEMALE" || $0.label == "FACE_MALE" }.compactMap {
                        let box = $0.boundingBox
                        return PurelinePersonCropPreprocessor.pixelFace(
                            visionBox: CGRect(x: box.x, y: box.y, width: box.width, height: box.height),
                            width: crop.image.width, height: crop.image.height)
                    }
                } catch { proof.record(.nudeCropFailed) }
                if config.pipeline.shortCircuitOnBlock,
                   nudeEvidence.contains(where: { PurelineImageSafetyPolicy.nudeNetBlocks($0, thresholds: config.nudeNet.thresholds) }) {
                    return decision(mobileEvidence: mobileEvidence, nudeEvidence: nudeEvidence, proof: proof,
                                    modelsRun: modelsRun, modelsPrepared: modelsPrepared, config: config)
                }
            }
            if mobileReady, !Task.isCancelled {
                let prepared: PersonCrop
                do {
                    let value = try PurelinePersonCropPreprocessor.prepare(crop, sourceFaceRects: sourceFaces, cropFaceRects: cropFaces)
                    prepared = value.crop
#if DEBUG
                    PurelineNativeDiagnosticRecorder.shared.record("prepared-crop") {
                        ["original": PurelineNativeDiagnosticRecorder.crop(crop),
                         "prepared": PurelineNativeDiagnosticRecorder.crop(prepared),
                         "preparedImage": try PurelineNativeDiagnosticRecorder.image(prepared.image),
                         "adjustment": String(describing: value.adjustment),
                         "sourceFacePixelsTopLeftXYWH": sourceFaces.map(PurelineNativeDiagnosticRecorder.rect),
                         "cropFacePixelsTopLeftXYWH": cropFaces.map(PurelineNativeDiagnosticRecorder.rect)]
                    }
#endif
                    if value.changed {
                        proof.recordPreservedCrop(wholeImage: value.adjustment == .wholeImageAspectFit,
                            body: value.adjustment == .bodyAspectFit, shifted: value.shifted)
                    }
                } catch { proof.record(.preprocessingFailed); continue }
                if !modelsRun.contains("MobileCLIP2-S2") { modelsRun.append("MobileCLIP2-S2") }
                do {
                    let result = try await driver.classifyMobile(prepared)
                    if proof.recordMobile(result, crop: crop) {
                        let evidence = PurelineMobileCLIPEvidence(source: result.detectionSource.rawValue,
                            woman: Double(result.scores.woman), man: Double(result.scores.man), uncertain: Double(result.scores.uncertain))
                        mobileEvidence.append(evidence)
                        if config.pipeline.shortCircuitOnBlock,
                           PurelineImageSafetyPolicy.mobileCLIPBlocks(evidence, policy: config.mobileCLIP2Policy) {
                            return decision(mobileEvidence: mobileEvidence, nudeEvidence: nudeEvidence, proof: proof,
                                            modelsRun: modelsRun, modelsPrepared: modelsPrepared, config: config)
                        }
                    }
                } catch { proof.record(.mobileInferenceFailed) }
            }
        }
        if Task.isCancelled { proof.record(.cancelled) }
        if nudeReady && config.nudeNet.runFullImage && !Task.isCancelled {
            if !modelsRun.contains("NudeNet320n") { modelsRun.append("NudeNet320n") }
            do {
#if DEBUG
                let diagnosticContext = PurelineNativeDiagnosticRecorder.shared.pushContext(["stage": "nudenet-full-image"])
                defer { PurelineNativeDiagnosticRecorder.shared.popContext(diagnosticContext) }
#endif
                let batch = try await driver.classifyNude(input)
                let valid = proof.recordNude(batch, cropID: nil)
#if DEBUG
                PurelineNativeDiagnosticRecorder.shared.record("nudenet-full-evidence") {
                    ["validDetections": valid.map(PurelineNativeDiagnosticRecorder.nude)]
                }
#endif
                nudeEvidence.append(contentsOf: valid.map { .init(label: $0.label, confidence: $0.confidence) })
            } catch { proof.record(.nudeFullImageFailed) }
        }
        return decision(mobileEvidence: mobileEvidence, nudeEvidence: nudeEvidence, proof: proof,
                        modelsRun: modelsRun, modelsPrepared: modelsPrepared, config: config)
    }

    private func decision(mobileEvidence: [PurelineMobileCLIPEvidence], nudeEvidence: [PurelineNudeNetEvidence],
                          proof: PurelineInspectionEvidence, modelsRun: [String], modelsPrepared: [String],
                          config: PurelineFilterConfiguration) -> DirectImageSafetyDecision {
        let mobileTrigger = mobileEvidence.first { PurelineImageSafetyPolicy.mobileCLIPBlocks($0, policy: config.mobileCLIP2Policy) }
        let nudeTrigger = nudeEvidence.filter { PurelineImageSafetyPolicy.nudeNetBlocks($0, thresholds: config.nudeNet.thresholds) }
            .max { $0.confidence < $1.confidence }
        let blocked = mobileTrigger != nil || nudeTrigger != nil
        let coverage = proof.snapshot(blockEvidenceSufficient: blocked)
        let woman = mobileEvidence.map(\.woman).max()
        return DirectImageSafetyDecision(
            allowed: !blocked && coverage.allowEvidenceComplete,
            risk: nudeTrigger != nil ? "nudity" : (mobileTrigger != nil ? "person-policy" : (coverage.complete ? "none" : "incomplete-evidence")),
            confidence: nudeTrigger?.confidence ?? mobileTrigger?.woman ?? 0,
            triggeredClass: nudeTrigger?.label ?? (mobileTrigger == nil ? nil : "MobileCLIP2"),
            personCount: proof.personCount, highestWomanScore: woman.map(Float.init),
            modelsRun: modelsRun, modelsPrepared: modelsPrepared, coverage: coverage
        )
    }

}
