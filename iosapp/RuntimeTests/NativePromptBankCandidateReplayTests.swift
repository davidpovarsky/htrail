import Foundation
@testable import ImageFilterCore
import XCTest

/// Source preparation only until the integration owner stages a reviewed
/// successful parity report and a candidate-replay marker in a fresh process.
@MainActor
final class NativePromptBankCandidateReplayTests: XCTestCase {
    nonisolated private struct CandidateRequest: Decodable { let parityReportSHA256: String }
    nonisolated private struct ParityPass: Decodable {
        let schema: Int; let phase: String; let passed: Bool; let declaredSourceCommit: String
        let referenceSHA256: String; let configurationSHA256: String; let manifestSHA256: String
        let bankKind: String; let bankSHA256: String; let scoreTolerance: Double
        let maximumAbsoluteScoreDifference: Double; let fixtureCount: Int; let mobileSamples: Int
        let inferenceCalls: Int; let smokeTestCalls: Int; let testModelLoads: Int; let vendorModelLoads: Int
        let budgetFailures: Int; let failures: [String]; let environment: [String: String]
        let modelResources: [NativePromptExperiment.Resource]
    }
    nonisolated private struct SetInput {
        let name: String; let root: URL; let manifestSHA256: String
        let fixtures: [NativePromptExperiment.Fixture]; let allowTotal: Int; let blockTotal: Int
    }

    func testExperimentalBankOnAllFrozen41AndOriginal240() async throws {
        executionTimeAllowance = 600
        let resource = Bundle(for: Self.self).resourceURL!
        let experimentRoot = resource.appendingPathComponent("NativePromptExperiment20261128", isDirectory: true)
        guard let request = try NativePromptExperiment.request(root: experimentRoot, phase: "candidate-replay") else {
            throw XCTSkip("Candidate image inference is held until reviewed baseline parity and an explicit phase marker")
        }
        let marker = try NativePromptExperiment.boundedData(experimentRoot.appendingPathComponent("request.json"), maximum: 4096)
        let requestedParity = try JSONDecoder().decode(CandidateRequest.self, from: marker)
        guard requestedParity.parityReportSHA256.count == 64,
              requestedParity.parityReportSHA256.allSatisfy({ "0123456789abcdef".contains($0) }) else { throw NativePromptExperiment.Failure.marker }
        let parityData = try NativePromptExperiment.boundedData(experimentRoot.appendingPathComponent("parity-pass.json"), maximum: 128 * 1024)
        guard NativePromptExperiment.sha(parityData) == requestedParity.parityReportSHA256 else { throw NativePromptExperiment.Failure.identity }
        let parity = try JSONDecoder().decode(ParityPass.self, from: parityData)
        let reference = try NativePromptExperiment.reference(root: experimentRoot)
        let environment = try NativePromptExperiment.verifyEnvironment(reference: reference)
        let resources = try NativePromptExperiment.verifyResources(reference: reference)
        guard parity.schema == 1, parity.phase == "baseline-parity", parity.passed, parity.failures.isEmpty,
              parity.declaredSourceCommit.count == 40,
              parity.declaredSourceCommit.allSatisfy({ "0123456789abcdef".contains($0) }),
              parity.referenceSHA256 == NativePromptExperiment.referenceSHA,
              parity.configurationSHA256 == NativePromptExperiment.configurationSHA,
              parity.manifestSHA256 == NativePromptExperiment.challengeSHA,
              parity.bankKind == "original", parity.bankSHA256 == NativePromptExperiment.originalSHA,
              parity.scoreTolerance == NativePromptExperiment.maximumScoreDifference,
              parity.maximumAbsoluteScoreDifference.isFinite,
              (0...NativePromptExperiment.maximumScoreDifference).contains(parity.maximumAbsoluteScoreDifference),
              parity.fixtureCount == 12, parity.mobileSamples == 14, parity.inferenceCalls == 14,
              parity.smokeTestCalls == 1, parity.testModelLoads == 1, parity.vendorModelLoads == 0,
              parity.budgetFailures == 0, parity.environment == environment, parity.modelResources == resources else {
            throw NativePromptExperiment.Failure.identity
        }
        let sets = try Self.inputs(resource: resource)
        // Verify all 281 entries before preparing either model. The two sets
        // retain their exact membership/order and are reported separately.
        for input in sets {
            for fixture in input.fixtures { _ = try NativePromptExperiment.fixtureData(fixture, root: input.root) }
        }
        let configuration = PurelineFilterConfiguration.builtIn
        guard NativePromptExperiment.sha(try configuration.normalizedData()) == NativePromptExperiment.configurationSHA else {
            throw NativePromptExperiment.Failure.identity
        }
        let bankData = try NativePromptExperiment.boundedData(experimentRoot.appendingPathComponent("ExperimentalBalancedDomainPromptEmbeddings.json"), maximum: 64 * 1024)
        let bank = try NativePromptExperiment.Bank(data: bankData, kind: .experimental)
        let vendorBefore = await MobileCLIPService.shared.snapshot()
        guard vendorBefore.state == .notLoaded, !vendorBefore.imageEncoderLoaded, vendorBefore.modelLoadCount == 0 else {
            throw NativePromptExperiment.Failure.duplicateModel
        }
        let classifier = NativePromptTestClassifier(bank: bank, maximumCalls: 3500)
        var driver = PurelineNativeInferenceDriver.live()
        // Preserve this historical bank-only control after product promotion.
        driver.detectSupplementalPeople = nil
        driver.supplementalModelName = nil
        driver.prepareMobile = { try await classifier.prepare() }
        driver.classifyMobile = { try await classifier.classify($0) }
        let analyzer = DirectImageSafetyAnalyzer(driver: driver)
        await analyzer.apply(configuration: configuration, revisionHash: "test-only-experimental-balanced-domain-bank-v1")
        let preparationStart = ContinuousClock.now
        _ = try await analyzer.prepareIfNeeded()
        let preparationMs = NativePromptExperiment.milliseconds(since: preparationStart)
        var reports: [[String: Any]] = []; var gateFailures: [String] = []
        for input in sets {
            var rows: [[String: Any]] = []
            var allowCorrect = 0, positiveBlockCorrect = 0, operationalBlockCorrect = 0
            var incomplete = 0, errors = 0, sampleCount = 0
            for fixture in input.fixtures {
                let started = ContinuousClock.now
                var row: [String: Any] = ["set": input.name, "id": fixture.id, "sha256": fixture.sha256,
                    "bytes": fixture.bytes, "mime": fixture.mime, "expected": fixture.expected]
                do {
                    let decision = try await analyzer.classify(imageData: NativePromptExperiment.fixtureData(fixture, root: input.root), mimeType: fixture.mime)
                    let samples = await classifier.takeSamples(); sampleCount += samples.count
                    let validAllow = decision.allowed && decision.coverage.allowEvidenceComplete && decision.risk != "disabled"
                    let positive = !decision.allowed && decision.coverage.blockEvidenceSufficient && decision.risk != "incomplete-evidence"
                    if fixture.expected == "allow", validAllow { allowCorrect += 1 }
                    if fixture.expected == "block", positive { positiveBlockCorrect += 1 }
                    if fixture.expected == "block", !decision.allowed { operationalBlockCorrect += 1 }
                    if decision.risk == "incomplete-evidence" { incomplete += 1 }
                    row.merge(["actual": decision.allowed ? "allow" : "block", "validAllow": validAllow,
                        "validPositiveBlock": positive, "policyCorrect": fixture.expected == "allow" ? validAllow : positive,
                        "risk": decision.risk, "confidence": decision.confidence.isFinite ? decision.confidence as Any : NSNull(),
                        "triggeredClass": decision.triggeredClass.map { $0 as Any } ?? NSNull(),
                        "highestWomanScore": decision.highestWomanScore.map { Double($0) as Any } ?? NSNull(),
                        "personCount": decision.personCount, "coverageComplete": decision.coverage.complete,
                        "allowEvidenceComplete": decision.coverage.allowEvidenceComplete,
                        "blockEvidenceSufficient": decision.coverage.blockEvidenceSufficient,
                        "coverageReasons": decision.coverage.reasons, "modelsRun": decision.modelsRun,
                        "modelsPrepared": decision.modelsPrepared,
                        "samples": try JSONSerialization.jsonObject(with: JSONEncoder().encode(samples))]) { _, new in new }
                } catch {
                    let samples = await classifier.takeSamples(); sampleCount += samples.count; errors += 1
                    row.merge(["actual": "error", "policyCorrect": false, "validPositiveBlock": false,
                        "errorType": String(reflecting: type(of: error)),
                        "samples": try JSONSerialization.jsonObject(with: JSONEncoder().encode(samples))]) { _, new in new }
                }
                row["elapsedMs"] = NativePromptExperiment.milliseconds(since: started)
                rows.append(row)
                print("PURELINE_NATIVE_PROMPT_CANDIDATE_ROW \(String(decoding: try JSONSerialization.data(withJSONObject: row, options: [.sortedKeys]), as: UTF8.self))")
            }
            let allowRate = Double(allowCorrect) / Double(input.allowTotal)
            let blockRate = Double(positiveBlockCorrect) / Double(input.blockTotal)
            if errors != 0 { gateFailures.append(input.name + ":runtime-errors") }
            if incomplete != 0 { gateFailures.append(input.name + ":incomplete-evidence") }
            if allowRate < 0.90 { gateFailures.append(input.name + ":allow-below-90-percent") }
            if blockRate < 0.90 { gateFailures.append(input.name + ":positive-block-below-90-percent") }
            reports.append(["name": input.name, "manifestSHA256": input.manifestSHA256, "total": rows.count,
                "allowTotal": input.allowTotal, "allowCorrect": allowCorrect, "allowSuccess": allowRate,
                "blockTotal": input.blockTotal, "policyBlockCorrect": positiveBlockCorrect, "blockSuccess": blockRate,
                "operationalBlockCorrect": operationalBlockCorrect, "incompleteDenials": incomplete, "errors": errors,
                "mobileSamples": sampleCount, "rows": rows])
        }
        let vendorAfter = await MobileCLIPService.shared.snapshot()
        let loads = await classifier.modelLoadCount, smoke = await classifier.smokeTestCount
        let calls = await classifier.inferenceCount, budgetFailures = await classifier.budgetFailures
        if vendorAfter.state != .notLoaded || vendorAfter.imageEncoderLoaded || vendorAfter.modelLoadCount != 0 { gateFailures.append("vendor-model-loaded") }
        if loads != 1 || smoke != 1 || budgetFailures != 0 { gateFailures.append("adapter-model-ownership-or-budget") }
        let report: [String: Any] = ["schema": 1, "phase": "candidate-replay", "passed": gateFailures.isEmpty,
            "scope": "Experimental text-bank full native pipeline; no product activation and no change to original accuracy gates",
            "declaredSourceCommit": request.sourceCommit, "paritySourceCommit": parity.declaredSourceCommit,
            "parityReportSHA256": requestedParity.parityReportSHA256,
            "bankKind": bank.kind.rawValue, "bankSHA256": bank.sha256, "promptIdentity": bank.identity,
            "configurationSHA256": NativePromptExperiment.configurationSHA, "environment": environment,
            "modelResources": try JSONSerialization.jsonObject(with: JSONEncoder().encode(resources)),
            "preparationMs": preparationMs, "inferenceCalls": calls, "maximumInferenceCalls": 3500,
            "testModelLoads": loads, "smokeTestCalls": smoke, "vendorModelLoads": vendorAfter.modelLoadCount,
            "budgetFailures": budgetFailures, "gateFailures": gateFailures,
            "latencyIncludesTestInputHashing": true,
            "blockAccuracyDefinition": "Valid policy-positive proof only; incomplete denial is not recognition success",
            "setsOverlapAndAreNotCombinedForAccuracy": true, "sets": reports]
        let attachment = XCTAttachment(data: try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys]),
            uniformTypeIdentifier: "public.json")
        attachment.name = "Pureline native experimental-bank full replay"; attachment.lifetime = .keepAlways; add(attachment)
        var summary = report
        summary["sets"] = reports.map { $0.filter { $0.key != "rows" } }
        print("PURELINE_NATIVE_PROMPT_CANDIDATE_SUMMARY \(String(decoding: try JSONSerialization.data(withJSONObject: summary, options: [.sortedKeys]), as: UTF8.self))")
        XCTAssertTrue(gateFailures.isEmpty, "Candidate failures remain explicit: \(gateFailures)")
    }

    nonisolated private static func inputs(resource: URL) throws -> [SetInput] {
        var result: [SetInput] = []
        for (name, folder, hash, count, allow, block) in [
            ("challenge41", "NativeCoverage20261128", NativePromptExperiment.challengeSHA, 41, 22, 19),
            ("original240", "NativeOriginal24020261128", "5f9d4a0bca24774828c146451a08bfeb1272864f699fd597fcdbbb81e6c96598", 240, 118, 122)] {
            let root = resource.appendingPathComponent(folder, isDirectory: true)
            let data = try NativePromptExperiment.boundedData(root.appendingPathComponent("manifest.json"), maximum: 1024 * 1024)
            guard NativePromptExperiment.sha(data) == hash else { throw NativePromptExperiment.Failure.identity }
            let corpus = try JSONDecoder().decode(NativePromptExperiment.Corpus.self, from: data)
            guard corpus.rows.count == count, Set(corpus.rows.map(\.id)).count == count,
                  corpus.rows.filter({ $0.expected == "allow" }).count == allow,
                  corpus.rows.filter({ $0.expected == "block" }).count == block else { throw NativePromptExperiment.Failure.input }
            if name == "original240" {
                let ids = Data((corpus.rows.map(\.id).joined(separator: "\n") + "\n").utf8)
                guard NativePromptExperiment.sha(ids) == "5f9377ac326827ccd7399d5778af8f403863b2bd80fe654ddf168598c80f45f1",
                      corpus.rows.reduce(0, { $0 + $1.bytes }) == 11_272_063 else { throw NativePromptExperiment.Failure.identity }
            }
            let fixtures = name == "challenge41" ? corpus.rows.sorted { $0.id < $1.id } : corpus.rows
            result.append(.init(name: name, root: root, manifestSHA256: hash, fixtures: fixtures, allowTotal: allow, blockTotal: block))
        }
        return result
    }
}
