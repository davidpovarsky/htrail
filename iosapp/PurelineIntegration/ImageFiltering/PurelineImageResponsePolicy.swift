import Foundation
import HTTrailCore
import ImageFilterCore

/// Downstream image policy; HTTrail stays transparent unless this adapter opts
/// in. OFF never reserves memory or invokes the classifier. Required filtering
/// always withholds unchecked images, including stale in-memory configurations.
public enum PurelineImageResponsePolicy {
    public struct Decision {
        public let disposition: StreamingResponseDisposition
        public let reason: String?
        public let failsOpen: Bool
    }

    /// A bounded, explicit incompatibility response for advanced Capture paths.
    /// The callback is evaluated at use time so a response started while OFF
    /// cannot use that earlier state to bypass filtering after it becomes ON.
    public static func safetyFallback(configuration: PurelineFilterConfiguration, enabled: Bool,
                                      cause: StreamingResponseSafetyFailure) -> CapturedResponse? {
        guard enabled, configuration.enabled else { return nil }
        let message: String
        if cause == .advancedResponseEditing {
            message = "Pureline cannot safely filter this advanced Capture response operation. Disable its response-editing, map-local, or throttle rule, or turn filtering off before using Capture editing."
        } else {
            message = "Pureline could not complete the required response inspection. The unchecked response was withheld."
        }
        return CapturedResponse(statusCode: 409, reasonPhrase: "Conflict", httpVersion: "HTTP/1.1",
            headers: [HeaderPair(name: "Content-Type", value: "text/plain; charset=utf-8"),
                      HeaderPair(name: "Cache-Control", value: "no-store"),
                      HeaderPair(name: "X-Pureline-Response-Safety", value: cause.rawValue)],
            body: Data(message.utf8), timestamp: Date())
    }

    public static func decide(request: CapturedRequest, metadata: StreamingResponseMetadata,
                              configuration: PurelineFilterConfiguration, enabled: Bool,
                              availableMemoryBytes: UInt64,
                              admission: PurelineInspectionAdmissionController) -> Decision {
        guard enabled, configuration.enabled else {
            return Decision(disposition: .stream, reason: nil, failsOpen: false)
        }
        let documentHeaders: [HeaderPair] = isDocument(metadata) && !requestsImage(request) ? [
            HeaderPair(name: "Content-Security-Policy", value: "img-src http: https:"),
            HeaderPair(name: "Cache-Control", value: "no-store"),
            HeaderPair(name: "X-Pureline-Embedded-Images", value: "contained-local")
        ] : []
        guard request.method.uppercased() != "HEAD", metadata.statusCode != 204,
              metadata.statusCode != 304, !(100..<200).contains(metadata.statusCode) else {
            return Decision(disposition: documentHeaders.isEmpty ? .stream : .streamAppendingHeaders(documentHeaders), reason: nil, failsOpen: false)
        }
        if !isPlausibleImage(request: request, metadata: metadata) {
            let fallback = placeholder(metadata: metadata, reason: "prefix-incomplete")
            return Decision(disposition: .probeImage(failureResponse: fallback, nonImageHeaders: documentHeaders),
                            reason: nil, failsOpen: false)
        }
        if (300..<400).contains(metadata.statusCode) {
            // Browsers follow Location; the intermediate representation has
            // not been inspected and cannot be supplied as image bytes.
            let removed = ["content-length", "content-encoding", "transfer-encoding",
                           "content-md5", "content-range", "etag", "cache-control", "expires"]
            var headers = metadata.headers.filter { !removed.contains($0.name.lowercased()) }
            headers.append(HeaderPair(name: "Content-Length", value: "0"))
            headers.append(HeaderPair(name: "Cache-Control", value: "no-store"))
            let empty = CapturedResponse(statusCode: metadata.statusCode, reasonPhrase: metadata.reasonPhrase,
                httpVersion: metadata.httpVersion, headers: headers, body: Data(), timestamp: Date())
            return Decision(disposition: .respond(empty), reason: "image-redirect-body-withheld", failsOpen: false)
        }
        if metadata.statusCode >= 400 {
            return Decision(disposition: .respond(placeholder(metadata: metadata, reason: "image-origin-error")),
                            reason: "image-origin-error", failsOpen: false)
        }
        guard (200..<300).contains(metadata.statusCode) else {
            return Decision(disposition: .stream, reason: nil, failsOpen: false)
        }
        if metadata.statusCode == 206 {
            return failure(metadata: metadata, reason: "partial-image")
        }
        if let encoding = metadata.header("Content-Encoding")?.lowercased(),
           !encoding.isEmpty, encoding != "identity" {
            return Decision(disposition: .probeImage(
                failureResponse: placeholder(metadata: metadata, reason: "encoded-image-incomplete"),
                requiresImage: true), reason: nil, failsOpen: false)
        }
        let maximumBytes = configuration.pipeline.maximumImageBytes
        let length = metadata.header("Content-Length").flatMap(Int.init)
        if let length, length <= 0 || length > maximumBytes {
            return failure(metadata: metadata, reason: "image-size")
        }
        guard availableMemoryBytes >= configuration.runtime.minimumAvailableMemoryBytes else {
            return failure(metadata: metadata, reason: "memory-pressure")
        }
        // Unknown/chunked bodies reserve the complete cap before reading. Their
        // size can no longer bypass inspection or overcommit the byte budget.
        guard admission.tryReserve(id: inspectionID(request), bytes: length ?? maximumBytes) else {
            return failure(metadata: metadata, reason: "inspection-capacity")
        }
        let fallback = placeholder(metadata: metadata, reason: "inspection-incomplete")
        return Decision(disposition: .inspect(maximumBytes: maximumBytes, failureResponse: fallback), reason: nil, failsOpen: false)
    }

    public static func inspectionID(_ request: CapturedRequest) -> String {
        "\(request.timestamp.timeIntervalSince1970)-\(request.method)-\(request.url)"
    }

    public static func placeholder(metadata: StreamingResponseMetadata, reason: String) -> CapturedResponse {
        let replaced = ["content-type", "content-length", "content-encoding", "transfer-encoding",
                        "content-md5", "etag", "content-range", "accept-ranges", "cache-control", "expires",
                        "x-httrail-image-filter"]
        var headers = metadata.headers.filter { !replaced.contains($0.name.lowercased()) }
        headers.append(HeaderPair(name: "Content-Type", value: "image/svg+xml; charset=utf-8"))
        headers.append(HeaderPair(name: "Cache-Control", value: "no-store"))
        headers.append(HeaderPair(name: "X-HTTrail-Image-Filter", value: reason))
        return CapturedResponse(statusCode: 200, reasonPhrase: "OK", httpVersion: metadata.httpVersion,
                                headers: headers, body: placeholderData, timestamp: Date())
    }

    public static func placeholder(response: CapturedResponse, reason: String) -> CapturedResponse {
        placeholder(metadata: .init(statusCode: response.statusCode, reasonPhrase: response.reasonPhrase,
                                    httpVersion: response.httpVersion, headers: response.headers), reason: reason)
    }

    /// Request intent is an additional required-inspection signal. In
    /// particular, an image response labelled as text must not become a plain
    /// stream. Accept is only a fallback for clients without Fetch Metadata;
    /// ordinary navigation Accept values also list image types and must not
    /// turn HTML, stylesheets, or scripts into image inspection buffers.
    public static func requestsImage(_ request: CapturedRequest) -> Bool {
        let destinations = request.headers.filter {
            $0.name.caseInsensitiveCompare("Sec-Fetch-Dest") == .orderedSame
        }
        if !destinations.isEmpty {
            return destinations.contains {
                $0.value.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() == "image"
            }
        }
        var hasImage = false
        for header in request.headers where header.name.caseInsensitiveCompare("Accept") == .orderedSame {
            for range in header.value.split(separator: ",") {
                let parts = range.split(separator: ";", omittingEmptySubsequences: false)
                guard let first = parts.first else { continue }
                let media = first.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
                let excluded = parts.dropFirst().contains { parameter in
                    let pair = parameter.split(separator: "=", maxSplits: 1)
                    return pair.count == 2
                        && pair[0].trimmingCharacters(in: .whitespacesAndNewlines).lowercased() == "q"
                        && Double(pair[1].trimmingCharacters(in: .whitespacesAndNewlines)) == 0
                }
                if excluded || media.isEmpty { continue }
                if media.hasPrefix("image/"), media.count > "image/".count { hasImage = true }
                else if media != "*/*" { return false }
            }
        }
        return hasImage
    }

    /// A bounded signature hint, never a decoding or safety verdict. The
    /// classifier still validates the complete bytes and configured evidence.
    public static func rasterMediaType(_ body: Data) -> String? {
        let prefix = Array(body.prefix(16))
        if prefix.starts(with: [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]) { return "image/png" }
        if prefix.starts(with: [0xff, 0xd8, 0xff]) { return "image/jpeg" }
        if prefix.starts(with: Array("GIF87a".utf8)) || prefix.starts(with: Array("GIF89a".utf8)) { return "image/gif" }
        if prefix.count >= 12, prefix[0..<4].elementsEqual("RIFF".utf8),
           prefix[8..<12].elementsEqual("WEBP".utf8) { return "image/webp" }
        if prefix.starts(with: [0x42, 0x4d]) { return "image/bmp" }
        if prefix.starts(with: [0x49, 0x49, 0x2a, 0x00]) || prefix.starts(with: [0x4d, 0x4d, 0x00, 0x2a]) { return "image/tiff" }
        if prefix.starts(with: [0x00, 0x00, 0x01, 0x00]) { return "image/x-icon" }
        if prefix.count >= 12, prefix[4..<8].elementsEqual("ftyp".utf8) {
            switch String(bytes: prefix[8..<12], encoding: .ascii) {
            case "heic", "heix", "hevc", "hevx": return "image/heic"
            case "mif1", "msf1": return "image/heif"
            case "avif", "avis": return "image/avif"
            default: break // A generic ISO media container can be a video.
            }
        }
        return nil
    }

    /// Call only after an allow verdict. Correcting a proven raster's MIME
    /// preserves its body and all other headers; it never admits unchecked
    /// bytes or converts an unsupported representation into an allow verdict.
    public static func correctedAllowedRasterResponse(_ response: CapturedResponse) -> CapturedResponse? {
        guard let actual = rasterMediaType(response.body) else { return nil }
        let types = response.headers.filter { $0.name.caseInsensitiveCompare("Content-Type") == .orderedSame }
        if types.count == 1,
           types[0].value.split(separator: ";", maxSplits: 1).first?
            .trimmingCharacters(in: .whitespacesAndNewlines).lowercased() == actual { return nil }
        var result = response
        result.headers.removeAll { $0.name.caseInsensitiveCompare("Content-Type") == .orderedSame }
        result.headers.append(HeaderPair(name: "Content-Type", value: actual))
        return result
    }

    /// Only the exact inspected normalized raster/animation may replace an
    /// allowed SVG or animation. Origin encoding and representation validators
    /// cannot describe these different bytes.
    public static func normalizedAllowedImageResponse(_ response: CapturedResponse, data: Data, mimeType: String) -> CapturedResponse {
        let removed = ["content-type", "content-length", "content-encoding", "transfer-encoding",
                       "content-md5", "content-range", "accept-ranges", "etag", "cache-control", "expires",
                       "x-httrail-image-filter", "x-content-type-options"]
        var headers = response.headers.filter { !removed.contains($0.name.lowercased()) }
        headers.append(HeaderPair(name: "Content-Type", value: mimeType))
        headers.append(HeaderPair(name: "Content-Length", value: String(data.count)))
        headers.append(HeaderPair(name: "Cache-Control", value: "no-store"))
        headers.append(HeaderPair(name: "X-Content-Type-Options", value: "nosniff"))
        return CapturedResponse(statusCode: response.statusCode, reasonPhrase: response.reasonPhrase,
            httpVersion: response.httpVersion, headers: headers, body: data, timestamp: response.timestamp)
    }

    private static func failure(metadata: StreamingResponseMetadata, reason: String) -> Decision {
        Decision(disposition: .respond(placeholder(metadata: metadata, reason: reason)),
                 reason: reason, failsOpen: false)
    }

    private static func isPlausibleImage(request: CapturedRequest, metadata: StreamingResponseMetadata) -> Bool {
        if requestsImage(request) { return true }
        if let contentType = metadata.header("Content-Type")?.lowercased() {
            if contentType.hasPrefix("image/") { return true }
            if !contentType.isEmpty && !contentType.hasPrefix("application/octet-stream") { return false }
        }
        let path = request.path.lowercased().split(separator: "?", maxSplits: 1).first.map(String.init) ?? request.path
        return [".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif", ".svg", ".svgz"]
            .contains { path.hasSuffix($0) }
    }

    private static func isDocument(_ metadata: StreamingResponseMetadata) -> Bool {
        metadata.headers.contains { header in
            guard header.name.caseInsensitiveCompare("Content-Type") == .orderedSame else { return false }
            let mediaType = header.value.split(separator: ";", maxSplits: 1).first
                .map { $0.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() }
            return mediaType == "text/html" || mediaType == "application/xhtml+xml"
        }
    }

    private static let placeholderData = Data("""
    <svg xmlns="http://www.w3.org/2000/svg" width="640" height="400" viewBox="0 0 640 400">
      <rect width="640" height="400" fill="#111827"/>
      <path d="M320 105l92 34v70c0 58-38 111-92 132-54-21-92-74-92-132v-70z" fill="#374151"/>
      <path d="M286 200l25 25 48-55" fill="none" stroke="#9CA3AF" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/>
      <text x="320" y="365" text-anchor="middle" fill="#D1D5DB" font-family="-apple-system,BlinkMacSystemFont,sans-serif" font-size="24">Blocked by Image Filter</text>
    </svg>
    """.utf8)
}

