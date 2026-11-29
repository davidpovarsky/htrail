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
        guard case .streamAppendingHeaders(let additions) = decision.disposition else {
            return XCTFail("HTML must use the pre-body header-only streaming path")
        }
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
            guard case .stream = decide(metadata).disposition else { XCTFail("Non-document \(type) must be unchanged"); continue }
        }
    }

    func testRasterImageStillUsesBoundedInspectionAndSVGStillUsesSafePlaceholder() {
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
        guard case .respond(let safe) = decide(svg).disposition else { return XCTFail("External SVG policy must be retained") }
        XCTAssertEqual(safe.header("X-HTTrail-Image-Filter"), "unsupported-svg")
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

    private func request(method: String = "GET") -> CapturedRequest {
        CapturedRequest(method: method, url: "https://fixture.invalid/document", scheme: "https",
            host: "fixture.invalid", port: 443, path: "/document", httpVersion: "HTTP/1.1",
            headers: [], body: Data(), timestamp: Date())
    }
    private func decide(_ metadata: StreamingResponseMetadata, method: String = "GET",
                        config: PurelineFilterConfiguration = .builtIn, enabled: Bool = true,
                        admission: PurelineInspectionAdmissionController = PurelineInspectionAdmissionController()) -> PurelineImageResponsePolicy.Decision {
        PurelineImageResponsePolicy.decide(request: request(method: method), metadata: metadata, configuration: config,
            enabled: enabled, availableMemoryBytes: 0, admission: admission)
    }
}
