// Test-target only: no product loader, bundled model or filtering policy is changed.
import CoreGraphics
import CoreML
import CryptoKit
import Foundation

nonisolated enum NativeYOLOXCore {
    static let checkpointSHA256 = "cd28f55fbbc1829f99d9ac9b38a16d259a22889739c8728ea877610201feff7b"
    static let upstreamCommit = "419778480ab6ec0590e5d3831b3afb3b46ab2aa3"
    static let side = 416, rows = 3549, attributes = 85
    static let confidenceThreshold = 0.30, iouThreshold = 0.50 // Existing server detector, not native decision policy.
    static let maximumPixels = 4_194_304

    enum Failure: Error { case dimensions, tensorShape, tensorType, nonfinite, confidence, assetIdentity, modelContract, pixelBuffer, missingOutput }
    struct FileIdentity: Codable, Equatable, Sendable { let path: String; let bytes: Int; let sha256: String }
    struct Prepared: Sendable {
        let tensor: [Float]
        let width: Int, height: Int, resizedWidth: Int, resizedHeight: Int
        let scale: Double
    }
    struct Detection: Codable, Equatable, Sendable {
        let row: Int
        let confidence: Double
        // Top-left normalized coordinates are the pinned server decoder convention.
        let x: Double, y: Double, width: Double, height: Double
        var visionBox: CGRect { CGRect(x: x, y: 1 - y - height, width: width, height: height) }
        var area: Double { width * height }
    }

    static func sha256(_ data: Data) -> String { SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined() }

    static func decode(_ output: [Float], width: Int, height: Int, scale: Double) throws -> [Detection] {
        guard output.count == rows * attributes else { throw Failure.tensorShape }
        guard width > 0, height > 0, width <= 4096, height <= 4096, width * height <= maximumPixels,
              scale.isFinite, scale > 0 else { throw Failure.dimensions }
        guard output.allSatisfy(\.isFinite) else { throw Failure.nonfinite }
        var candidates: [Detection] = []
        for row in 0..<rows {
            let start = row * attributes
            var category = 0
            for index in 1..<80 where output[start + 5 + index] > output[start + 5 + category] { category = index }
            let confidence = Double(output[start + 4]) * Double(output[start + 5 + category])
            guard confidence.isFinite, (0...1).contains(confidence) else { throw Failure.confidence }
            // Person-only preselection is equivalent to server class-aware NMS.
            guard category == 0, confidence >= confidenceThreshold else { continue }
            let cx = Double(output[start]) / scale, cy = Double(output[start + 1]) / scale
            let w = Double(output[start + 2]) / scale, h = Double(output[start + 3]) / scale
            let left = max(0, min(Double(width), cx - w / 2)), top = max(0, min(Double(height), cy - h / 2))
            let right = max(left, min(Double(width), cx + w / 2)), bottom = max(top, min(Double(height), cy + h / 2))
            guard right - left >= 1, bottom - top >= 1 else { continue }
            candidates.append(Detection(row: row, confidence: confidence, x: left / Double(width), y: top / Double(height),
                                        width: (right - left) / Double(width), height: (bottom - top) / Double(height)))
        }
        candidates.sort { $0.confidence == $1.confidence ? $0.row < $1.row : $0.confidence > $1.confidence }
        var kept: [Detection] = []
        for candidate in candidates {
            // Server retains same-class boxes only for IoU < threshold; equality suppresses.
            if kept.allSatisfy({ intersectionOverUnion(candidate, $0) < iouThreshold }) { kept.append(candidate) }
        }
        // Preserve the server's stable area sort after confidence-ordered NMS.
        return kept.enumerated().sorted { a, b in a.element.area == b.element.area ? a.offset < b.offset : a.element.area > b.element.area }.map(\.element)
    }

    static func intersectionOverUnion(_ a: Detection, _ b: Detection) -> Double {
        let w = max(0, min(a.x + a.width, b.x + b.width) - max(a.x, b.x))
        let h = max(0, min(a.y + a.height, b.y + b.height) - max(a.y, b.y))
        let intersection = w * h, union = a.area + b.area - intersection
        return union > 0 ? intersection / union : 0
    }

    private struct Coefficients { let first: Int; let weights: [Int64] }
    private static func coefficients(input: Int, output: Int) -> [Coefficients] {
        let scale = Double(input) / Double(output), filterScale = max(1, scale), precision = Double(1 << 22)
        return (0..<output).map { index in
            let center = (Double(index) + 0.5) * scale
            let first = max(0, Int(center - filterScale + 0.5)), end = min(input, Int(center + filterScale + 0.5))
            let raw = (first..<end).map { x -> Double in max(0, 1 - abs((Double(x) - center + 0.5) * (1.0 / filterScale))) }
            let total = raw.reduce(0, +)
            return Coefficients(first: first, weights: raw.map { Int64((total > 0 ? $0 / total : $0) * precision + 0.5) })
        }
    }

    /// RGB/RGBx pixels in top-to-bottom row order, already oriented upright.
    /// Separable 22-bit rounded bilinear convolution implements the pinned Pillow11.2.1 RGB contract; qualify tensor parity separately.
    /// CGImage decoding/color conversion is a separate, explicitly measured boundary.
    static func prepareRGB(_ pixels: [UInt8], width: Int, height: Int, pixelStride: Int = 3) throws -> Prepared {
        guard width > 0, height > 0, width <= 4096, height <= 4096, width * height <= maximumPixels,
              [3, 4].contains(pixelStride), pixels.count == width * height * pixelStride else { throw Failure.dimensions }
        let scale = min(Double(side) / Double(width), Double(side) / Double(height))
        let targetWidth = max(1, Int(Double(width) * scale)), targetHeight = max(1, Int(Double(height) * scale))
        let horizontal = coefficients(input: width, output: targetWidth), vertical = coefficients(input: height, output: targetHeight)
        let half: Int64 = 1 << 21
        var firstPass = [UInt8](repeating: 0, count: targetWidth * height * 3)
        for y in 0..<height { for x in 0..<targetWidth {
            for channel in 0..<3 {
                var sum = half
                for (offset, weight) in horizontal[x].weights.enumerated() {
                    sum += Int64(pixels[(y * width + horizontal[x].first + offset) * pixelStride + channel]) * weight
                }
                firstPass[(y * targetWidth + x) * 3 + channel] = UInt8(clamping: sum >> 22)
            }
        } }
        var tensor = [Float](repeating: 114, count: 3 * side * side)
        for y in 0..<targetHeight { for x in 0..<targetWidth {
            for channel in 0..<3 {
                var sum = half
                for (offset, weight) in vertical[y].weights.enumerated() {
                    sum += Int64(firstPass[((vertical[y].first + offset) * targetWidth + x) * 3 + channel]) * weight
                }
                tensor[(2 - channel) * side * side + y * side + x] = Float(UInt8(clamping: sum >> 22))
            }
        } }
        return Prepared(tensor: tensor, width: width, height: height, resizedWidth: targetWidth, resizedHeight: targetHeight, scale: scale)
    }

    static func prepare(_ image: CGImage) throws -> Prepared {
        let width = image.width, height = image.height
        guard width > 0, height > 0, width <= 4096, height <= 4096, width * height <= maximumPixels else { throw Failure.dimensions }
        var pixels = [UInt8](repeating: 0, count: width * height * 4)
        try pixels.withUnsafeMutableBytes { memory in
            guard let space = CGColorSpace(name: CGColorSpace.sRGB), let context = CGContext(data: memory.baseAddress,
                width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4, space: space,
                bitmapInfo: CGBitmapInfo.byteOrder32Big.rawValue | CGImageAlphaInfo.noneSkipLast.rawValue) else { throw Failure.pixelBuffer }
            context.interpolationQuality = .none
            context.setBlendMode(.copy)
            context.draw(image, in: CGRect(x: 0, y: 0, width: width, height: height))
        }
        return try prepareRGB(pixels, width: width, height: height, pixelStride: 4)
    }

    static func inputArray(_ tensor: [Float]) throws -> MLMultiArray {
        guard tensor.count == 3 * side * side, tensor.allSatisfy({ $0.isFinite && (0...255).contains($0) }) else { throw Failure.tensorShape }
        let value = try MLMultiArray(shape: [1, 3, NSNumber(value: side), NSNumber(value: side)], dataType: .float32)
        guard value.strides.map(\.intValue) == [3 * side * side, side * side, side, 1] else { throw Failure.tensorShape }
        let pointer = value.dataPointer.assumingMemoryBound(to: Float.self)
        for index in tensor.indices { pointer[index] = tensor[index] }
        return value
    }

    static func outputValues(_ value: MLMultiArray) throws -> [Float] {
        guard value.dataType == .float32 else { throw Failure.tensorType }
        guard value.shape.map(\.intValue) == [1, rows, attributes], value.strides.count == 3 else { throw Failure.tensorShape }
        let strides = value.strides.map(\.intValue)
        guard strides.allSatisfy({ $0 > 0 && $0 < 4_000_000 }),
              (rows - 1) * strides[1] + (attributes - 1) * strides[2] < 4_000_000 else { throw Failure.tensorShape }
        let pointer = value.dataPointer.assumingMemoryBound(to: Float.self)
        var result = [Float](repeating: 0, count: rows * attributes)
        for row in 0..<rows { for column in 0..<attributes {
            let number = pointer[row * strides[1] + column * strides[2]]
            guard number.isFinite else { throw Failure.nonfinite }
            result[row * attributes + column] = number
        } }
        return result
    }

    static func verifyCompiledAssets(at root: URL, expected: [FileIdentity]) throws {
        guard root.pathExtension == "mlmodelc", !expected.isEmpty, expected.count <= 128,
              Set(expected.map(\.path)).count == expected.count else { throw Failure.assetIdentity }
        let manager = FileManager.default
        guard let enumerator = manager.enumerator(at: root, includingPropertiesForKeys: [.isRegularFileKey, .isSymbolicLinkKey]) else { throw Failure.assetIdentity }
        var actualPaths = Set<String>()
        for case let url as URL in enumerator {
            let values = try url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey])
            guard values.isSymbolicLink != true else { throw Failure.assetIdentity }
            if values.isRegularFile == true { actualPaths.insert(String(url.path.dropFirst(root.path.count + 1))); guard actualPaths.count <= 128 else { throw Failure.assetIdentity } }
        }
        guard actualPaths == Set(expected.map(\.path)) else { throw Failure.assetIdentity }
        for file in expected {
            guard !file.path.hasPrefix("/"), !file.path.split(separator: "/").contains(".."),
                  file.bytes >= 0, file.bytes <= 64 * 1024 * 1024, file.sha256.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil else { throw Failure.assetIdentity }
            let url = root.appendingPathComponent(file.path)
            guard try url.resourceValues(forKeys: [.fileSizeKey]).fileSize == file.bytes else { throw Failure.assetIdentity }
            let data = try Data(contentsOf: url, options: .mappedIfSafe)
            guard data.count == file.bytes, sha256(data) == file.sha256 else { throw Failure.assetIdentity }
        }
    }
}

/// Only test support constructs this object; its caller supplies a frozen compiled-file identity.
/// A lock serializes predictions because the native driver can be called from multiple tasks.
nonisolated final class NativeYOLOXExperimentalModel: @unchecked Sendable {
    private let model: MLModel
    private let lock = NSLock()
    private var calls = 0
    var predictionCount: Int { lock.lock(); defer { lock.unlock() }; return calls }
    let compiledFiles: [NativeYOLOXCore.FileIdentity]

    init(compiledModel: URL, expectedFiles: [NativeYOLOXCore.FileIdentity]) throws {
        try NativeYOLOXCore.verifyCompiledAssets(at: compiledModel, expected: expectedFiles)
        let configuration = MLModelConfiguration(); configuration.computeUnits = .cpuOnly
        let loaded = try MLModel(contentsOf: compiledModel, configuration: configuration)
        let inputs = loaded.modelDescription.inputDescriptionsByName, outputs = loaded.modelDescription.outputDescriptionsByName
        guard Set(inputs.keys) == ["images"], Set(outputs.keys) == ["output"],
              let input = inputs["images"]?.multiArrayConstraint, let output = outputs["output"]?.multiArrayConstraint,
              input.dataType == .float32, output.dataType == .float32,
              input.shape.map(\.intValue) == [1, 3, 416, 416], output.shape.map(\.intValue) == [1, 3549, 85] else { throw NativeYOLOXCore.Failure.modelContract }
        model = loaded; compiledFiles = expectedFiles
    }

    func predictPrepared(_ tensor: [Float]) throws -> [Float] {
        let input = try NativeYOLOXCore.inputArray(tensor)
        lock.lock(); defer { lock.unlock() }
        let provider = try MLDictionaryFeatureProvider(dictionary: ["images": MLFeatureValue(multiArray: input)])
        calls += 1
        let prediction = try model.prediction(from: provider, options: MLPredictionOptions())
        guard let value = prediction.featureValue(for: "output")?.multiArrayValue else { throw NativeYOLOXCore.Failure.missingOutput }
        return try NativeYOLOXCore.outputValues(value)
    }

    func detect(_ image: CGImage) throws -> (NativeYOLOXCore.Prepared, [NativeYOLOXCore.Detection]) {
        let prepared = try NativeYOLOXCore.prepare(image)
        let output = try predictPrepared(prepared.tensor)
        return (prepared, try NativeYOLOXCore.decode(output, width: prepared.width, height: prepared.height, scale: prepared.scale))
    }
}
