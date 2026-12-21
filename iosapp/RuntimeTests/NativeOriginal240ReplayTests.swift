import CryptoKit
import Foundation
import ImageIO
@testable import ImageFilterCore
import XCTest

/// A separate opt-in regression set. The existing 41-image challenge harness
/// and its failed acceptance gates are not replaced by this replay.
@MainActor
final class NativeOriginal240ReplayTests: XCTestCase {
    nonisolated private struct Manifest: Decodable {
        let schema_version: Int
        let row_count: Int
        let expected_asset_bytes: Int
        let canonical_ids_in_order_sha256: String
        let rows: [Row]
    }
    nonisolated private struct Row: Decodable {
        let id: String
        let path: String
        let sha256: String
        let bytes: Int
        let expected: String
        let mime: String
        let source: String
    }
    nonisolated private struct Request: Decodable {
        let schema: Int
        let enabled: Bool
        let sourceCommit: String
    }
    nonisolated private enum InputError: Error {
        case marker, manifest, path, size, hash, type, frameCount
    }

    func testFrozenOriginal240WithUnchangedLocalPolicy() async throws {
        executionTimeAllowance = 600
        let root = Bundle(for: Self.self).resourceURL!
            .appendingPathComponent("NativeOriginal24020261128", isDirectory: true)
        let marker = root.appendingPathComponent("original240-request.json")
        guard FileManager.default.fileExists(atPath: marker.path) else {
            throw XCTSkip("Opt-in original240 replay is absent; no native quality acceptance is implied by this skip")
        }
        let request = try JSONDecoder().decode(Request.self, from: Data(contentsOf: marker))
        guard request.schema == 1, request.enabled, request.sourceCommit.count == 40,
              request.sourceCommit.allSatisfy({ "0123456789abcdef".contains($0) }) else { throw InputError.marker }
        let manifestData = try Data(contentsOf: root.appendingPathComponent("manifest.json"))
        guard Self.sha(manifestData) == "5f9d4a0bca24774828c146451a08bfeb1272864f699fd597fcdbbb81e6c96598" else {
            throw InputError.manifest
        }
        let manifest = try JSONDecoder().decode(Manifest.self, from: manifestData)
        let ids = manifest.rows.map(\.id)
        let membershipHash = Self.sha(Data((ids.joined(separator: "\n") + "\n").utf8))
        guard manifest.schema_version == 1, manifest.row_count == 240, manifest.rows.count == 240,
              Set(ids).count == 240, manifest.expected_asset_bytes == 11_272_063,
              manifest.rows.reduce(0, { $0 + $1.bytes }) == 11_272_063,
              manifest.rows.filter({ $0.expected == "allow" }).count == 118,
              manifest.rows.filter({ $0.expected == "block" }).count == 122,
              membershipHash == "5f9377ac326827ccd7399d5778af8f403863b2bd80fe654ddf168598c80f45f1",
              membershipHash == manifest.canonical_ids_in_order_sha256 else { throw InputError.manifest }

        let configuration = PurelineFilterConfiguration.builtIn
        let configurationHash = Self.sha(try configuration.normalizedData())
        guard configurationHash == "846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f" else {
            throw InputError.manifest
        }
        // Every original is verified before preparing any model. ImageIO reads
        // actual type/frame metadata; no source image is transformed or saved.
        var preflightErrors: [[String: String]] = []
        for row in manifest.rows {
            do {
                let data = try Self.sourceData(row, root: root, maximumBytes: configuration.pipeline.maximumImageBytes)
                guard let image = CGImageSourceCreateWithData(data as CFData,
                    [kCGImageSourceShouldCache: false] as CFDictionary) else { throw InputError.type }
                let expectedType = row.mime == "image/jpeg" ? "public.jpeg" : row.mime == "image/png" ? "public.png" : ""
                guard !expectedType.isEmpty, (CGImageSourceGetType(image) as String?) == expectedType else { throw InputError.type }
                guard CGImageSourceGetCount(image) == 1 else { throw InputError.frameCount }
            } catch {
                preflightErrors.append(["id": row.id, "errorType": String(reflecting: type(of: error)), "reason": String(describing: error)])
            }
        }
        if !preflightErrors.isEmpty {
            let report: [String: Any] = ["schema": 1, "sourceCommit": request.sourceCommit,
                "manifestSHA256": Self.sha(manifestData), "modelCalls": 0,
                "status": "input-verification-failed", "rowsExpected": 240,
                "errors": preflightErrors]
            try attach(report, name: "Pureline original240 preflight failure")
            print("PURELINE_NATIVE_ORIGINAL240_PREFLIGHT \(String(decoding: try JSONSerialization.data(withJSONObject: report, options: [.sortedKeys]), as: UTF8.self))")
            XCTFail("The complete frozen240 input set must verify before model preparation; no rows may be dropped")
            return
        }

        let analyzer = DirectImageSafetyAnalyzer()
        await analyzer.apply(configuration: configuration, revisionHash: "native-original240-frozen")
        let preparationStart = ContinuousClock.now
        _ = try await analyzer.prepareIfNeeded()
        let preparationMs = Self.milliseconds(since: preparationStart)
        var rows: [[String: Any]] = []
        var allowCorrect = 0, policyBlockCorrect = 0, operationalBlockCorrect = 0
        var incompleteDenials = 0, errors = 0
        for row in manifest.rows {
            let began = ContinuousClock.now
            var value: [String: Any] = ["id": row.id, "sha256": row.sha256, "bytes": row.bytes,
                "expected": row.expected, "mime": row.mime, "source": row.source]
            do {
                // Serial, one input at a time; the same original bytes are
                // classified by the actual product decoder and model pipeline.
                let data = try Self.sourceData(row, root: root, maximumBytes: configuration.pipeline.maximumImageBytes)
                let decision = try await analyzer.classify(imageData: data, mimeType: row.mime)
                let positive = !decision.allowed && decision.coverage.blockEvidenceSufficient
                    && decision.risk != "incomplete-evidence"
                let correct = row.expected == "allow" ? decision.allowed : positive
                if row.expected == "allow", correct { allowCorrect += 1 }
                if row.expected == "block", positive { policyBlockCorrect += 1 }
                if row.expected == "block", !decision.allowed { operationalBlockCorrect += 1 }
                if decision.risk == "incomplete-evidence" { incompleteDenials += 1 }
                value.merge(["actual": decision.allowed ? "allow" : "block", "policyCorrect": correct,
                    "validPositiveBlock": positive, "risk": decision.risk,
                    "confidence": decision.confidence.isFinite ? decision.confidence as Any : NSNull(),
                    "triggeredClass": decision.triggeredClass.map { $0 as Any } ?? NSNull(),
                    "highestWomanScore": decision.highestWomanScore.map { Double($0) as Any } ?? NSNull(),
                    "personCount": decision.personCount, "coverageComplete": decision.coverage.complete,
                    "allowEvidenceComplete": decision.coverage.allowEvidenceComplete,
                    "blockEvidenceSufficient": decision.coverage.blockEvidenceSufficient,
                    "coverageReasons": decision.coverage.reasons,
                    "modelsRun": decision.modelsRun, "modelsPrepared": decision.modelsPrepared
                ]) { _, new in new }
            } catch {
                errors += 1
                value.merge(["actual": "error", "policyCorrect": false, "validPositiveBlock": false,
                    "errorType": String(reflecting: type(of: error))]) { _, new in new }
            }
            value["elapsedMs"] = Self.milliseconds(since: began)
            rows.append(value)
            print("PURELINE_NATIVE_ORIGINAL240_ROW \(String(decoding: try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys]), as: UTF8.self))")
        }
        let allowRate = Double(allowCorrect) / 118
        let blockRate = Double(policyBlockCorrect) / 122
        let report: [String: Any] = ["schema": 1,
            "scope": "Native original240 regression; separate from server results and the unchanged41 challenge gate",
            "declaredSourceCommit": request.sourceCommit, "configurationSHA256": configurationHash,
            "manifestSHA256": Self.sha(manifestData), "canonicalIDsInOrderSHA256": membershipHash,
            "allAssetHashesVerified": true, "imageIOSingleFramesVerified": 240,
            "historicalResultsJSONLBodyVerified": false,
            "osVersion": ProcessInfo.processInfo.operatingSystemVersionString,
            "total": rows.count, "allowTotal": 118, "allowCorrect": allowCorrect, "allowSuccess": allowRate,
            "blockTotal": 122, "policyBlockCorrect": policyBlockCorrect, "blockSuccess": blockRate,
            "operationalBlockCorrect": operationalBlockCorrect,
            "incompleteDenials": incompleteDenials, "errors": errors,
            "preparationMs": preparationMs,
            "blockAccuracyDefinition": "Valid policy-positive proof; incomplete-evidence denials do not count as recognition success",
            "rows": rows]
        try attach(report, name: "Pureline native original240 replay")
        let summary = report.filter { $0.key != "rows" }
        print("PURELINE_NATIVE_ORIGINAL240_SUMMARY \(String(decoding: try JSONSerialization.data(withJSONObject: summary, options: [.sortedKeys]), as: UTF8.self))")
        XCTAssertEqual(rows.count, 240)
        XCTAssertEqual(errors, 0, "Native decode/model errors remain explicit failures")
        XCTAssertGreaterThanOrEqual(allowRate, 0.90, "The original allow class must independently meet 90 percent")
        XCTAssertGreaterThanOrEqual(blockRate, 0.90, "Valid positive recognition of the original block class must independently meet 90 percent")
    }

    private func attach(_ value: [String: Any], name: String) throws {
        let attachment = XCTAttachment(data: try JSONSerialization.data(withJSONObject: value, options: [.prettyPrinted, .sortedKeys]),
                                       uniformTypeIdentifier: "public.json")
        attachment.name = name; attachment.lifetime = .keepAlways; add(attachment)
    }

    nonisolated private static func sourceData(_ row: Row, root: URL, maximumBytes: Int) throws -> Data {
        let parts = row.path.split(separator: "/", omittingEmptySubsequences: false)
        guard parts.count == 2, parts[0] == "images", !parts[1].isEmpty,
              parts.allSatisfy({ $0 != "." && $0 != ".." }) else { throw InputError.path }
        guard row.bytes > 0, row.bytes <= maximumBytes else { throw InputError.size }
        let data = try Data(contentsOf: root.appendingPathComponent(row.path))
        guard data.count == row.bytes else { throw InputError.size }
        guard sha(data) == row.sha256 else { throw InputError.hash }
        return data
    }

    nonisolated private static func sha(_ value: Data) -> String {
        SHA256.hash(data: value).map { String(format: "%02x", $0) }.joined()
    }
    nonisolated private static func milliseconds(since value: ContinuousClock.Instant) -> Double {
        let elapsed = value.duration(to: .now)
        return Double(elapsed.components.seconds) * 1000 + Double(elapsed.components.attoseconds) / 1e15
    }
}
