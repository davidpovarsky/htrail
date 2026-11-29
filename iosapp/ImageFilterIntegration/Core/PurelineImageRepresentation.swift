import CoreGraphics
import CryptoKit
import Foundation
import ImageIO

/// Representation coverage is separate from the unchanged per-raster model
/// decision. No original animation or SVG is released by this adapter.
public nonisolated enum PurelineImageRepresentation {
    public enum Failure: String, Error, Sendable {
        case invalidContainer, unsupportedRepresentation, sourceLimit, frameLimit
        case pixelLimit, outputLimit, invalidFrame, encodingFailed
        case incompleteEncoding, deadlineExceeded, configurationChanged, memoryPressure
    }

    public struct Limits: Sendable {
        public let maximumInputBytes: Int
        public let maximumDimension: Int
        public let maximumFramePixels: Int
        public let maximumFrames: Int
        public let maximumAggregatePixels: Int
        public let maximumOutputBytes: Int
        public let maximumSeconds: Double

        public init(maximumInputBytes: Int = 4 * 1024 * 1024,
                    maximumDimension: Int = 1536,
                    maximumFramePixels: Int = 2_359_296,
                    maximumFrames: Int = 64,
                    maximumAggregatePixels: Int = 16_000_000,
                    maximumOutputBytes: Int = 4 * 1024 * 1024,
                    maximumSeconds: Double = 60) {
            self.maximumInputBytes = maximumInputBytes
            self.maximumDimension = maximumDimension
            self.maximumFramePixels = maximumFramePixels
            self.maximumFrames = maximumFrames
            self.maximumAggregatePixels = maximumAggregatePixels
            self.maximumOutputBytes = maximumOutputBytes
            self.maximumSeconds = maximumSeconds
        }

        func validate() throws {
            guard (1...(16 * 1024 * 1024)).contains(maximumInputBytes),
                  (1...2048).contains(maximumDimension),
                  (1...4_194_304).contains(maximumFramePixels),
                  (1...64).contains(maximumFrames),
                  (1...16_000_000).contains(maximumAggregatePixels),
                  (1...(4 * 1024 * 1024)).contains(maximumOutputBytes),
                  maximumSeconds.isFinite, maximumSeconds > 0, maximumSeconds <= 60 else {
                throw Failure.sourceLimit
            }
        }
    }

    public struct RasterVerdict<Value: Sendable>: Sendable {
        public let allowed: Bool
        public let allowEvidenceComplete: Bool
        public let positiveBlock: Bool
        public let value: Value

        public init(allowed: Bool, allowEvidenceComplete: Bool, positiveBlock: Bool, value: Value) {
            self.allowed = allowed
            self.allowEvidenceComplete = allowEvidenceComplete
            self.positiveBlock = positiveBlock
            self.value = value
        }
    }

    public struct Result<Value: Sendable>: Sendable {
        public let kind: String
        public let verdict: RasterVerdict<Value>
        public let totalFrames: Int
        public let visitedFrames: Int
        public let classifiedFrames: Int
        public let reusedFrames: Int
        public let representationComplete: Bool
        /// Nil only for the unchanged static input path or a denied asset.
        public let output: Data?
        public let outputMIME: String?

        public var allowed: Bool { verdict.allowed && representationComplete }
        public var positiveBlock: Bool { !verdict.allowed && verdict.positiveBlock }
    }

    public static func inspect<Value: Sendable>(
        data: Data, declaredMIME: String, limits: Limits = Limits(),
        revision: @Sendable () async -> String,
        classify: @Sendable (Data, String) async throws -> RasterVerdict<Value>,
        renderSVG: @Sendable (Data, Limits) throws -> Data,
        canAllocate: @Sendable () -> Bool = { true }
    ) async throws -> Result<Value> {
        try limits.validate()
        guard !data.isEmpty, data.count <= limits.maximumInputBytes else { throw Failure.sourceLimit }
        try Task.checkCancellation()
        let revisionAtStart = await revision()
        let deadline = ContinuousClock.now.advanced(by: .seconds(limits.maximumSeconds))
        if isSVG(data, declaredMIME: declaredMIME) {
            try checkpoint(deadline)
            guard canAllocate() else { throw Failure.memoryPressure }
            let png = try renderSVG(data, limits)
            try checkpoint(deadline)
            let verdict = try await classify(png, "image/png")
            try await checkpoint(deadline, revisionAtStart, revision)
            let complete = verdict.allowed && verdict.allowEvidenceComplete
            return Result(kind: "svg-raster", verdict: verdict, totalFrames: 1, visitedFrames: 1,
                classifiedFrames: 1, reusedFrames: 0, representationComplete: complete || verdict.positiveBlock,
                output: complete ? png : nil, outputMIME: complete ? "image/png" : nil)
        }
        guard let source = CGImageSourceCreateWithData(data as CFData,
                [kCGImageSourceShouldCache: false] as CFDictionary),
              CGImageSourceGetStatus(source) == .statusComplete else { throw Failure.invalidContainer }
        let count = CGImageSourceGetCount(source)
        guard count > 0 else { throw Failure.invalidContainer }
        if count == 1 {
            // The qualified static classifier receives exactly the same bytes
            // and MIME. No raster resampling, canonicalization or new model.
            let verdict = try await classify(data, declaredMIME)
            try await checkpoint(deadline, revisionAtStart, revision)
            return Result(kind: "static", verdict: verdict, totalFrames: 1, visitedFrames: 1,
                classifiedFrames: 1, reusedFrames: 0, representationComplete: true,
                output: nil, outputMIME: nil)
        }
        guard count <= limits.maximumFrames else { throw Failure.frameLimit }
        let type = CGImageSourceGetType(source).map { $0 as String } ?? ""
        guard ["com.compuserve.gif", "public.png", "org.webmproject.webp"].contains(type) else {
            throw Failure.unsupportedRepresentation
        }
        let properties = CGImageSourceCopyProperties(source, nil) as? [CFString: Any] ?? [:]
        let first = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any] ?? [:]
        let width = try dimension(properties[kCGImagePropertyPixelWidth] ?? first[kCGImagePropertyPixelWidth])
        let height = try dimension(properties[kCGImagePropertyPixelHeight] ?? first[kCGImagePropertyPixelHeight])
        try validatePixels(width, height, limits)
        guard width <= limits.maximumAggregatePixels / height / count else { throw Failure.pixelLimit }

        // Canonical APNG frames are opaque, full-canvas, and independently
        // inspected. Looping therefore cannot reveal a disposal/blend state
        // that differs from the inspected frame cycle.
        let sink = PurelineBoundedImageSink(maximumBytes: limits.maximumOutputBytes)
        guard let consumer = sink.makeConsumer(),
              let destination = CGImageDestinationCreateWithDataConsumer(consumer, "public.png" as CFString, count, nil) else {
            throw Failure.encodingFailed
        }
        let loop = loopCount(properties, type)
        CGImageDestinationSetProperties(destination,
            [kCGImagePropertyPNGDictionary: [kCGImagePropertyAPNGLoopCount: loop]] as CFDictionary)
        var cache: [String: RasterVerdict<Value>] = [:]
        var frameHashes: [String] = []
        var durations: [Double] = []
        var last: RasterVerdict<Value>?
        var classified = 0, reused = 0
        for index in 0..<count {
            try await checkpoint(deadline, revisionAtStart, revision)
            guard canAllocate() else { throw Failure.memoryPressure }
            let frame: PurelineCanonicalRaster = try autoreleasepool {
                guard CGImageSourceGetStatusAtIndex(source, index) == .statusComplete,
                      let image = CGImageSourceCreateImageAtIndex(source, index,
                        [kCGImageSourceShouldCache: false, kCGImageSourceShouldAllowFloat: false] as CFDictionary),
                      image.width == width, image.height == height else { throw Failure.invalidFrame }
                return try PurelineCanonicalRaster(image: image, limits: limits)
            }
            let key = frame.pixelHash
            let verdict: RasterVerdict<Value>
            if let saved = cache[key] {
                verdict = saved
                reused += 1
            } else {
                let png = try frame.png(maximumBytes: limits.maximumInputBytes)
                verdict = try await classify(png, "image/png")
                classified += 1
                try await checkpoint(deadline, revisionAtStart, revision)
                if verdict.allowed && verdict.allowEvidenceComplete { cache[key] = verdict }
            }
            last = verdict
            if !verdict.allowed || !verdict.allowEvidenceComplete {
                return Result(kind: "animation", verdict: verdict, totalFrames: count, visitedFrames: index + 1,
                    classifiedFrames: classified, reusedFrames: reused, representationComplete: false,
                    output: nil, outputMIME: nil)
            }
            let frameProperties = CGImageSourceCopyPropertiesAtIndex(source, index, nil) as? [CFString: Any] ?? [:]
            let duration = try frameDuration(frameProperties, type)
            CGImageDestinationAddImage(destination, frame.image,
                [kCGImagePropertyPNGDictionary: [kCGImagePropertyAPNGDelayTime: duration,
                                                kCGImagePropertyAPNGUnclampedDelayTime: duration]] as CFDictionary)
            guard !sink.failed else { throw Failure.outputLimit }
            frameHashes.append(key)
            durations.append(duration)
        }
        guard CGImageDestinationFinalize(destination), !sink.failed, let verdict = last else { throw Failure.encodingFailed }
        let output = sink.data
        // Decoder/encoder agreement is checked on every delivered frame, not
        // inferred from a successful finalize or just the first image.
        try verifyCanonicalAnimation(output, expectedHashes: frameHashes, durations: durations, loop: loop, limits: limits, deadline: deadline)
        try await checkpoint(deadline, revisionAtStart, revision)
        return Result(kind: "animation", verdict: verdict, totalFrames: count, visitedFrames: count,
            classifiedFrames: classified, reusedFrames: reused, representationComplete: true,
            output: output, outputMIME: "image/png")
    }

    public static func isSVG(_ data: Data, declaredMIME: String) -> Bool {
        if declaredMIME.lowercased().split(separator: ";").first?.trimmingCharacters(in: .whitespaces) == "image/svg+xml" { return true }
        guard let text = String(data: data.prefix(4096), encoding: .utf8) else { return false }
        return text.range(of: #"<\s*(?:[A-Za-z_][A-Za-z0-9_.-]*:)?svg(?:\s|>)"#, options: .regularExpression) != nil
    }

    static func checkpoint(_ deadline: ContinuousClock.Instant) throws {
        try Task.checkCancellation()
        guard ContinuousClock.now < deadline else { throw Failure.deadlineExceeded }
    }

    private static func checkpoint(_ deadline: ContinuousClock.Instant, _ expected: String,
                                   _ revision: @Sendable () async -> String) async throws {
        try checkpoint(deadline)
        guard await revision() == expected else { throw Failure.configurationChanged }
        try checkpoint(deadline)
    }

    static func validatePixels(_ width: Int, _ height: Int, _ limits: Limits) throws {
        guard width > 0, height > 0, width <= limits.maximumDimension, height <= limits.maximumDimension,
              width <= limits.maximumFramePixels / height else { throw Failure.pixelLimit }
    }

    private static func dimension(_ value: Any?) throws -> Int {
        guard let number = value as? NSNumber, number.doubleValue.isFinite,
              number.doubleValue.rounded(.down) == number.doubleValue,
              number.doubleValue > 0, number.doubleValue <= 32768 else { throw Failure.pixelLimit }
        return number.intValue
    }

    private static func dictionary(_ properties: [CFString: Any], _ type: String) -> [CFString: Any] {
        let key = type == "com.compuserve.gif" ? kCGImagePropertyGIFDictionary
            : type == "org.webmproject.webp" ? kCGImagePropertyWebPDictionary : kCGImagePropertyPNGDictionary
        return properties[key] as? [CFString: Any] ?? [:]
    }

    private static func loopCount(_ properties: [CFString: Any], _ type: String) -> Int {
        let key = type == "com.compuserve.gif" ? kCGImagePropertyGIFLoopCount
            : type == "org.webmproject.webp" ? kCGImagePropertyWebPLoopCount : kCGImagePropertyAPNGLoopCount
        let number = dictionary(properties, type)[key] as? NSNumber
        guard let number, number.doubleValue.isFinite, number.doubleValue >= 0, number.doubleValue <= 65535 else { return 1 }
        return number.intValue
    }

    private static func frameDuration(_ properties: [CFString: Any], _ type: String) throws -> Double {
        let keys: [CFString] = type == "com.compuserve.gif" ? [kCGImagePropertyGIFUnclampedDelayTime, kCGImagePropertyGIFDelayTime]
            : type == "org.webmproject.webp" ? [kCGImagePropertyWebPUnclampedDelayTime, kCGImagePropertyWebPDelayTime]
            : [kCGImagePropertyAPNGUnclampedDelayTime, kCGImagePropertyAPNGDelayTime]
        let values = dictionary(properties, type)
        let raw = keys.compactMap { (values[$0] as? NSNumber)?.doubleValue }.first ?? 0.1
        guard raw.isFinite, raw >= 0, raw <= 60 else { throw Failure.invalidFrame }
        // A zero-duration source has browser-specific clamping. The delivered
        // canonical representation has an explicit, bounded nonzero duration.
        return raw == 0 ? 0.1 : raw
    }

    private static func verifyCanonicalAnimation(_ data: Data, expectedHashes: [String], durations: [Double], loop: Int,
                                                 limits: Limits, deadline: ContinuousClock.Instant) throws {
        guard data.count <= limits.maximumOutputBytes,
              let source = CGImageSourceCreateWithData(data as CFData, [kCGImageSourceShouldCache: false] as CFDictionary),
              CGImageSourceGetStatus(source) == .statusComplete,
              CGImageSourceGetCount(source) == expectedHashes.count else { throw Failure.incompleteEncoding }
        let properties = CGImageSourceCopyProperties(source, nil) as? [CFString: Any] ?? [:]
        guard loopCount(properties, "public.png") == loop else { throw Failure.incompleteEncoding }
        for index in expectedHashes.indices {
            try checkpoint(deadline)
            try autoreleasepool {
                guard let image = CGImageSourceCreateImageAtIndex(source, index, [kCGImageSourceShouldCache: false] as CFDictionary),
                      try PurelineCanonicalRaster(image: image, limits: limits).pixelHash == expectedHashes[index] else {
                    throw Failure.incompleteEncoding
                }
                let properties = CGImageSourceCopyPropertiesAtIndex(source, index, nil) as? [CFString: Any] ?? [:]
                guard abs(try frameDuration(properties, "public.png") - durations[index]) <= 0.001 else {
                    throw Failure.incompleteEncoding
                }
            }
        }
    }
}

/// One canonical opaque raster, released before the next frame is decoded.
/// The pixel hash is internal request-local identity, never browsing telemetry.
nonisolated struct PurelineCanonicalRaster {
    let image: CGImage
    let pixelHash: String

    init(image original: CGImage, limits: PurelineImageRepresentation.Limits) throws {
        try PurelineImageRepresentation.validatePixels(original.width, original.height, limits)
        let width = original.width, height = original.height
        guard let space = CGColorSpace(name: CGColorSpace.sRGB),
              let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                bytesPerRow: width * 4, space: space,
                bitmapInfo: CGBitmapInfo.byteOrder32Big.rawValue | CGImageAlphaInfo.noneSkipLast.rawValue),
              let bytes = context.data else { throw PurelineImageRepresentation.Failure.invalidFrame }
        context.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
        context.fill(CGRect(x: 0, y: 0, width: width, height: height))
        context.interpolationQuality = .none
        context.draw(original, in: CGRect(x: 0, y: 0, width: width, height: height))
        guard let normalized = context.makeImage() else { throw PurelineImageRepresentation.Failure.invalidFrame }
        var hash = SHA256()
        let raw = bytes.assumingMemoryBound(to: UInt8.self)
        // Do not hash the unused fourth byte, whose value is not contractual.
        for row in 0..<height {
            var rgb = Data(capacity: width * 3)
            for col in 0..<width {
                let index = (row * width + col) * 4
                rgb.append(raw[index]); rgb.append(raw[index + 1]); rgb.append(raw[index + 2])
            }
            hash.update(data: rgb)
        }
        image = normalized
        pixelHash = hash.finalize().map { String(format: "%02x", $0) }.joined()
    }

    func png(maximumBytes: Int) throws -> Data {
        let sink = PurelineBoundedImageSink(maximumBytes: maximumBytes)
        guard let consumer = sink.makeConsumer(),
              let destination = CGImageDestinationCreateWithDataConsumer(consumer, "public.png" as CFString, 1, nil) else {
            throw PurelineImageRepresentation.Failure.encodingFailed
        }
        CGImageDestinationAddImage(destination, image, nil)
        guard CGImageDestinationFinalize(destination), !sink.failed else { throw PurelineImageRepresentation.Failure.outputLimit }
        return sink.data
    }
}

/// ImageIO writes only into this bounded in-memory sink. It never creates files
/// or retains an unbounded encoded representation before testing its length.
nonisolated final class PurelineBoundedImageSink: @unchecked Sendable {
    private let lock = NSLock()
    private let maximumBytes: Int
    private var storage = Data()
    private var rejected = false
    init(maximumBytes: Int) { self.maximumBytes = maximumBytes }
    var failed: Bool { lock.lock(); defer { lock.unlock() }; return rejected }
    var data: Data { lock.lock(); defer { lock.unlock() }; return storage }

    private func append(_ pointer: UnsafeRawPointer, count: Int) -> Int {
        lock.lock(); defer { lock.unlock() }
        guard !rejected, count >= 0, count <= maximumBytes - storage.count else { rejected = true; return 0 }
        storage.append(pointer.assumingMemoryBound(to: UInt8.self), count: count)
        return count
    }

    func makeConsumer() -> CGDataConsumer? {
        let retained = Unmanaged.passRetained(self)
        var callbacks = CGDataConsumerCallbacks(putBytes: { info, bytes, count in
            guard let info, let bytes else { return 0 }
            return Unmanaged<PurelineBoundedImageSink>.fromOpaque(info).takeUnretainedValue().append(bytes, count: count)
        }, releaseConsumer: { info in
            if let info { Unmanaged<PurelineBoundedImageSink>.fromOpaque(info).release() }
        })
        guard let consumer = CGDataConsumer(info: retained.toOpaque(), callbacks: &callbacks) else {
            retained.release(); return nil
        }
        return consumer
    }
}
