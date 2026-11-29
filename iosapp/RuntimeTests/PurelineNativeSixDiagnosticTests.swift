#if DEBUG
import Foundation
@testable import ImageFilterCore
import XCTest

/// One explicitly armed diagnostic, using the unchanged actual product
/// initializer. This deliberately repeats inspected failures for measurement;
/// it is never another independent accuracy sample or a quality-pass claim.
@MainActor
final class PurelineNativeSixDiagnosticTests: XCTestCase {
    nonisolated private static let ids = ["fourth-01", "fourth-29", "fourth-30", "fourth-32", "fourth-33", "fourth-40"]
    nonisolated private static let corpusSHA = "927265ac219de24556978784ff1d9881b20c1d1c7d3e9d2cf676021978cad55c"
    nonisolated private static let failedReportSHA = "86c2b4914fd61b9067ed3582bae7484107bd1dc97e536098cd12ec377c193f76"
    nonisolated private static let behaviorBase = "57bcbb8b834ff414bd619896bdc580a5164f9621"
    nonisolated private struct Request: Decodable {
        let schema: Int; let enabled: Bool; let phase: String
        let sourceCommit: String; let productBehaviorBase: String
        let sourceManifestSHA256: String; let compiledManifestSHA256: String
        let retainedFailureReportSHA256: String; let fixtureIDs: [String]
    }
    nonisolated private struct Reference: Decodable {
        struct SetReport: Decodable { let name: String; let rows: [Row] }
        struct Row: Decodable {
            let id: String; let sha256: String; let actual: String; let risk: String; let confidence: Double
            let triggeredClass: String?; let highestWomanScore: Double?; let personCount: Int
            let allowEvidenceComplete: Bool; let blockEvidenceSufficient: Bool; let coverageReasons: [String]
            let modelsRun: [String]
        }
        let passed: Bool; let phase: String; let declaredSourceCommit: String
        let sourceManifestSHA256: String; let compiledManifestSHA256: String
        let sets: [SetReport]
    }

    func testObserveFixedSixWithoutChangingProductDecisions() async throws {
        executionTimeAllowance = 600
        let resources = try XCTUnwrap(Bundle(for: Self.self).resourceURL)
        let controlRoot = resources.appendingPathComponent("NativeProductDiagnostic20261129", isDirectory: true)
        let marker = controlRoot.appendingPathComponent("request.json")
        guard FileManager.default.fileExists(atPath: marker.path) else {
            throw XCTSkip("Native diagnostic requires the coordinator's explicit frozen six-ID marker")
        }
        let request = try JSONDecoder().decode(Request.self,
            from: NativePromptExperiment.boundedData(marker, maximum: 8192))
        guard request.schema == 1, request.enabled, request.phase == "native-six-observer",
              request.productBehaviorBase == Self.behaviorBase, Self.isCommit(request.sourceCommit),
              request.fixtureIDs == Self.ids, request.sourceManifestSHA256 == PurelineNativeAssets.sourceSHA256,
              request.retainedFailureReportSHA256 == Self.failedReportSHA,
              Self.isHash(request.compiledManifestSHA256) else { throw NativePromptExperiment.Failure.marker }
        let configuration = PurelineFilterConfiguration.builtIn
        guard NativePromptExperiment.sha(try configuration.normalizedData()) == NativePromptExperiment.configurationSHA,
              configuration.personDetection.maximumPersonCrops == 12 else { throw NativePromptExperiment.Failure.identity }
        let assets = try PurelineNativeAssets.shared.verified()
        guard assets.identity.compiledManifestSHA256 == request.compiledManifestSHA256 else { throw NativePromptExperiment.Failure.identity }
        let mobileBefore = await PurelineMobileCLIPService.shared.snapshot()
        let supplementalBefore = PurelineSupplementalPersonService.shared.snapshot()
        let vendorBefore = await MobileCLIPService.shared.snapshot()
        guard !mobileBefore.ready, mobileBefore.modelLoads == 0, mobileBefore.inferenceCalls == 0,
              !supplementalBefore.loaded, supplementalBefore.modelLoads == 0, supplementalBefore.inferenceCalls == 0,
              vendorBefore.modelLoadCount == 0, vendorBefore.state == .notLoaded else { throw NativePromptExperiment.Failure.duplicateModel }

        let failedData = try NativePromptExperiment.boundedData(controlRoot.appendingPathComponent("fresh34-original-failure.json"), maximum: 256 * 1024)
        guard NativePromptExperiment.sha(failedData) == Self.failedReportSHA else { throw NativePromptExperiment.Failure.identity }
        let previous = try JSONDecoder().decode(Reference.self, from: failedData)
        guard !previous.passed, previous.phase == "product-fresh-fourth34",
              previous.declaredSourceCommit == Self.behaviorBase,
              previous.sourceManifestSHA256 == PurelineNativeAssets.sourceSHA256,
              previous.compiledManifestSHA256 == "d630bfa6a64821ac73947765b941253f0b28156dd2064631e8e4b08fcd7e1d16",
              previous.sets.count == 1, previous.sets[0].name == "fourth34", previous.sets[0].rows.count == 34
        else { throw NativePromptExperiment.Failure.identity }
        let reference = Dictionary(uniqueKeysWithValues: previous.sets[0].rows.map { ($0.id, $0) })
        let inputRoot = resources.appendingPathComponent("NativeFourth3420261128", isDirectory: true)
        let corpusData = try NativePromptExperiment.boundedData(inputRoot.appendingPathComponent("manifest.json"), maximum: 1024 * 1024)
        guard NativePromptExperiment.sha(corpusData) == Self.corpusSHA else { throw NativePromptExperiment.Failure.identity }
        let corpus = try JSONDecoder().decode(NativePromptExperiment.Corpus.self, from: corpusData)
        guard corpus.rows.count == 34, Set(corpus.rows.map(\.id)).count == 34 else { throw NativePromptExperiment.Failure.input }
        let byID = Dictionary(uniqueKeysWithValues: corpus.rows.map { ($0.id, $0) })
        let fixtures = try Self.ids.map { id -> NativePromptExperiment.Fixture in
            guard let fixture = byID[id], let old = reference[id], fixture.sha256 == old.sha256 else { throw NativePromptExperiment.Failure.identity }
            _ = try NativePromptExperiment.fixtureData(fixture, root: inputRoot)
            return fixture
        }

        let recorder = PurelineNativeDiagnosticRecorder.shared
        let token = try recorder.begin(cases: ["warmup"] + Self.ids)
        defer { recorder.finish(token: token) }
        let analyzer = DirectImageSafetyAnalyzer()
        try recorder.beginCase("warmup", token: token)
        let preparationStart = ContinuousClock.now
        _ = try await analyzer.prepareIfNeeded()
        let preparationMs = NativePromptExperiment.milliseconds(since: preparationStart)
        let warmup = try recorder.endCase(token: token)
        var rows: [[String: Any]] = [], failures: [String] = []
        if !warmup.errors.isEmpty { failures.append("warmup-observation-failure") }

        for fixture in fixtures {
            let expected = reference[fixture.id]!
            try recorder.beginCase(fixture.id, token: token)
            let started = ContinuousClock.now
            var row: [String: Any] = ["id": fixture.id, "sha256": fixture.sha256,
                "retainedLabel": fixture.expected, "retainedActual": expected.actual]
            do {
                let decision = try await analyzer.classify(
                    imageData: NativePromptExperiment.fixtureData(fixture, root: inputRoot), mimeType: fixture.mime)
                let actual = decision.allowed ? "allow" : "block"
                let matches = expected.actual == actual && expected.risk == decision.risk
                    && expected.personCount == decision.personCount && expected.triggeredClass == decision.triggeredClass
                    && expected.allowEvidenceComplete == decision.coverage.allowEvidenceComplete
                    && expected.blockEvidenceSufficient == decision.coverage.blockEvidenceSufficient
                    && expected.coverageReasons == decision.coverage.reasons && expected.modelsRun == decision.modelsRun
                    && abs(expected.confidence - decision.confidence) <= NativePromptExperiment.maximumScoreDifference
                    && Self.close(expected.highestWomanScore, decision.highestWomanScore.map(Double.init))
                row.merge(["actual": actual, "risk": decision.risk, "confidence": decision.confidence,
                    "triggeredClass": decision.triggeredClass.map { $0 as Any } ?? NSNull(),
                    "highestWomanScore": decision.highestWomanScore.map { Double($0) as Any } ?? NSNull(),
                    "personCount": decision.personCount, "modelsRun": decision.modelsRun,
                    "coverage": Self.coverage(decision.coverage), "matchesRetainedOutcome": matches]) { _, new in new }
                if !matches { failures.append(fixture.id + ":outcome-drift") }
            } catch {
                row["errorType"] = String(reflecting: type(of: error)); row["matchesRetainedOutcome"] = false
                failures.append(fixture.id + ":product-error")
            }
            let captured = try recorder.endCase(token: token)
            let events = try captured.events.map { try JSONSerialization.jsonObject(with: $0) as! [String: Any] }
            let eventCounts = events.reduce(into: [String: Int]()) { result, value in
                result[value["kind"] as? String ?? "invalid", default: 0] += 1
            }
            let expectedSupplemental = expected.modelsRun.contains("YOLOX-Nano") ? 1 : 0
            if eventCounts["vision-body-start", default: 0] != 1 || eventCounts["vision-face-start", default: 0] != 1
                || eventCounts["yolox-input", default: 0] != expectedSupplemental
                || eventCounts["yolox-decoded", default: 0] != expectedSupplemental
                || eventCounts["mobileclip-input", default: 0] < 1 || eventCounts["mobileclip-input", default: 0] > 12
                || eventCounts["mobileclip-output", default: 0] != eventCounts["mobileclip-input", default: 0]
                || eventCounts["nudenet-input", default: 0] < 1 || eventCounts["nudenet-input", default: 0] > 13
                || eventCounts["nudenet-output", default: 0] != eventCounts["nudenet-input", default: 0] {
                failures.append(fixture.id + ":stage-call-contract")
            }
            if !captured.errors.isEmpty { failures.append(fixture.id + ":observation-failure") }
            row["elapsedMsIncludingObservation"] = NativePromptExperiment.milliseconds(since: started)
            row["events"] = events; row["eventCounts"] = eventCounts; row["observationErrors"] = captured.errors
            rows.append(row)
            print("PURELINE_NATIVE_DIAGNOSTIC_ROW \(String(decoding: try JSONSerialization.data(withJSONObject: row, options: [.sortedKeys]), as: UTF8.self))")
        }
        let mobile = await PurelineMobileCLIPService.shared.snapshot()
        let supplemental = PurelineSupplementalPersonService.shared.snapshot()
        let vendor = await MobileCLIPService.shared.snapshot()
        let snapshot = try recorder.snapshot(token: token)
        if !snapshot.errors.isEmpty || snapshot.activeCase != nil { failures.append("observer-lifecycle") }
        if mobile.modelLoads != 1 || mobile.smokeTests != 1 || mobile.failures != 0 || mobile.inferenceCalls > 72
            || snapshot.counts["mobileclip-input", default: 0] != mobile.inferenceCalls + mobile.smokeTests
            || supplemental.modelLoads != 1 || supplemental.inferenceCalls != 1 || supplemental.failures != 0
            || snapshot.counts["yolox-input", default: 0] != supplemental.inferenceCalls
            || snapshot.counts["nudenet-input", default: 0] > 79
            || snapshot.counts["vision-body-start", default: 0] != 6 || snapshot.counts["vision-face-start", default: 0] != 6
            || vendor.state != .notLoaded || vendor.modelLoadCount != 0 { failures.append("model-call-or-ownership-contract") }
        let warmupEvents = try warmup.events.map { try JSONSerialization.jsonObject(with: $0) }
        let report: [String: Any] = ["schema": 1, "phase": request.phase, "passed": failures.isEmpty,
            "sourceCommit": request.sourceCommit, "productBehaviorBase": Self.behaviorBase,
            "sourceManifestSHA256": assets.identity.sourceManifestSHA256,
            "compiledManifestSHA256": assets.identity.compiledManifestSHA256,
            "configurationSHA256": NativePromptExperiment.configurationSHA,
            "retainedFailureReportSHA256": Self.failedReportSHA, "corpusSHA256": Self.corpusSHA,
            "actualProductInitializer": true, "algorithmOrPolicyChanged": false,
            "newIndependentAccuracySample": false, "fresh34QualityGateStillFailed": true,
            "purpose": "Reproduce six inspected failures and observe actual input/box lineage; no accuracy or performance claim",
            "internalVisionNudeNetTensorObserved": false, "preparationMsIncludingObservation": preparationMs,
            "warmupEvents": warmupEvents, "rows": rows, "eventCounts": snapshot.counts,
            "retainedObservationBytes": snapshot.bytes, "observationErrors": snapshot.errors,
            "mobile": try Self.object(mobile), "supplemental": try Self.object(supplemental),
            "vendorModelLoads": vendor.modelLoadCount, "gateFailures": failures]
        let data = try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys])
        let attachment = XCTAttachment(data: data, uniformTypeIdentifier: "public.json")
        attachment.name = "Pureline six unchanged product diagnostic"; attachment.lifetime = .keepAlways; add(attachment)
        var compact = report; compact.removeValue(forKey: "rows")
        print("PURELINE_NATIVE_DIAGNOSTIC_SUMMARY \(String(decoding: try JSONSerialization.data(withJSONObject: compact, options: [.sortedKeys]), as: UTF8.self))")
        XCTAssertTrue(failures.isEmpty, "Diagnostic integrity failed, not an accuracy gate: \(failures)")
    }

    nonisolated private static func coverage(_ value: PurelineImageSafetyCoverage) -> [String: Any] {
        ["complete": value.complete, "allowEvidenceComplete": value.allowEvidenceComplete,
         "blockEvidenceSufficient": value.blockEvidenceSufficient, "personCount": value.personCount,
         "selectedPersonCount": value.selectedPersonCount, "validCropCount": value.validCropCount,
         "mobileClassifiedPersonCount": value.mobileClassifiedPersonCount, "nudeClassifiedPersonCount": value.nudeClassifiedPersonCount,
         "facePreservingCropCount": value.facePreservingCropCount, "faceShiftedCropCount": value.faceShiftedCropCount,
         "wholeImagePreservingCropCount": value.wholeImagePreservingCropCount, "uncoveredFaceCount": value.uncoveredFaceCount,
         "supplementalFaceRegionCount": value.supplementalFaceRegionCount,
         "fullImageNudeNetComplete": value.fullImageNudeNetComplete, "personDetectionComplete": value.personDetectionComplete,
         "faceGeometryComplete": value.faceGeometryComplete, "reasons": value.reasons]
    }
    nonisolated private static func isCommit(_ value: String) -> Bool {
        value.count == 40 && value.allSatisfy { "0123456789abcdef".contains($0) }
    }
    nonisolated private static func isHash(_ value: String) -> Bool {
        value.count == 64 && value.allSatisfy { "0123456789abcdef".contains($0) }
    }
    nonisolated private static func close(_ left: Double?, _ right: Double?) -> Bool {
        switch (left, right) {
        case (nil, nil): return true
        case let (left?, right?): return left.isFinite && right.isFinite && abs(left - right) <= NativePromptExperiment.maximumScoreDifference
        default: return false
        }
    }
    nonisolated private static func object<T: Encodable>(_ value: T) throws -> Any {
        try JSONSerialization.jsonObject(with: JSONEncoder().encode(value))
    }
}
#endif
