import Foundation
import XCTest
import NIOCore
import NIOPosix
import NIOHTTP1
@testable import HTTrailCore
#if PURELINE_IMAGE_POLICY_TESTS
import ImageFilterCore
#endif

/// Real loopback HTTP, fake inspection only. A gated origin proves that the
/// response head and first body chunk are delivered before the remaining body
/// exists; these controls never fetch a public page or load an image model.
final class ResponseSafetyTests: XCTestCase, @unchecked Sendable {
    private let originHeaders = [
        HeaderPair(name: "Content-Type", value: "text/html; charset=utf-8"),
        HeaderPair(name: "Content-Security-Policy", value: "default-src 'self'"),
        HeaderPair(name: "Content-Security-Policy", value: "script-src 'none'"),
        HeaderPair(name: "Content-Security-Policy-Report-Only", value: "img-src 'none'"),
        HeaderPair(name: "Cache-Control", value: "private, max-age=60"),
        HeaderPair(name: "X-Origin-Preserved", value: "exact")
    ]
    private static let additions = [
        HeaderPair(name: "Content-Security-Policy", value: "img-src http: https:"),
        HeaderPair(name: "Cache-Control", value: "no-store"),
        HeaderPair(name: "X-Pureline-Embedded-Images", value: "contained-local")
    ]

    func testHeaderAdditionStreamsBeforeOriginCompletionAndPreservesDuplicatePolicies() async throws {
        for chunked in [false, true] {
            let calls = SafetyCount()
            try await withLab(headers: originHeaders, prefix: Data("<html>FIRST".utf8),
                              suffix: Data(repeating: 0x78, count: 256 * 1024), chunked: chunked,
                              configure: { server, _ in
                server.captureBodyCap = 4
                server.streamingResponseDispositionPolicy = { _, _ in .streamAppendingHeaders(Self.additions) }
                server.streamingResponseInspector = { _, response in calls.increment(); return response }
            }) { lab in
                try await lab.request()
                await self.fulfillment(of: [lab.client.headArrived, lab.client.firstBodyArrived], timeout: 5)
                XCTAssertFalse(lab.gate.released)
                XCTAssertEqual(lab.client.bytes, Data("<html>FIRST".utf8))
                XCTAssertEqual(lab.client.values("Content-Security-Policy"),
                    ["default-src 'self'", "script-src 'none'", "img-src http: https:"])
                XCTAssertEqual(lab.client.values("Content-Security-Policy-Report-Only"), ["img-src 'none'"])
                XCTAssertEqual(lab.client.values("Cache-Control"), ["private, max-age=60", "no-store"])
                XCTAssertEqual(lab.client.values("X-Origin-Preserved"), ["exact"])
                XCTAssertEqual(lab.client.events.first, "head")
                try await lab.gate.release()
                await self.fulfillment(of: [lab.client.completed], timeout: 5)
                XCTAssertEqual(lab.client.bytes, lab.gate.allBytes)
                XCTAssertEqual(calls.value, 0)
                XCTAssertNil(lab.client.failure)
                XCTAssertEqual(lab.sink.flows.first?.response?.body.count, 4)
                XCTAssertEqual(lab.sink.flows.first?.response?.bodyTruncated, true)
                XCTAssertEqual(lab.sink.flows.first?.response?.headers.filter {
                    $0.name.caseInsensitiveCompare("Content-Security-Policy") == .orderedSame
                }.map(\.value), ["default-src 'self'", "script-src 'none'", "img-src http: https:"])
            }
        }
    }

    func testDefaultCaptureStreamsUnchangedWithoutHeaderAdditions() async throws {
        try await withLab(headers: originHeaders) { lab in
            try await lab.request()
            await self.fulfillment(of: [lab.client.firstBodyArrived], timeout: 5)
            XCTAssertEqual(lab.client.values("Content-Security-Policy"), ["default-src 'self'", "script-src 'none'"])
            XCTAssertEqual(lab.client.values("Cache-Control"), ["private, max-age=60"])
            XCTAssertTrue(lab.client.values("X-Pureline-Embedded-Images").isEmpty)
            try await lab.gate.release()
            await self.fulfillment(of: [lab.client.completed], timeout: 5)
            XCTAssertEqual(lab.client.bytes, lab.gate.allBytes)
        }
    }

    func testRequiredFilteringRejectsLegacyResponseRuleBeforeOriginRead() async throws {
        for kind in [RuleKind.rewriteResponse, .breakpoint, .throttle] {
            try await withLab(configure: { server, engine in
                var rule = InterceptRule(); rule.kind = kind; rule.urlPattern = "*"
                rule.breakResponse = true; rule.throttleMS = 30_000; rule.findText = "ORIGINAL"; rule.replaceText = "EDITED"
                engine.setRules([rule])
                server.streamingResponseFallbackPolicy = { _, cause in Self.fallback(cause) }
            }) { lab in
                try await lab.request()
                await self.fulfillment(of: [lab.client.completed], timeout: 5)
                XCTAssertEqual(lab.client.status, 409)
                XCTAssertEqual(lab.client.bytes, Data("WITHHELD".utf8))
                XCTAssertEqual(lab.gate.requests.value, 0, "legacy buffering must be rejected before origin I/O")
                XCTAssertEqual(lab.client.values("X-Safety-Cause"), ["advanced-response-editing"])
                XCTAssertNil(lab.client.failure)
            }
        }
    }

    func testMapLocalRejectionPrecedesReadAndSavedRuleStillWorksWhenOff() async throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("pureline-safety-\(UUID().uuidString)")
        try Data("LOCAL-ORIGINAL".utf8).write(to: file)
        defer { try? FileManager.default.removeItem(at: file) }
        let enabled = SafetyFlag(true)
        try await withLab(configure: { server, engine in
            var rule = InterceptRule(); rule.kind = .mapLocal; rule.urlPattern = "*"
            rule.localFilePath = file.path; rule.localContentType = "image/png"
            engine.setRules([rule])
            server.streamingResponseFallbackPolicy = { _, cause in enabled.value ? Self.fallback(cause) : nil }
        }) { lab in
            try await lab.request()
            await self.fulfillment(of: [lab.client.completed], timeout: 5)
            XCTAssertEqual(lab.client.bytes, Data("WITHHELD".utf8))
            XCTAssertEqual(lab.gate.requests.value, 0)
            enabled.set(false)
            let next = try await lab.newClient()
            try await lab.request(using: next)
            await self.fulfillment(of: [next.collector.completed], timeout: 5)
            XCTAssertEqual(next.collector.bytes, Data("LOCAL-ORIGINAL".utf8))
            XCTAssertEqual(next.collector.status, 200)
        }
    }

    func testSyntheticImageUsesFinalInspectorForGETAndStreamingPOST() async throws {
        for method in [HTTPMethod.GET, .POST] {
            let file = FileManager.default.temporaryDirectory.appendingPathComponent("pureline-synthetic-\(UUID().uuidString)")
            try Data("UNCHECKED".utf8).write(to: file)
            defer { try? FileManager.default.removeItem(at: file) }
            let calls = SafetyCount()
            try await withLab(configure: { server, engine in
                var rule = InterceptRule(); rule.kind = .mapLocal; rule.urlPattern = "*"; rule.localFilePath = file.path
                rule.localContentType = "image/png"; engine.setRules([rule])
                server.streamRequestBodies = true
                server.streamingResponseDispositionPolicy = { _, _ in .inspect(maximumBytes: 100) }
                server.streamingResponseInspector = { _, response in
                    calls.increment(); XCTAssertEqual(response.body, Data("UNCHECKED".utf8))
                    var output = response; output.body = Data("CHECKED".utf8); return output
                }
            }) { lab in
                try await lab.request(method: method)
                await self.fulfillment(of: [lab.client.completed], timeout: 5)
                XCTAssertEqual(lab.client.bytes, Data("CHECKED".utf8))
                XCTAssertEqual(calls.value, 1)
                XCTAssertEqual(lab.gate.requests.value, 0)
            }
        }
    }

    func testBufferedRuleOutputIsInspectedAfterEditing() async throws {
        let calls = SafetyCount()
        try await withLab(headers: [HeaderPair(name: "Content-Type", value: "image/png")],
                          prefix: Data("ORIGINAL".utf8), suffix: Data(), configure: { server, engine in
            var rule = InterceptRule(); rule.kind = .rewriteResponse; rule.urlPattern = "*"
            rule.findText = "ORIGINAL"; rule.replaceText = "RULE-EDITED"; engine.setRules([rule])
            server.streamingResponseDispositionPolicy = { _, _ in .inspect(maximumBytes: 100) }
            server.streamingResponseInspector = { _, response in
                calls.increment(); XCTAssertEqual(response.body, Data("RULE-EDITED".utf8))
                var output = response; output.body = Data("INSPECTED".utf8); return output
            }
        }) { lab in
            try await lab.request(); await self.fulfillment(of: [lab.gate.prefixSent], timeout: 5)
            try await lab.gate.release(); await self.fulfillment(of: [lab.client.completed], timeout: 5)
            XCTAssertEqual(lab.client.bytes, Data("INSPECTED".utf8)); XCTAssertEqual(calls.value, 1)
        }
    }

    func testOFFToONDuringBufferedBodyRejectsWithoutReleasingPrefix() async throws {
        let enabled = SafetyFlag(false)
        try await withLab(configure: { server, engine in
            var rule = InterceptRule(); rule.kind = .rewriteResponse; rule.urlPattern = "*"
            rule.findText = "ORIGINAL"; rule.replaceText = "EDITED"; engine.setRules([rule])
            server.streamingResponseFallbackPolicy = { _, cause in enabled.value ? Self.fallback(cause) : nil }
        }) { lab in
            try await lab.request(); await self.fulfillment(of: [lab.gate.prefixSent], timeout: 5)
            XCTAssertTrue(lab.client.bytes.isEmpty)
            enabled.set(true)
            try await lab.gate.release(); await self.fulfillment(of: [lab.client.completed], timeout: 5)
            XCTAssertEqual(lab.client.status, 409)
            XCTAssertEqual(lab.client.bytes, Data("WITHHELD".utf8))
            XCTAssertNil(lab.client.bytes.range(of: Data("ORIGINAL".utf8)))
        }
    }

    func testOFFToONDuringResponseEditorRejectsEditedOutput() async throws {
        let enabled = SafetyFlag(false), edits = SafetyCount()
        try await withLab(configure: { server, engine in
            var rule = InterceptRule(); rule.kind = .breakpoint; rule.urlPattern = "*"
            rule.breakRequest = false; rule.breakResponse = true; engine.setRules([rule])
            engine.breakpointHandler = { event in
                edits.increment(); enabled.set(true)
                var response = event.response!; response.body = Data("EDITOR-UNCHECKED".utf8)
                return BreakpointEdit(response: response)
            }
            server.streamingResponseFallbackPolicy = { _, cause in enabled.value ? Self.fallback(cause) : nil }
        }) { lab in
            try await lab.request(); await self.fulfillment(of: [lab.gate.prefixSent], timeout: 5)
            try await lab.gate.release(); await self.fulfillment(of: [lab.client.completed], timeout: 5)
            XCTAssertEqual(edits.value, 1); XCTAssertEqual(lab.client.bytes, Data("WITHHELD".utf8))
        }
    }

    func testRequiredMissingInspectorNeverReleasesStreamingOrSyntheticOriginal() async throws {
        for synthetic in [false, true] {
            let file = FileManager.default.temporaryDirectory.appendingPathComponent("pureline-no-inspector-\(UUID().uuidString)")
            try Data("UNCHECKED".utf8).write(to: file)
            defer { try? FileManager.default.removeItem(at: file) }
            try await withLab(configure: { server, engine in
                if synthetic {
                    var rule = InterceptRule(); rule.kind = .mapLocal; rule.urlPattern = "*"
                    rule.localFilePath = file.path; rule.localContentType = "image/png"; engine.setRules([rule])
                }
                server.streamingResponseDispositionPolicy = { _, _ in .inspect(maximumBytes: 100) }
                server.streamingResponseFallbackPolicy = { _, cause in
                    cause == .advancedResponseEditing ? nil : Self.fallback(cause)
                }
            }) { lab in
                try await lab.request(); await self.fulfillment(of: [lab.client.completed], timeout: 5)
                XCTAssertEqual(lab.client.bytes, Data("WITHHELD".utf8))
                XCTAssertEqual(lab.client.values("X-Safety-Cause"), ["inspection-unavailable"])
            }
        }
    }

    func testSyntheticInspectionSizeAndThrowFailuresRemainSafe() async throws {
        for maximum in [4, 100] {
            let file = FileManager.default.temporaryDirectory.appendingPathComponent("pureline-inspector-error-\(UUID().uuidString)")
            try Data("UNCHECKED".utf8).write(to: file)
            defer { try? FileManager.default.removeItem(at: file) }
            let calls = SafetyCount()
            try await withLab(configure: { server, engine in
                var rule = InterceptRule(); rule.kind = .mapLocal; rule.urlPattern = "*"
                rule.localFilePath = file.path; engine.setRules([rule])
                server.streamingResponseDispositionPolicy = { _, _ in .inspect(maximumBytes: maximum) }
                server.streamingResponseFallbackPolicy = { _, cause in
                    cause == .advancedResponseEditing ? nil : Self.fallback(cause)
                }
                server.streamingResponseInspector = { _, _ in calls.increment(); throw CocoaError(.fileReadCorruptFile) }
            }) { lab in
                try await lab.request(); await self.fulfillment(of: [lab.client.completed], timeout: 5)
                XCTAssertEqual(lab.client.bytes, Data("WITHHELD".utf8))
                XCTAssertEqual(calls.value, maximum == 4 ? 0 : 1)
                XCTAssertEqual(lab.client.values("X-Safety-Cause"),
                    [maximum == 4 ? "inspection-incomplete" : "inspection-failed"])
            }
        }
    }

    func testSyntheticHEADDoesNotTransmitUninspectedBody() async throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("pureline-head-\(UUID().uuidString)")
        try Data("UNCHECKED".utf8).write(to: file)
        defer { try? FileManager.default.removeItem(at: file) }
        let calls = SafetyCount()
        try await withLab(configure: { server, engine in
            var rule = InterceptRule(); rule.kind = .mapLocal; rule.urlPattern = "*"
            rule.localFilePath = file.path; rule.localContentType = "image/png"; engine.setRules([rule])
            server.streamingResponseDispositionPolicy = { _, _ in .inspect(maximumBytes: 100) }
            server.streamingResponseInspector = { _, response in calls.increment(); return response }
        }) { lab in
            try await lab.request(method: .HEAD)
            await self.fulfillment(of: [lab.client.completed], timeout: 5)
            XCTAssertTrue(lab.client.bytes.isEmpty); XCTAssertEqual(calls.value, 0)
            XCTAssertEqual(lab.client.values("Content-Length"), [String(Data("UNCHECKED".utf8).count)])
            XCTAssertNil(lab.client.failure)
        }
    }

    func testMaterializedDocumentsReceiveTheSameHeaderOnlyPolicy() async throws {
        for synthetic in [false, true] {
            let file = FileManager.default.temporaryDirectory.appendingPathComponent("pureline-document-\(UUID().uuidString)")
            try Data("<html>SYNTHETIC</html>".utf8).write(to: file)
            defer { try? FileManager.default.removeItem(at: file) }
            try await withLab(headers: originHeaders, configure: { server, engine in
                var rule = InterceptRule(); rule.kind = synthetic ? .mapLocal : .rewriteResponse
                rule.urlPattern = "*"; rule.localFilePath = file.path; rule.localContentType = "text/html"
                rule.findText = "ORIGINAL"; rule.replaceText = "EDITED"; engine.setRules([rule])
                server.streamingResponseDispositionPolicy = { _, _ in .streamAppendingHeaders(Self.additions) }
            }) { lab in
                try await lab.request()
                if !synthetic {
                    await self.fulfillment(of: [lab.gate.prefixSent], timeout: 5)
                    try await lab.gate.release()
                }
                await self.fulfillment(of: [lab.client.completed], timeout: 5)
                XCTAssertEqual(lab.client.values("Content-Security-Policy"),
                    synthetic ? ["img-src http: https:"] : ["default-src 'self'", "script-src 'none'", "img-src http: https:"])
                XCTAssertEqual(lab.client.values("X-Pureline-Embedded-Images"), ["contained-local"])
                XCTAssertEqual(lab.client.bytes, Data((synthetic ? "<html>SYNTHETIC</html>" : "EDITED-PREFIX-SUFFIX").utf8))
                XCTAssertNil(lab.client.failure)
            }
        }
    }

    #if PURELINE_IMAGE_POLICY_TESTS
    func testProductPolicyWithholdsMisdeclaredImageUntilFakeInspectorCompletes() async throws {
        let intentCases: [(String, [HeaderPair])] = [
            ("text/plain", [HeaderPair(name: "Sec-Fetch-Dest", value: "image")]),
            ("text/html", [HeaderPair(name: "Sec-Fetch-Dest", value: "image")]),
            ("application/javascript", [HeaderPair(name: "Sec-Fetch-Dest", value: "image")]),
            ("text/plain", [HeaderPair(name: "Accept", value: "image/avif,image/webp,image/*,*/*;q=.8")])
        ]
        for (type, headers) in intentCases {
            let calls = SafetyCount(), admission = PurelineInspectionAdmissionController()
            try await withLab(headers: [HeaderPair(name: "Content-Type", value: type)],
                              prefix: Data([0xff, 0xd8, 0xff]) + Data("UNCHECKED".utf8),
                              suffix: Data("-COMPLETE-IMAGE".utf8), chunked: true, configure: { server, _ in
                Self.configureProductPolicy(server, admission: admission)
                server.streamingResponseInspector = { request, response in
                    calls.increment()
                    defer { admission.release(id: PurelineImageResponsePolicy.inspectionID(request)) }
                    XCTAssertTrue(response.body.starts(with: [0xff, 0xd8, 0xff]))
                    return PurelineImageResponsePolicy.placeholder(response: response, reason: "fake-inspector-blocked")
                }
            }) { lab in
                try await lab.request(headers: headers)
                await self.fulfillment(of: [lab.gate.prefixSent], timeout: 5)
                XCTAssertTrue(lab.client.events.isEmpty, "No uninspected head or image prefix may be relayed")
                XCTAssertEqual(calls.value, 0)
                try await lab.gate.release()
                await self.fulfillment(of: [lab.client.completed], timeout: 5)
                XCTAssertEqual(calls.value, 1)
                XCTAssertEqual(lab.client.values("X-HTTrail-Image-Filter"), ["fake-inspector-blocked"])
                XCTAssertNil(lab.client.bytes.range(of: Data("UNCHECKED".utf8)))
                XCTAssertEqual(admission.snapshot().inFlightBytes, 0)
                XCTAssertNil(lab.client.failure)
            }
        }
    }

    func testProductPolicyCorrectsRasterMIMEOnlyAfterFakeAllowInspection() async throws {
        let calls = SafetyCount(), admission = PurelineInspectionAdmissionController()
        try await withLab(headers: [HeaderPair(name: "Content-Type", value: "text/plain"),
                                    HeaderPair(name: "X-Origin-Preserved", value: "exact")],
                          prefix: Data([0xff, 0xd8, 0xff]), suffix: Data("FAKE-JPEG-FIXTURE".utf8), configure: { server, _ in
            Self.configureProductPolicy(server, admission: admission)
            server.streamingResponseInspector = { request, response in
                calls.increment()
                defer { admission.release(id: PurelineImageResponsePolicy.inspectionID(request)) }
                return PurelineImageResponsePolicy.correctedAllowedRasterResponse(response)
            }
        }) { lab in
            try await lab.request(headers: [HeaderPair(name: "Sec-Fetch-Dest", value: "image")])
            await self.fulfillment(of: [lab.gate.prefixSent], timeout: 5)
            XCTAssertTrue(lab.client.events.isEmpty)
            try await lab.gate.release()
            await self.fulfillment(of: [lab.client.completed], timeout: 5)
            XCTAssertEqual(calls.value, 1)
            XCTAssertEqual(lab.client.values("Content-Type"), ["image/jpeg"])
            XCTAssertEqual(lab.client.values("X-Origin-Preserved"), ["exact"])
            XCTAssertEqual(lab.client.bytes, lab.gate.allBytes)
            XCTAssertEqual(admission.snapshot().inFlightBytes, 0)
        }
    }

    func testProductPolicyDoesNotBufferStylesScriptsOrNavigationAcceptAsImages() async throws {
        let cases: [(String, [HeaderPair], Bool)] = [
            ("text/css", [HeaderPair(name: "Sec-Fetch-Dest", value: "style"), HeaderPair(name: "Accept", value: "image/*,*/*")], false),
            ("application/javascript", [HeaderPair(name: "Sec-Fetch-Dest", value: "script"), HeaderPair(name: "Accept", value: "image/png")], false),
            ("text/html", [HeaderPair(name: "Accept", value: "text/html,application/xhtml+xml,image/avif,image/webp,*/*;q=.8")], true)
        ]
        for (type, headers, document) in cases {
            let calls = SafetyCount(), admission = PurelineInspectionAdmissionController()
            try await withLab(headers: [HeaderPair(name: "Content-Type", value: type)], configure: { server, _ in
                Self.configureProductPolicy(server, admission: admission)
                server.streamingResponseInspector = { _, response in calls.increment(); return response }
            }) { lab in
                try await lab.request(headers: headers)
                await self.fulfillment(of: [lab.client.firstBodyArrived], timeout: 5)
                XCTAssertFalse(lab.gate.released)
                XCTAssertEqual(lab.client.bytes, lab.gate.prefix)
                XCTAssertEqual(lab.client.values("X-Pureline-Embedded-Images"), document ? ["contained-local"] : [])
                XCTAssertEqual(admission.snapshot().inFlightBytes, 0)
                try await lab.gate.release()
                await self.fulfillment(of: [lab.client.completed], timeout: 5)
                XCTAssertEqual(calls.value, 0)
                XCTAssertEqual(lab.client.bytes, lab.gate.allBytes)
            }
        }
    }

    func testProductPolicyImageDestinationRemainsTransparentWithEitherFilterFlagOff() async throws {
        for flags in [(false, true), (true, false)] {
            let calls = SafetyCount(), admission = PurelineInspectionAdmissionController()
            try await withLab(headers: [HeaderPair(name: "Content-Type", value: "text/html")],
                              prefix: Data([0xff, 0xd8, 0xff]), configure: { server, _ in
                Self.configureProductPolicy(server, admission: admission, enabled: flags.0, configurationEnabled: flags.1)
                server.streamingResponseInspector = { _, response in calls.increment(); return response }
            }) { lab in
                try await lab.request(headers: [HeaderPair(name: "Sec-Fetch-Dest", value: "image")])
                await self.fulfillment(of: [lab.client.firstBodyArrived], timeout: 5)
                XCTAssertFalse(lab.gate.released)
                XCTAssertEqual(lab.client.values("Content-Type"), ["text/html"])
                XCTAssertTrue(lab.client.values("X-Pureline-Embedded-Images").isEmpty)
                try await lab.gate.release()
                await self.fulfillment(of: [lab.client.completed], timeout: 5)
                XCTAssertEqual(lab.client.bytes, lab.gate.allBytes)
                XCTAssertEqual(calls.value, 0); XCTAssertEqual(admission.snapshot().inFlightBytes, 0)
            }
        }
    }

    func testProductPolicyImageErrorAndRedirectBodiesAreWithheldWithoutInference() async throws {
        for status in [HTTPResponseStatus.found, .temporaryRedirect, .notFound, .internalServerError] {
            let calls = SafetyCount(), admission = PurelineInspectionAdmissionController()
            try await withLab(headers: [HeaderPair(name: "Content-Type", value: "text/plain"),
                                       HeaderPair(name: "Location", value: "/next-image"),
                                       HeaderPair(name: "X-HTTrail-Image-Filter", value: "untrusted-origin-label")],
                              prefix: Data([0xff, 0xd8, 0xff]) + Data("UNCHECKED".utf8), status: status,
                              configure: { server, _ in
                Self.configureProductPolicy(server, admission: admission)
                server.streamingResponseInspector = { _, response in calls.increment(); return response }
            }) { lab in
                try await lab.request(headers: [HeaderPair(name: "Sec-Fetch-Dest", value: "image")])
                await self.fulfillment(of: [lab.client.completed], timeout: 5)
                XCTAssertEqual(calls.value, 0); XCTAssertEqual(admission.snapshot().inFlightBytes, 0)
                XCTAssertEqual(lab.client.values("Cache-Control"), ["no-store"])
                XCTAssertNil(lab.client.bytes.range(of: Data("UNCHECKED".utf8)))
                if status.code < 400 {
                    XCTAssertEqual(lab.client.status, Int(status.code)); XCTAssertTrue(lab.client.bytes.isEmpty)
                    XCTAssertEqual(lab.client.values("Location"), ["/next-image"])
                } else {
                    XCTAssertEqual(lab.client.status, 200)
                    XCTAssertEqual(lab.client.values("X-HTTrail-Image-Filter"), ["image-origin-error"])
                }
                XCTAssertNil(lab.client.failure)
            }
        }
    }

    func testProductPolicyOrdinaryAPIErrorsAndDisabledImageErrorsRemainTransparent() async throws {
        for enabled in [false, true] {
            let calls = SafetyCount(), admission = PurelineInspectionAdmissionController()
            try await withLab(headers: [HeaderPair(name: "Content-Type", value: enabled ? "application/json" : "image/jpeg")],
                              status: .notFound, configure: { server, _ in
                Self.configureProductPolicy(server, admission: admission, enabled: enabled)
                server.streamingResponseInspector = { _, response in calls.increment(); return response }
            }) { lab in
                try await lab.request(headers: enabled ? [] : [HeaderPair(name: "Sec-Fetch-Dest", value: "image")])
                await self.fulfillment(of: [lab.client.firstBodyArrived], timeout: 5)
                XCTAssertEqual(lab.client.status, 404); XCTAssertFalse(lab.gate.released)
                try await lab.gate.release()
                await self.fulfillment(of: [lab.client.completed], timeout: 5)
                XCTAssertEqual(lab.client.bytes, lab.gate.allBytes)
                XCTAssertEqual(calls.value, 0); XCTAssertEqual(admission.snapshot().inFlightBytes, 0)
            }
        }
    }

    private static func configureProductPolicy(_ server: ProxyServer, admission: PurelineInspectionAdmissionController,
                                               enabled: Bool = true, configurationEnabled: Bool = true) {
        var config = PurelineFilterConfiguration.builtIn; config.enabled = configurationEnabled
        let configuration = config
        server.streamingResponseDispositionPolicy = { request, metadata in
            PurelineImageResponsePolicy.decide(request: request, metadata: metadata, configuration: configuration,
                enabled: enabled, availableMemoryBytes: .max, admission: admission).disposition
        }
        server.streamingResponseFallbackPolicy = { _, cause in
            PurelineImageResponsePolicy.safetyFallback(configuration: configuration, enabled: enabled, cause: cause)
        }
    }
    #endif

    private static func fallback(_ cause: StreamingResponseSafetyFailure) -> CapturedResponse {
        CapturedResponse(statusCode: 409, reasonPhrase: "Conflict", httpVersion: "HTTP/1.1",
            headers: [HeaderPair(name: "Content-Type", value: "text/plain"),
                      HeaderPair(name: "Cache-Control", value: "no-store"),
                      HeaderPair(name: "X-Safety-Cause", value: cause.rawValue)],
            body: Data("WITHHELD".utf8), timestamp: Date())
    }

    private func withLab(headers: [HeaderPair] = [HeaderPair(name: "Content-Type", value: "text/plain")],
                         prefix: Data = Data("ORIGINAL-PREFIX".utf8), suffix: Data = Data("-SUFFIX".utf8),
                         chunked: Bool = false, status: HTTPResponseStatus = .ok,
                         configure: (ProxyServer, InterceptEngine) -> Void = { _, _ in },
                         test: (SafetyLab) async throws -> Void) async throws {
        let lab = try await SafetyLab(headers: headers, prefix: prefix, suffix: suffix,
                                      chunked: chunked, status: status, configure: configure)
        do { try await test(lab) }
        catch { await lab.close(); throw error }
        await lab.close()
        XCTAssertTrue(lab.closed)
    }
}

private final class SafetyFlag: @unchecked Sendable {
    private let lock = NSLock(); private var storage: Bool
    init(_ value: Bool) { storage = value }
    var value: Bool { lock.lock(); defer { lock.unlock() }; return storage }
    func set(_ value: Bool) { lock.lock(); defer { lock.unlock() }; storage = value }
}
private final class SafetyCount: @unchecked Sendable {
    private let lock = NSLock(); private var storage = 0
    var value: Int { lock.lock(); defer { lock.unlock() }; return storage }
    func increment() { lock.lock(); defer { lock.unlock() }; storage += 1 }
}
private final class SafetySink: FlowSink, @unchecked Sendable {
    private let lock = NSLock(); private var storage: [Flow] = []
    var flows: [Flow] { lock.lock(); defer { lock.unlock() }; return storage }
    func record(_ flow: Flow) { lock.lock(); defer { lock.unlock() }; storage.append(flow) }
}

private final class SafetyClient: ChannelInboundHandler, @unchecked Sendable {
    typealias InboundIn = HTTPClientResponsePart
    let headArrived = XCTestExpectation(description: "head before remaining body")
    let firstBodyArrived = XCTestExpectation(description: "first body before origin completes")
    let completed = XCTestExpectation(description: "response completed")
    private let lock = NSLock()
    private var headers: [HeaderPair] = []
    private var data = Data(), sequence: [String] = []
    private var code = 0, error: String?, didFinish = false, didBody = false
    var status: Int { lock.lock(); defer { lock.unlock() }; return code }
    var bytes: Data { lock.lock(); defer { lock.unlock() }; return data }
    var events: [String] { lock.lock(); defer { lock.unlock() }; return sequence }
    var failure: String? { lock.lock(); defer { lock.unlock() }; return error }
    func values(_ name: String) -> [String] {
        lock.lock(); defer { lock.unlock() }
        return headers.filter { $0.name.caseInsensitiveCompare(name) == .orderedSame }.map(\.value)
    }
    func channelRead(context: ChannelHandlerContext, data: NIOAny) {
        lock.lock(); defer { lock.unlock() }
        switch unwrapInboundIn(data) {
        case .head(let head):
            code = Int(head.status.code); headers = head.headers.map { HeaderPair(name: $0.name, value: $0.value) }
            sequence.append("head"); headArrived.fulfill()
        case .body(let body):
            self.data.append(contentsOf: body.readableBytesView); sequence.append("body")
            if !didBody { didBody = true; firstBodyArrived.fulfill() }
        case .end:
            sequence.append("end"); if !didFinish { didFinish = true; completed.fulfill() }
        }
    }
    func errorCaught(context: ChannelHandlerContext, error: Error) {
        lock.lock(); self.error = String(describing: error)
        if !didFinish { didFinish = true; completed.fulfill() }; lock.unlock()
        context.close(promise: nil)
    }
}

private final class SafetyOriginGate: @unchecked Sendable {
    let prefixSent = XCTestExpectation(description: "origin prefix flushed")
    let requests = SafetyCount()
    let headers: [HeaderPair], prefix: Data, suffix: Data, chunked: Bool, status: HTTPResponseStatus
    private let lock = NSLock(); private var channel: Channel?, didRelease = false
    init(headers: [HeaderPair], prefix: Data, suffix: Data, chunked: Bool, status: HTTPResponseStatus) {
        self.headers = headers; self.prefix = prefix; self.suffix = suffix; self.chunked = chunked; self.status = status
    }
    var allBytes: Data { prefix + suffix }
    var released: Bool { lock.lock(); defer { lock.unlock() }; return didRelease }
    func store(_ channel: Channel) { lock.lock(); defer { lock.unlock() }; self.channel = channel }
    private func takeForRelease() -> Channel? {
        lock.lock(); defer { lock.unlock() }; guard !didRelease else { return nil }
        didRelease = true; return channel
    }
    func release() async throws {
        guard let channel = takeForRelease(), channel.isActive else { return }
        var buffer = channel.allocator.buffer(capacity: suffix.count); buffer.writeBytes(suffix)
        if buffer.readableBytes > 0 { channel.write(NIOAny(HTTPServerResponsePart.body(.byteBuffer(buffer))), promise: nil) }
        try await channel.writeAndFlush(NIOAny(HTTPServerResponsePart.end(nil))).get()
    }
    func ownedChannel() -> Channel? { lock.lock(); defer { lock.unlock() }; return channel }
}
private final class SafetyOriginHandler: ChannelInboundHandler {
    typealias InboundIn = HTTPServerRequestPart
    private let gate: SafetyOriginGate
    init(_ gate: SafetyOriginGate) { self.gate = gate }
    func channelRead(context: ChannelHandlerContext, data: NIOAny) {
        guard case .end = unwrapInboundIn(data) else { return }
        gate.requests.increment(); gate.store(context.channel)
        var headers = HTTPHeaders(gate.headers.map { ($0.name, $0.value) })
        if gate.chunked { headers.add(name: "Transfer-Encoding", value: "chunked") }
        else { headers.add(name: "Content-Length", value: String(gate.allBytes.count)) }
        headers.add(name: "Connection", value: "close")
        context.write(NIOAny(HTTPServerResponsePart.head(HTTPResponseHead(version: .http1_1, status: gate.status, headers: headers))), promise: nil)
        var buffer = context.channel.allocator.buffer(capacity: gate.prefix.count); buffer.writeBytes(gate.prefix)
        context.writeAndFlush(NIOAny(HTTPServerResponsePart.body(.byteBuffer(buffer)))).whenComplete { [gate] _ in gate.prefixSent.fulfill() }
    }
}

private final class SafetyLab: @unchecked Sendable {
    struct Client: @unchecked Sendable { let channel: Channel; let collector: SafetyClient }
    let group = MultiThreadedEventLoopGroup(numberOfThreads: 2)
    let gate: SafetyOriginGate, sink = SafetySink(), proxy: ProxyServer
    private var origin: Channel?, clients: [Client] = []
    private(set) var closed = false
    var client: SafetyClient { clients[0].collector }
    init(headers: [HeaderPair], prefix: Data, suffix: Data, chunked: Bool, status: HTTPResponseStatus,
         configure: (ProxyServer, InterceptEngine) -> Void) async throws {
        gate = SafetyOriginGate(headers: headers, prefix: prefix, suffix: suffix, chunked: chunked, status: status)
        let engine = InterceptEngine()
        proxy = ProxyServer(port: 0, certificateAuthority: try CertificateAuthority.create(), sink: sink, engine: engine, group: group)
        proxy.bindHost = "127.0.0.1"; proxy.verifyUpstreamCertificates = true
        proxy.captureBodyCap = 64; proxy.upstreamIdleTimeout = .seconds(10)
        configure(proxy, engine)
        do {
            origin = try await ServerBootstrap(group: group).serverChannelOption(ChannelOptions.socketOption(.so_reuseaddr), value: 1)
                .childChannelInitializer { [gate] channel in
                    channel.pipeline.configureHTTPServerPipeline().flatMap { channel.pipeline.addHandler(SafetyOriginHandler(gate)) }
                }.bind(host: "127.0.0.1", port: 0).get()
            try await proxy.start(); _ = try await newClient()
        } catch { await close(); throw error }
    }
    func newClient() async throws -> Client {
        let collector = SafetyClient()
        let channel = try await ClientBootstrap(group: group).connectTimeout(.seconds(3)).channelInitializer { channel in
            channel.pipeline.addHTTPClientHandlers().flatMap { channel.pipeline.addHandler(collector) }
        }.connect(host: "127.0.0.1", port: proxy.boundPort).get()
        let result = Client(channel: channel, collector: collector); clients.append(result); return result
    }
    func request(using selected: Client? = nil, method: HTTPMethod = .GET, headers: [HeaderPair] = []) async throws {
        let connection = selected ?? clients[0]
        let port = origin!.localAddress!.port!
        let body = method == .POST ? Data("upload".utf8) : Data()
        let head = HTTPRequestHead(version: .http1_1, method: method, uri: "http://127.0.0.1:\(port)/fixture",
            headers: HTTPHeaders([("Host", "127.0.0.1:\(port)"), ("Content-Length", String(body.count)), ("Connection", "close")]
                + headers.map { ($0.name, $0.value) }))
        connection.channel.write(NIOAny(HTTPClientRequestPart.head(head)), promise: nil)
        if !body.isEmpty {
            var buffer = connection.channel.allocator.buffer(capacity: body.count); buffer.writeBytes(body)
            connection.channel.write(NIOAny(HTTPClientRequestPart.body(.byteBuffer(buffer))), promise: nil)
        }
        try await connection.channel.writeAndFlush(NIOAny(HTTPClientRequestPart.end(nil))).get()
    }
    func close() async {
        for item in clients where item.channel.isActive { try? await item.channel.close().get() }
        if let channel = gate.ownedChannel(), channel.isActive { try? await channel.close().get() }
        if let origin, origin.isActive { try? await origin.close().get() }
        try? await proxy.stop(); try? await group.shutdownGracefully(); closed = true
    }
}
