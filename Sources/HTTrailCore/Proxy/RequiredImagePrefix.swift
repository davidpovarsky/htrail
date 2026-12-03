import Foundation
import CZlib

/// Structural classification only. An image result always requires the normal
/// complete-body inspector; these bytes never establish an ALLOW verdict.
enum RequiredImagePrefixKind: Equatable {
    case pending
    case nonImage
    case image(String)
}

enum RequiredImagePrefixFailure: String, Error {
    case capacity = "prefix-capacity"
    case encodedLimit = "prefix-encoded-limit"
    case undecidedLimit = "prefix-undecided-limit"
    case unsupportedEncoding = "prefix-unsupported-encoding"
    case invalidEncoding = "prefix-invalid-encoding"
    case incompleteEncoding = "prefix-incomplete-encoding"
    case imageSize = "prefix-image-size"
    case deadline = "prefix-deadline"
}

/// Process-wide ownership is separate from full-image admission. Prefix memory
/// is charged before copying, and every terminal path releases idempotently.
final class RequiredImagePrefixBudget: @unchecked Sendable {
    static let shared = RequiredImagePrefixBudget()
    private let lock = NSLock()
    private var owners = 0
    private var bytes = 0
    let maximumOwners: Int
    let maximumBytes: Int
    init(maximumOwners: Int = 128, maximumBytes: Int = 2 * 1024 * 1024) {
        self.maximumOwners = maximumOwners; self.maximumBytes = maximumBytes
    }
    func acquire() -> Bool {
        lock.lock(); defer { lock.unlock() }
        guard owners < maximumOwners else { return false }
        owners += 1; return true
    }
    func charge(_ count: Int) -> Bool {
        lock.lock(); defer { lock.unlock() }
        guard count >= 0, count <= maximumBytes - bytes else { return false }
        bytes += count; return true
    }
    func release(bytes count: Int) {
        lock.lock(); defer { lock.unlock() }
        precondition(owners > 0 && count >= 0 && count <= bytes)
        owners -= 1; bytes -= count
    }
    var snapshot: (owners: Int, bytes: Int) {
        lock.lock(); defer { lock.unlock() }; return (owners, bytes)
    }
}

/// Incremental zlib with an explicit output bound. Unconsumed bytes are reported
/// to the caller; no pointer into a temporary Swift buffer survives a call.
private final class RequiredImageInflater {
    private let stream: UnsafeMutablePointer<z_stream>
    private(set) var ended = false
    init(gzip: Bool) throws {
        stream = try Self.makeStream(gzip: gzip)
    }
    private static func makeStream(gzip: Bool) throws -> UnsafeMutablePointer<z_stream> {
        let pointer = UnsafeMutablePointer<z_stream>.allocate(capacity: 1); pointer.initialize(to: z_stream())
        let code = inflateInit2_(pointer, gzip ? 31 : 15, ZLIB_VERSION, Int32(MemoryLayout<z_stream>.size))
        guard code == Z_OK else {
            pointer.deinitialize(count: 1); pointer.deallocate()
            throw RequiredImagePrefixFailure.invalidEncoding
        }
        return pointer
    }
    deinit { inflateEnd(stream); stream.deinitialize(count: 1); stream.deallocate() }

    func consume(_ data: Data, maximumOutput: Int) throws -> (data: Data, consumed: Int) {
        guard maximumOutput > 0 else { return (Data(), 0) }
        guard !ended else {
            if data.isEmpty { return (Data(), 0) }
            // Concatenated members/trailing bytes are not silently discarded.
            throw RequiredImagePrefixFailure.invalidEncoding
        }
        var result = Data()
        var consumed = 0
        try data.withUnsafeBytes { raw in
            stream.pointee.next_in = UnsafeMutablePointer(mutating: raw.bindMemory(to: Bytef.self).baseAddress)
            stream.pointee.avail_in = uInt(data.count)
            defer { stream.pointee.next_in = nil; stream.pointee.avail_in = 0 }
            while result.count < maximumOutput {
                let size = min(8192, maximumOutput - result.count)
                var output = [UInt8](repeating: 0, count: size)
                let before = stream.pointee.avail_in
                let code: Int32 = output.withUnsafeMutableBytes { bytes in
                    stream.pointee.next_out = bytes.bindMemory(to: Bytef.self).baseAddress
                    stream.pointee.avail_out = uInt(size)
                    defer { stream.pointee.next_out = nil }
                    return inflate(stream, Z_NO_FLUSH)
                }
                let produced = size - Int(stream.pointee.avail_out)
                result.append(contentsOf: output.prefix(produced))
                consumed = data.count - Int(stream.pointee.avail_in)
                if code == Z_STREAM_END {
                    ended = true
                    guard stream.pointee.avail_in == 0 else { throw RequiredImagePrefixFailure.invalidEncoding }
                    break
                }
                guard code == Z_OK || code == Z_BUF_ERROR else { throw RequiredImagePrefixFailure.invalidEncoding }
                if produced == 0 && stream.pointee.avail_in == before { break }
                if stream.pointee.avail_in == 0 && produced < size { break }
            }
        }
        return (result, consumed)
    }
}

/// One event-loop-confined prefix owner. The encoded prefix is preserved until
/// a nonimage decision; compressed images restart a bounded full-body decoder
/// from those exact retained bytes, so no prefix output can be lost.
final class RequiredImagePrefix {
    static let maximumDecodedBytes = 512
    static let maximumEncodedBytes = 64 * 1024
    static let maximumSeconds: Double = 18
    private let budget: RequiredImagePrefixBudget
    private var ownsBudget = false
    private var chargedBytes = 0
    private let encoding: String
    private var inflater: RequiredImageInflater?
    private var encoded = Data()
    private var decoded = Data()
    private var decodedInputOffset = 0
    private var imageInflater: RequiredImageInflater?
    private var imageEncodedBytes = 0
    private var imageMaximumBytes = 0
    private(set) var kind: RequiredImagePrefixKind = .pending
    private let deadline: UInt64

    init(headers: [HeaderPair], budget: RequiredImagePrefixBudget = .shared,
         now: UInt64 = DispatchTime.now().uptimeNanoseconds,
         maximumSeconds: Double = RequiredImagePrefix.maximumSeconds) throws {
        self.budget = budget
        let values = headers.filter { $0.name.caseInsensitiveCompare("Content-Encoding") == .orderedSame }
            .flatMap { $0.value.split(separator: ",", omittingEmptySubsequences: false) }
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() }
        guard values.count <= 1 else { throw RequiredImagePrefixFailure.unsupportedEncoding }
        encoding = values.first ?? "identity"
        guard ["", "identity", "gzip", "x-gzip", "deflate"].contains(encoding) else {
            throw RequiredImagePrefixFailure.unsupportedEncoding
        }
        let duration = min(maximumSeconds, Self.maximumSeconds)
        guard duration > 0 && duration.isFinite else { throw RequiredImagePrefixFailure.deadline }
        deadline = now &+ UInt64(duration * 1_000_000_000)
        guard budget.acquire() else { throw RequiredImagePrefixFailure.capacity }
        ownsBudget = true
        if encoding == "gzip" || encoding == "x-gzip" || encoding == "deflate" {
            do { inflater = try RequiredImageInflater(gzip: encoding != "deflate") }
            catch { release(); throw error }
        }
    }
    deinit { release() }
    var remainingEncodedBytes: Int { Self.maximumEncodedBytes - encoded.count }

    func append(_ bytes: Data, final: Bool = false,
                now: UInt64 = DispatchTime.now().uptimeNanoseconds) throws -> RequiredImagePrefixKind {
        guard now < deadline else { throw RequiredImagePrefixFailure.deadline }
        guard kind == .pending else { return kind }
        guard bytes.count <= remainingEncodedBytes else { throw RequiredImagePrefixFailure.encodedLimit }
        guard budget.charge(bytes.count) else { throw RequiredImagePrefixFailure.capacity }
        chargedBytes += bytes.count; encoded.append(bytes)
        if let inflater {
            let input = Data(encoded.dropFirst(decodedInputOffset))
            let piece = try inflater.consume(input, maximumOutput: Self.maximumDecodedBytes - decoded.count)
            decodedInputOffset += piece.consumed; decoded.append(piece.data)
            if final && !inflater.ended && decoded.count < Self.maximumDecodedBytes {
                throw RequiredImagePrefixFailure.incompleteEncoding
            }
        } else {
            decoded = Data(encoded.prefix(Self.maximumDecodedBytes))
        }
        // A final transport chunk is not a complete decoded prefix when the
        // decoder stopped at its output cap. Otherwise 512 spaces followed by
        // an SVG (including in gzip) could be released as an empty nonimage.
        let completePrefix = final && (inflater.map { $0.ended } ?? (decoded.count == encoded.count))
        kind = try Self.classify(decoded, final: completePrefix)
        if kind == .pending && (decoded.count >= Self.maximumDecodedBytes || encoded.count >= Self.maximumEncodedBytes) {
            throw RequiredImagePrefixFailure.undecidedLimit
        }
        return kind
    }

    func takeNonImageBytes() -> Data {
        precondition(kind == .nonImage)
        return takeOriginalBytes()
    }

    /// Only the caller's current OFF policy can authorize this branch for an
    /// image. Normal ON handling uses startImage and never forwards this data.
    func takeOriginalBytes() -> Data {
        let bytes = encoded; encoded = Data(); decoded = Data(); inflater = nil
        release(); return bytes
    }

    func startImage(maximumBytes: Int) throws -> Data {
        guard case .image = kind, maximumBytes > 0, encoded.count <= maximumBytes else {
            throw RequiredImagePrefixFailure.imageSize
        }
        imageMaximumBytes = maximumBytes; imageEncodedBytes = 0
        let prefix = encoded; encoded = Data(); decoded = Data(); inflater = nil; release()
        if encoding == "gzip" || encoding == "x-gzip" || encoding == "deflate" {
            imageInflater = try RequiredImageInflater(gzip: encoding != "deflate")
        }
        return try appendImage(prefix, remainingOutputBytes: maximumBytes)
    }

    func appendImage(_ bytes: Data, remainingOutputBytes: Int) throws -> Data {
        guard bytes.count <= imageMaximumBytes - imageEncodedBytes, remainingOutputBytes >= 0 else {
            throw RequiredImagePrefixFailure.imageSize
        }
        imageEncodedBytes += bytes.count
        if let imageInflater {
            let result = try imageInflater.consume(bytes, maximumOutput: remainingOutputBytes + 1)
            guard result.data.count <= remainingOutputBytes, result.consumed == bytes.count else {
                throw RequiredImagePrefixFailure.imageSize
            }
            return result.data
        }
        guard bytes.count <= remainingOutputBytes else { throw RequiredImagePrefixFailure.imageSize }
        return bytes
    }

    func finishImage(remainingOutputBytes: Int) throws -> Data {
        guard let imageInflater else { return Data() }
        let tail = try imageInflater.consume(Data(), maximumOutput: remainingOutputBytes + 1).data
        guard tail.count <= remainingOutputBytes else { throw RequiredImagePrefixFailure.imageSize }
        guard imageInflater.ended else { throw RequiredImagePrefixFailure.incompleteEncoding }
        return tail
    }

    func release() {
        if ownsBudget { ownsBudget = false; budget.release(bytes: chargedBytes); chargedBytes = 0 }
    }

    static func classify(_ data: Data, final: Bool) throws -> RequiredImagePrefixKind {
        let p = Array(data.prefix(maximumDecodedBytes))
        if p.isEmpty { return final ? .nonImage : .pending }
        let signatures: [([UInt8], String)] = [
            ([0xff,0xd8,0xff], "image/jpeg"),
            ([0x89,0x50,0x4e,0x47,0x0d,0x0a,0x1a,0x0a], "image/png"),
            (Array("GIF87a".utf8), "image/gif"), (Array("GIF89a".utf8), "image/gif"),
            ([0x42,0x4d], "image/bmp"), ([0x49,0x49,0x2a,0], "image/tiff"),
            ([0x4d,0x4d,0,0x2a], "image/tiff"), ([0,0,1,0], "image/x-icon"),
            ([0,0,2,0], "image/x-icon"), ([0xff,0x0a], "image/jxl"),
            ([0,0,0,12,0x4a,0x58,0x4c,0x20,0x0d,0x0a,0x87,0x0a], "image/jxl")
        ]
        for (bytes, mime) in signatures {
            if p.starts(with: bytes) { return .image(mime) }
            if bytes.starts(with: p) { return final ? .image(mime) : .pending }
        }
        if p.count >= 12, p[0..<4].elementsEqual("RIFF".utf8), p[8..<12].elementsEqual("WEBP".utf8) {
            return .image("image/webp")
        }
        if p.count >= 12, p[4..<8].elementsEqual("ftyp".utf8) {
            let declared = p[0..<4].reduce(0) { ($0 << 8) | Int($1) }
            guard declared >= 16, declared.isMultiple(of: 4) else { throw RequiredImagePrefixFailure.undecidedLimit }
            // Compatible image brands may occur after byte 32. Inspect the
            // bounded complete ftyp box before ruling an ISO container out.
            let end = min(p.count, declared)
            let brands = stride(from: 8, to: end - 3, by: 4).filter { $0 != 12 }
                .map { String(bytes: p[$0..<($0 + 4)], encoding: .ascii) ?? "" }
            if brands.contains(where: { ["avif","avis"].contains($0) }) { return .image("image/avif") }
            if brands.contains(where: { ["heic","heix","hevc","hevx"].contains($0) }) { return .image("image/heic") }
            if brands.contains(where: { ["mif1","msf1"].contains($0) }) { return .image("image/heif") }
            if p.count < declared {
                if final { throw RequiredImagePrefixFailure.undecidedLimit }
                return .pending
            }
        }
        // UTF-16/32 XML cannot be safely classified by this UTF-8 prolog parser.
        if p.starts(with: [0xff,0xfe]) || p.starts(with: [0xfe,0xff]) || p.starts(with: [0,0,0xfe,0xff]) {
            throw RequiredImagePrefixFailure.undecidedLimit
        }
        var offset = p.starts(with: [0xef,0xbb,0xbf]) ? 3 : 0
        if p.count < 3 && [UInt8](arrayLiteral: 0xef,0xbb,0xbf).starts(with: p) { return final ? .nonImage : .pending }
        func starts(_ text: String) -> Bool { p.dropFirst(offset).starts(with: text.utf8) }
        func partial(_ text: String) -> Bool { Array(text.utf8).starts(with: p.dropFirst(offset)) }
        while true {
            while offset < p.count && [9,10,13,32].contains(p[offset]) { offset += 1 }
            if offset == p.count { return final ? .nonImage : .pending }
            if starts("<!--") {
                guard let end = find(Array("-->".utf8), in: p, from: offset + 4) else {
                    return final ? .nonImage : .pending
                }
                offset = end + 3; continue
            }
            if starts("<?") {
                guard let end = find(Array("?>".utf8), in: p, from: offset + 2) else {
                    return final ? .nonImage : .pending
                }
                offset = end + 2; continue
            }
            if partial("<!--") || partial("<?") { return final ? .nonImage : .pending }
            if p[offset] == 60 {
                let remaining = String(bytes: p.dropFirst(offset), encoding: .utf8) ?? ""
                let lower = remaining.lowercased()
                if lower.hasPrefix("<!doctype") {
                    if lower.hasPrefix("<!doctype html") { return .nonImage }
                    if lower.hasPrefix("<!doctype svg") { return .image("image/svg+xml") }
                    if !remaining.contains(">") { return final ? .nonImage : .pending }
                    throw RequiredImagePrefixFailure.undecidedLimit
                }
                if "<!doctype".hasPrefix(lower) { return final ? .nonImage : .pending }
                let nameBytes = p.dropFirst(offset + 1).prefix { byte in
                    (65...90).contains(byte) || (97...122).contains(byte) || (48...57).contains(byte) || [58,95,45].contains(byte)
                }
                let name = String(bytes: nameBytes, encoding: .ascii) ?? ""
                if offset + 1 + nameBytes.count == p.count {
                    if final && name.split(separator: ":").last?.lowercased() == "svg" { return .image("image/svg+xml") }
                    return final ? .nonImage : .pending
                }
                if name.split(separator: ":").last?.lowercased() == "svg" { return .image("image/svg+xml") }
                return .nonImage
            }
            // Fixed raster/ISO/RIFF signatures require at most 32 bytes.
            return p.count >= 12 || final ? .nonImage : .pending
        }
    }

    private static func find(_ pattern: [UInt8], in bytes: [UInt8], from: Int) -> Int? {
        guard pattern.count <= bytes.count - from else { return nil }
        for i in from...(bytes.count - pattern.count) where bytes[i..<(i + pattern.count)].elementsEqual(pattern) { return i }
        return nil
    }

    static func inspectionHeaders(_ headers: [HeaderPair], mime: String) -> [HeaderPair] {
        let removed = ["content-type", "content-length", "content-encoding", "transfer-encoding",
                       "content-md5", "etag", "content-range", "accept-ranges", "x-httrail-image-filter"]
        var result = headers.filter { !removed.contains($0.name.lowercased()) }
        result.append(HeaderPair(name: "Content-Type", value: mime))
        return result
    }
}

/// Preserve the client's supported intersection and q-values. Unsupported
/// compression is not newly advertised; identity;q=0 is retained if necessary
/// so an origin can return 406 instead of silently inventing a supported codec.
enum RequiredImageAcceptEncoding {
    static func supported(_ headers: [HeaderPair]) -> String {
        let values = headers.filter { $0.name.caseInsensitiveCompare("Accept-Encoding") == .orderedSame }.map(\.value)
        guard !values.isEmpty else { return "identity" }
        guard values.reduce(0, { $0 + $1.utf8.count }) <= 4096 else { return "identity;q=0" }
        let pieces = values.flatMap { $0.split(separator: ",", omittingEmptySubsequences: false) }
        guard pieces.count <= 32 else { return "identity;q=0" }
        var qualities: [String: Double] = [:]
        for piece in pieces {
            let bits = piece.split(separator: ";", omittingEmptySubsequences: false)
            guard let first = bits.first else { continue }
            let name = first.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            guard !name.isEmpty else { continue }
            var q = 1.0
            for parameter in bits.dropFirst() {
                let pair = parameter.split(separator: "=", maxSplits: 1)
                guard pair.count == 2, pair[0].trimmingCharacters(in: .whitespacesAndNewlines).lowercased() == "q",
                      let value = Double(pair[1].trimmingCharacters(in: .whitespacesAndNewlines)),
                      value.isFinite, (0...1).contains(value) else { return "identity;q=0" }
                q = value
            }
            // Duplicate conflicting advertisements use the restrictive value.
            qualities[name] = min(qualities[name] ?? 1, q)
        }
        let supported = ["gzip", "x-gzip", "deflate", "identity"]
        var result: [String] = []
        for name in supported {
            if let q = qualities[name] { result.append(q == 1 ? name : name + ";q=" + String(q)) }
            else if name == "identity" {
                let q = qualities["*"] == 0 ? 0.0 : 1.0
                result.append(q == 1 ? "identity" : "identity;q=0")
            } else if let q = qualities["*"], q > 0 {
                result.append(q == 1 ? name : name + ";q=" + String(q))
            }
        }
        return result.isEmpty ? "identity;q=0" : result.joined(separator: ", ")
    }
}
