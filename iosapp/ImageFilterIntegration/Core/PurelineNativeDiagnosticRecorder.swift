#if DEBUG
import CoreGraphics
import CoreML
import CoreVideo
import CryptoKit
import Foundation
import ImageIO

/// Opt-in, bounded public-fixture instrumentation. The type and every call site
/// are absent from Release. No image/feature buffer is retained in a record.
nonisolated final class PurelineNativeDiagnosticRecorder: @unchecked Sendable {
    static let shared = PurelineNativeDiagnosticRecorder()
    enum Failure: Error { case activeRun, foreignRun, invalidCase, unfinishedContext, input, capacity }
    struct CaseResult: Sendable {
        let id: String
        let events: [Data]
        let errors: [String]
    }
    struct Snapshot: Sendable {
        let events: Int
        let bytes: Int
        let errors: [String]
        let counts: [String: Int]
        let activeCase: String?
    }
    struct ContextToken: Sendable {
        let runID: UUID
        let id: UUID
    }
    nonisolated private struct Context {
        let token: UUID
        let fields: [String: Any]
    }
    private let lock = NSLock()
    private var run: UUID?
    private var permitted: Set<String> = []
    private var seen: Set<String> = []
    private var caseID: String?
    private var contexts: [Context] = []
    private var events: [Data] = []
    private var errors: [String] = []
    private var caseErrors: [String] = []
    private var totalBytes = 0, totalEvents = 0
    private var counts: [String: Int] = [:]
    private let maximumCaseEvents = 256, maximumEventBytes = 1024 * 1024
    private let maximumTotalBytes = 16 * 1024 * 1024

    func begin(cases: [String]) throws -> UUID {
        lock.lock(); defer { lock.unlock() }
        guard run == nil else { throw Failure.activeRun }
        guard (1...8).contains(cases.count), Set(cases).count == cases.count,
              cases.allSatisfy({ !$0.isEmpty && $0.count <= 40 && $0.allSatisfy { "abcdefghijklmnopqrstuvwxyz0123456789-".contains($0) } })
        else { throw Failure.invalidCase }
        let token = UUID()
        run = token; permitted = Set(cases); seen = []; caseID = nil
        contexts = []; events = []; errors = []; caseErrors = []
        totalBytes = 0; totalEvents = 0; counts = [:]
        return token
    }

    func beginCase(_ id: String, token: UUID) throws {
        lock.lock(); defer { lock.unlock() }
        guard run == token else { throw Failure.foreignRun }
        guard caseID == nil, contexts.isEmpty, permitted.contains(id), !seen.contains(id) else { throw Failure.invalidCase }
        seen.insert(id); caseID = id; events = []; caseErrors = []
    }

    func endCase(token: UUID) throws -> CaseResult {
        lock.lock(); defer { lock.unlock() }
        guard run == token, let id = caseID else { throw Failure.foreignRun }
        if !contexts.isEmpty { failLocked("unclosed-context") }
        let result = CaseResult(id: id, events: events, errors: caseErrors)
        events = []; caseErrors = []; contexts = []; caseID = nil
        return result
    }

    func snapshot(token: UUID) throws -> Snapshot {
        lock.lock(); defer { lock.unlock() }
        guard run == token else { throw Failure.foreignRun }
        return .init(events: totalEvents, bytes: totalBytes, errors: errors, counts: counts, activeCase: caseID)
    }

    /// Cleanup is scoped to the caller's token, including a failed test's defer.
    /// It cannot clear another test/owner's observer.
    func finish(token: UUID) {
        lock.lock(); defer { lock.unlock() }
        guard run == token else { return }
        run = nil; permitted = []; seen = []; caseID = nil; contexts = []
        events = []; errors = []; caseErrors = []; counts = [:]
        totalBytes = 0; totalEvents = 0
    }

    func pushContext(_ fields: [String: Any]) -> ContextToken? {
        lock.lock(); defer { lock.unlock() }
        guard let run, caseID != nil else { return nil }
        guard contexts.count < 8 else { failLocked("context-capacity"); return nil }
        let token = UUID(); contexts.append(.init(token: token, fields: fields))
        return .init(runID: run, id: token)
    }

    func popContext(_ token: ContextToken?) {
        guard let token else { return }
        lock.lock(); defer { lock.unlock() }
        guard run == token.runID else { return }
        guard contexts.last?.token == token.id else { failLocked("context-order"); return }
        contexts.removeLast()
    }

    /// Nonthrowing observation preserves the delegate's result/error semantics.
    /// Any instrumentation error is separately fatal to the diagnostic gate.
    func record(_ kind: String, _ fields: () throws -> [String: Any] = { [:] }) {
        lock.lock()
        guard let active = run, let id = caseID else { lock.unlock(); return }
        let context = contexts.last?.fields ?? [:]
        if events.count >= maximumCaseEvents { failLocked("event-capacity"); lock.unlock(); return }
        lock.unlock()
        let encoded: Data
        do {
            let value: [String: Any] = ["caseID": id, "kind": kind,
                "context": context, "fields": try fields()]
            // Darwin Foundation can raise NSInvalidArgumentException for NaN;
            // Swift catch cannot preserve the delegate across that exception.
            // Validate once before encoding and retain an ordinary observer error.
            guard JSONSerialization.isValidJSONObject(value) else { throw Failure.input }
            encoded = try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys])
        } catch {
            lock.lock(); defer { lock.unlock() }
            if run == active { failLocked("observation:" + kind + ":" + String(reflecting: type(of: error))) }
            return
        }
        lock.lock(); defer { lock.unlock() }
        guard run == active else { return }
        guard caseID == id else { failLocked("observation-lifetime"); return }
        guard encoded.count <= maximumEventBytes, totalBytes <= maximumTotalBytes - encoded.count,
              events.count < maximumCaseEvents else { failLocked("retained-byte-capacity"); return }
        events.append(encoded); totalBytes += encoded.count; totalEvents += 1
        counts[kind, default: 0] += 1
    }

    private func failLocked(_ value: String) {
        if errors.count < 64 { errors.append((caseID ?? "no-case") + ":" + value) }
        if caseErrors.count < 64 { caseErrors.append(value) }
    }

    static func rect(_ value: CGRect) -> [Double] {
        [Double(value.minX), Double(value.minY), Double(value.width), Double(value.height)]
    }

    static func detection(_ value: HumanDetection) -> [String: Any] {
        ["id": value.id.uuidString, "source": value.source.rawValue,
         "confidence": Double(value.confidence), "visionBottomLeftBoxXYWH": rect(value.boundingBox)]
    }

    static func face(_ value: PurelineFaceObservation) -> [String: Any] {
        ["id": value.id.uuidString, "confidence": Double(value.confidence),
         "visionBottomLeftBoxXYWH": rect(value.boundingBox),
         "fallback": detection(value.personFallback)]
    }

    static func crop(_ value: PersonCrop) -> [String: Any] {
        ["id": value.id.uuidString, "source": value.detectionSource.rawValue,
         "confidence": Double(value.detectionConfidence),
         "sourceTopLeftBoxXYWH": rect(value.sourceBoundingBox),
         "expandedTopLeftBoxXYWH": rect(value.expandedBoundingBox),
         "sourcePixelRectXYWH": rect(value.pixelRect),
         "imageWidth": value.image.width, "imageHeight": value.image.height]
    }

    static func nude(_ value: NudeDetection) -> [String: Any] {
        ["classID": value.classId, "label": value.label, "confidence": value.confidence,
         "visionBottomLeftBoxXYWH": [value.boundingBox.x, value.boundingBox.y,
                                    value.boundingBox.width, value.boundingBox.height]]
    }

    static func source(_ data: Data) throws -> [String: Any] {
        guard data.count <= 4 * 1024 * 1024, let source = CGImageSourceCreateWithData(data as CFData, nil),
              let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any] else { throw Failure.input }
        // Explicit allowlist: no EXIF/location/comments or source address.
        return ["bytes": data.count, "sha256": PurelineNativeAssets.sha256(data),
            "frameCount": CGImageSourceGetCount(source),
            "width": (properties[kCGImagePropertyPixelWidth] as? NSNumber)?.intValue ?? 0,
            "height": (properties[kCGImagePropertyPixelHeight] as? NSNumber)?.intValue ?? 0,
            "orientation": (properties[kCGImagePropertyOrientation] as? NSNumber)?.intValue ?? 1]
    }

    static func image(_ image: CGImage) throws -> [String: Any] {
        guard image.width > 0, image.height > 0, let bytes = image.dataProvider?.data,
              CFDataGetLength(bytes) <= 64 * 1024 * 1024 else { throw Failure.input }
        let data = bytes as Data
        return ["width": image.width, "height": image.height, "bitsPerComponent": image.bitsPerComponent,
            "bitsPerPixel": image.bitsPerPixel, "bytesPerRow": image.bytesPerRow,
            "bitmapInfo": image.bitmapInfo.rawValue, "alphaInfo": image.alphaInfo.rawValue,
            "colorSpaceName": image.colorSpace?.name as String? ?? "unnamed",
            "providerBytes": data.count, "providerSHA256": PurelineNativeAssets.sha256(data),
            "hashMeaning": "Actual submitted CGImage backing data and format; no claim of internal Vision tensor identity"]
    }

    static func pixelBuffer(_ buffer: CVPixelBuffer) throws -> [String: Any] {
        let width = CVPixelBufferGetWidth(buffer), height = CVPixelBufferGetHeight(buffer)
        guard width > 0, height > 0, width <= 416, height <= 416,
              CVPixelBufferGetPixelFormatType(buffer) == kCVPixelFormatType_32BGRA,
              !CVPixelBufferIsPlanar(buffer), CVPixelBufferGetBytesPerRow(buffer) >= width * 4 else { throw Failure.input }
        guard CVPixelBufferLockBaseAddress(buffer, .readOnly) == kCVReturnSuccess else { throw Failure.input }
        defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }
        guard let base = CVPixelBufferGetBaseAddress(buffer) else { throw Failure.input }
        let stride = CVPixelBufferGetBytesPerRow(buffer)
        guard CVPixelBufferGetDataSize(buffer) >= stride * height else { throw Failure.input }
        var hasher = SHA256()
        for row in 0..<height {
            hasher.update(data: Data(bytesNoCopy: base.advanced(by: row * stride), count: width * 4, deallocator: .none))
        }
        return ["width": width, "height": height, "format": "BGRA8", "bytesPerRow": stride,
            "hashedMeaningfulBytes": width * height * 4, "sha256PackedRows": hasher.finalize().map { String(format: "%02x", $0) }.joined(),
            "hashMeaning": "Actual submitted CoreML image feature, packed meaningful pixel bytes; row padding omitted"]
    }

    static func tensor(_ tensor: MLMultiArray) throws -> [String: Any] {
        let shape = tensor.shape.map(\.intValue), strides = tensor.strides.map(\.intValue)
        guard tensor.dataType == .float32, shape == [1, 3, 416, 416],
              strides == [3 * 416 * 416, 416 * 416, 416, 1], tensor.count == 3 * 416 * 416 else { throw Failure.input }
        let raw = Data(bytesNoCopy: tensor.dataPointer, count: tensor.count * MemoryLayout<Float>.stride, deallocator: .none)
        var hasher = SHA256(); hasher.update(data: raw)
        return ["shape": shape, "strides": strides, "dtype": "Float32", "byteOrder": "little-endian-arm64",
            "bytes": raw.count, "sha256COrder": hasher.finalize().map { String(format: "%02x", $0) }.joined(),
            "hashMeaning": "Actual submitted MLMultiArray storage, verified contiguous NCHW"]
    }
}
#endif
