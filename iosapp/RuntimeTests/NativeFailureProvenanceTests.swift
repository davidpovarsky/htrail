import CoreGraphics
import CoreImage
import CoreVideo
import CryptoKit
import Foundation
import ImageIO
@testable import ImageFilterCore
import XCTest

nonisolated private struct TraceCorpus: Decodable { let rows: [TraceFixture] }
nonisolated private struct TraceFixture: Decodable {
    let id: String; let path: String; let sha256: String; let mime: String; let expected: String
}
nonisolated private struct TraceRequest: Decodable {
    let schema: Int; let enabled: Bool; let sourceCommit: String
}
nonisolated private enum TraceError: Error { case bounds, image, modelResource, invalidRequest }

/// Public-fixture diagnostic only. A marker in the opt-in test resource folder
/// is required; neither the product nor the frozen accuracy harness reads it.
@MainActor
final class NativeFailureProvenanceTests: XCTestCase {
    func testFrozenPublicFailureProvenance() async throws {
        executionTimeAllowance = 120
        let root = Bundle(for: Self.self).resourceURL!.appendingPathComponent("NativeCoverage20261128")
        let marker = root.appendingPathComponent("trace-request.json")
        guard FileManager.default.fileExists(atPath: marker.path) else {
            throw XCTSkip("Opt-in public provenance diagnostic requires trace-request.json; accuracy evidence is unchanged")
        }
        let request = try JSONDecoder().decode(TraceRequest.self, from: Data(contentsOf: marker))
        guard request.schema == 1, request.enabled, request.sourceCommit.count == 40,
              request.sourceCommit.allSatisfy({ "0123456789abcdef".contains($0) }) else { throw TraceError.invalidRequest }
        let manifest = try Data(contentsOf: root.appendingPathComponent("manifest.json"))
        guard TraceValues.sha(manifest) == "8cd668879ea132a1a83a6500d5ef46df02971d6433e260bc8feff1a636c607d0" else { throw TraceError.invalidRequest }
        let corpus = try JSONDecoder().decode(TraceCorpus.self, from: manifest)
        let selected: Set<String> = ["challenge-14", "challenge-15", "challenge-30", "challenge-34",
            "challenge-35", "challenge-36", "challenge-39", "postfix-08",
            "challenge-06", "challenge-13", "challenge-16", "randomuser-men-03"]
        let fixtures = corpus.rows.filter { selected.contains($0.id) }.sorted { $0.id < $1.id }
        guard corpus.rows.count == 41, fixtures.count == 12, Set(fixtures.map(\.id)) == selected else { throw TraceError.invalidRequest }
        // Verify every selected public source before loading a model or recording
        // pixels. No arbitrary path, downloaded asset or user image is accepted.
        for fixture in fixtures {
            let parts = fixture.path.split(separator: "/")
            guard parts.count == 2, parts[0] == "images", !parts.contains("..") else { throw TraceError.invalidRequest }
            let data = try Data(contentsOf: root.appendingPathComponent(fixture.path))
            guard data.count <= 4 * 1024 * 1024, TraceValues.sha(data) == fixture.sha256 else { throw TraceError.invalidRequest }
        }
        let configuration = PurelineFilterConfiguration.builtIn
        let configurationHash = TraceValues.sha(try configuration.normalizedData())
        guard configurationHash == "846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f" else { throw TraceError.invalidRequest }
        let models = try TraceValues.modelResources()
        let budget = TraceBudget()
        var rows: [[String: Any]] = []
        for fixture in fixtures {
            let trace = TraceSink(fixture: fixture.id, budget: budget)
            let analyzer = DirectImageSafetyAnalyzer(driver: trace.wrap(.live()))
            await analyzer.apply(configuration: configuration, revisionHash: "public-provenance-diagnostic")
            let started = Date()
            let decision = try await analyzer.classify(imageData: Data(contentsOf: root.appendingPathComponent(fixture.path)), mimeType: fixture.mime)
            let row: [String: Any] = ["id": fixture.id, "sourceSHA256": fixture.sha256, "expected": fixture.expected,
                "allowed": decision.allowed, "risk": decision.risk, "confidence": TraceValues.number(decision.confidence),
                "triggeredClass": decision.triggeredClass.map { $0 as Any } ?? NSNull(), "personCount": decision.personCount,
                "coverageComplete": decision.coverage.complete, "coverageReasons": decision.coverage.reasons,
                "facePreservingCropCount": decision.coverage.facePreservingCropCount,
                "faceShiftedCropCount": decision.coverage.faceShiftedCropCount,
                "wholeImagePreservingCropCount": decision.coverage.wholeImagePreservingCropCount,
                "supplementalFaceRegionCount": decision.coverage.supplementalFaceRegionCount,
                "seconds": Date().timeIntervalSince(started), "events": trace.eventsSnapshot()]
            rows.append(row)
            for value in trace.attachmentsSnapshot() {
                let attachment = XCTAttachment(data: value.data, uniformTypeIdentifier: value.type)
                attachment.name = value.name; attachment.lifetime = .keepAlways; add(attachment)
            }
            print("PURELINE_NATIVE_TRACE_ROW \(String(decoding: try JSONSerialization.data(withJSONObject: row, options: [.sortedKeys]), as: UTF8.self))")
        }
        let report: [String: Any] = ["schema": 1,
            "scope": "Twelve frozen public failure/control fixtures; provenance diagnosis, not an independent quality gate",
            "declaredSourceCommit": request.sourceCommit, "configurationSHA256": configurationHash,
            "manifestSHA256": TraceValues.sha(manifest), "osVersion": ProcessInfo.processInfo.operatingSystemVersionString,
            "modelResources": models, "budget": budget.snapshot(), "rows": rows]
        let data = try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys])
        let attachment = XCTAttachment(data: data, uniformTypeIdentifier: "public.json")
        attachment.name = "Pureline public native provenance"; attachment.lifetime = .keepAlways; add(attachment)
        let summary = report.filter { $0.key != "rows" }
        print("PURELINE_NATIVE_TRACE_SUMMARY \(String(decoding: try JSONSerialization.data(withJSONObject: summary, options: [.sortedKeys]), as: UTF8.self))")
        XCTAssertEqual(budget.diagnosticErrors, 0, "A diagnostic capture error must remain visible")
        XCTAssertFalse(budget.modelLimitReached)
    }
}

nonisolated private final class TraceBudget: @unchecked Sendable {
    private let lock = NSLock()
    private var rgbBytes = 0, pngBytes = 0, calls = 0, dropped = 0, errors = 0
    private var limitReached = false
    func claim(bytes: Int, rgb: Bool) -> Bool {
        lock.lock(); defer { lock.unlock() }
        let remaining = rgb ? 8 * 1024 * 1024 - rgbBytes : 4 * 1024 * 1024 - pngBytes
        guard bytes <= remaining else { dropped += 1; return false }
        if rgb { rgbBytes += bytes } else { pngBytes += bytes }
        return true
    }
    func claimModelCall() throws {
        lock.lock(); defer { lock.unlock() }
        guard calls < 300 else { limitReached = true; throw TraceError.bounds }
        calls += 1
    }
    func recordError() { lock.lock(); defer { lock.unlock() }; errors += 1 }
    var diagnosticErrors: Int { lock.lock(); defer { lock.unlock() }; return errors }
    var modelLimitReached: Bool { lock.lock(); defer { lock.unlock() }; return limitReached }
    func snapshot() -> [String: Any] {
        lock.lock(); defer { lock.unlock() }
        return ["modelCalls": calls, "maximumModelCalls": 300, "rgbBytes": rgbBytes,
            "pngBytes": pngBytes, "omittedAttachments": dropped, "diagnosticErrors": errors, "modelLimitReached": limitReached]
    }
}

nonisolated private final class TraceSink: @unchecked Sendable {
    struct Attachment: Sendable { let name: String; let type: String; let data: Data }
    private let fixture: String
    private let budget: TraceBudget
    private let lock = NSLock()
    private var events: [[String: Any]] = [], attachments: [Attachment] = []
    private var imageSources: [ObjectIdentifier: String] = [:], savedHashes: Set<String> = []
    init(fixture: String, budget: TraceBudget) { self.fixture = fixture; self.budget = budget }
    func record(_ kind: String, _ values: [String: Any]) {
        lock.lock(); defer { lock.unlock() }
        guard events.count < 128 else { budget.recordError(); return }
        events.append(values.merging(["kind": kind]) { _, new in new })
    }
    func eventsSnapshot() -> [[String: Any]] { lock.lock(); defer { lock.unlock() }; return events }
    func attachmentsSnapshot() -> [Attachment] { lock.lock(); defer { lock.unlock() }; return attachments }
    private func register(_ image: CGImage, source: String) {
        lock.lock(); defer { lock.unlock() }; imageSources[ObjectIdentifier(image)] = source
    }
    private func source(_ image: CGImage) -> String {
        lock.lock(); defer { lock.unlock() }; return imageSources[ObjectIdentifier(image)] ?? "unlinked"
    }
    private func capture(_ image: CGImage, rgb: Bool) -> [String: Any] {
        do {
            let data = rgb ? try TraceValues.mobileRGB(image) : try TraceValues.png(image)
            let hash = TraceValues.sha(data)
            let name = "native-trace-\(fixture)-\(hash.prefix(16))-\(rgb ? "rgb256.bin" : "input.png")"
            lock.lock()
            let isNew = savedHashes.insert(hash + (rgb ? "/rgb" : "/png")).inserted
            lock.unlock()
            let kept = isNew && budget.claim(bytes: data.count, rgb: rgb)
            if kept {
                lock.lock(); attachments.append(.init(name: name, type: rgb ? "public.data" : "public.png", data: data)); lock.unlock()
            }
            return ["sha256": hash, "bytes": data.count, "attachment": name, "newAttachmentKept": kept,
                "width": image.width, "height": image.height,
                "representation": rgb ? "RGB256 reproduced with pinned Vendor CI center/resize; no model-call substitution" : "PNG of actual CGImage passed to stage"]
        } catch {
            budget.recordError(); return ["captureError": String(reflecting: type(of: error))]
        }
    }
    func wrap(_ live: PurelineNativeInferenceDriver) -> PurelineNativeInferenceDriver {
        var driver = live
        driver.detectPeople = { image in
            self.register(image.image, source: "decoded-full-frame")
            let values = try live.detectPeople(image)
            self.record("people", ["width": image.image.width, "height": image.image.height,
                "observations": values.prefix(256).map(TraceValues.detection), "count": values.count])
            return values
        }
        driver.detectFaces = { image in
            let values = try live.detectFaces(image)
            self.record("faces", ["count": values.count, "observations": values.prefix(256).map {
                ["id": $0.id.uuidString, "confidence": TraceValues.number(Double($0.confidence)), "box": TraceValues.box($0.boundingBox)] as [String: Any]
            }])
            return values
        }
        driver.crop = { image, detection, configuration in
            let value = live.crop(image, detection, configuration)
            var event: [String: Any] = ["detection": TraceValues.detection(detection), "succeeded": value != nil]
            if let value {
                self.register(value.image, source: value.id.uuidString)
                event["crop"] = TraceValues.crop(value)
            }
            self.record("original-crop", event); return value
        }
        driver.prepareMobile = {
            try await live.prepareMobile()
            let metrics = await MobileCLIPService.shared.snapshot()
            self.record("mobile-preparation", ["selectedComputeUnits": metrics.selectedComputeUnits ?? "unknown"])
        }
        driver.classifyMobile = { crop in
            try self.budget.claimModelCall()
            let input = self.capture(crop.image, rgb: true)
            let value = try await live.classifyMobile(crop)
            self.record("mobile-result", ["crop": TraceValues.crop(crop), "input": input,
                "predictedClass": value.predictedClass.rawValue, "confidence": TraceValues.number(Double(value.confidence)),
                "scores": ["woman": TraceValues.number(Double(value.scores.woman)), "man": TraceValues.number(Double(value.scores.man)),
                    "uncertain": TraceValues.number(Double(value.scores.uncertain)), "notPerson": TraceValues.number(Double(value.scores.notPerson))]])
            return value
        }
        driver.classifyNude = { image in
            try self.budget.claimModelCall()
            let input = self.capture(image.image, rgb: false)
            let value = try await live.classifyNude(image)
            self.record("nude-result", ["source": self.source(image.image), "input": input,
                "inferenceDurationMs": value.inferenceDurationMs, "count": value.detections.count,
                "detections": value.detections.prefix(512).map {
                    ["classId": $0.classId, "label": $0.label, "confidence": TraceValues.number($0.confidence),
                     "box": [TraceValues.number($0.boundingBox.x), TraceValues.number($0.boundingBox.y),
                        TraceValues.number($0.boundingBox.width), TraceValues.number($0.boundingBox.height)]] as [String: Any]
                }])
            return value
        }
        return driver
    }
}

nonisolated private enum TraceValues {
    static func number(_ value: Double) -> Any {
        if value.isFinite { return value }
        return NSNull()
    }
    static func sha(_ data: Data) -> String { SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined() }
    static func box(_ value: CGRect) -> [Any] { [value.minX, value.minY, value.width, value.height].map { number(Double($0)) } }
    static func detection(_ value: HumanDetection) -> [String: Any] {
        ["id": value.id.uuidString, "source": value.source.rawValue, "confidence": number(Double(value.confidence)), "box": box(value.boundingBox)]
    }
    static func crop(_ value: PersonCrop) -> [String: Any] {
        ["id": value.id.uuidString, "source": value.detectionSource.rawValue, "confidence": number(Double(value.detectionConfidence)),
         "sourceBox": box(value.sourceBoundingBox), "expandedBox": box(value.expandedBoundingBox),
         "pixelRect": box(value.pixelRect), "imageWidth": value.image.width, "imageHeight": value.image.height]
    }
    static func png(_ image: CGImage) throws -> Data {
        let data = NSMutableData()
        guard let writer = CGImageDestinationCreateWithData(data, "public.png" as CFString, 1, nil) else { throw TraceError.image }
        CGImageDestinationAddImage(writer, image, nil)
        guard CGImageDestinationFinalize(writer) else { throw TraceError.image }
        return data as Data
    }
    static func mobileRGB(_ image: CGImage) throws -> Data {
        var value: CVPixelBuffer?
        let attributes: [CFString: Any] = [kCVPixelBufferCGImageCompatibilityKey: true,
            kCVPixelBufferCGBitmapContextCompatibilityKey: true, kCVPixelBufferMetalCompatibilityKey: true]
        guard CVPixelBufferCreate(kCFAllocatorDefault, 256, 256, kCVPixelFormatType_32BGRA,
            attributes as CFDictionary, &value) == kCVReturnSuccess, let value else { throw TraceError.image }
        let source = CIImage(cgImage: image), side = min(image.width, image.height)
        let square = source.cropped(to: CGRect(x: source.extent.midX - CGFloat(side) / 2,
            y: source.extent.midY - CGFloat(side) / 2, width: CGFloat(side), height: CGFloat(side)))
        let resized = square.transformed(by: CGAffineTransform(translationX: -square.extent.minX, y: -square.extent.minY))
            .transformed(by: CGAffineTransform(scaleX: 256 / CGFloat(side), y: 256 / CGFloat(side)))
        CIContext(options: [.cacheIntermediates: false]).render(resized, to: value,
            bounds: CGRect(x: 0, y: 0, width: 256, height: 256), colorSpace: CGColorSpaceCreateDeviceRGB())
        CVPixelBufferLockBaseAddress(value, .readOnly); defer { CVPixelBufferUnlockBaseAddress(value, .readOnly) }
        guard let base = CVPixelBufferGetBaseAddress(value)?.assumingMemoryBound(to: UInt8.self) else { throw TraceError.image }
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
    static func modelResources() throws -> [[String: Any]] {
        var result: [[String: Any]] = [], total: UInt64 = 0
        for (name, ext) in [("MobileCLIP2S2ImageEncoder", "mlmodelc"), ("NudeNet320n", "mlmodelc"), ("MobileCLIP2S2PromptEmbeddings", "json")] {
            guard let url = Bundle.main.url(forResource: name, withExtension: ext) else { throw TraceError.modelResource }
            let files: [URL]
            if ext == "json" { files = [url] }
            else {
                guard let enumerator = FileManager.default.enumerator(at: url, includingPropertiesForKeys: [.isRegularFileKey], options: []) else { throw TraceError.modelResource }
                files = enumerator.compactMap { $0 as? URL }.filter { (try? $0.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true }
            }
            guard files.count <= 256 else { throw TraceError.bounds }
            for file in files.sorted(by: { $0.path < $1.path }) {
                let handle = try FileHandle(forReadingFrom: file); defer { try? handle.close() }
                var hasher = SHA256(), bytes: UInt64 = 0
                while let chunk = try handle.read(upToCount: 64 * 1024), !chunk.isEmpty {
                    bytes += UInt64(chunk.count); total += UInt64(chunk.count)
                    guard total <= 2 * 1024 * 1024 * 1024 else { throw TraceError.bounds }
                    hasher.update(data: chunk)
                }
                result.append(["resource": name, "file": ext == "json" ? file.lastPathComponent : String(file.path.dropFirst(url.path.count + 1)),
                    "bytes": bytes, "sha256": hasher.finalize().map { String(format: "%02x", $0) }.joined()])
            }
        }
        return result
    }
}
