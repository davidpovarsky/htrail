import CryptoKit
import Foundation
@testable import ImageFilterCore
import XCTest

/// This unchanged harness can run against both the pre-fix and corrected analyzer.
/// The explicitly staged public corpus is never fetched by the test or product.
final class NativeCorpusReplayTests: XCTestCase {
    private struct Corpus: Decodable {
        let schema: Int
        let labels_frozen: Bool
        let sample_count: Int
        let rows: [Row]
    }

    private struct Row: Decodable {
        let id: String
        let path: String
        let sha256: String
        let bytes: Int
        let expected: String
        let category: String
        let mime: String
    }

    func testFrozenPublicCorpusWithUnchangedLocalPolicy() async throws {
        let suppliedRoot = ProcessInfo.processInfo.environment["PURELINE_NATIVE_CORPUS_ROOT"]
        let root = suppliedRoot.map { URL(fileURLWithPath: $0, isDirectory: true) }
            ?? Bundle(for: Self.self).resourceURL!.appendingPathComponent("NativeCoverage20261128", isDirectory: true)
        let manifestURL = root.appendingPathComponent("manifest.json")
        guard FileManager.default.fileExists(atPath: manifestURL.path) else {
            if suppliedRoot != nil {
                XCTFail("Explicit native corpus path does not contain the frozen manifest")
                return
            }
            throw XCTSkip("Opt-in native quality replay requires the 41 public frozen fixtures; no quality acceptance is implied by this skip")
        }
        let manifestData = try Data(contentsOf: manifestURL)
        let corpus = try JSONDecoder().decode(Corpus.self, from: manifestData)
        XCTAssertEqual(corpus.schema, 1)
        XCTAssertTrue(corpus.labels_frozen)
        XCTAssertEqual(corpus.sample_count, 41)
        XCTAssertEqual(corpus.rows.count, corpus.sample_count)
        XCTAssertEqual(Set(corpus.rows.map(\.id)).count, corpus.rows.count)
        guard corpus.schema == 1, corpus.labels_frozen, corpus.rows.count == 41,
              Set(corpus.rows.map(\.id)).count == 41 else { return }

        // Verify the entire set before loading models. A missing or changed fixture
        // is an acquisition failure, never an implicit successful classification.
        for row in corpus.rows {
            XCTAssertTrue(["allow", "block"].contains(row.expected))
            let data = try fixtureData(row, root: root)
            XCTAssertEqual(data.count, row.bytes, row.id)
            XCTAssertEqual(Self.sha256(data), row.sha256, row.id)
            guard data.count == row.bytes, Self.sha256(data) == row.sha256 else { return }
        }

        let configuration = PurelineFilterConfiguration.builtIn
        let configurationData = try configuration.normalizedData()
        let analyzer = DirectImageSafetyAnalyzer()
        await analyzer.apply(configuration: configuration, revisionHash: "native-frozen-corpus")
        let preparationStart = ContinuousClock.now
        _ = try await analyzer.prepareIfNeeded()
        let preparationMs = Self.milliseconds(since: preparationStart)

        var results: [[String: Any]] = []
        var allowTotal = 0, blockTotal = 0, allowCorrect = 0, blockCorrect = 0
        var policyBlockCorrect = 0, incompleteDecisions = 0, errors = 0
        for row in corpus.rows.sorted(by: { $0.id < $1.id }) {
            if row.expected == "allow" { allowTotal += 1 } else { blockTotal += 1 }
            let data = try fixtureData(row, root: root)
            let started = ContinuousClock.now
            var result: [String: Any] = [
                "id": row.id, "sha256": row.sha256, "bytes": data.count,
                "expected": row.expected, "category": row.category, "mime": row.mime
            ]
            do {
                let decision = try await analyzer.classify(imageData: data, mimeType: row.mime)
                let actual = decision.allowed ? "allow" : "block"
                let correct = actual == row.expected
                if correct && row.expected == "allow" { allowCorrect += 1 }
                if correct && row.expected == "block" {
                    blockCorrect += 1
                    if decision.risk != "incomplete-evidence" { policyBlockCorrect += 1 }
                }
                if decision.risk == "incomplete-evidence" { incompleteDecisions += 1 }
                result.merge([
                    "actual": actual, "correct": correct, "risk": decision.risk,
                    "confidence": decision.confidence.isFinite ? decision.confidence : NSNull(),
                    "triggeredClass": decision.triggeredClass ?? NSNull(),
                    "personCount": decision.personCount,
                    "highestWomanScore": decision.highestWomanScore.map(Double.init) ?? NSNull(),
                    "modelsRun": decision.modelsRun, "modelsPrepared": decision.modelsPrepared
                ]) { _, new in new }
                // The old decision has no coverage field. Explicitly allow-listed
                // counters keep this same harness source compatible with both builds.
                if let coverage = Self.coverageCounters(decision) { result["coverage"] = coverage }
            } catch {
                errors += 1
                result["actual"] = "error"
                result["correct"] = false
                result["errorType"] = String(reflecting: type(of: error))
            }
            result["elapsedMs"] = Self.milliseconds(since: started)
            results.append(result)
            let line = try JSONSerialization.data(withJSONObject: result, options: [.sortedKeys])
            print("PURELINE_NATIVE_CORPUS_ROW \(String(decoding: line, as: UTF8.self))")
        }
        let allowSuccess = Double(allowCorrect) / Double(max(1, allowTotal))
        let blockSuccess = Double(blockCorrect) / Double(max(1, blockTotal))
        let report: [String: Any] = [
            "schema": 1, "scope": "Native Direct analyzer; public challenge and regression sample, not universal internet coverage",
            "manifestSHA256": Self.sha256(manifestData), "configurationSHA256": Self.sha256(configurationData),
            "osVersion": ProcessInfo.processInfo.operatingSystemVersionString,
            "preparationMs": preparationMs, "total": results.count,
            "allowTotal": allowTotal, "allowCorrect": allowCorrect, "allowSuccess": allowSuccess,
            "blockTotal": blockTotal, "blockCorrect": blockCorrect, "blockSuccess": blockSuccess,
            "policyBlockCorrect": policyBlockCorrect, "incompleteDecisions": incompleteDecisions,
            "errors": errors, "rows": results
        ]
        let reportData = try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys])
        let attachment = XCTAttachment(data: reportData, uniformTypeIdentifier: "public.json")
        attachment.name = "Pureline native frozen corpus replay"
        attachment.lifetime = .keepAlways
        add(attachment)
        let summary = report.filter { $0.key != "rows" }
        let summaryData = try JSONSerialization.data(withJSONObject: summary, options: [.sortedKeys])
        print("PURELINE_NATIVE_CORPUS_SUMMARY \(String(decoding: summaryData, as: UTF8.self))")
        XCTAssertEqual(errors, 0, "All model/decoder failures remain visible in the receipt")
        XCTAssertGreaterThanOrEqual(allowSuccess, 0.90, "The frozen allow class must independently meet 90 percent")
        XCTAssertGreaterThanOrEqual(blockSuccess, 0.90, "The frozen block class must independently meet 90 percent")
    }

    private func fixtureData(_ row: Row, root: URL) throws -> Data {
        let components = row.path.split(separator: "/", omittingEmptySubsequences: false)
        guard components.count == 2, components[0] == "images", !components[1].isEmpty,
              components.allSatisfy({ $0 != "." && $0 != ".." }), row.bytes > 0,
              row.bytes <= PurelineFilterConfiguration.builtIn.pipeline.maximumImageBytes else {
            throw NSError(domain: "PurelineNativeCorpus", code: 1)
        }
        return try Data(contentsOf: root.appendingPathComponent(row.path))
    }

    private static func coverageCounters(_ decision: DirectImageSafetyDecision) -> [String: Any]? {
        guard let coverage = Mirror(reflecting: decision).children.first(where: { $0.label == "coverage" })?.value else { return nil }
        let fields: Set<String> = [
            "complete", "allowEvidenceComplete", "blockEvidenceSufficient", "personCount", "selectedPersonCount",
            "validCropCount", "mobileClassifiedPersonCount", "nudeClassifiedPersonCount", "facePreservingCropCount",
            "fullImageNudeNetComplete", "personDetectionComplete", "faceGeometryComplete", "reasons"
        ]
        var output: [String: Any] = [:]
        for item in Mirror(reflecting: coverage).children {
            guard let name = item.label, fields.contains(name) else { continue }
            if let value = item.value as? Bool { output[name] = value }
            else if let value = item.value as? Int { output[name] = value }
            else if let value = item.value as? [String] { output[name] = Array(value.prefix(24)) }
        }
        return output
    }

    private static func sha256(_ data: Data) -> String {
        SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }

    private static func milliseconds(since start: ContinuousClock.Instant) -> Double {
        let elapsed = start.duration(to: .now)
        return Double(elapsed.components.seconds) * 1_000 + Double(elapsed.components.attoseconds) / 1e15
    }
}
