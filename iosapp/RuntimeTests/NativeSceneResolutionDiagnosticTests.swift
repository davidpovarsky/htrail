import CoreGraphics
import CoreImage
import CoreVideo
import CryptoKit
import Foundation
import ImageIO
@testable import ImageFilterCore
import XCTest

nonisolated private struct SceneCorpus: Decodable { let rows: [SceneFixture] }
nonisolated private struct SceneFixture: Decodable {
    let id: String; let path: String; let sha256: String; let mime: String; let expected: String
}
nonisolated private struct SceneRequest: Decodable {
    let schema: Int; let enabled: Bool; let sourceCommit: String
}
nonisolated private enum SceneError: Error {
    case invalidRequest, source, geometry, image, modelResource, classifierBudget, invalidScores
}

/// Test-only, label-independent geometry. The full image always remains a
/// reference; eligible 60%-size corner windows overlap by 20% of each source
/// dimension, before integer rounding. No detector or classifier selects them.
nonisolated private enum SceneWindows {
    static func tiles(width: Int, height: Int) throws -> [CGRect] {
        guard width > 0, height > 0, width <= 16_384, height <= 16_384 else { throw SceneError.geometry }
        let tileWidth = (3 * width + 4) / 5
        let tileHeight = (3 * height + 4) / 5
        guard max(tileWidth, tileHeight) >= 256 else { return [] }
        var rectangles: [CGRect] = []
        for y in [0, height - tileHeight] {
            for x in [0, width - tileWidth] {
                let rect = CGRect(x: x, y: y, width: tileWidth, height: tileHeight)
                if !rectangles.contains(rect) { rectangles.append(rect) }
            }
        }
        return rectangles
    }
}

/// A bounded diagnostic, not a product policy or a replacement quality gate.
/// The frozen41 and original240 replay tests retain all existing assertions.
@MainActor
final class NativeSceneResolutionDiagnosticTests: XCTestCase {
    func testCornerWindowsCoverSourceWithFixedOverlap() throws {
        let values = try SceneWindows.tiles(width: 1_000, height: 500)
        XCTAssertEqual(values, [CGRect(x: 0, y: 0, width: 600, height: 300),
            CGRect(x: 400, y: 0, width: 600, height: 300),
            CGRect(x: 0, y: 200, width: 600, height: 300),
            CGRect(x: 400, y: 200, width: 600, height: 300)])
        let source = CGRect(x: 0, y: 0, width: 1_000, height: 500)
        XCTAssertTrue(values.allSatisfy { source.contains($0) })
        XCTAssertEqual(values[0].intersection(values[1]).width, 200)
        XCTAssertEqual(values[0].intersection(values[2]).height, 100)
        for y in [0.0, 249.5, 499.5] { for x in [0.0, 499.5, 999.5] {
            XCTAssertTrue(values.contains { $0.contains(CGPoint(x: x, y: y)) })
        } }
    }

    func testSmallImagesDoNotInventEligibleTilesAndDuplicateWindowsAreRemoved() throws {
        XCTAssertTrue(try SceneWindows.tiles(width: 128, height: 128).isEmpty)
        XCTAssertTrue(try SceneWindows.tiles(width: 425, height: 100).isEmpty)
        XCTAssertEqual(try SceneWindows.tiles(width: 426, height: 100).count, 4)
        XCTAssertEqual(try SceneWindows.tiles(width: 600, height: 1).count, 2)
        XCTAssertThrowsError(try SceneWindows.tiles(width: 0, height: 500))
        let rounded = try SceneWindows.tiles(width: 1_001, height: 503)
        XCTAssertTrue(rounded.allSatisfy { $0.width == 601 && $0.height == 302 })
        XCTAssertEqual(rounded.last?.maxX, 1_001)
        XCTAssertEqual(rounded.last?.maxY, 503)
    }

    func testFrozenPublicSceneResolutionDiagnostic() async throws {
        executionTimeAllowance = 120
        let root = Bundle(for: Self.self).resourceURL!
            .appendingPathComponent("NativeCoverage20261128", isDirectory: true)
        let marker = root.appendingPathComponent("scene-resolution-request.json")
        guard FileManager.default.fileExists(atPath: marker.path) else {
            throw XCTSkip("Opt-in scene-resolution diagnostic is absent; no quality acceptance is implied")
        }
        let request = try JSONDecoder().decode(SceneRequest.self, from: Data(contentsOf: marker))
        guard request.schema == 1, request.enabled, request.sourceCommit.count == 40,
              request.sourceCommit.allSatisfy({ "0123456789abcdef".contains($0) }) else { throw SceneError.invalidRequest }
        let manifest = try Data(contentsOf: root.appendingPathComponent("manifest.json"))
        guard SceneValues.sha(manifest) == "8cd668879ea132a1a83a6500d5ef46df02971d6433e260bc8feff1a636c607d0" else {
            throw SceneError.invalidRequest
        }
        let corpus = try JSONDecoder().decode(SceneCorpus.self, from: manifest)
        let selected: Set<String> = ["challenge-06", "challenge-13", "challenge-14", "challenge-15",
            "challenge-16", "challenge-30", "challenge-34", "challenge-35", "challenge-36", "challenge-39",
            "postfix-08", "randomuser-men-03", "challenge-01", "challenge-05", "challenge-07",
            "challenge-11", "challenge-17", "challenge-20"]
        let fixtures = corpus.rows.filter { selected.contains($0.id) }.sorted { $0.id < $1.id }
        guard corpus.rows.count == 41, fixtures.count == 18, Set(fixtures.map(\.id)) == selected else {
            throw SceneError.invalidRequest
        }
        let configuration = PurelineFilterConfiguration.builtIn
        let configurationHash = SceneValues.sha(try configuration.normalizedData())
        guard configurationHash == "846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f" else {
            throw SceneError.invalidRequest
        }
        // Verify the complete frozen selection before loading any model. A
        // missing or changed source fails the run, never removes a hard case.
        for fixture in fixtures { _ = try SceneValues.sourceData(fixture, root: root, maximumBytes: configuration.pipeline.maximumImageBytes) }
        let resources = try SceneValues.modelResources()
        let policy = configuration.mobileCLIP2Policy
        // This historical diagnostic compares the original Vendor scene scores.
        // Product promotion must not silently change its recorded bank/metrics.
        var driver = PurelineNativeInferenceDriver.live()
        let vendor = MobileCLIPService.shared
        driver.prepareMobile = { try await vendor.loadIfNeeded() }
        driver.classifyMobile = { try await vendor.classify($0) }
        driver.detectSupplementalPeople = nil
        driver.supplementalModelName = nil
        let preparationStarted = ContinuousClock.now
        try await driver.prepareMobile()
        let preparationMs = SceneValues.milliseconds(since: preparationStarted)
        let metrics = await MobileCLIPService.shared.snapshot()
        var rows: [[String: Any]] = [], classifierCalls = 0, diagnosticErrors = 0
        let started = ContinuousClock.now

        for fixture in fixtures {
            let fixtureStarted = ContinuousClock.now
            let data = try SceneValues.sourceData(fixture, root: root, maximumBytes: configuration.pipeline.maximumImageBytes)
            guard let decoded = PurelineImageDecoder.decode(data, pipeline: configuration.pipeline) else { throw SceneError.image }
            let windows = try SceneWindows.tiles(width: decoded.width, height: decoded.height)
            let regions = [CGRect(x: 0, y: 0, width: decoded.width, height: decoded.height)] + windows
            var samples: [[String: Any]] = []
            for (index, rect) in regions.enumerated() {
                var sample: [String: Any] = ["kind": index == 0 ? "full-frame-reference" : "corner-window",
                    "index": index, "sourcePixelRect": SceneValues.box(rect), "diagnosticAnnotationsOnly": true]
                let sampleStarted = ContinuousClock.now
                do {
                    guard classifierCalls < 90 else { throw SceneError.classifierBudget }
                    let image: CGImage
                    if index == 0 { image = decoded }
                    else {
                        guard let region = decoded.cropping(to: rect), region.width == Int(rect.width),
                              region.height == Int(rect.height) else { throw SceneError.geometry }
                        image = region
                    }
                    // A region is a standalone diagnostic scene. It is never
                    // inserted into the product's person/face evidence ledger.
                    let crop = PersonCrop(id: UUID(), image: image,
                        sourceBoundingBox: CGRect(x: 0, y: 0, width: 1, height: 1),
                        expandedBoundingBox: CGRect(x: 0, y: 0, width: 1, height: 1),
                        pixelRect: CGRect(x: 0, y: 0, width: image.width, height: image.height),
                        detectionConfidence: 0, detectionSource: .wholeImageFallback)
                    let prepared = try PurelinePersonCropPreprocessor.prepare(crop, sourceFaceRects: [], cropFaceRects: [])
                    sample["preprocessing"] = prepared.adjustment == .wholeImageAspectFit
                        ? "existing-whole-image-aspect-fit" : "existing-square-input"
                    sample["preparedWidth"] = prepared.crop.image.width
                    sample["preparedHeight"] = prepared.crop.image.height
                    sample["preprocessingMs"] = SceneValues.milliseconds(since: sampleStarted)
                    let hashingStarted = ContinuousClock.now
                    let rgb = try SceneValues.mobileRGB(prepared.crop.image)
                    sample["rgb256SHA256"] = SceneValues.sha(rgb)
                    sample["rgbBytes"] = rgb.count
                    sample["inputHashMs"] = SceneValues.milliseconds(since: hashingStarted)
                    classifierCalls += 1
                    let inferenceStarted = ContinuousClock.now
                    let result = try await driver.classifyMobile(prepared.crop)
                    sample["inferenceMs"] = SceneValues.milliseconds(since: inferenceStarted)
                    let woman = Double(result.scores.woman), man = Double(result.scores.man)
                    let uncertain = Double(result.scores.uncertain), notPerson = Double(result.scores.notPerson)
                    sample["scores"] = ["woman": SceneValues.number(woman), "man": SceneValues.number(man),
                        "uncertain": SceneValues.number(uncertain), "notPerson": SceneValues.number(notPerson)]
                    guard [woman, man, uncertain, notPerson].allSatisfy({ $0.isFinite && (0...1).contains($0) }) else {
                        throw SceneError.invalidScores
                    }
                    sample["predictedClass"] = result.predictedClass.rawValue
                    sample["wholePositiveWomanCriterionMet"] = woman >= policy.blockWomanWithoutMarginIfScoreAtLeast
                        || (woman >= policy.wholeImageFallbackWomanMinScore && woman - man >= policy.womanMinMarginOverMan)
                    sample["wholeUncertaintyCriterionMet"] = uncertain >= policy.uncertainMinScore
                    sample["currentWholePolicyWouldBlock"] = PurelineImageSafetyPolicy.mobileCLIPBlocks(
                        .init(source: "wholeImageFallback", woman: woman, man: man, uncertain: uncertain), policy: policy)
                    sample["status"] = "complete"
                } catch {
                    diagnosticErrors += 1
                    sample["status"] = "error"
                    sample["errorType"] = String(reflecting: type(of: error))
                    sample["error"] = String(describing: error)
                }
                sample["elapsedMs"] = SceneValues.milliseconds(since: sampleStarted)
                samples.append(sample)
            }
            let row: [String: Any] = ["id": fixture.id, "sourceSHA256": fixture.sha256,
                "expected": fixture.expected, "mime": fixture.mime, "decodedWidth": decoded.width,
                "decodedHeight": decoded.height, "eligibleTileCount": windows.count,
                "fullFrameReferenceCount": 1, "samples": samples,
                "elapsedMs": SceneValues.milliseconds(since: fixtureStarted)]
            rows.append(row)
            print("PURELINE_NATIVE_SCENE_ROW \(String(decoding: try JSONSerialization.data(withJSONObject: row, options: [.sortedKeys]), as: UTF8.self))")
        }
        let report: [String: Any] = ["schema": 1,
            "scope": "Eighteen frozen public failure/control fixtures; resolution diagnosis, not independent accuracy acceptance",
            "declaredSourceCommit": request.sourceCommit, "configurationSHA256": configurationHash,
            "manifestSHA256": SceneValues.sha(manifest), "modelResources": resources,
            "osVersion": ProcessInfo.processInfo.operatingSystemVersionString,
            "selectedComputeUnits": metrics.selectedComputeUnits ?? "unknown",
            "geometry": "Full-frame reference for every fixture; up to four ceil(0.60*width) by ceil(0.60*height) corner windows; emit windows only if their long edge is at least 256",
            "inputHashRepresentation": "RGB256 reproduced with the pinned Vendor CI center/resize after existing whole-image aspect preservation; not substituted into the model call",
            "thresholdAnnotations": ["wholeWoman": policy.wholeImageFallbackWomanMinScore,
                "highWomanBypass": policy.blockWomanWithoutMarginIfScoreAtLeast,
                "womanMinusManMargin": policy.womanMinMarginOverMan, "uncertain": policy.uncertainMinScore],
            "classifierCalls": classifierCalls, "maximumClassifierCalls": 90,
            "preparationCalls": 1, "preparationIncludesExistingWarmup": true,
            "humanDetectorCalls": 0, "faceDetectorCalls": 0, "nudeNetCalls": 0,
            "fullFrameReferences": rows.count, "diagnosticErrors": diagnosticErrors,
            "preparationMs": preparationMs, "diagnosticMs": SceneValues.milliseconds(since: started),
            "productPolicyChanged": false, "productDecisionsProduced": false, "rows": rows]
        let attachment = XCTAttachment(data: try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys]),
            uniformTypeIdentifier: "public.json")
        attachment.name = "Pureline public native scene resolution"; attachment.lifetime = .keepAlways; add(attachment)
        print("PURELINE_NATIVE_SCENE_SUMMARY \(String(decoding: try JSONSerialization.data(withJSONObject: report.filter { $0.key != "rows" }, options: [.sortedKeys]), as: UTF8.self))")
        XCTAssertEqual(rows.count, 18)
        XCTAssertEqual(diagnosticErrors, 0, "Diagnostic failures must remain visible, not become favorable missing samples")
        XCTAssertLessThanOrEqual(classifierCalls, 90)
        XCTAssertEqual(classifierCalls, rows.reduce(0) { $0 + (($1["samples"] as? [[String: Any]])?.count ?? 0) })
    }
}

nonisolated private enum SceneValues {
    static func sourceData(_ fixture: SceneFixture, root: URL, maximumBytes: Int) throws -> Data {
        let parts = fixture.path.split(separator: "/", omittingEmptySubsequences: false)
        guard parts.count == 2, parts[0] == "images", !parts[1].isEmpty,
              parts.allSatisfy({ $0 != "." && $0 != ".." }) else { throw SceneError.source }
        let data = try Data(contentsOf: root.appendingPathComponent(fixture.path))
        guard !data.isEmpty, data.count <= maximumBytes, sha(data) == fixture.sha256 else { throw SceneError.source }
        return data
    }
    static func number(_ value: Double) -> Any { value.isFinite ? value as Any : NSNull() }
    static func box(_ value: CGRect) -> [Double] { [value.minX, value.minY, value.width, value.height].map(Double.init) }
    static func sha(_ data: Data) -> String { SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined() }
    static func milliseconds(since instant: ContinuousClock.Instant) -> Double {
        let elapsed = instant.duration(to: .now)
        return Double(elapsed.components.seconds) * 1000 + Double(elapsed.components.attoseconds) / 1e15
    }

    static func modelResources() throws -> [[String: Any]] {
        guard let model = Bundle.main.url(forResource: "MobileCLIP2S2ImageEncoder", withExtension: "mlmodelc"),
              let prompts = Bundle.main.url(forResource: "MobileCLIP2S2PromptEmbeddings", withExtension: "json"),
              let enumerator = FileManager.default.enumerator(at: model, includingPropertiesForKeys: [.isRegularFileKey]) else {
            throw SceneError.modelResource
        }
        let modelFiles = enumerator.compactMap { $0 as? URL }
            .filter { (try? $0.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true }
        guard !modelFiles.isEmpty, modelFiles.count <= 256 else { throw SceneError.modelResource }
        var result: [[String: Any]] = [], total = 0
        for file in (modelFiles + [prompts]).sorted(by: { $0.path < $1.path }) {
            let handle = try FileHandle(forReadingFrom: file); defer { try? handle.close() }
            var hasher = SHA256(), count = 0
            while let chunk = try handle.read(upToCount: 64 * 1024), !chunk.isEmpty {
                count += chunk.count; total += chunk.count
                guard total <= 128 * 1024 * 1024 else { throw SceneError.modelResource }
                hasher.update(data: chunk)
            }
            let hash = hasher.finalize().map { String(format: "%02x", $0) }.joined()
            if file == prompts {
                guard hash == "8f411353a134d8c32fd9d6e309bc228481fce5b8dd46e867a864c0f4d139aedf" else { throw SceneError.modelResource }
            } else if file.lastPathComponent == "weight.bin" {
                guard hash == "aeddb3adbdfe179261639817572e49d1d1c19213f84a3bd913a7736e075388a9" else { throw SceneError.modelResource }
            }
            result.append(["resource": file == prompts ? "MobileCLIP2S2PromptEmbeddings" : "MobileCLIP2S2ImageEncoder",
                "file": file == prompts ? file.lastPathComponent : String(file.path.dropFirst(model.path.count + 1)),
                "bytes": count, "sha256": hash])
        }
        guard modelFiles.filter({ $0.lastPathComponent == "weight.bin" }).count == 1 else { throw SceneError.modelResource }
        return result
    }

    /// Hash reproduction only: mirrors the already audited trace helper and
    /// pinned Vendor CI preprocessing. The live classifier receives the actual
    /// prepared CGImage, without replacing its internal pixel-buffer path.
    static func mobileRGB(_ image: CGImage) throws -> Data {
        var value: CVPixelBuffer?
        let attributes: [CFString: Any] = [kCVPixelBufferCGImageCompatibilityKey: true,
            kCVPixelBufferCGBitmapContextCompatibilityKey: true, kCVPixelBufferMetalCompatibilityKey: true]
        guard CVPixelBufferCreate(kCFAllocatorDefault, 256, 256, kCVPixelFormatType_32BGRA,
            attributes as CFDictionary, &value) == kCVReturnSuccess, let value else { throw SceneError.image }
        let source = CIImage(cgImage: image), side = min(image.width, image.height)
        let square = source.cropped(to: CGRect(x: source.extent.midX - CGFloat(side) / 2,
            y: source.extent.midY - CGFloat(side) / 2, width: CGFloat(side), height: CGFloat(side)))
        let resized = square.transformed(by: CGAffineTransform(translationX: -square.extent.minX, y: -square.extent.minY))
            .transformed(by: CGAffineTransform(scaleX: 256 / CGFloat(side), y: 256 / CGFloat(side)))
        CIContext(options: [.cacheIntermediates: false]).render(resized, to: value,
            bounds: CGRect(x: 0, y: 0, width: 256, height: 256), colorSpace: CGColorSpaceCreateDeviceRGB())
        CVPixelBufferLockBaseAddress(value, .readOnly); defer { CVPixelBufferUnlockBaseAddress(value, .readOnly) }
        guard let base = CVPixelBufferGetBaseAddress(value)?.assumingMemoryBound(to: UInt8.self) else { throw SceneError.image }
        let stride = CVPixelBufferGetBytesPerRow(value)
        var rgb = Data(count: 256 * 256 * 3)
        rgb.withUnsafeMutableBytes { memory in
            let output = memory.bindMemory(to: UInt8.self)
            for y in 0..<256 { for x in 0..<256 {
                let input = y * stride + x * 4, target = (y * 256 + x) * 3
                output[target] = base[input + 2]; output[target + 1] = base[input + 1]; output[target + 2] = base[input]
            } }
        }
        return rgb
    }
}
