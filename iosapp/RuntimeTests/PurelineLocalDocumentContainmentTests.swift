import Foundation
import XCTest
import HTTrailCore
import ImageFilterCore

/// Policy controls only: these use no decoder, Vision request, or image model.
final class PurelineLocalDocumentContainmentTests: XCTestCase {
    func testEnabledHTMLAppendsIndependentPolicyWithoutAdmissionOrOriginMutation() {
        let admission = PurelineInspectionAdmissionController()
        let origin = [HeaderPair(name: "Content-Type", value: "text/html; charset=utf-8"),
                      HeaderPair(name: "Content-Security-Policy", value: "default-src 'self'"),
                      HeaderPair(name: "Content-Security-Policy", value: "script-src 'none'"),
                      HeaderPair(name: "Content-Security-Policy-Report-Only", value: "img-src data:"),
                      HeaderPair(name: "Content-Encoding", value: "gzip")]
        let metadata = StreamingResponseMetadata(statusCode: 200, reasonPhrase: "OK", httpVersion: "HTTP/1.1", headers: origin)
        let decision = decide(metadata, admission: admission)
        guard case .probeImage(_, let additions, let requiresImage) = decision.disposition else {
            return XCTFail("HTML must verify its bounded prefix before its header-only streaming path")
        }
        XCTAssertFalse(requiresImage)
        XCTAssertEqual(additions.map(\.name), ["Content-Security-Policy", "Cache-Control", "X-Pureline-Embedded-Images"])
        XCTAssertEqual(additions.map(\.value), ["img-src http: https:", "no-store", "contained-local"])
        XCTAssertEqual(metadata.headers.map(\.name), origin.map(\.name))
        XCTAssertEqual(metadata.headers.map(\.value), origin.map(\.value))
        XCTAssertEqual(admission.snapshot().inFlightBytes, 0)
        XCTAssertEqual(admission.snapshot().active, 0)
        XCTAssertNil(decision.reason); XCTAssertFalse(decision.failsOpen)
    }

    func testXHTMLCaseWhitespaceParametersAndNonSuccessDocumentsAreContained() {
        for type in [" Application/XHTML+XML ; charset=utf-8", "TEXT/HTML", "text/html; charset=iso-8859-1"] {
            for status in [200, 304, 404, 500] {
                let metadata = StreamingResponseMetadata(statusCode: status, reasonPhrase: "fixture", httpVersion: "HTTP/1.1",
                    headers: [HeaderPair(name: "cOnTeNt-TyPe", value: type), HeaderPair(name: "Content-Length", value: "0")])
                guard case .streamAppendingHeaders = decide(metadata, method: "HEAD").disposition else {
                    XCTFail("Declared documents must retain header containment, including bodyless metadata")
                    continue
                }
            }
        }
    }

    func testBothFilterFlagsMustBeEnabled() {
        let metadata = StreamingResponseMetadata(statusCode: 200, reasonPhrase: "OK", httpVersion: "HTTP/1.1",
            headers: [HeaderPair(name: "Content-Type", value: "text/html")])
        for flags in [(false, true), (true, false), (false, false)] {
            var config = PurelineFilterConfiguration.builtIn; config.enabled = flags.1
            let admission = PurelineInspectionAdmissionController()
            guard case .stream = decide(metadata, config: config, enabled: flags.0, admission: admission).disposition else {
                XCTFail("Disabled Capture must be transparent"); continue
            }
            XCTAssertEqual(admission.snapshot().inFlightBytes, 0)
            for cause in [StreamingResponseSafetyFailure.advancedResponseEditing, .inspectionUnavailable, .inspectionIncomplete, .inspectionFailed] {
                XCTAssertNil(PurelineImageResponsePolicy.safetyFallback(configuration: config, enabled: flags.0, cause: cause))
            }
        }
    }

    func testCSSJavaScriptJSONAndUndeclaredDocumentsAreUnchanged() {
        for type in ["text/css", "application/javascript", "text/javascript", "application/json", "text/plain", "text/html-other", ""] {
            let metadata = StreamingResponseMetadata(statusCode: 200, reasonPhrase: "OK", httpVersion: "HTTP/1.1",
                headers: type.isEmpty ? [] : [HeaderPair(name: "Content-Type", value: type)])
            guard case .probeImage(_, let additions, let requiresImage) = decide(metadata).disposition else { XCTFail("Non-document \(type) needs bounded prefix verification"); continue }
            XCTAssertTrue(additions.isEmpty); XCTAssertFalse(requiresImage)
        }
    }

    func testRasterAndSVGBothRequireBoundedInspectionBeforeDelivery() {
        let admission = PurelineInspectionAdmissionController(), config = PurelineFilterConfiguration.builtIn
        let metadata = StreamingResponseMetadata(statusCode: 200, reasonPhrase: "OK", httpVersion: "HTTP/1.1",
            headers: [HeaderPair(name: "Content-Type", value: "image/png"), HeaderPair(name: "Content-Length", value: "123")])
        let request = self.request()
        let result = PurelineImageResponsePolicy.decide(request: request, metadata: metadata, configuration: config,
            enabled: true, availableMemoryBytes: .max, admission: admission)
        guard case .inspect(let maximum, let fallback) = result.disposition else { return XCTFail("Raster path must retain inspection") }
        XCTAssertEqual(maximum, config.pipeline.maximumImageBytes); XCTAssertNotNil(fallback)
        XCTAssertEqual(admission.snapshot().inFlightBytes, 123)
        admission.release(id: PurelineImageResponsePolicy.inspectionID(request))
        let svg = StreamingResponseMetadata(statusCode: 200, reasonPhrase: "OK", httpVersion: "HTTP/1.1",
            headers: [HeaderPair(name: "Content-Type", value: "image/svg+xml")])
        let svgResult = PurelineImageResponsePolicy.decide(request: request, metadata: svg, configuration: config,
            enabled: true, availableMemoryBytes: .max, admission: admission)
        guard case .inspect(let svgMaximum, let svgFallback) = svgResult.disposition else { return XCTFail("SVG must be inspected before its normalized PNG can be delivered") }
        XCTAssertEqual(svgMaximum, config.pipeline.maximumImageBytes)
        XCTAssertNotNil(svgFallback)
        admission.release(id: PurelineImageResponsePolicy.inspectionID(request))
    }

    func testSafetyFallbackIsBoundedExplicitNoStoreAndUsesOnlyFixedCause() {
        for cause in [StreamingResponseSafetyFailure.advancedResponseEditing, .inspectionUnavailable, .inspectionIncomplete, .inspectionFailed] {
            let response = PurelineImageResponsePolicy.safetyFallback(configuration: .builtIn, enabled: true, cause: cause)
            XCTAssertEqual(response?.statusCode, 409)
            XCTAssertEqual(response?.header("Cache-Control"), "no-store")
            XCTAssertEqual(response?.header("X-Pureline-Response-Safety"), cause.rawValue)
            XCTAssertLessThan(response?.body.count ?? .max, 512)
            XCTAssertEqual(response?.contentType, "text/plain; charset=utf-8")
        }
    }

    func testImageDestinationOverridesMisdeclaredTextAndDocumentTypes() {
        for type in ["text/plain", "text/html", "application/xhtml+xml", "application/javascript", "text/css", "application/octet-stream", ""] {
            let admission = PurelineInspectionAdmissionController()
            let request = request(headers: [HeaderPair(name: "sEc-FeTcH-DeSt", value: " Image ")])
            let metadata = StreamingResponseMetadata(statusCode: 200, reasonPhrase: "OK", httpVersion: "HTTP/1.1",
                headers: [HeaderPair(name: "Content-Type", value: type), HeaderPair(name: "Content-Length", value: "23")])
            let result = PurelineImageResponsePolicy.decide(request: request, metadata: metadata, configuration: .builtIn,
                enabled: true, availableMemoryBytes: .max, admission: admission)
            guard case .inspect(let maximum, let fallback) = result.disposition else {
                XCTFail("Image destination must inspect even when declared \(type)"); continue
            }
            XCTAssertEqual(maximum, PurelineFilterConfiguration.builtIn.pipeline.maximumImageBytes)
            XCTAssertNotNil(fallback); XCTAssertEqual(admission.snapshot().inFlightBytes, 23)
            admission.release(id: PurelineImageResponsePolicy.inspectionID(request))
            XCTAssertEqual(admission.snapshot().inFlightBytes, 0)
        }
    }

    func testAcceptFallbackRequiresImageSpecificRangesAndAbsentDestination() {
        for accept in ["image/avif,image/webp,image/*,*/*;q=0.8", "IMAGE/PNG", "image/jpeg; q=1, text/html;q=0"] {
            XCTAssertTrue(PurelineImageResponsePolicy.requestsImage(request(headers: [HeaderPair(name: "Accept", value: accept)])))
        }
        for accept in ["*/*", "image/png;q=0", "text/html,application/xhtml+xml,image/avif,image/webp,*/*;q=.8", "image/png,text/css", "image/jpeg,application/json", "image/", ""] {
            XCTAssertFalse(PurelineImageResponsePolicy.requestsImage(request(headers: [HeaderPair(name: "Accept", value: accept)])))
        }
        for destination in ["document", "style", "script", "empty", ""] {
            XCTAssertFalse(PurelineImageResponsePolicy.requestsImage(request(headers: [
                HeaderPair(name: "Sec-Fetch-Dest", value: destination),
                HeaderPair(name: "Accept", value: "image/png,image/*,*/*")
            ])), "A present destination must not be replaced by Accept")
        }
        XCTAssertFalse(PurelineImageResponsePolicy.requestsImage(request(headers: [
            HeaderPair(name: "Accept", value: "image/png"), HeaderPair(name: "Accept", value: "text/html")
        ])), "Every Accept field participates")
    }

    func testImageIntentKeepsDisabledCaptureTransparentAndSafetyLimitsBounded() {
        let request = request(headers: [HeaderPair(name: "Sec-Fetch-Dest", value: "image")])
        let metadata = StreamingResponseMetadata(statusCode: 200, reasonPhrase: "OK", httpVersion: "HTTP/1.1",
            headers: [HeaderPair(name: "Content-Type", value: "text/html"), HeaderPair(name: "Content-Length", value: "23")])
        for flags in [(false, true), (true, false)] {
            var config = PurelineFilterConfiguration.builtIn; config.enabled = flags.1
            let admission = PurelineInspectionAdmissionController()
            let result = PurelineImageResponsePolicy.decide(request: request, metadata: metadata, configuration: config,
                enabled: flags.0, availableMemoryBytes: .max, admission: admission)
            guard case .stream = result.disposition else { XCTFail("OFF must remain transparent"); continue }
            XCTAssertEqual(admission.snapshot().inFlightBytes, 0)
        }
        let admission = PurelineInspectionAdmissionController()
        let result = PurelineImageResponsePolicy.decide(request: request, metadata: metadata, configuration: .builtIn,
            enabled: true, availableMemoryBytes: 0, admission: admission)
        guard case .respond(let safe) = result.disposition else { return XCTFail("Image intent cannot bypass memory protection") }
        XCTAssertEqual(safe.header("X-HTTrail-Image-Filter"), "memory-pressure")
        XCTAssertEqual(admission.snapshot().inFlightBytes, 0)
    }

    func testRasterSignatureHintsAreBoundedAndDoNotTreatGenericVideoAsImage() {
        let samples: [(Data, String)] = [
            (Data([0xff, 0xd8, 0xff, 0xe0]), "image/jpeg"),
            (Data([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), "image/png"),
            (Data("GIF89a".utf8), "image/gif"),
            (Data("RIFF0000WEBP".utf8), "image/webp"),
            (Data([0x49, 0x49, 0x2a, 0x00]), "image/tiff"),
            (Data([0, 0, 0, 16]) + Data("ftypheic".utf8), "image/heic"),
            (Data([0, 0, 0, 16]) + Data("ftypavif".utf8), "image/avif")
        ]
        for (bytes, expected) in samples {
            XCTAssertEqual(PurelineImageResponsePolicy.rasterMediaType(bytes), expected)
            XCTAssertEqual(PurelineImageResponsePolicy.rasterMediaType(bytes + Data(repeating: 1, count: 1024)), expected)
        }
        for bytes in [Data(), Data([0xff, 0xd8]), Data("<svg></svg>".utf8), Data("0000ftypisom".utf8), Data("unknown".utf8)] {
            XCTAssertNil(PurelineImageResponsePolicy.rasterMediaType(bytes))
        }
    }

    func testAllowedRasterCorrectionPreservesBytesAndAllOtherHeaders() {
        let bytes = Data([0xff, 0xd8, 0xff]) + Data("FAKE-FIXTURE-NOT-A-DECODER-TEST".utf8)
        let original = CapturedResponse(statusCode: 200, reasonPhrase: "OK", httpVersion: "HTTP/1.1",
            headers: [HeaderPair(name: "Content-Type", value: "text/plain"),
                      HeaderPair(name: "content-type", value: "application/octet-stream"),
                      HeaderPair(name: "Content-Length", value: String(bytes.count)),
                      HeaderPair(name: "Content-Security-Policy", value: "default-src 'none'"),
                      HeaderPair(name: "ETag", value: "fixture")], body: bytes, timestamp: Date())
        let corrected = PurelineImageResponsePolicy.correctedAllowedRasterResponse(original)
        XCTAssertEqual(corrected?.body, original.body)
        XCTAssertEqual(corrected?.headers.filter { $0.name.caseInsensitiveCompare("Content-Type") == .orderedSame }.map(\.value), ["image/jpeg"])
        XCTAssertEqual(corrected?.header("Content-Length"), String(bytes.count))
        XCTAssertEqual(corrected?.header("Content-Security-Policy"), "default-src 'none'")
        XCTAssertEqual(corrected?.header("ETag"), "fixture")
        XCTAssertEqual(original.contentType, "text/plain")
        XCTAssertNil(corrected.flatMap(PurelineImageResponsePolicy.correctedAllowedRasterResponse))
    }

    func testImageRedirectAndErrorBodiesCannotUseNonSuccessBypass() {
        let request = request(headers: [HeaderPair(name: "Sec-Fetch-Dest", value: "image")])
        for status in [301, 302, 303, 307, 308, 400, 401, 404, 500, 503] {
            let admission = PurelineInspectionAdmissionController()
            let metadata = StreamingResponseMetadata(statusCode: status, reasonPhrase: "fixture", httpVersion: "HTTP/1.1",
                headers: [HeaderPair(name: "Content-Type", value: "text/plain"), HeaderPair(name: "Content-Length", value: "99"),
                          HeaderPair(name: "Location", value: "/next-image"), HeaderPair(name: "Content-Encoding", value: "gzip"),
                          HeaderPair(name: "X-HTTrail-Image-Filter", value: "untrusted-origin-label")])
            let result = PurelineImageResponsePolicy.decide(request: request, metadata: metadata, configuration: .builtIn,
                enabled: true, availableMemoryBytes: .max, admission: admission)
            guard case .respond(let safe) = result.disposition else { XCTFail("Image status \(status) cannot stream unchecked bytes"); continue }
            XCTAssertEqual(admission.snapshot().inFlightBytes, 0)
            XCTAssertEqual(safe.header("Cache-Control"), "no-store")
            XCTAssertNil(safe.header("Content-Encoding"))
            if status < 400 {
                XCTAssertEqual(safe.statusCode, status); XCTAssertTrue(safe.body.isEmpty)
                XCTAssertEqual(safe.header("Location"), "/next-image")
                XCTAssertEqual(safe.header("Content-Length"), "0")
            } else {
                XCTAssertEqual(safe.statusCode, 200)
                XCTAssertEqual(safe.headers.filter { $0.name.caseInsensitiveCompare("X-HTTrail-Image-Filter") == .orderedSame }.map(\.value), ["image-origin-error"])
            }
        }
        let apiError = StreamingResponseMetadata(statusCode: 404, reasonPhrase: "Not Found", httpVersion: "HTTP/1.1",
            headers: [HeaderPair(name: "Content-Type", value: "application/json")])
        guard case .probeImage = decide(apiError).disposition else { return XCTFail("Ordinary API errors need prefix verification before unchanged streaming") }
    }

    func testEnabledConfigurationRejectsEveryFailOpenActionWithoutChangingEncodedDefaults() throws {
        let original = try PurelineFilterConfiguration.builtIn.normalizedData()
        let actions: [(String, WritableKeyPath<PurelineFilterConfiguration.FailurePolicy, PurelineFilterConfiguration.FailureAction>)] = [
            ("classifierError", \.classifierError), ("modelUnavailable", \.modelUnavailable),
            ("imageTooLarge", \.imageTooLarge), ("memoryPressure", \.memoryPressure),
            ("unsupportedEncoding", \.unsupportedEncoding)
        ]
        for (name, keyPath) in actions {
            var invalid = PurelineFilterConfiguration.builtIn
            invalid.failurePolicy[keyPath: keyPath] = .failOpen
            let errors = PurelineFilterConfigurationValidator.validate(invalid)
            XCTAssertEqual(errors.map(\.path), ["failurePolicy.\(name)"])
            XCTAssertThrowsError(try PurelineFilterConfigurationValidator.decodeAndValidate(invalid.normalizedData()))
            invalid.enabled = false
            XCTAssertTrue(PurelineFilterConfigurationValidator.validate(invalid).isEmpty)
            XCTAssertEqual(try PurelineFilterConfigurationValidator.decodeAndValidate(invalid.normalizedData()), invalid)
        }
        var invalid = PurelineFilterConfiguration.builtIn
        invalid.runtime.inspectionQueueOverflowAction = .failOpen
        XCTAssertEqual(PurelineFilterConfigurationValidator.validate(invalid).map(\.path), ["runtime.inspectionQueueOverflowAction"])
        invalid.enabled = false
        XCTAssertTrue(PurelineFilterConfigurationValidator.validate(invalid).isEmpty)
        XCTAssertEqual(try PurelineFilterConfiguration.builtIn.normalizedData(), original)
        XCTAssertEqual(try PurelineFilterConfigurationValidator.decodeAndValidate(original), .builtIn)
    }

    func testRequiredPolicyDefendsAgainstUnvalidatedFailOpenConfiguration() {
        var config = PurelineFilterConfiguration.builtIn
        config.failurePolicy.classifierError = .failOpen
        config.failurePolicy.modelUnavailable = .failOpen
        config.failurePolicy.imageTooLarge = .failOpen
        config.failurePolicy.memoryPressure = .failOpen
        config.failurePolicy.unsupportedEncoding = .failOpen
        config.runtime.inspectionQueueOverflowAction = .failOpen
        let request = request(headers: [HeaderPair(name: "Sec-Fetch-Dest", value: "image")])
        let fixtures: [(Int, [HeaderPair], UInt64)] = [
            (206, [HeaderPair(name: "Content-Type", value: "image/png")], .max),
            (200, [HeaderPair(name: "Content-Type", value: "image/png"), HeaderPair(name: "Content-Encoding", value: "identity"), HeaderPair(name: "Content-Length", value: "-1")], .max),
            (200, [HeaderPair(name: "Content-Type", value: "image/png"), HeaderPair(name: "Content-Length", value: String(config.pipeline.maximumImageBytes + 1))], .max),
            (200, [HeaderPair(name: "Content-Type", value: "image/png")], 0)
        ]
        for (status, headers, memory) in fixtures {
            let admission = PurelineInspectionAdmissionController()
            let metadata = StreamingResponseMetadata(statusCode: status, reasonPhrase: "fixture", httpVersion: "HTTP/1.1", headers: headers)
            let result = PurelineImageResponsePolicy.decide(request: request, metadata: metadata, configuration: config,
                enabled: true, availableMemoryBytes: memory, admission: admission)
            guard case .respond(let safe) = result.disposition else { XCTFail("Required inspection must not fail open"); continue }
            XCTAssertFalse(result.failsOpen)
            XCTAssertFalse(safe.body.isEmpty)
            XCTAssertEqual(safe.header("Cache-Control"), "no-store")
            XCTAssertEqual(admission.snapshot().inFlightBytes, 0)
            let off = PurelineImageResponsePolicy.decide(request: request, metadata: metadata, configuration: config,
                enabled: false, availableMemoryBytes: memory, admission: admission)
            guard case .stream = off.disposition else { XCTFail("Capture OFF must remain transparent"); continue }
        }
        let admission = PurelineInspectionAdmissionController()
        admission.apply(config.runtime, maximumImageBytes: config.pipeline.maximumImageBytes)
        let metadata = StreamingResponseMetadata(statusCode: 200, reasonPhrase: "OK", httpVersion: "HTTP/1.1",
            headers: [HeaderPair(name: "Content-Type", value: "image/png")])
        let accepted = PurelineImageResponsePolicy.decide(request: request, metadata: metadata, configuration: config,
            enabled: true, availableMemoryBytes: .max, admission: admission)
        guard case .inspect(_, let fallback) = accepted.disposition else { return XCTFail("Image must be inspected") }
        XCTAssertNotNil(fallback, "Required body collection cannot forward original bytes on overflow")
        admission.release(id: PurelineImageResponsePolicy.inspectionID(request))
        var held: [String] = []
        for index in 0..<3 {
            let id = "held-\(index)"
            XCTAssertTrue(admission.tryReserve(id: id, bytes: config.pipeline.maximumImageBytes))
            held.append(id)
        }
        defer { held.forEach { admission.release(id: $0) } }
        let overflow = PurelineImageResponsePolicy.decide(request: request, metadata: metadata, configuration: config,
            enabled: true, availableMemoryBytes: .max, admission: admission)
        guard case .respond = overflow.disposition else { return XCTFail("Capacity exhaustion cannot fail open") }
        XCTAssertEqual(overflow.reason, "inspection-capacity")
        XCTAssertFalse(overflow.failsOpen)
    }

    private func request(method: String = "GET", headers: [HeaderPair] = []) -> CapturedRequest {
        CapturedRequest(method: method, url: "https://fixture.invalid/document", scheme: "https",
            host: "fixture.invalid", port: 443, path: "/document", httpVersion: "HTTP/1.1",
            headers: headers, body: Data(), timestamp: Date())
    }
    private func decide(_ metadata: StreamingResponseMetadata, method: String = "GET",
                        config: PurelineFilterConfiguration = .builtIn, enabled: Bool = true,
                        admission: PurelineInspectionAdmissionController = PurelineInspectionAdmissionController()) -> PurelineImageResponsePolicy.Decision {
        PurelineImageResponsePolicy.decide(request: request(method: method), metadata: metadata, configuration: config,
            enabled: enabled, availableMemoryBytes: 0, admission: admission)
    }
}

