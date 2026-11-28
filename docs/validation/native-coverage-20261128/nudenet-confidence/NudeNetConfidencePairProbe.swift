import Foundation
import CoreML
import Vision
import CoreGraphics
import CoreVideo
import ImageIO
import CryptoKit

// Diagnostic only: pair Vision observations with direct CoreML outputs for the
// identical 320x320 pixel buffer. This is not a filtering quality evaluation.
struct Corpus: Decodable { let rows: [Row] }
struct Row: Decodable { let id: String; let path: String; let sha256: String }
enum ProbeError: Error { case input, buffer, output, matching }
let args = CommandLine.arguments
guard args.count == 4 else { fatalError("usage: probe compiled-model frozen-corpus output-json") }
let modelURL = URL(fileURLWithPath: args[1]), corpusURL = URL(fileURLWithPath: args[2])
let outputURL = URL(fileURLWithPath: args[3])
let labels = ["FEMALE_GENITALIA_COVERED", "FACE_FEMALE", "BUTTOCKS_EXPOSED",
    "FEMALE_BREAST_EXPOSED", "FEMALE_GENITALIA_EXPOSED", "MALE_BREAST_EXPOSED",
    "ANUS_EXPOSED", "FEET_EXPOSED", "BELLY_COVERED", "FEET_COVERED",
    "ARMPITS_COVERED", "ARMPITS_EXPOSED", "FACE_MALE", "BELLY_EXPOSED",
    "MALE_GENITALIA_EXPOSED", "ANUS_COVERED", "FEMALE_BREAST_COVERED", "BUTTOCKS_COVERED"]
func sha(_ data: Data) -> String { SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined() }
func buffer(_ data: Data) throws -> (CVPixelBuffer, String) {
    guard let source = CGImageSourceCreateWithData(data as CFData, nil),
          let image = CGImageSourceCreateThumbnailAtIndex(source, 0, [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceThumbnailMaxPixelSize: 320,
            kCGImageSourceShouldCacheImmediately: true] as CFDictionary) else { throw ProbeError.input }
    var value: CVPixelBuffer?
    guard CVPixelBufferCreate(kCFAllocatorDefault, 320, 320, kCVPixelFormatType_32BGRA,
        [kCVPixelBufferCGImageCompatibilityKey: true, kCVPixelBufferCGBitmapContextCompatibilityKey: true] as CFDictionary,
        &value) == kCVReturnSuccess, let value else { throw ProbeError.buffer }
    CVPixelBufferLockBaseAddress(value, [])
    defer { CVPixelBufferUnlockBaseAddress(value, []) }
    guard let base = CVPixelBufferGetBaseAddress(value),
          let context = CGContext(data: base, width: 320, height: 320, bitsPerComponent: 8,
            bytesPerRow: CVPixelBufferGetBytesPerRow(value), space: CGColorSpace(name: CGColorSpace.sRGB)!,
            bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue) else { throw ProbeError.buffer }
    context.setFillColor(red: 0, green: 0, blue: 0, alpha: 1)
    context.fill(CGRect(x: 0, y: 0, width: 320, height: 320))
    let scale = min(320 / CGFloat(image.width), 320 / CGFloat(image.height))
    let width = CGFloat(image.width) * scale, height = CGFloat(image.height) * scale
    context.interpolationQuality = .high
    context.draw(image, in: CGRect(x: (320 - width) / 2, y: (320 - height) / 2, width: width, height: height))
    let bytes = Data(bytes: base, count: CVPixelBufferGetBytesPerRow(value) * 320)
    return (value, sha(bytes))
}
func distance(_ lhs: CGRect, _ rhs: CGRect) -> Double {
    Double(abs(lhs.minX - rhs.minX) + abs(lhs.minY - rhs.minY) + abs(lhs.width - rhs.width) + abs(lhs.height - rhs.height))
}
let manifest = try Data(contentsOf: corpusURL.appendingPathComponent("manifest.json"))
guard sha(manifest) == "8cd668879ea132a1a83a6500d5ef46df02971d6433e260bc8feff1a636c607d0" else { throw ProbeError.input }
let corpus = try JSONDecoder().decode(Corpus.self, from: manifest)
guard corpus.rows.count == 41 else { throw ProbeError.input }
var rows: [[String: Any]] = []
let started = Date()
for (unitName, units) in [("cpuOnly", MLComputeUnits.cpuOnly), ("all", MLComputeUnits.all)] {
    let configuration = MLModelConfiguration(); configuration.computeUnits = units
    let model = try MLModel(contentsOf: modelURL, configuration: configuration)
    let visionModel = try VNCoreMLModel(for: model)
    for item in corpus.rows.sorted(by: { $0.id < $1.id }) {
        let data = try Data(contentsOf: corpusURL.appendingPathComponent(item.path))
        guard sha(data) == item.sha256 else { throw ProbeError.input }
        let (pixelBuffer, inputHash) = try buffer(data)
        let output = try model.prediction(from: MLDictionaryFeatureProvider(dictionary: ["image": MLFeatureValue(pixelBuffer: pixelBuffer)]))
        guard let scores = output.featureValue(for: "confidence")?.multiArrayValue,
              let coordinates = output.featureValue(for: "coordinates")?.multiArrayValue,
              scores.shape.count == 2, scores.shape[1].intValue >= labels.count,
              coordinates.shape.count == 2, coordinates.shape[1].intValue == 4,
              scores.shape[0] == coordinates.shape[0], scores.shape[0].intValue <= 512 else { throw ProbeError.output }
        let request = VNCoreMLRequest(model: visionModel); request.imageCropAndScaleOption = .scaleFit
        try VNImageRequestHandler(cvPixelBuffer: pixelBuffer, orientation: .up).perform([request])
        guard let observations = request.results as? [VNRecognizedObjectObservation],
              observations.count == scores.shape[0].intValue else { throw ProbeError.output }
        let count = scores.shape[0].intValue, columns = scores.shape[1].intValue
        var boxes: [CGRect] = []
        for row in 0..<count {
            let x = coordinates[row * 4].doubleValue, y = coordinates[row * 4 + 1].doubleValue
            let w = coordinates[row * 4 + 2].doubleValue, h = coordinates[row * 4 + 3].doubleValue
            boxes.append(CGRect(x: x - w / 2, y: 1 - y - h / 2, width: w, height: h))
        }
        var used: Set<Int> = [], matches: [[String: Any]] = []
        for observation in observations {
            let options = boxes.indices.filter { !used.contains($0) }.map { index -> (Int, Double) in
                let clipped = boxes[index].intersection(CGRect(x: 0, y: 0, width: 1, height: 1))
                return (index, min(distance(boxes[index], observation.boundingBox), distance(clipped, observation.boundingBox)))
            }
            guard let match = options.min(by: { $0.1 < $1.1 }), match.1 < 0.00001 else { throw ProbeError.matching }
            used.insert(match.0)
            var maxError = 0.0, rawSum = 0.0, unknownNonzero = 0
            for column in 0..<columns {
                let raw = scores[match.0 * columns + column].doubleValue
                rawSum += raw
                if column >= labels.count { if raw != 0 { unknownNonzero += 1 }; continue }
                guard let label = observation.labels.first(where: { $0.identifier == labels[column] }) else { throw ProbeError.output }
                maxError = max(maxError, abs(raw - Double(label.confidence) * Double(observation.confidence)))
            }
            let top = observation.labels.first!
            matches.append(["rawSum": rawSum, "observationConfidence": observation.confidence,
                "aboveOne": rawSum > 1, "maxClassError": maxError,
                "sumError": abs(rawSum - Double(observation.confidence)), "coordinateError": match.1,
                "partialBox": !CGRect(x: 0, y: 0, width: 1, height: 1).contains(boxes[match.0]),
                "unknownNonzero": unknownNonzero, "topLabel": top.identifier,
                "conditionalConfidence": top.confidence,
                "recoveredConfidence": Double(top.confidence) * Double(observation.confidence)])
        }
        rows.append(["id": item.id, "units": unitName, "sourceSHA256": item.sha256,
            "pixelBufferSHA256": inputHash, "objects": count, "matches": matches])
    }
}
let report: [String: Any] = ["schema": 1, "scope": "Paired confidence semantics, not filtering quality",
    "platform": ProcessInfo.processInfo.operatingSystemVersionString, "seconds": Date().timeIntervalSince(started),
    "manifestSHA256": sha(manifest), "rows": rows]
try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys]).write(to: outputURL, options: .atomic)
print("paired rows \(rows.count)")
