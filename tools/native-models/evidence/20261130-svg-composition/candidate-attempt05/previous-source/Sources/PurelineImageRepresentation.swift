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

        public var allowed: Bool { verdict.allowed && verdict.allowEvidenceComplete && representationComplete }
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
        let type = CGImageSourceGetType(source).map { $0 as String } ?? ""
        try PurelineImageContainerBoundary.validate(data, type: type, decodedFrames: count, maximumFrames: limits.maximumFrames)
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
            guard let info else { return 0 }
            return Unmanaged<PurelineBoundedImageSink>.fromOpaque(info).takeUnretainedValue().append(bytes, count: count)
        }, releaseConsumer: { info in
            if let info { Unmanaged<PurelineBoundedImageSink>.fromOpaque(info).release() }
        })
        guard let consumer = CGDataConsumer(info: retained.toOpaque(), cbks: &callbacks) else {
            retained.release(); return nil
        }
        return consumer
    }
}


/// ImageIO may report a complete first frame for a truncated animation. Match
/// its frame count to a bounded, fully terminated container before any verdict.
/// This parser does not decode pixels or replace ImageIO's decoding checks.
private nonisolated enum PurelineImageContainerBoundary {
    typealias Failure = PurelineImageRepresentation.Failure
    private struct Cursor {
        let bytes: [UInt8]
        var offset = 0
        var remaining: Int { bytes.count - offset }
        mutating func skip(_ count: Int) throws {
            guard count >= 0, count <= remaining else { throw Failure.invalidContainer }
            offset += count
        }
        mutating func byte() throws -> UInt8 {
            guard remaining > 0 else { throw Failure.invalidContainer }
            defer { offset += 1 }; return bytes[offset]
        }
        func uint32(_ at: Int, little: Bool = false) throws -> Int {
            guard at >= 0, at <= bytes.count, bytes.count - at >= 4 else { throw Failure.invalidContainer }
            let values = little ? [bytes[at + 3], bytes[at + 2], bytes[at + 1], bytes[at]]
                                : Array(bytes[at..<(at + 4)])
            return values.reduce(0) { ($0 << 8) | Int($1) }
        }
        func name(_ at: Int) -> String { String(decoding: bytes[at..<(at + 4)], as: UTF8.self) }
        mutating func subBlocks(requireData: Bool = false) throws {
            var count = 0, total = 0
            while true {
                let size = Int(try byte())
                if size == 0 { break }
                count += 1
                guard count <= 65536 else { throw Failure.invalidContainer }
                try skip(size); total += size
            }
            guard !requireData || total > 0 else { throw Failure.invalidContainer }
        }
    }

    static func validate(_ data: Data, type: String, decodedFrames: Int, maximumFrames: Int) throws {
        guard ["com.compuserve.gif", "public.png", "org.webmproject.webp"].contains(type) else { return }
        var cursor = Cursor(bytes: Array(data))
        let frames: Int
        switch type {
        case "com.compuserve.gif": frames = try gif(&cursor, maximumFrames: maximumFrames)
        case "public.png": frames = try png(&cursor, maximumFrames: maximumFrames)
        default: frames = try webp(&cursor, maximumFrames: maximumFrames)
        }
        guard frames == decodedFrames else { throw Failure.invalidContainer }
    }

    private static func gif(_ cursor: inout Cursor, maximumFrames: Int) throws -> Int {
        guard cursor.remaining >= 13,
              ["GIF87a", "GIF89a"].contains(String(decoding: cursor.bytes.prefix(6), as: UTF8.self)) else {
            throw Failure.invalidContainer
        }
        let packed = cursor.bytes[10]
        try cursor.skip(13)
        if packed & 0x80 != 0 { try cursor.skip(3 * (1 << (Int(packed & 7) + 1))) }
        var frames = 0, blocks = 0
        while cursor.remaining > 0 {
            blocks += 1
            guard blocks <= 65536 else { throw Failure.invalidContainer }
            switch try cursor.byte() {
            case 0x3b:
                guard cursor.remaining == 0, frames > 0 else { throw Failure.invalidContainer }
                return frames
            case 0x21:
                _ = try cursor.byte()
                try cursor.subBlocks()
            case 0x2c:
                guard cursor.remaining >= 9 else { throw Failure.invalidContainer }
                let packed = cursor.bytes[cursor.offset + 8]
                try cursor.skip(9)
                if packed & 0x80 != 0 { try cursor.skip(3 * (1 << (Int(packed & 7) + 1))) }
                guard (2...8).contains(Int(try cursor.byte())) else { throw Failure.invalidContainer }
                try cursor.subBlocks(requireData: true)
                frames += 1
                guard frames <= maximumFrames else { throw Failure.frameLimit }
            default: throw Failure.invalidContainer
            }
        }
        throw Failure.invalidContainer
    }

    private static let crcTable: [UInt32] = (0..<256).map { value in
        var crc = UInt32(value)
        for _ in 0..<8 { crc = crc & 1 == 0 ? crc >> 1 : (crc >> 1) ^ 0xedb88320 }
        return crc
    }
    private static func crc32(_ bytes: [UInt8], _ range: Range<Int>) -> UInt32 {
        var crc = UInt32.max
        for index in range { crc = (crc >> 8) ^ crcTable[Int((crc ^ UInt32(bytes[index])) & 0xff)] }
        return crc ^ UInt32.max
    }

    private static func png(_ cursor: inout Cursor, maximumFrames: Int) throws -> Int {
        guard cursor.bytes.starts(with: [137,80,78,71,13,10,26,10]) else { throw Failure.invalidContainer }
        try cursor.skip(8)
        var chunks = 0, declared: Int?, frames = 0, sequence = 0
        var hasIDAT = false, frameHasData = false
        while cursor.remaining >= 12 {
            let start = cursor.offset, size = try cursor.uint32(start)
            guard size <= cursor.remaining - 12 else { throw Failure.invalidContainer }
            let name = cursor.name(start + 4), payload = start + 8
            guard UInt32(try cursor.uint32(payload + size)) == crc32(cursor.bytes, (start + 4)..<(payload + size)) else {
                throw Failure.invalidContainer
            }
            chunks += 1
            guard chunks <= 65536, chunks > 1 || (name == "IHDR" && size == 13) else { throw Failure.invalidContainer }
            switch name {
            case "IHDR": guard chunks == 1, size == 13 else { throw Failure.invalidContainer }
            case "acTL":
                guard size == 8, declared == nil, !hasIDAT else { throw Failure.invalidContainer }
                let count = try cursor.uint32(payload)
                guard count > 0 else { throw Failure.invalidContainer }
                guard count <= maximumFrames else { throw Failure.frameLimit }
                declared = count
            case "fcTL":
                guard size == 26, declared != nil, frames == 0 || frameHasData,
                      try cursor.uint32(payload) == sequence else { throw Failure.invalidContainer }
                sequence += 1; frames += 1; frameHasData = false
            case "fdAT":
                guard size > 4, declared != nil, frames > 0,
                      try cursor.uint32(payload) == sequence else { throw Failure.invalidContainer }
                sequence += 1; frameHasData = true
            case "IDAT":
                if size > 0 {
                    hasIDAT = true
                    if frames > 0 { frameHasData = true }
                }
            case "IEND":
                guard size == 0, hasIDAT, start + 12 == cursor.bytes.count else { throw Failure.invalidContainer }
                if let declared {
                    guard frames == declared, frameHasData else { throw Failure.invalidContainer }
                    return frames
                }
                guard frames == 0 else { throw Failure.invalidContainer }
                return 1
            default: break
            }
            try cursor.skip(size + 12)
        }
        throw Failure.invalidContainer
    }

    private static func webp(_ cursor: inout Cursor, maximumFrames: Int) throws -> Int {
        guard cursor.remaining >= 12, cursor.name(0) == "RIFF", cursor.name(8) == "WEBP",
              try cursor.uint32(4, little: true) == cursor.bytes.count - 8 else { throw Failure.invalidContainer }
        try cursor.skip(12)
        var frames = 0, chunks = 0, animationFlag = false, animationHeader = false, staticImages = 0
        while cursor.remaining >= 8 {
            let start = cursor.offset, name = cursor.name(start)
            let size = try cursor.uint32(start + 4, little: true), padding = size & 1
            guard size <= cursor.remaining - 8, padding <= cursor.remaining - 8 - size else { throw Failure.invalidContainer }
            let payload = start + 8, end = payload + size
            chunks += 1; guard chunks <= 65536 else { throw Failure.invalidContainer }
            switch name {
            case "VP8X":
                guard chunks == 1, size == 10 else { throw Failure.invalidContainer }
                animationFlag = cursor.bytes[payload] & 2 != 0
            case "ANIM":
                guard size == 6, animationFlag, !animationHeader, frames == 0 else { throw Failure.invalidContainer }
                animationHeader = true
            case "ANMF":
                guard size > 16, animationHeader, staticImages == 0 else { throw Failure.invalidContainer }
                var offset = payload + 16, images = 0, subchunks = 0
                while offset <= end - 8 {
                    let kind = cursor.name(offset), length = try cursor.uint32(offset + 4, little: true)
                    guard length <= end - offset - 8, length & 1 <= end - offset - 8 - length else {
                        throw Failure.invalidContainer
                    }
                    guard ["ALPH", "VP8 ", "VP8L"].contains(kind) else { throw Failure.invalidContainer }
                    if kind != "ALPH" { images += 1 }
                    subchunks += 1; guard subchunks <= 3 else { throw Failure.invalidContainer }
                    offset += 8 + length + (length & 1)
                }
                guard offset == end, images == 1 else { throw Failure.invalidContainer }
                frames += 1; guard frames <= maximumFrames else { throw Failure.frameLimit }
            case "VP8 ", "VP8L":
                guard !animationFlag, size > 0 else { throw Failure.invalidContainer }
                staticImages += 1
            default: break
            }
            try cursor.skip(8 + size + padding)
        }
        guard cursor.remaining == 0 else { throw Failure.invalidContainer }
        if animationFlag {
            guard animationHeader, frames > 0, staticImages == 0 else { throw Failure.invalidContainer }
            return frames
        }
        guard frames == 0, staticImages == 1 else { throw Failure.invalidContainer }
        return 1
    }
}
