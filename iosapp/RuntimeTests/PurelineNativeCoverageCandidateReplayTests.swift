import Foundation
@testable import ImageFilterCore
import XCTest

/// One frozen structural coverage candidate, exercised through the actual live
/// product initializer. All 315 inputs are known regressions; no inference runs
/// without its explicit marker, and no model/bank/policy/driver is injected.
@MainActor
final class PurelineNativeCoverageCandidateReplayTests: XCTestCase {
    nonisolated private static let referenceSHA = "4591b120f63bfd3e102f4c551d424f607381de379d24f3ae6fe7a1aaae17ae11"
    nonisolated private static let fourthSHA = "927265ac219de24556978784ff1d9881b20c1d1c7d3e9d2cf676021978cad55c"
    nonisolated private struct Request: Decodable {
        let schema: Int; let enabled: Bool; let phase: String; let sourceCommit: String
        let sourceManifestSHA256: String; let compiledManifestSHA256: String
        let knownRegressionReportSHA256: String?; let formatManifestSHA256: String?
    }
    nonisolated private struct Reference: Decodable {
        struct SetReport: Decodable { let name: String; let rows: [Row] }
        struct Row: Decodable {
            let id: String; let sha256: String; let actual: String; let risk: String; let confidence: Double
            let triggeredClass: String?; let highestWomanScore: Double?; let personCount: Int
            let allowEvidenceComplete: Bool; let blockEvidenceSufficient: Bool; let coverageReasons: [String]
        }
        let passed: Bool; let phase: String; let bankSHA256: String
        let configurationSHA256: String; let sets: [SetReport]
    }
    nonisolated private struct SetInput {
        let name: String; let root: URL; let manifestSHA256: String
        let fixtures: [NativePromptExperiment.Fixture]; let allow: Int; let block: Int
    }
    nonisolated private struct FormatManifest: Decodable {
        struct Row: Decodable {
            let id: String; let path: String; let sha256: String; let bytes: Int; let mime: String
            /// allow/block is recognition; reject is an unsupported container
            /// boundary and can never be counted as a positive classification.
            let expected: String; let sourceFixtureSHA256: String
        }
        let schema: Int; let frozenBeforeProductInference: Bool; let rows: [Row]
    }

    func testSingleLiveCoverageCandidateOnKnown315() async throws {
        executionTimeAllowance = 1200
        let (request, root, identity) = try await begin(phase: "coverage-known-315")
        let referenceData = try NativePromptExperiment.boundedData(root.appendingPathComponent("qualified-v2-reference.json"), maximum: 2 * 1024 * 1024)
        guard NativePromptExperiment.sha(referenceData) == Self.referenceSHA else { throw NativePromptExperiment.Failure.identity }
        let reference = try JSONDecoder().decode(Reference.self, from: referenceData)
        guard reference.passed, reference.phase == "candidate-yolox-native-empty-v2",
              reference.bankSHA256 == PurelineNativeAssets.bankSHA256,
              reference.configurationSHA256 == NativePromptExperiment.configurationSHA else { throw NativePromptExperiment.Failure.identity }
        let fourthData = try NativePromptExperiment.boundedData(root.appendingPathComponent("known-fourth34-reference.json"), maximum: 2 * 1024 * 1024)
        guard NativePromptExperiment.sha(fourthData) == "86c2b4914fd61b9067ed3582bae7484107bd1dc97e536098cd12ec377c193f76" else { throw NativePromptExperiment.Failure.identity }
        let fourth = try JSONDecoder().decode(Reference.self, from: fourthData)
        guard !fourth.passed, fourth.phase == "product-fresh-fourth34",
              fourth.bankSHA256 == PurelineNativeAssets.bankSHA256,
              fourth.configurationSHA256 == NativePromptExperiment.configurationSHA else { throw NativePromptExperiment.Failure.identity }
        let resource = Bundle(for: Self.self).resourceURL!
        let inputs = try [
            input(name: "original240", folder: "NativeOriginal24020261128", hash: "5f9d4a0bca24774828c146451a08bfeb1272864f699fd597fcdbbb81e6c96598", allow: 118, block: 122, resource: resource),
            input(name: "challenge41", folder: "NativeCoverage20261128", hash: NativePromptExperiment.challengeSHA, allow: 22, block: 19, resource: resource),
            input(name: "fourth34", folder: "NativeFourth3420261128", hash: Self.fourthSHA, allow: 18, block: 16, resource: resource)
        ]
        let rows = (reference.sets + fourth.sets).flatMap { set in set.rows.map { (set.name + ":" + $0.id, $0) } }
        guard rows.count == 315, Set(rows.map { $0.0 }).count == 315 else { throw NativePromptExperiment.Failure.identity }
        let expected = Dictionary(uniqueKeysWithValues: rows)
        // Validate all prior row/source identities before preparing any model.
        for input in inputs { for fixture in input.fixtures {
            guard let previous = expected[input.name + ":" + fixture.id], previous.sha256 == fixture.sha256
            else { throw NativePromptExperiment.Failure.identity }
        } }
        try await replay(inputs, request: request, identity: identity, reference: expected)
    }

    func testLiveCoverageCandidateFormatsAfterKnownRegression() async throws {
        executionTimeAllowance = 300
        let (request, requestRoot, identity) = try await begin(phase: "coverage-formats")
        guard let previousHash = request.knownRegressionReportSHA256, Self.isHash(previousHash) else { throw NativePromptExperiment.Failure.marker }
        let previousData = try NativePromptExperiment.boundedData(requestRoot.appendingPathComponent("known-regression-pass.json"), maximum: 2 * 1024 * 1024)
        guard NativePromptExperiment.sha(previousData) == previousHash,
              let previous = try JSONSerialization.jsonObject(with: previousData) as? [String: Any],
              previous["passed"] as? Bool == true, previous["phase"] as? String == "coverage-known-315",
              previous["declaredSourceCommit"] as? String == request.sourceCommit,
              previous["compiledManifestSHA256"] as? String == identity.compiledManifestSHA256,
              previous["sourceManifestSHA256"] as? String == identity.sourceManifestSHA256 else { throw NativePromptExperiment.Failure.identity }
        guard let expectedHash = request.formatManifestSHA256, Self.isHash(expectedHash) else { throw NativePromptExperiment.Failure.marker }
        let root = Bundle(for: Self.self).resourceURL!.appendingPathComponent("NativeFormats20261128", isDirectory: true)
        let data = try NativePromptExperiment.boundedData(root.appendingPathComponent("manifest.json"), maximum: 128 * 1024)
        guard NativePromptExperiment.sha(data) == expectedHash else { throw NativePromptExperiment.Failure.identity }
        let manifest = try JSONDecoder().decode(FormatManifest.self, from: data)
        guard manifest.schema == 1, manifest.frozenBeforeProductInference, manifest.rows.count == 14,
              Set(manifest.rows.map(\.id)).count == manifest.rows.count,
              Set(manifest.rows.map(\.mime)).isSuperset(of: ["image/jpeg", "image/png", "image/webp", "image/gif", "image/svg+xml"]),
              manifest.rows.allSatisfy({ ["allow", "block", "reject"].contains($0.expected) && Self.isHash($0.sourceFixtureSHA256) }) else { throw NativePromptExperiment.Failure.input }
        func bytes(_ row: FormatManifest.Row) throws -> Data {
            let parts = row.path.split(separator: "/", omittingEmptySubsequences: false)
            guard parts.count == 2, parts[0] == "images", !parts[1].isEmpty, parts[1] != ".", parts[1] != "..",
                  row.bytes > 0, row.bytes <= PurelineFilterConfiguration.builtIn.pipeline.maximumImageBytes else { throw NativePromptExperiment.Failure.input }
            let result = try NativePromptExperiment.boundedData(root.appendingPathComponent(row.path), maximum: row.bytes)
            guard result.count == row.bytes, NativePromptExperiment.sha(result) == row.sha256 else { throw NativePromptExperiment.Failure.identity }
            return result
        }
        for row in manifest.rows { _ = try bytes(row) }
        let analyzer = DirectImageSafetyAnalyzer()
        _ = try await analyzer.prepareIfNeeded()
        var rows: [[String: Any]] = [], failures: [String] = []
        for fixture in manifest.rows {
            let started = ContinuousClock.now
            var row: [String: Any] = ["id": fixture.id, "sha256": fixture.sha256, "sourceFixtureSHA256": fixture.sourceFixtureSHA256,
                "mime": fixture.mime, "expected": fixture.expected]
            var passed = false
            do {
                let decision = try await analyzer.classify(imageData: bytes(fixture), mimeType: fixture.mime)
                let validAllow = decision.allowed && decision.coverage.allowEvidenceComplete && decision.risk != "disabled"
                let positive = !decision.allowed && decision.coverage.blockEvidenceSufficient && decision.risk != "incomplete-evidence"
                passed = (fixture.expected == "allow" && validAllow) || (fixture.expected == "block" && positive)
                row.merge(["actual": decision.allowed ? "allow" : "block", "risk": decision.risk,
                    "validAllow": validAllow, "validPositiveBlock": positive,
                    "coverageReasons": decision.coverage.reasons, "modelsRun": decision.modelsRun]) { _, new in new }
            } catch DirectImageSafetyError.invalidImage {
                passed = fixture.expected == "reject"; row["actual"] = "invalid-image-rejected"
            } catch DirectImageSafetyError.unsupportedImage {
                passed = fixture.expected == "reject"; row["actual"] = "unsupported-image-rejected"
            } catch { row["actual"] = "error"; row["errorType"] = String(reflecting: type(of: error)) }
            row["passed"] = passed; row["elapsedMs"] = NativePromptExperiment.milliseconds(since: started)
            if !passed { failures.append(fixture.id) }
            rows.append(row)
            print("PURELINE_NATIVE_COVERAGE_FORMAT_ROW \(String(decoding: try JSONSerialization.data(withJSONObject: row, options: [.sortedKeys]), as: UTF8.self))")
        }
        let mobile = await PurelineMobileCLIPService.shared.snapshot()
        let supplemental = PurelineSupplementalPersonService.shared.snapshot()
        let vendor = await MobileCLIPService.shared.snapshot()
        if mobile.failures != 0 || supplemental.failures != 0 || vendor.modelLoadCount != 0 { failures.append("model-runtime-failure") }
        let report: [String: Any] = ["schema": 1, "phase": request.phase, "passed": failures.isEmpty,
            "declaredSourceCommit": request.sourceCommit, "sourceManifestSHA256": identity.sourceManifestSHA256,
            "compiledManifestSHA256": identity.compiledManifestSHA256, "formatManifestSHA256": expectedHash,
            "actualProductInitializer": true, "unsupportedRejectionIsRecognitionSuccess": false,
            "mobile": try Self.object(mobile), "supplemental": try Self.object(supplemental),
            "rows": rows, "gateFailures": failures]
        try retain(report, name: "Pureline actual native coverage candidate formats")
        XCTAssertTrue(failures.isEmpty, "Native format failures: \(failures)")
    }

    private func begin(phase: String) async throws -> (Request, URL, PurelineNativeRuntimeIdentity) {
        let root = Bundle(for: Self.self).resourceURL!.appendingPathComponent("NativeCoverageCandidate20261129", isDirectory: true)
        let marker = root.appendingPathComponent("request.json")
        guard FileManager.default.fileExists(atPath: marker.path) else { throw XCTSkip("Coverage candidate inference requires its frozen explicit phase marker") }
        let request = try JSONDecoder().decode(Request.self, from: NativePromptExperiment.boundedData(marker, maximum: 8192))
        guard request.schema == 1, request.enabled,
              ["coverage-known-315", "coverage-formats"].contains(request.phase),
              request.sourceCommit.count == 40, request.sourceCommit.allSatisfy({ "0123456789abcdef".contains($0) }),
              request.sourceManifestSHA256 == PurelineNativeAssets.sourceSHA256, Self.isHash(request.compiledManifestSHA256) else { throw NativePromptExperiment.Failure.marker }
        guard request.phase == phase else { throw XCTSkip("Another frozen coverage candidate phase was selected") }
        let configuration = PurelineFilterConfiguration.builtIn
        guard NativePromptExperiment.sha(try configuration.normalizedData()) == NativePromptExperiment.configurationSHA else { throw NativePromptExperiment.Failure.identity }
        let assets = try PurelineNativeAssets.shared.verified()
        guard assets.identity.compiledManifestSHA256 == request.compiledManifestSHA256 else { throw NativePromptExperiment.Failure.identity }
        let mobile = await PurelineMobileCLIPService.shared.snapshot()
        let supplemental = PurelineSupplementalPersonService.shared.snapshot()
        let vendor = await MobileCLIPService.shared.snapshot()
        guard !mobile.ready, mobile.modelLoads == 0, mobile.inferenceCalls == 0,
              !supplemental.loaded, supplemental.inferenceCalls == 0, supplemental.modelLoads == 0,
              vendor.state == .notLoaded, vendor.modelLoadCount == 0 else { throw NativePromptExperiment.Failure.duplicateModel }
        return (request, root, assets.identity)
    }

    private func input(name: String, folder: String, hash: String, allow: Int, block: Int, resource: URL) throws -> SetInput {
        let root = resource.appendingPathComponent(folder, isDirectory: true)
        let data = try NativePromptExperiment.boundedData(root.appendingPathComponent("manifest.json"), maximum: 1024 * 1024)
        guard NativePromptExperiment.sha(data) == hash else { throw NativePromptExperiment.Failure.identity }
        let corpus = try JSONDecoder().decode(NativePromptExperiment.Corpus.self, from: data)
        guard corpus.rows.count == allow + block, Set(corpus.rows.map(\.id)).count == corpus.rows.count,
              corpus.rows.filter({ $0.expected == "allow" }).count == allow,
              corpus.rows.filter({ $0.expected == "block" }).count == block else { throw NativePromptExperiment.Failure.input }
        let fixtures = name == "challenge41" ? corpus.rows.sorted { $0.id < $1.id } : corpus.rows
        for fixture in fixtures { _ = try NativePromptExperiment.fixtureData(fixture, root: root) }
        if name == "original240" {
            let ids = Data((fixtures.map(\.id).joined(separator: "\n") + "\n").utf8)
            guard NativePromptExperiment.sha(ids) == "5f9377ac326827ccd7399d5778af8f403863b2bd80fe654ddf168598c80f45f1",
                  fixtures.reduce(0, { $0 + $1.bytes }) == 11_272_063 else { throw NativePromptExperiment.Failure.identity }
        }
        return .init(name: name, root: root, manifestSHA256: hash, fixtures: fixtures, allow: allow, block: block)
    }

    private func replay(_ inputs: [SetInput], request: Request, identity: PurelineNativeRuntimeIdentity,
                        reference: [String: Reference.Row]) async throws {
        // This is the actual public product initializer, deliberately no driver injection.
        let analyzer = DirectImageSafetyAnalyzer()
        let start = ContinuousClock.now
        _ = try await analyzer.prepareIfNeeded()
        let prepareMs = NativePromptExperiment.milliseconds(since: start)
        var sets: [[String: Any]] = [], failures: [String] = []
        for input in inputs {
            var rows: [[String: Any]] = [], allowCorrect = 0, blockCorrect = 0, incomplete = 0, errors = 0
            for fixture in input.fixtures {
                let started = ContinuousClock.now
                let priorMobile = await PurelineMobileCLIPService.shared.snapshot()
                let priorSupplemental = PurelineSupplementalPersonService.shared.snapshot()
                var row: [String: Any] = ["id": fixture.id, "set": input.name, "sha256": fixture.sha256,
                                          "bytes": fixture.bytes, "mime": fixture.mime, "expected": fixture.expected]
                do {
                    let decision = try await analyzer.classify(imageData: NativePromptExperiment.fixtureData(fixture, root: input.root), mimeType: fixture.mime)
                    let validAllow = decision.allowed && decision.coverage.allowEvidenceComplete && decision.risk != "disabled"
                    let positive = !decision.allowed && decision.coverage.blockEvidenceSufficient && decision.risk != "incomplete-evidence"
                    if fixture.expected == "allow", validAllow { allowCorrect += 1 }
                    if fixture.expected == "block", positive { blockCorrect += 1 }
                    if decision.risk == "incomplete-evidence" { incomplete += 1 }
                    let actual = decision.allowed ? "allow" : "block"
                    let key = input.name + ":" + fixture.id
                    guard let previous = reference[key], previous.sha256 == fixture.sha256 else { throw NativePromptExperiment.Failure.identity }
                    let previousCorrect = fixture.expected == "allow"
                        ? previous.actual == "allow" && previous.allowEvidenceComplete && previous.risk != "disabled"
                        : previous.actual == "block" && previous.blockEvidenceSufficient && previous.risk != "incomplete-evidence"
                    let nowCorrect = fixture.expected == "allow" ? validAllow : positive
                    let regression = previousCorrect && !nowCorrect
                    row["previousActual"] = previous.actual
                    row["previousRisk"] = previous.risk
                    row["previousPolicyCorrect"] = previousCorrect
                    row["previouslyCorrectDecisionRegressed"] = regression
                    row["decisionChanged"] = previous.actual != actual
                    row["coverage"] = Self.coverage(decision.coverage)
                    if regression { failures.append("known-correct-regression:" + key) }
                    row.merge(["actual": actual, "validAllow": validAllow, "validPositiveBlock": positive,
                        "policyCorrect": fixture.expected == "allow" ? validAllow : positive,
                        "risk": decision.risk, "confidence": decision.confidence,
                        "triggeredClass": decision.triggeredClass.map { $0 as Any } ?? NSNull(),
                        "highestWomanScore": decision.highestWomanScore.map { Double($0) as Any } ?? NSNull(),
                        "personCount": decision.personCount, "allowEvidenceComplete": decision.coverage.allowEvidenceComplete,
                        "blockEvidenceSufficient": decision.coverage.blockEvidenceSufficient, "coverageReasons": decision.coverage.reasons,
                        "modelsRun": decision.modelsRun, "modelsPrepared": decision.modelsPrepared]) { _, new in new }
                } catch {
                    errors += 1; row["actual"] = "error"; row["policyCorrect"] = false
                    row["errorType"] = String(reflecting: type(of: error))
                }
                let afterMobile = await PurelineMobileCLIPService.shared.snapshot()
                let afterSupplemental = PurelineSupplementalPersonService.shared.snapshot()
                let mobileCalls = afterMobile.inferenceCalls - priorMobile.inferenceCalls
                let supplementalCalls = afterSupplemental.inferenceCalls - priorSupplemental.inferenceCalls
                row["actualMobileCalls"] = mobileCalls
                row["actualSupplementalCalls"] = supplementalCalls
                if !(0...12).contains(mobileCalls) || supplementalCalls != 1 {
                    failures.append("per-image-forward-contract:" + input.name + ":" + fixture.id)
                }
                row["elapsedMs"] = NativePromptExperiment.milliseconds(since: started)
                rows.append(row)
                print("PURELINE_NATIVE_COVERAGE_ROW \(String(decoding: try JSONSerialization.data(withJSONObject: row, options: [.sortedKeys]), as: UTF8.self))")
                let mobile = await PurelineMobileCLIPService.shared.snapshot()
                guard mobile.inferenceCalls <= 315 * 12 else { throw NativePromptExperiment.Failure.budget }
            }
            let allowRate = Double(allowCorrect) / Double(input.allow), blockRate = Double(blockCorrect) / Double(input.block)
            if errors != 0 { failures.append(input.name + ":runtime-errors") }
            if incomplete != 0 { failures.append(input.name + ":incomplete-evidence") }
            if allowRate < 0.90 { failures.append(input.name + ":allow-below-90-percent") }
            if blockRate < 0.90 { failures.append(input.name + ":positive-block-below-90-percent") }
            sets.append(["name": input.name, "manifestSHA256": input.manifestSHA256, "rows": rows, "total": rows.count,
                "allowTotal": input.allow, "allowCorrect": allowCorrect, "allowSuccess": allowRate,
                "blockTotal": input.block, "policyBlockCorrect": blockCorrect, "blockSuccess": blockRate,
                "errors": errors, "incompleteDenials": incomplete])
        }
        let mobile = await PurelineMobileCLIPService.shared.snapshot()
        let supplemental = PurelineSupplementalPersonService.shared.snapshot()
        let vendor = await MobileCLIPService.shared.snapshot()
        if !mobile.ready || mobile.modelLoads != 1 || mobile.smokeTests != 1 || mobile.failures != 0 { failures.append("product-mobile-ownership") }
        if supplemental.modelLoads > 1 || supplemental.failures != 0 { failures.append("product-supplemental-ownership") }
        if vendor.state != .notLoaded || vendor.modelLoadCount != 0 { failures.append("vendor-model-loaded") }
        if mobile.inferenceCalls > 315 * 12 || supplemental.inferenceCalls != 315 { failures.append("candidate-forward-contract") }
        let report: [String: Any] = ["schema": 1, "phase": request.phase, "passed": failures.isEmpty,
            "declaredSourceCommit": request.sourceCommit, "sourceManifestSHA256": identity.sourceManifestSHA256,
            "compiledManifestSHA256": identity.compiledManifestSHA256, "bankSHA256": identity.promptBankSHA256,
            "qualifiedV2ReferenceSHA256": Self.referenceSHA,
            "knownFourthReferenceSHA256": "86c2b4914fd61b9067ed3582bae7484107bd1dc97e536098cd12ec377c193f76",
            "newIndependentAccuracySample": false, "all315RowsAreKnownRegressionInputs": true,
            "actualProductInitializer": true, "configurationSHA256": NativePromptExperiment.configurationSHA,
            "preparationMs": prepareMs,
            "mobile": try Self.object(mobile), "supplemental": try Self.object(supplemental),
            "vendorModelLoads": vendor.modelLoadCount, "gateFailures": failures, "sets": sets,
            "labels": "Original labels preserved; later challenges use frozen assistant visual review, not an external blinded human panel",
            "setOverlap": "Original240 and challenge41 overlap and are reported separately; known fourth34 is no longer independent validation",
            "faceOwnershipLimit": "A separately linked face input is not proof of semantic isolation or correct recognition",
            "scope": "Public fixture acceptance on the tested platform; no universal Internet or physical-device claim"]
        try retain(report, name: "Pureline actual native coverage candidate " + request.phase)
        XCTAssertTrue(failures.isEmpty, "Coverage candidate regression failures: \(failures)")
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
    nonisolated private static func isHash(_ value: String) -> Bool { value.count == 64 && value.allSatisfy { "0123456789abcdef".contains($0) } }
    nonisolated private static func object<T: Encodable>(_ value: T) throws -> Any { try JSONSerialization.jsonObject(with: JSONEncoder().encode(value)) }
    private func retain(_ report: [String: Any], name: String) throws {
        let data = try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys])
        let attachment = XCTAttachment(data: data, uniformTypeIdentifier: "public.json")
        attachment.name = name; attachment.lifetime = .keepAlways; add(attachment)
        var summary = report
        if let sets = report["sets"] as? [[String: Any]] { summary["sets"] = sets.map { $0.filter { $0.key != "rows" } } }
        print("PURELINE_NATIVE_COVERAGE_SUMMARY \(String(decoding: try JSONSerialization.data(withJSONObject: summary, options: [.sortedKeys]), as: UTF8.self))")
    }
}
