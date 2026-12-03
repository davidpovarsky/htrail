import Foundation
@testable import ImageFilterCore
import XCTest

@MainActor
final class NativePromptBankParityTests: XCTestCase {
    private var experimentRoot: URL {
        Bundle(for: Self.self).resourceURL!.appendingPathComponent("NativePromptExperiment20261128", isDirectory: true)
    }

    func testOriginalBankMatchesArchivedVendor() async throws {
        executionTimeAllowance = 120
        guard let request = try NativePromptExperiment.request(root: experimentRoot, phase: "baseline-parity") else {
            throw XCTSkip("Opt-in baseline-bank parity is absent; the experimental bank has no native qualification")
        }
        let reference = try NativePromptExperiment.reference(root: experimentRoot)
        let environment = try NativePromptExperiment.verifyEnvironment(reference: reference)
        let resources = try NativePromptExperiment.verifyResources(reference: reference)
        let corpusRoot = Bundle(for: Self.self).resourceURL!.appendingPathComponent("NativeCoverage20261128", isDirectory: true)
        let manifest = try NativePromptExperiment.boundedData(corpusRoot.appendingPathComponent("manifest.json"), maximum: 128 * 1024)
        guard NativePromptExperiment.sha(manifest) == NativePromptExperiment.challengeSHA else { throw NativePromptExperiment.Failure.identity }
        let corpus = try JSONDecoder().decode(NativePromptExperiment.Corpus.self, from: manifest)
        let fixtures = corpus.rows.filter { NativePromptExperiment.referenceIDs.contains($0.id) }.sorted { $0.id < $1.id }
        guard corpus.rows.count == 41, fixtures.count == 12,
              Set(fixtures.map(\.id)) == NativePromptExperiment.referenceIDs else { throw NativePromptExperiment.Failure.input }
        for fixture in fixtures {
            _ = try NativePromptExperiment.fixtureData(fixture, root: corpusRoot)
            guard let row = reference.rows.first(where: { $0.id == fixture.id }),
                  row.sourceSHA256 == fixture.sha256, row.expected == fixture.expected else { throw NativePromptExperiment.Failure.identity }
        }
        let configuration = PurelineFilterConfiguration.builtIn
        guard NativePromptExperiment.sha(try configuration.normalizedData()) == NativePromptExperiment.configurationSHA,
              let bankURL = Bundle.main.url(forResource: "MobileCLIP2S2PromptEmbeddings", withExtension: "json") else {
            throw NativePromptExperiment.Failure.identity
        }
        let bank = try NativePromptExperiment.Bank(data: NativePromptExperiment.boundedData(bankURL, maximum: 64 * 1024), kind: .original)
        let vendorBefore = await MobileCLIPService.shared.snapshot()
        guard vendorBefore.state == .notLoaded, !vendorBefore.imageEncoderLoaded, vendorBefore.modelLoadCount == 0 else {
            throw NativePromptExperiment.Failure.duplicateModel
        }
        let classifier = NativePromptTestClassifier(bank: bank, maximumCalls: 14)
        // Replace both closures before analyzer construction/model preparation.
        // All detector, crop, face and NudeNet closures retain their live values.
        var driver = PurelineNativeInferenceDriver.live()
        // Preserve this historical bank-only control after product promotion.
        driver.detectSupplementalPeople = nil
        driver.supplementalModelName = nil
        driver.prepareMobile = { try await classifier.prepare() }
        driver.classifyMobile = { try await classifier.classify($0) }
        let analyzer = DirectImageSafetyAnalyzer(driver: driver)
        await analyzer.apply(configuration: configuration, revisionHash: "test-only-original-bank-parity")
        _ = try await analyzer.prepareIfNeeded()

        var rows: [[String: Any]] = []; var failures: [String] = []; var worst = 0.0; var sampleCount = 0
        for fixture in fixtures {
            let expected = reference.rows.first { $0.id == fixture.id }!
            let expectedSamples = expected.events.filter { $0.kind == "mobile-result" }
            var row: [String: Any] = ["id": fixture.id, "sourceSHA256": fixture.sha256, "expected": fixture.expected]
            var mismatches: [String] = []
            do {
                let decision = try await analyzer.classify(imageData: NativePromptExperiment.fixtureData(fixture, root: corpusRoot), mimeType: fixture.mime)
                let samples = await classifier.takeSamples(); sampleCount += samples.count
                if samples.count != expectedSamples.count { mismatches.append("mobile-crop-count") }
                for (index, pair) in zip(samples, expectedSamples).enumerated() {
                    let (actual, previous) = pair
                    if actual.crop != previous.crop { mismatches.append("crop-geometry-or-source-\(index)") }
                    if actual.inputSHA256 != previous.input?.sha256 { mismatches.append("actual-input-hash-\(index)") }
                    if actual.predictedClass != previous.predictedClass { mismatches.append("predicted-class-\(index)") }
                    guard actual.scores.count == 4, let scores = previous.scores,
                          NativePromptExperiment.classes.allSatisfy({ scores[$0]?.isFinite == true }) else {
                        mismatches.append("missing-score-\(index)"); continue
                    }
                    for (position, name) in NativePromptExperiment.classes.enumerated() {
                        let difference = abs(Double(actual.scores[position]) - scores[name]!)
                        if !difference.isFinite { mismatches.append("nonfinite-score-\(index)-\(name)") }
                        else {
                            worst = max(worst, difference)
                            if difference > NativePromptExperiment.maximumScoreDifference { mismatches.append("score-tolerance-\(index)-\(name)") }
                        }
                    }
                }
                if decision.allowed != expected.allowed || decision.risk != expected.risk
                    || decision.triggeredClass != expected.triggeredClass || decision.personCount != expected.personCount
                    || decision.coverage.complete != expected.coverageComplete || decision.coverage.reasons != expected.coverageReasons {
                    mismatches.append("full-pipeline-decision")
                }
                let confidenceDifference = abs(decision.confidence - expected.confidence)
                if !decision.confidence.isFinite || !confidenceDifference.isFinite
                    || confidenceDifference > NativePromptExperiment.maximumScoreDifference {
                    mismatches.append("decision-confidence")
                }
                row.merge(["allowed": decision.allowed, "risk": decision.risk, "personCount": decision.personCount,
                    "confidence": decision.confidence.isFinite ? decision.confidence as Any : NSNull(),
                    "referenceConfidence": expected.confidence,
                    "decisionConfidenceDifference": confidenceDifference.isFinite ? confidenceDifference as Any : NSNull(),
                    "coverageComplete": decision.coverage.complete, "coverageReasons": decision.coverage.reasons,
                    "samples": try JSONSerialization.jsonObject(with: JSONEncoder().encode(samples))]) { _, new in new }
            } catch {
                _ = await classifier.takeSamples()
                mismatches.append("runtime-error")
                row["errorType"] = String(reflecting: type(of: error))
            }
            row["mismatches"] = mismatches
            failures += mismatches.map { fixture.id + ":" + $0 }; rows.append(row)
            print("PURELINE_NATIVE_PROMPT_PARITY_ROW \(String(decoding: try JSONSerialization.data(withJSONObject: row, options: [.sortedKeys]), as: UTF8.self))")
        }
        let vendorAfter = await MobileCLIPService.shared.snapshot()
        let loadCount = await classifier.modelLoadCount, calls = await classifier.inferenceCount
        let smokeCalls = await classifier.smokeTestCount, budgetFailures = await classifier.budgetFailures
        if vendorAfter.state != .notLoaded || vendorAfter.imageEncoderLoaded || vendorAfter.modelLoadCount != 0 { failures.append("vendor-model-loaded") }
        if loadCount != 1 || smokeCalls != 1 || budgetFailures != 0 { failures.append("adapter-model-ownership") }
        if sampleCount != 14 || calls != 14 { failures.append("all-fourteen-crops-required") }
        let report: [String: Any] = ["schema": 1, "phase": "baseline-parity", "passed": failures.isEmpty,
            "scope": "Test-only CPU_ONLY Mobile adapter against archived actual Vendor full-pipeline evidence",
            "declaredSourceCommit": request.sourceCommit, "referenceSourceCommit": reference.summary.declaredSourceCommit,
            "referenceSHA256": NativePromptExperiment.referenceSHA,
            "configurationSHA256": NativePromptExperiment.configurationSHA, "manifestSHA256": NativePromptExperiment.challengeSHA,
            "bankKind": bank.kind.rawValue, "bankSHA256": bank.sha256, "promptIdentity": bank.identity,
            "environment": environment, "modelResources": try JSONSerialization.jsonObject(with: JSONEncoder().encode(resources)),
            "scoreTolerance": NativePromptExperiment.maximumScoreDifference, "maximumAbsoluteScoreDifference": worst,
            "fixtureCount": rows.count, "mobileSamples": sampleCount, "inferenceCalls": calls,
            "smokeTestCalls": smokeCalls, "testModelLoads": loadCount, "vendorModelLoads": vendorAfter.modelLoadCount,
            "budgetFailures": budgetFailures, "failures": failures, "rows": rows]
        let attachment = XCTAttachment(data: try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys]),
            uniformTypeIdentifier: "public.json")
        attachment.name = "Pureline native original-bank adapter parity"; attachment.lifetime = .keepAlways; add(attachment)
        print("PURELINE_NATIVE_PROMPT_PARITY_SUMMARY \(String(decoding: try JSONSerialization.data(withJSONObject: report.filter { $0.key != "rows" }, options: [.sortedKeys]), as: UTF8.self))")
        XCTAssertTrue(failures.isEmpty, "All fixed inputs, crop sequence, four scores and full-pipeline decisions must match: \(failures)")
        XCTAssertEqual(rows.count, 12)
    }

    func testExperimentalBytesCannotMasqueradeAsOriginalBank() throws {
        guard try NativePromptExperiment.request(root: experimentRoot, phase: "baseline-parity") != nil else {
            throw XCTSkip("Opt-in test bank resource is absent")
        }
        let data = try NativePromptExperiment.boundedData(experimentRoot.appendingPathComponent("ExperimentalBalancedDomainPromptEmbeddings.json"), maximum: 64 * 1024)
        let candidate = try NativePromptExperiment.Bank(data: data, kind: .experimental)
        XCTAssertEqual(candidate.identity, NativePromptExperiment.experimentalIdentity)
        XCTAssertNotEqual(candidate.identity, MobileCLIPPromptConfiguration.configurationHash)
        XCTAssertThrowsError(try NativePromptExperiment.Bank(data: data, kind: .original))
        var altered = data; altered[altered.startIndex] ^= 1
        XCTAssertThrowsError(try NativePromptExperiment.Bank(data: altered, kind: .experimental))
    }
}
