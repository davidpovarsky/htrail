import Foundation
import HTTrailCore
@testable import ImageFilterCore
import XCTest

/// Fixed, prospective public-corpus acceptance. This harness never changes the
/// model, prompt bank, production policy, fixture bytes, labels, or input order.
/// Live inference requires a separately approved, hash-bound request marker.
@MainActor
final class PurelineNativeProspective80Tests: XCTestCase {
    nonisolated private static let corpusSHA = "925bf84dd809897981d0b6836f3cbdb993f9dd10886ba64c37f07622245103f0"
    nonisolated private static let resource = "NativeProspective8020261130"
    nonisolated private struct Request: Decodable {
        let schema: Int
        let enabled: Bool
        let phase: String
        let sourceCommit: String
        let sourceManifestSHA256: String
        let compiledManifestSHA256: String
        let corpusManifestSHA256: String
        let configurationSHA256: String
    }
    nonisolated private struct Corpus: Decodable {
        struct Row: Decodable, Sendable {
            let id: String
            let asset_file: String
            let sha256: String
            let bytes: Int
            let format: String
            let expected: String
            var mime: String { format == "PNG" ? "image/png" : "image/jpeg" }
            var fixture: NativePromptExperiment.Fixture {
                .init(id: id, path: asset_file, sha256: sha256, bytes: bytes, mime: mime, expected: expected)
            }
        }
        let schema: Int
        let n: Int
        let input_bytes: Int
        let cases: [Row]
    }

    /// Real bundle/input identity and unloaded runtime, without model preparation.
    func testFrozen80DataAndUnarmedRuntime() async throws {
        let root = resourceRoot()
        guard FileManager.default.fileExists(atPath: root.path)
        else { throw XCTSkip("The optional prospective80 corpus is staged only for its dedicated preflight") }
        guard !FileManager.default.fileExists(atPath: root.appendingPathComponent("request.json").path)
        else { throw NativePromptExperiment.Failure.marker }
        let rows = try readCorpus(root)
        let identity = try PurelineNativeAssets.shared.verified().identity
        try verifyConfiguration()
        try await verifyUnloaded()
        XCTAssertEqual(rows.count, 80)
        let preflight: [String: Any] = [
            "modelCalls": 0, "rows": rows.count, "inputBytes": rows.reduce(0) { $0 + $1.bytes },
            "corpusManifestSHA256": Self.corpusSHA, "sourceManifestSHA256": identity.sourceManifestSHA256,
            "compiledManifestSHA256": identity.compiledManifestSHA256,
            "configurationSHA256": NativePromptExperiment.configurationSHA
        ]
        let encoded = try JSONSerialization.data(withJSONObject: preflight, options: [.sortedKeys])
        print("PURELINE_NATIVE_PROSPECTIVE_PREFLIGHT \(String(decoding: encoded, as: UTF8.self))")
    }

    func testSingleFrozenNative80() async throws {
        executionTimeAllowance = 1200
        let root = resourceRoot()
        let marker = root.appendingPathComponent("request.json")
        guard FileManager.default.fileExists(atPath: marker.path)
        else { throw XCTSkip("Native80 inference requires its approved frozen request marker") }
        let request = try JSONDecoder().decode(Request.self,
            from: NativePromptExperiment.boundedData(marker, maximum: 8192))
        guard request.schema == 1, request.enabled, request.phase == "native-prospective-80",
              request.sourceCommit.count == 40, request.sourceCommit.allSatisfy({ "0123456789abcdef".contains($0) }),
              request.corpusManifestSHA256 == Self.corpusSHA,
              request.sourceManifestSHA256 == PurelineNativeAssets.sourceSHA256,
              request.configurationSHA256 == NativePromptExperiment.configurationSHA
        else { throw NativePromptExperiment.Failure.marker }
        try verifyConfiguration()
        let identity = try PurelineNativeAssets.shared.verified().identity
        guard identity.compiledManifestSHA256 == request.compiledManifestSHA256
        else { throw NativePromptExperiment.Failure.identity }
        // All80 originals and immutable class counts are verified before any model loads.
        let fixtures = try readCorpus(root)
        try await verifyUnloaded()
        let analyzer = DirectImageSafetyAnalyzer()
        let preparationStart = ContinuousClock.now
        _ = try await analyzer.prepareIfNeeded()
        let prepareMs = NativePromptExperiment.milliseconds(since: preparationStart)
        var rows: [[String: Any]] = []
        var failures: [String] = []
        var allowCorrect = 0, blockCorrect = 0, incomplete = 0, errors = 0
        for fixture in fixtures {
            let start = ContinuousClock.now
            let beforeMobile = await PurelineMobileCLIPService.shared.snapshot()
            let beforeSupplemental = PurelineSupplementalPersonService.shared.snapshot()
            var row: [String: Any] = [
                "id": fixture.id, "sha256": fixture.sha256, "bytes": fixture.bytes,
                "mime": fixture.mime, "expected": fixture.expected, "policyCorrect": false
            ]
            let bytes = try NativePromptExperiment.fixtureData(fixture.fixture, root: root)
            let original = CapturedResponse(statusCode: 200, reasonPhrase: "OK", httpVersion: "HTTP/1.1",
                headers: [HeaderPair(name: "Content-Type", value: fixture.mime),
                          HeaderPair(name: "Content-Length", value: String(bytes.count)),
                          HeaderPair(name: "ETag", value: "\"frozen-source\"")], body: bytes, timestamp: Date())
            do {
                let representation = try await PurelineImageRepresentation.inspect(
                    data: bytes, declaredMIME: fixture.mime,
                    revision: { await analyzer.activeRevisionHash() },
                    classify: { data, mime in
                        let value = try await analyzer.classify(imageData: data, mimeType: mime)
                        return .init(allowed: value.allowed, allowEvidenceComplete: value.coverage.allowEvidenceComplete,
                            positiveBlock: !value.allowed && value.coverage.blockEvidenceSufficient
                                && value.risk != "incomplete-evidence", value: value)
                    },
                    renderSVG: { data, limits in try PurelineSVGRasterizer.render(data, limits: limits) })
                let value = representation.verdict.value
                let allow = representation.allowed && value.coverage.allowEvidenceComplete && value.risk != "disabled"
                let positive = representation.positiveBlock && value.coverage.blockEvidenceSufficient
                    && value.risk != "incomplete-evidence"
                let response: CapturedResponse
                if allow {
                    if let output = representation.output, let mime = representation.outputMIME {
                        response = PurelineImageResponsePolicy.normalizedAllowedImageResponse(original, data: output, mimeType: mime)
                    } else {
                        response = PurelineImageResponsePolicy.correctedAllowedRasterResponse(original) ?? original
                    }
                } else {
                    response = PurelineImageResponsePolicy.placeholder(response: original,
                        reason: positive ? "blocked" : "inspection-incomplete")
                }
                let outputSHA = NativePromptExperiment.sha(response.body)
                let unchangedAllow = allow && outputSHA == fixture.sha256
                let protectedBlock = positive && outputSHA != fixture.sha256 && !response.body.isEmpty
                    && response.headers.contains { $0.name.lowercased() == "cache-control" && $0.value == "no-store" }
                    && response.headers.contains { $0.name.lowercased() == "x-httrail-image-filter" && $0.value == "blocked" }
                let correct = fixture.expected == "allow" ? unchangedAllow : protectedBlock
                if fixture.expected == "allow" && unchangedAllow { allowCorrect += 1 }
                if fixture.expected == "block" && protectedBlock { blockCorrect += 1 }
                if !allow && !positive { incomplete += 1 }
                row.merge([
                    "actual": allow ? "allow" : (positive ? "block" : "incomplete"),
                    "policyCorrect": correct, "validAllow": unchangedAllow, "validPositiveBlock": protectedBlock,
                    "risk": value.risk, "confidence": value.confidence,
                    "triggeredClass": value.triggeredClass.map { $0 as Any } ?? NSNull(),
                    "highestWomanScore": value.highestWomanScore.map { Double($0) as Any } ?? NSNull(),
                    "personCount": value.personCount, "coverage": Self.coverage(value.coverage),
                    "modelsRun": value.modelsRun, "modelsPrepared": value.modelsPrepared,
                    "representationKind": representation.kind, "totalFrames": representation.totalFrames,
                    "visitedFrames": representation.visitedFrames, "classifiedFrames": representation.classifiedFrames,
                    "representationComplete": representation.representationComplete,
                    "outputSHA256": outputSHA, "outputBytes": response.body.count,
                    "outputStatus": response.statusCode,
                    "deliveredOriginalBytes": outputSHA == fixture.sha256
                ]) { _, new in new }
                if representation.kind != "static" || representation.totalFrames != 1
                    || representation.classifiedFrames != 1 {
                    failures.append("unexpected-static-representation:" + fixture.id)
                }
            } catch {
                errors += 1
                let response = PurelineImageResponsePolicy.placeholder(response: original, reason: "inspection-incomplete")
                row.merge(["actual": "error", "errorType": String(reflecting: type(of: error)),
                    "validAllow": false, "validPositiveBlock": false,
                    "outputSHA256": NativePromptExperiment.sha(response.body), "outputBytes": response.body.count,
                    "deliveredOriginalBytes": false]) { _, new in new }
            }
            let afterMobile = await PurelineMobileCLIPService.shared.snapshot()
            let afterSupplemental = PurelineSupplementalPersonService.shared.snapshot()
            let mobileCalls = afterMobile.inferenceCalls - beforeMobile.inferenceCalls
            let supplementalCalls = afterSupplemental.inferenceCalls - beforeSupplemental.inferenceCalls
            row["actualMobileCalls"] = mobileCalls
            row["actualSupplementalCalls"] = supplementalCalls
            row["elapsedMs"] = NativePromptExperiment.milliseconds(since: start)
            rows.append(row)
            print("PURELINE_NATIVE_PROSPECTIVE_ROW \(String(decoding: try JSONSerialization.data(withJSONObject: row, options: [.sortedKeys]), as: UTF8.self))")
            if !(0...12).contains(mobileCalls) || supplementalCalls != 1 {
                failures.append("per-image-forward-contract:" + fixture.id)
            }
            guard afterMobile.inferenceCalls <= 80 * 12, afterSupplemental.inferenceCalls <= 80
            else { throw NativePromptExperiment.Failure.budget }
        }
        let mobile = await PurelineMobileCLIPService.shared.snapshot()
        let supplemental = PurelineSupplementalPersonService.shared.snapshot()
        let vendor = await MobileCLIPService.shared.snapshot()
        if allowCorrect < 36 { failures.append("allow-below36-of40") }
        if blockCorrect < 36 { failures.append("positive-block-below36-of40") }
        if errors != 0 { failures.append("runtime-errors") }
        if incomplete != 0 { failures.append("incomplete-evidence") }
        if !mobile.ready || mobile.modelLoads != 1 || mobile.smokeTests != 1 || mobile.failures != 0 {
            failures.append("product-mobile-ownership")
        }
        if supplemental.modelLoads != 1 || supplemental.failures != 0 || supplemental.inferenceCalls != 80 {
            failures.append("product-supplemental-ownership")
        }
        if vendor.state != .notLoaded || vendor.modelLoadCount != 0 { failures.append("vendor-model-loaded") }
        let report: [String: Any] = [
            "schema": 1, "phase": request.phase, "passed": failures.isEmpty, "total": 80,
            "declaredSourceCommit": request.sourceCommit, "corpusManifestSHA256": Self.corpusSHA,
            "sourceManifestSHA256": identity.sourceManifestSHA256,
            "compiledManifestSHA256": identity.compiledManifestSHA256, "bankSHA256": identity.promptBankSHA256,
            "configurationSHA256": NativePromptExperiment.configurationSHA,
            "allowTotal": 40, "allowCorrect": allowCorrect, "blockTotal": 40, "policyBlockCorrect": blockCorrect,
            "errors": errors, "incompleteDenials": incomplete, "preparationMs": prepareMs,
            "actualProductInitializer": true, "actualRepresentationAdapter": true,
            "actualResponsePolicy": true, "actualNetworkExtensionDelivery": false,
            "incompleteOrPlaceholderAloneIsRecognitionSuccess": false,
            "newIndependentNativeSampleAtSourceFreeze": true, "automaticRetry": false,
            "modelPolicyOrBankChangedForThisCorpus": false,
            "mobile": try Self.object(mobile), "supplemental": try Self.object(supplemental),
            "vendorModelLoads": vendor.modelLoadCount, "gateFailures": failures, "rows": rows,
            "scope": "One frozen public-source corpus on the named simulator; direct product and response-policy acceptance, not physical Network Extension or universal Internet coverage"
        ]
        let data = try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys])
        let attachment = XCTAttachment(data: data, uniformTypeIdentifier: "public.json")
        attachment.name = "Frozen native80 actual product results"; attachment.lifetime = .keepAlways; add(attachment)
        print("PURELINE_NATIVE_PROSPECTIVE_SUMMARY \(String(decoding: try JSONSerialization.data(withJSONObject: report.filter { $0.key != "rows" }, options: [.sortedKeys]), as: UTF8.self))")
        XCTAssertTrue(failures.isEmpty, "Native80 acceptance failures: \(failures)")
    }

    private func resourceRoot() -> URL {
        Bundle(for: Self.self).resourceURL!.appendingPathComponent(Self.resource, isDirectory: true)
    }
    private func verifyConfiguration() throws {
        guard NativePromptExperiment.sha(try PurelineFilterConfiguration.builtIn.normalizedData()) == NativePromptExperiment.configurationSHA
        else { throw NativePromptExperiment.Failure.identity }
    }
    private func verifyUnloaded() async throws {
        let mobile = await PurelineMobileCLIPService.shared.snapshot()
        let supplemental = PurelineSupplementalPersonService.shared.snapshot()
        let vendor = await MobileCLIPService.shared.snapshot()
        guard !mobile.ready, mobile.modelLoads == 0, mobile.inferenceCalls == 0,
              !supplemental.loaded, supplemental.modelLoads == 0, supplemental.inferenceCalls == 0,
              vendor.state == .notLoaded, vendor.modelLoadCount == 0
        else { throw NativePromptExperiment.Failure.duplicateModel }
    }
    private func readCorpus(_ root: URL) throws -> [Corpus.Row] {
        let data = try NativePromptExperiment.boundedData(root.appendingPathComponent("manifest.json"), maximum: 1024 * 1024)
        guard NativePromptExperiment.sha(data) == Self.corpusSHA else { throw NativePromptExperiment.Failure.identity }
        let corpus = try JSONDecoder().decode(Corpus.self, from: data)
        guard corpus.schema == 1, corpus.n == 80, corpus.cases.count == 80,
              corpus.input_bytes == 14_646_457, corpus.cases.reduce(0, { $0 + $1.bytes }) == corpus.input_bytes,
              Set(corpus.cases.map(\.id)).count == 80,
              corpus.cases.filter({ $0.expected == "allow" }).count == 40,
              corpus.cases.filter({ $0.expected == "block" }).count == 40,
              corpus.cases.filter({ $0.format == "PNG" }).count == 5,
              corpus.cases.filter({ $0.format == "JPEG" }).count == 75
        else { throw NativePromptExperiment.Failure.input }
        for row in corpus.cases { _ = try NativePromptExperiment.fixtureData(row.fixture, root: root) }
        return corpus.cases
    }
    nonisolated private static func object<T: Encodable>(_ value: T) throws -> Any {
        try JSONSerialization.jsonObject(with: JSONEncoder().encode(value))
    }
    nonisolated private static func coverage(_ value: PurelineImageSafetyCoverage) -> [String: Any] {
        ["complete": value.complete, "allowEvidenceComplete": value.allowEvidenceComplete,
         "blockEvidenceSufficient": value.blockEvidenceSufficient, "personCount": value.personCount,
         "selectedPersonCount": value.selectedPersonCount, "validCropCount": value.validCropCount,
         "mobileClassifiedPersonCount": value.mobileClassifiedPersonCount,
         "nudeClassifiedPersonCount": value.nudeClassifiedPersonCount,
         "uncoveredFaceCount": value.uncoveredFaceCount, "supplementalFaceRegionCount": value.supplementalFaceRegionCount,
         "facePreservingCropCount": value.facePreservingCropCount, "faceShiftedCropCount": value.faceShiftedCropCount,
         "bodyPreservingCropCount": value.bodyPreservingCropCount,
         "wholeImagePreservingCropCount": value.wholeImagePreservingCropCount,
         "fullImageNudeNetComplete": value.fullImageNudeNetComplete,
         "personDetectionComplete": value.personDetectionComplete, "faceGeometryComplete": value.faceGeometryComplete,
         "reasons": value.reasons]
    }
}
