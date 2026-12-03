import CoreGraphics
import CoreML
import CoreVideo
import Foundation
import Vision

/// Vision object labels are conditional probabilities. The object observation's
/// confidence must be included to recover the model's class score. This adapter
/// keeps the bundled model and its existing Vision/NMS preprocessing unchanged.
nonisolated enum PurelineNudeNetDecoder {
    enum InvalidEvidence: Error { case confidence, label, boundingBox, observationLimit }

    static func detection(observationConfidence: Double, label: String,
                          labelConfidence: Double, boundingBox: CGRect) throws -> NudeDetection {
        // VNCoreMLRequest can forward an unnormalized observation confidence
        // greater than one. Validate the recovered score, not an invented cap
        // on that intermediate sum. Do not rescale policy thresholds.
        guard observationConfidence.isFinite, observationConfidence > 0,
              labelConfidence.isFinite, (0...1).contains(labelConfidence) else {
            throw InvalidEvidence.confidence
        }
        let confidence = observationConfidence * labelConfidence
        guard confidence.isFinite, (0...1).contains(confidence) else { throw InvalidEvidence.confidence }
        guard let classID = NudeNetLabels.classId(for: label) else { throw InvalidEvidence.label }
        guard let visible = PurelineInspectionEvidence.visibleImageRect(boundingBox) else {
            throw InvalidEvidence.boundingBox
        }
        return NudeDetection(classId: classID, label: label, confidence: confidence,
            boundingBox: NormalizedBoundingBox(x: Double(visible.minX), y: Double(visible.minY),
                width: Double(visible.width), height: Double(visible.height)))
    }

    static func decode(_ observations: [VNRecognizedObjectObservation]) throws -> [NudeDetection] {
        guard observations.count <= 512 else { throw InvalidEvidence.observationLimit }
        return try observations.map { observation in
            guard let label = observation.labels.first else { throw InvalidEvidence.label }
            return try detection(observationConfidence: Double(observation.confidence),
                label: label.identifier, labelConfidence: Double(label.confidence), boundingBox: observation.boundingBox)
        }.sorted { $0.confidence > $1.confidence }
    }
}

/// Pureline owns only the integration and interpretation of the unchanged
/// NudeNet320n package. Vendor source, weights, compute units, NMS defaults,
/// scaleFit, and the top-label selection remain unchanged.
actor PurelineNudeNetService {
    static let shared = PurelineNudeNetService()
    enum ServiceError: Error { case modelUnavailable, invalidOutput, pixelBuffer }
    private var model: VNCoreMLModel?
    private var warmed = false

    func warmUp() throws {
        if warmed { return }
        if model == nil {
            let configuration = MLModelConfiguration()
            configuration.computeUnits = .all
            guard let url = Bundle.main.url(forResource: "NudeNet320n", withExtension: "mlmodelc") else {
                throw ServiceError.modelUnavailable
            }
            model = try VNCoreMLModel(for: MLModel(contentsOf: url, configuration: configuration))
        }
        guard let model else { throw ServiceError.modelUnavailable }
        var value: CVPixelBuffer?
        let attributes: [CFString: Any] = [kCVPixelBufferCGImageCompatibilityKey: true,
            kCVPixelBufferCGBitmapContextCompatibilityKey: true]
        guard CVPixelBufferCreate(kCFAllocatorDefault, 320, 320, kCVPixelFormatType_32BGRA,
            attributes as CFDictionary, &value) == kCVReturnSuccess, let buffer = value else { throw ServiceError.pixelBuffer }
        CVPixelBufferLockBaseAddress(buffer, [])
        if let address = CVPixelBufferGetBaseAddress(buffer) {
            memset(address, 0, CVPixelBufferGetBytesPerRow(buffer) * CVPixelBufferGetHeight(buffer))
        }
        CVPixelBufferUnlockBaseAddress(buffer, [])
#if DEBUG
        PurelineNativeDiagnosticRecorder.shared.record("nudenet-input") {
            ["purpose": "warmup", "visionPolicy": "scaleFit", "submittedPixelBuffer": try PurelineNativeDiagnosticRecorder.pixelBuffer(buffer),
             "internalVisionTensorObserved": false]
        }
#endif
        let request = VNCoreMLRequest(model: model)
        request.imageCropAndScaleOption = .scaleFit
        try VNImageRequestHandler(cvPixelBuffer: buffer).perform([request])
        warmed = true
    }

    func detect(image: PurelineInferenceImage) throws -> NudeDetectionBatch {
        try warmUp()
        guard let model else { throw ServiceError.modelUnavailable }
        let started = ContinuousClock.now
        let request = VNCoreMLRequest(model: model)
        request.imageCropAndScaleOption = .scaleFit
#if DEBUG
        PurelineNativeDiagnosticRecorder.shared.record("nudenet-input") {
            ["purpose": "classification", "visionPolicy": "scaleFit", "submittedCGImage": try PurelineNativeDiagnosticRecorder.image(image.image),
             "internalVisionTensorObserved": false]
        }
#endif
        try autoreleasepool {
            try VNImageRequestHandler(cgImage: image.image, orientation: .up).perform([request])
        }
        guard let observations = request.results as? [VNRecognizedObjectObservation] else { throw ServiceError.invalidOutput }
        let detections = try PurelineNudeNetDecoder.decode(observations)
#if DEBUG
        PurelineNativeDiagnosticRecorder.shared.record("nudenet-output") {
            ["rawObservations": observations.map { observation -> [String: Any] in
                ["observationConfidence": Double(observation.confidence),
                 "topLabel": observation.labels.first.map { $0.identifier as Any } ?? NSNull(),
                 "topLabelConditionalConfidence": observation.labels.first.map { Double($0.confidence) as Any } ?? NSNull(),
                 "visionBottomLeftBoxXYWH": PurelineNativeDiagnosticRecorder.rect(observation.boundingBox)]
            }, "decodedDetections": detections.map(PurelineNativeDiagnosticRecorder.nude)]
        }
#endif
        let duration = started.duration(to: .now)
        let milliseconds = Int(duration.components.seconds * 1_000)
            + Int(duration.components.attoseconds / 1_000_000_000_000_000)
        return NudeDetectionBatch(detections: detections, inferenceDurationMs: milliseconds)
    }
}
