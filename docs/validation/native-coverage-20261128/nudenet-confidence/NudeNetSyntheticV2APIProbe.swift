import Foundation
import CoreML
import Vision
import CoreGraphics
import CoreVideo
import ImageIO
import CryptoKit

// Standalone macOS diagnostic. Never edits the app, model specification, weights,
// thresholds, or Vendor. Exact public inputs and every float output are retained.
let arguments = CommandLine.arguments
guard arguments.count == 4 else { fatalError("usage: probe package output-directory full|raw") }
let packageURL = URL(fileURLWithPath: arguments[1])
let outputURL = URL(fileURLWithPath: arguments[2])
let modelKind = arguments[3]
let fileManager = FileManager.default
try fileManager.createDirectory(at: outputURL, withIntermediateDirectories: true)
let inputURL = outputURL.appendingPathComponent("inputs")
let labels = ["FEMALE_GENITALIA_COVERED", "FACE_FEMALE", "BUTTOCKS_EXPOSED",
    "FEMALE_BREAST_EXPOSED", "FEMALE_GENITALIA_EXPOSED", "MALE_BREAST_EXPOSED",
    "ANUS_EXPOSED", "FEET_EXPOSED", "BELLY_COVERED", "FEET_COVERED",
    "ARMPITS_COVERED", "ARMPITS_EXPOSED", "FACE_MALE", "BELLY_EXPOSED",
    "MALE_GENITALIA_EXPOSED", "ANUS_COVERED", "FEMALE_BREAST_COVERED", "BUTTOCKS_COVERED"]

enum ProbeError: Error { case decode, pixelBuffer, output }
func sha256(_ data: Data) -> String { SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined() }
func saveJSON(_ value: Any, name: String) throws {
    let data = try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys, .prettyPrinted])
    try data.write(to: outputURL.appendingPathComponent(name), options: .atomic)
}
func decode(_ name: String) throws -> CGImage {
    let data = try Data(contentsOf: inputURL.appendingPathComponent(name))
    guard let source = CGImageSourceCreateWithData(data as CFData,
        [kCGImageSourceShouldCache: false] as CFDictionary),
        let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
        let width = properties[kCGImagePropertyPixelWidth] as? NSNumber,
        let height = properties[kCGImagePropertyPixelHeight] as? NSNumber else { throw ProbeError.decode }
    let options: [CFString: Any] = [
        kCGImageSourceCreateThumbnailFromImageAlways: true,
        kCGImageSourceCreateThumbnailWithTransform: true,
        kCGImageSourceThumbnailMaxPixelSize: max(width.intValue, height.intValue),
        kCGImageSourceShouldCacheImmediately: true,
        kCGImageSourceShouldAllowFloat: false
    ]
    guard let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary) else { throw ProbeError.decode }
    return image
}

func goldenBuffer() throws -> CVPixelBuffer {
    let rgb = try Data(contentsOf: inputURL.appendingPathComponent("bird-pillow-rgb320.bin"))
    guard rgb.count == 320 * 320 * 3,
          sha256(rgb) == "f15a0b301a86b676d65314ce1cd41d2bea59737053ee3289432a206dd180c8e3" else { throw ProbeError.pixelBuffer }
    var value: CVPixelBuffer?
    let attributes: [CFString: Any] = [kCVPixelBufferCGImageCompatibilityKey: true,
        kCVPixelBufferCGBitmapContextCompatibilityKey: true, kCVPixelBufferIOSurfacePropertiesKey: [:]]
    guard CVPixelBufferCreate(kCFAllocatorDefault, 320, 320, kCVPixelFormatType_32BGRA,
        attributes as CFDictionary, &value) == kCVReturnSuccess, let buffer = value else { throw ProbeError.pixelBuffer }
    CVPixelBufferLockBaseAddress(buffer, [])
    defer { CVPixelBufferUnlockBaseAddress(buffer, []) }
    guard let base = CVPixelBufferGetBaseAddress(buffer) else { throw ProbeError.pixelBuffer }
    let stride = CVPixelBufferGetBytesPerRow(buffer)
    let pointer = base.assumingMemoryBound(to: UInt8.self)
    for y in 0..<320 {
        for x in 0..<320 {
            let source = (y * 320 + x) * 3, target = y * stride + x * 4
            pointer[target] = rgb[source + 2]
            pointer[target + 1] = rgb[source + 1]
            pointer[target + 2] = rgb[source]
            pointer[target + 3] = 255
        }
    }
    return buffer
}

func describe(_ model: MLModel) -> [String: Any] {
    var inputs: [String: String] = [:], outputs: [String: String] = [:]
    for (name, description) in model.modelDescription.inputDescriptionsByName { inputs[name] = description.description }
    for (name, description) in model.modelDescription.outputDescriptionsByName { outputs[name] = description.description }
    return ["inputs": inputs, "outputs": outputs]
}

func tensor(_ array: MLMultiArray, name: String) throws -> [String: Any] {
    let shape = array.shape.map(\.intValue)
    guard array.count <= 2_000_000 else { throw ProbeError.output }
    var values: [Float] = []
    values.reserveCapacity(array.count)
    for i in 0..<array.count { values.append(array[i].floatValue) }
    let bytes = values.withUnsafeBytes { Data($0) }
    try bytes.write(to: outputURL.appendingPathComponent(name + ".f32"), options: .atomic)
    var result: [String: Any] = ["shape": shape, "count": values.count, "dtype": "float32-little-endian",
        "strides": array.strides.map(\.intValue), "sha256": sha256(bytes), "file": name + ".f32",
        "minimum": values.min() ?? 0, "maximum": values.max() ?? 0]
    if shape.count == 2 && shape[1] == labels.count {
        var maxima = Array(repeating: Float(0), count: labels.count)
        for row in 0..<shape[0] {
            for column in labels.indices { maxima[column] = max(maxima[column], values[row * labels.count + column]) }
        }
        result["classMaxima"] = Dictionary(uniqueKeysWithValues: labels.enumerated().map { ($0.element, maxima[$0.offset]) })
    }
    return result
}

func direct(_ model: MLModel, buffer: CVPixelBuffer, tag: String) throws -> [String: Any] {
    let started = Date()
    let features = try MLDictionaryFeatureProvider(dictionary: ["image": MLFeatureValue(pixelBuffer: buffer)])
    let output = try model.prediction(from: features)
    var tensors: [String: Any] = [:]
    for name in output.featureNames.sorted() {
        if let array = output.featureValue(for: name)?.multiArrayValue {
            tensors[name] = try tensor(array, name: tag + "-" + name)
        }
    }
    return ["kind": "direct", "tag": tag, "seconds": Date().timeIntervalSince(started), "tensors": tensors]
}

func vision(_ model: VNCoreMLModel, handler: VNImageRequestHandler, tag: String) throws -> [String: Any] {
    let request = VNCoreMLRequest(model: model)
    request.imageCropAndScaleOption = .scaleFit
    let started = Date()
    try handler.perform([request])
    guard let observations = request.results as? [VNRecognizedObjectObservation], observations.count <= 4096 else { throw ProbeError.output }
    let rows: [[String: Any]] = observations.map { observation in
        let box = observation.boundingBox
        return ["box": [box.minX, box.minY, box.width, box.height], "confidence": observation.confidence,
            "labels": observation.labels.map { ["identifier": $0.identifier, "confidence": $0.confidence] }]
    }
    var maxima: [String: Float] = [:]
    for observation in observations {
        // This is exactly the vendor's choice of the first label per observation.
        if let label = observation.labels.first { maxima[label.identifier] = max(maxima[label.identifier] ?? 0, label.confidence) }
    }
    return ["kind": "vision", "tag": tag, "seconds": Date().timeIntervalSince(started),
        "count": rows.count, "firstLabelMaxima": maxima, "observations": rows]
}

var results: [[String: Any]] = []
let totalStarted = Date()
let compiled = try MLModel.compileModel(at: packageURL)
let savedCompiled = outputURL.appendingPathComponent("compiled-" + modelKind + ".mlmodelc")
guard !fileManager.fileExists(atPath: savedCompiled.path) else { fatalError("refuse to overwrite existing diagnostic compilation") }
try fileManager.moveItem(at: compiled, to: savedCompiled)
let buffer = try goldenBuffer()
let images = modelKind == "full" ? try [
    ("jpeg960", decode("bird-original.jpg")),
    ("png960", decode("bird-pillow-rgb960.png")),
    ("png320", decode("bird-pillow-bilinear-rgb320.png"))
] : []
var descriptions: [String: Any] = [:]
for (unitName, units) in [("cpuOnly", MLComputeUnits.cpuOnly), ("all", MLComputeUnits.all)] {
    let configuration = MLModelConfiguration()
    configuration.computeUnits = units
    let model = try MLModel(contentsOf: savedCompiled, configuration: configuration)
    descriptions[unitName] = describe(model)
    results.append(try direct(model, buffer: buffer, tag: modelKind + "-" + unitName + "-golden320"))
    if modelKind == "full" || modelKind.hasPrefix("synthetic") {
        let vnModel = try VNCoreMLModel(for: model)
        for (name, image) in images {
            results.append(try vision(vnModel, handler: VNImageRequestHandler(cgImage: image, orientation: .up),
                tag: modelKind + "-" + unitName + "-" + name))
        }
        results.append(try vision(vnModel, handler: VNImageRequestHandler(cvPixelBuffer: buffer, orientation: .up),
            tag: modelKind + "-" + unitName + "-golden320"))
    }
}
let report: [String: Any] = ["schema": 1, "modelKind": modelKind, "platform": ProcessInfo.processInfo.operatingSystemVersionString,
    "seconds": Date().timeIntervalSince(totalStarted), "modelDescriptions": descriptions, "results": results]
try saveJSON(report, name: modelKind + "-results.json")
print(String(data: try JSONSerialization.data(withJSONObject: report, options: [.sortedKeys]), encoding: .utf8)!)
