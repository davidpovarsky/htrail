import CoreGraphics
import CryptoKit
import Foundation
import ImageIO

// Exact production representation sources are compiled into this standalone
// no-model executable. The injected verdict closure is explicitly synthetic.
private struct Manifest: Decodable {
    struct Raster: Decodable {
        struct Frame: Decodable { let index: Int; let width: Int; let height: Int; let rgbWhiteSHA256: String }
        let id: String; let path: String; let bytes: Int; let sha256: String; let frameCount: Int; let frames: [Frame]
    }
    struct SVG: Decodable {
        let id: String; let path: String; let sha256: String
        let reference: String; let referenceSHA256: String
        let maximumMeanAbsoluteRGBError: Double; let maximumFractionPixelsOver32: Double
    }
    struct Known: Decodable { let id: String; let path: String; let sha256: String; let bytes: Int }
    let schema: Int; let models: Int; let rasters: [Raster]; let svgControls: [SVG]; let knownSVGs: [Known]
}
private enum TestFailure: Error { case assertion(String), expectedFailure, identity }
private func expect(_ value: @autoclosure () -> Bool, _ reason: String) throws {
    if !value() { throw TestFailure.assertion(reason) }
}
private func sha(_ data: Data) -> String { SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined() }

private actor Calls {
    var hashes: [String] = []
    var revision = "frozen-policy"
    let blockAt: Int?
    let incompleteAt: Int?
    let cancelAt: Int?
    let reviseAt: Int?
    let pause: Bool
    init(blockAt: Int? = nil, incompleteAt: Int? = nil, cancelAt: Int? = nil, reviseAt: Int? = nil, pause: Bool = false) {
        self.blockAt = blockAt; self.incompleteAt = incompleteAt; self.cancelAt = cancelAt; self.reviseAt = reviseAt; self.pause = pause
    }
    func classify(_ data: Data, _ mime: String) async throws -> PurelineImageRepresentation.RasterVerdict<Int> {
        hashes.append(sha(data))
        let index = hashes.count
        if pause { try await Task.sleep(for: .milliseconds(10)) }
        if cancelAt == index { withUnsafeCurrentTask { $0?.cancel() } }
        if reviseAt == index { revision = "new-policy" }
        return .init(allowed: blockAt != index, allowEvidenceComplete: incompleteAt != index,
                     positiveBlock: blockAt == index, value: index)
    }
}

private func inspect(_ data: Data, mime: String = "image/gif", calls: Calls = Calls(),
                     limits: PurelineImageRepresentation.Limits = .init(), canAllocate: @escaping @Sendable () -> Bool = { true }) async throws -> PurelineImageRepresentation.Result<Int> {
    try await PurelineImageRepresentation.inspect(data: data, declaredMIME: mime, limits: limits,
        revision: { await calls.revision }, classify: { try await calls.classify($0, $1) },
        renderSVG: { try PurelineSVGRasterizer.render($0, limits: $1) }, canAllocate: canAllocate)
}

private func raster(_ data: Data) throws -> CGImage {
    guard let source = CGImageSourceCreateWithData(data as CFData, nil),
          CGImageSourceGetCount(source) == 1,
          let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else { throw TestFailure.identity }
    return image
}
private func rgb(_ image: CGImage) throws -> [UInt8] {
    guard image.width <= 1536, image.height <= 1536,
          let context = CGContext(data: nil, width: image.width, height: image.height, bitsPerComponent: 8,
            bytesPerRow: image.width * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
            bitmapInfo: CGBitmapInfo.byteOrder32Big.rawValue | CGImageAlphaInfo.noneSkipLast.rawValue),
          let bytes = context.data else { throw TestFailure.identity }
    context.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    context.fill(CGRect(x: 0, y: 0, width: image.width, height: image.height))
    context.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
    let raw = bytes.assumingMemoryBound(to: UInt8.self)
    var output = [UInt8](); output.reserveCapacity(image.width * image.height * 3)
    for index in stride(from: 0, to: image.width * image.height * 4, by: 4) {
        output.append(raw[index]); output.append(raw[index + 1]); output.append(raw[index + 2])
    }
    return output
}

@main private enum Controls {
    static func main() async throws {
        if CommandLine.arguments.count == 5 && CommandLine.arguments[1] == "composition" {
            try await compositionControls(root: URL(fileURLWithPath: CommandLine.arguments[2]),
                expectedManifest: CommandLine.arguments[3], output: URL(fileURLWithPath: CommandLine.arguments[4]))
            return
        }
        guard CommandLine.arguments.count == 4 else { throw TestFailure.identity }
        let root = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
        let output = URL(fileURLWithPath: CommandLine.arguments[3])
        guard !FileManager.default.fileExists(atPath: output.path) else { throw TestFailure.identity }
        let manifestData = try Data(contentsOf: root.appendingPathComponent("manifest.json"))
        guard sha(manifestData) == CommandLine.arguments[2], manifestData.count < 256 * 1024 else { throw TestFailure.identity }
        let manifest = try JSONDecoder().decode(Manifest.self, from: manifestData)
        guard manifest.schema == 1, manifest.models == 0, manifest.rasters.count == 6,
              manifest.svgControls.count == 11, manifest.knownSVGs.count == 31 else { throw TestFailure.identity }
        var cases: [[String: Any]] = []
        let started = Date()
        func record(_ name: String, _ operation: () async throws -> [String: Any]) async {
            do { var row = try await operation(); row["name"] = name; row["passed"] = true; cases.append(row) }
            catch { cases.append(["name": name, "passed": false, "error": String(describing: error)]) }
        }
        func input(_ name: String) throws -> Data {
            guard let row = manifest.rasters.first(where: { $0.id == name }), !row.path.contains("/") else { throw TestFailure.identity }
            let data = try Data(contentsOf: root.appendingPathComponent(row.path))
            try expect(data.count == row.bytes && sha(data) == row.sha256, "raster fixture hash")
            return data
        }
        let gif = try input("gif-disposal.gif")
        await record("static-original-byte-path") {
            let data = try input("static.png"), calls = Calls()
            let result = try await inspect(data, mime: "image/png", calls: calls)
            try expect(result.kind == "static" && result.allowed && result.output == nil, "static result")
            let hashes = await calls.hashes
            try expect(hashes == [sha(data)], "static input bytes changed")
            return ["classifierCalls": hashes.count, "inputSHA256": sha(data)]
        }
        for row in manifest.rasters where row.frameCount > 1 {
            await record("complete-animation-" + row.id) {
                let data = try input(row.id), calls = Calls()
                let result = try await inspect(data, calls: calls)
                try expect(result.allowed && result.representationComplete && result.totalFrames == row.frameCount && result.visitedFrames == row.frameCount, "complete frame accounting")
                guard let normalized = result.output, let source = CGImageSourceCreateWithData(normalized as CFData, nil) else { throw TestFailure.assertion("no normalized animation") }
                try expect(CGImageSourceGetCount(source) == row.frameCount, "encoded frame count")
                var hashes: [String] = []
                for frame in row.frames {
                    guard let image = CGImageSourceCreateImageAtIndex(source, frame.index, nil) else { throw TestFailure.identity }
                    let canonical = try PurelineCanonicalRaster(image: image, limits: .init())
                    try expect(image.width == frame.width && image.height == frame.height && canonical.pixelHash == frame.rgbWhiteSHA256, "Pillow frame mismatch at \(frame.index)")
                    hashes.append(canonical.pixelHash)
                }
                let count = await calls.hashes.count
                if row.id == "duplicates.png" { try expect(count == 2 && result.reusedFrames == 2, "duplicate verdict reuse") }
                return ["frames": row.frameCount, "classifierCalls": count, "reused": result.reusedFrames,
                        "outputSHA256": sha(normalized), "outputBytes": normalized.count, "pixelHashes": hashes]
            }
        }
        await record("static-incomplete-evidence-never-becomes-allow") {
            let calls = Calls(incompleteAt: 1)
            let result = try await inspect(try input("static.png"), mime: "image/png", calls: calls)
            try expect(!result.allowed && !result.positiveBlock && result.output == nil, "static incomplete evidence falsely allowed")
            return ["classifierCalls": await calls.hashes.count]
        }
        for row in manifest.rasters where row.frameCount > 1 {
            await record("container-terminal-and-midstream-truncation-" + row.id) {
                let original = try input(row.id)
                for length in [original.count - 1, original.count / 2] {
                    let calls = Calls()
                    do {
                        _ = try await inspect(Data(original.prefix(length)), calls: calls)
                        throw TestFailure.expectedFailure
                    } catch is PurelineImageRepresentation.Failure { }
                    let count = await calls.hashes.count
                    try expect(count == 0, "incomplete container reached classifier")
                }
                return ["classifierCalls": 0, "truncations": 2]
            }
        }
        await record("late-positive-block-inspects-last-frame") {
            let calls = Calls(blockAt: 4), result = try await inspect(gif, calls: calls)
            try expect(!result.allowed && result.positiveBlock && result.output == nil && result.visitedFrames == 4, "late block was skipped")
            return ["classifierCalls": await calls.hashes.count, "visitedFrames": result.visitedFrames]
        }
        await record("incomplete-evidence-never-becomes-allow") {
            let calls = Calls(incompleteAt: 2), result = try await inspect(gif, calls: calls)
            try expect(!result.allowed && !result.positiveBlock && result.output == nil && result.visitedFrames == 2, "incomplete falsely allowed")
            return ["classifierCalls": await calls.hashes.count]
        }
        let limits: [(String, PurelineImageRepresentation.Limits, PurelineImageRepresentation.Failure)] = [
            ("input", .init(maximumInputBytes: 1), .sourceLimit),
            ("frames", .init(maximumFrames: 3), .frameLimit),
            ("pixels", .init(maximumFramePixels: 64 * 48 - 1), .pixelLimit),
            ("aggregate", .init(maximumAggregatePixels: 64 * 48 * 4 - 1), .pixelLimit)
        ]
        for (name, limit, expected) in limits {
            await record("limit-before-classifier-" + name) {
                let calls = Calls()
                do { _ = try await inspect(gif, calls: calls, limits: limit); throw TestFailure.expectedFailure }
                catch let failure as PurelineImageRepresentation.Failure { try expect(failure == expected, "wrong limit") }
                let recordedHashes = await calls.hashes
                try expect(recordedHashes.isEmpty, "bound checked after classifier")
                return ["classifierCalls": 0]
            }
        }
        await record("bounded-encoded-output") {
            let calls = Calls()
            do { _ = try await inspect(gif, calls: calls, limits: .init(maximumOutputBytes: 64)); throw TestFailure.expectedFailure }
            catch let failure as PurelineImageRepresentation.Failure {
                try expect([.outputLimit, .encodingFailed].contains(failure), "wrong encoder cap failure")
            }
            return ["classifierCalls": await calls.hashes.count]
        }
        await record("malformed-container-no-verdict") {
            let calls = Calls()
            do { _ = try await inspect(Data("not an image".utf8), calls: calls); throw TestFailure.expectedFailure }
            catch let failure as PurelineImageRepresentation.Failure { try expect(failure == .invalidContainer, "wrong malformed error") }
            let recordedHashes = await calls.hashes
                try expect(recordedHashes.isEmpty, "malformed input reached classifier")
            return ["classifierCalls": 0]
        }
        await record("truncated-animation-no-allow") {
            let calls = Calls()
            do { _ = try await inspect(gif.prefix(gif.count / 2), calls: calls); throw TestFailure.expectedFailure }
            catch is PurelineImageRepresentation.Failure { }
            return ["classifierCalls": await calls.hashes.count]
        }
        await record("memory-pressure-before-decoding") {
            let calls = Calls()
            do { _ = try await inspect(gif, calls: calls, canAllocate: { false }); throw TestFailure.expectedFailure }
            catch let failure as PurelineImageRepresentation.Failure { try expect(failure == .memoryPressure, "wrong memory failure") }
            let recordedHashes = await calls.hashes
                try expect(recordedHashes.isEmpty, "memory refusal reached classifier")
            return ["classifierCalls": 0]
        }
        for late in [false, true] {
            await record(late ? "cancel-after-last-classifier-no-output" : "cancel-before-input-no-classifier") {
                let calls = Calls(cancelAt: late ? 4 : nil)
                let task = Task {
                    if !late { withUnsafeCurrentTask { $0?.cancel() } }
                    return try await inspect(gif, calls: calls)
                }
                do { _ = try await task.value; throw TestFailure.expectedFailure }
                catch is CancellationError { }
                let count = await calls.hashes.count
                try expect(count == (late ? 4 : 0), "cancel boundary count")
                return ["classifierCalls": count]
            }
        }
        await record("revision-change-no-mixed-policy-allow") {
            let calls = Calls(reviseAt: 2)
            do { _ = try await inspect(gif, calls: calls); throw TestFailure.expectedFailure }
            catch let failure as PurelineImageRepresentation.Failure { try expect(failure == .configurationChanged, "wrong revision failure") }
            let recordedHashes = await calls.hashes
            try expect(recordedHashes.count == 2, "revision changed without stopping")
            return ["classifierCalls": 2]
        }
        await record("immutable-deadline-no-detached-work") {
            let calls = Calls(pause: true)
            do { _ = try await inspect(gif, calls: calls, limits: .init(maximumSeconds: 0.001)); throw TestFailure.expectedFailure }
            catch let failure as PurelineImageRepresentation.Failure { try expect(failure == .deadlineExceeded, "wrong deadline failure") }
            let recordedHashes = await calls.hashes
            try expect(recordedHashes.count <= 1, "deadline renewed")
            return ["classifierCalls": await calls.hashes.count]
        }
        for row in manifest.svgControls {
            await record("svg-independent-reference-" + row.id) {
                let data = try Data(contentsOf: root.appendingPathComponent(row.path))
                let reference = try Data(contentsOf: root.appendingPathComponent(row.reference))
                try expect(sha(data) == row.sha256 && sha(reference) == row.referenceSHA256, "SVG fixture identity")
                let calls = Calls(), result = try await inspect(data, mime: "image/svg+xml", calls: calls)
                guard let normalized = result.output else { throw TestFailure.assertion("missing PNG") }
                let renderedDirectory = output.deletingLastPathComponent().appendingPathComponent("synthetic-svg-renders", isDirectory: true)
                try FileManager.default.createDirectory(at: renderedDirectory, withIntermediateDirectories: true)
                try normalized.write(to: renderedDirectory.appendingPathComponent(row.id + ".png"), options: .withoutOverwriting)
                try expect(result.allowed && result.kind == "svg-raster" && result.outputMIME == "image/png", "SVG normalization path")
                let recordedHashes = await calls.hashes
                try expect(recordedHashes == [sha(normalized)], "classifier did not receive delivered PNG")
                let actualImage = try raster(normalized), referenceImage = try raster(reference)
                try expect(actualImage.width == referenceImage.width && actualImage.height == referenceImage.height, "SVG dimensions")
                let actual = try rgb(actualImage), expected = try rgb(referenceImage)
                var total = 0, over = 0
                for index in stride(from: 0, to: actual.count, by: 3) {
                    let differences = (0..<3).map { abs(Int(actual[index + $0]) - Int(expected[index + $0])) }
                    total += differences.reduce(0, +)
                    if differences.max()! > 32 { over += 1 }
                }
                let mean = Double(total) / Double(actual.count), fraction = Double(over) / Double(actual.count / 3)
                let metrics: [String: Any] = ["meanAbsoluteRGBError": mean, "fractionPixelsOver32": fraction,
                                             "outputSHA256": sha(normalized), "classifierCalls": await calls.hashes.count]
                if mean > row.maximumMeanAbsoluteRGBError || fraction > row.maximumFractionPixelsOver32 {
                    throw TestFailure.assertion("independent render disagreement: mean=\(mean) over32=\(fraction)")
                }
                return metrics
            }
        }
        await record("svg-unused-canonical-namespace-alias-preserves-render") {
            let plain = "<svg xmlns='http://www.w3.org/2000/svg' width='16' height='16'><rect width='16' height='16' fill='red'/></svg>"
            let alias = plain.replacingOccurrences(of: " width='16'", with: " xmlns:svg='http://www.w3.org/2000/svg' width='16'", range: plain.range(of: " width='16'"))
            let expected = try PurelineSVGRasterizer.render(Data(plain.utf8), limits: .init())
            let calls = Calls(), result = try await inspect(Data(alias.utf8), mime: "image/svg+xml", calls: calls)
            guard let normalized = result.output else { throw TestFailure.assertion("missing namespace-alias PNG") }
            try expect(result.allowed && normalized == expected, "unused canonical namespace changed pixels")
            return ["classifierCalls": await calls.hashes.count, "outputSHA256": sha(normalized)]
        }
        await record("svg-redefined-namespace-alias-rejected") {
            let data = Data("<svg xmlns='http://www.w3.org/2000/svg' xmlns:svg='https://fixture.invalid/' width='16' height='16'><rect width='16' height='16'/></svg>".utf8)
            let calls = Calls()
            do { _ = try await inspect(data, mime: "image/svg+xml", calls: calls); throw TestFailure.expectedFailure }
            catch is PurelineSVGRasterizer.Failure { }
            let count = await calls.hashes.count
            try expect(count == 0, "noncanonical namespace reached classifier")
            return ["classifierCalls": count]
        }
        let negativeBodies: [(String, String)] = [
            ("script", "<script>alert(1)</script>"),
            ("event", "<rect width='10' height='10' onclick='x()'/>"),
            ("network-image", "<image width='10' height='10' href='https://fixture.invalid/image.png'/>"),
            ("file-image", "<image width='10' height='10' href='file:///tmp/owned-not-read.png'/>"),
            ("relative-image", "<image href='owned-not-read.png'/>") ,
            ("external-css", "<style>@import url('https://fixture.invalid/style.css');</style>"),
            ("font", "<text x='1' y='10'>unsupported text</text>"),
            ("font-face", "<style>@font-face { font-family: x; src: url(data:font/woff;base64,AAAA); }</style>"),
            ("foreign-object", "<foreignObject><div xmlns='http://www.w3.org/1999/xhtml'>x</div></foreignObject>"),
            ("mask", "<mask id='m'><rect width='10' height='10'/></mask>"),
            ("filter", "<filter id='f'><feGaussianBlur stdDeviation='2'/></filter>"),
            ("pattern", "<pattern id='p' width='1' height='1'/>") ,
            ("unsupported-blend-mode", "<rect width='10' height='10' style='mix-blend-mode:screen'/>") ,
            ("unknown-attribute", "<rect width='10' height='10' unexpected='1'/>") ,
            ("bad-path", "<path d='M0 0 C10 20'/>") ,
            ("bad-transform", "<g transform='scale(NaN)'><rect width='10' height='10'/></g>"),
            ("non-finite", "<rect width='Infinity' height='10'/>") ,
            ("missing-reference", "<use href='#missing'/>") ,
            ("cycle", "<g id='a'><use href='#a'/></g>"),
            ("mutual-cycle", "<defs><g id='a'><use href='#b'/></g><g id='b'><use href='#a'/></g></defs><use href='#a'/>") ,
            ("nested-viewport", "<svg width='10' height='10'><rect width='10' height='10'/></svg>"),
            ("node-limit", String(repeating: "<rect width='1' height='1'/>", count: 1025)),
            ("depth-limit", String(repeating: "<g>", count: 40) + "<rect width='1' height='1'/>" + String(repeating: "</g>", count: 40)),
            ("path-limit", "<path d='M0 0 " + String(repeating: "L1 1 ", count: 16385) + "'/>")
        ]
        for (name, body) in negativeBodies {
            await record("svg-rejected-" + name) {
                let data = Data(("<svg xmlns='http://www.w3.org/2000/svg' width='128' height='128'>" + body + "</svg>").utf8)
                let calls = Calls()
                do { _ = try await inspect(data, mime: "image/svg+xml", calls: calls); throw TestFailure.expectedFailure }
                catch is PurelineSVGRasterizer.Failure { }
                let recordedHashes = await calls.hashes
                try expect(recordedHashes.isEmpty, "unsupported feature reached classifier")
                return ["classifierCalls": 0]
            }
        }
        await record("svg-entity-declaration-rejected-before-parser") {
            let data = Data("<!DOCTYPE svg [<!ENTITY x SYSTEM 'file:///tmp/owned-not-read'>]><svg xmlns='http://www.w3.org/2000/svg' width='128' height='128'><title>&x;</title></svg>".utf8)
            let calls = Calls()
            do { _ = try await inspect(data, mime: "image/svg+xml", calls: calls); throw TestFailure.expectedFailure }
            catch is PurelineSVGRasterizer.Failure { }
            let recordedHashes = await calls.hashes
                try expect(recordedHashes.isEmpty, "entity reached classifier")
            return ["classifierCalls": 0]
        }
        var known: [[String: Any]] = []
        for row in manifest.knownSVGs {
            let data = try Data(contentsOf: root.appendingPathComponent(row.path))
            try expect(data.count == row.bytes && sha(data) == row.sha256, "known SVG bytes")
            var result: [String: Any] = ["id": row.id, "inputSHA256": row.sha256, "modelCalls": 0]
            do {
                let summary = try PurelineSVGPreflight.validate(data, limits: .init())
                result["preflightPassed"] = true; result["nodes"] = summary.nodes; result["pathSegments"] = summary.pathSegments
                let png = try PurelineSVGRasterizer.render(data, limits: .init())
                result["rasterized"] = true; result["pngSHA256"] = sha(png); result["pngBytes"] = png.count
            } catch let failure as PurelineSVGPreflight.Failure {
                result["preflightPassed"] = false; result["rasterized"] = false; result["unsupportedCategory"] = failure.rawValue
            } catch let failure as PurelineSVGRasterizer.Failure {
                result["rasterized"] = false; result["unsupportedCategory"] = failure.rawValue
            } catch {
                result["rasterized"] = false; result["unsupportedCategory"] = "representation_failure"
            }
            known.append(result)
        }
        let report: [String: Any] = ["schema": 1, "startedUTC": ISO8601DateFormatter().string(from: started),
            "endedUTC": ISO8601DateFormatter().string(from: Date()), "modelCalls": 0, "publicRequests": 0,
            "manifestSHA256": sha(manifestData), "passed": cases.allSatisfy { $0["passed"] as? Bool == true },
            "tests": cases, "knownSVGInventory": known,
            "knownSVGRecognitionClaim": false, "knownSVGUnsupportedRowsRemainInAccuracyDenominator": true,
            "scope": "actual Apple decoder/encoder/renderer with synthetic verdict closure; no classifier accuracy, physical device or NE lifecycle claim"]
        try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys]).write(to: output, options: .withoutOverwriting)
        let compact = report.filter { !["tests", "knownSVGInventory"].contains($0.key) }
        print(String(decoding: try JSONSerialization.data(withJSONObject: compact, options: [.sortedKeys]), as: UTF8.self))
        let failed = cases.filter { $0["passed"] as? Bool != true }.count
        print("controls=\(cases.count) failed=\(failed) knownSVGs=\(known.count)")
    }
}

private func compositionControls(root: URL, expectedManifest: String, output: URL) async throws {
    try expect(!FileManager.default.fileExists(atPath: output.path), "fresh composition output required")
    let manifestData = try Data(contentsOf: root.appendingPathComponent("manifest.json"))
    try expect(sha(manifestData) == expectedManifest, "frozen composition manifest")
    guard let manifest = try JSONSerialization.jsonObject(with: manifestData) as? [String: Any],
          manifest["schema"] as? Int == 1,
          manifest["modelCalls"] as? Int == 0,
          var inputs = manifest["cases"] as? [[String: Any]], inputs.count == 14,
          var known = manifest["knownSource"] as? [String: Any] else { throw TestFailure.identity }
    known["id"] = "known-svg-00"; inputs.append(known)
    try FileManager.default.createDirectory(at: output, withIntermediateDirectories: false)
    var tests: [[String: Any]] = []
    func record(_ name: String, _ body: () async throws -> [String: Any]) async {
        do { var row = try await body(); row["name"] = name; row["passed"] = true; tests.append(row) }
        catch { tests.append(["name": name, "passed": false, "error": String(describing: error)]) }
    }
    for input in inputs {
        guard let id = input["id"] as? String, let path = input["path"] as? String,
              let expected = input["sha256"] as? String,
              let width = input["width"] as? Int, let height = input["height"] as? Int,
              id.range(of: #"^[a-z0-9-]+$"#, options: .regularExpression) != nil else { throw TestFailure.identity }
        await record("composition-render-" + id) {
            let url = path.hasPrefix("/") ? URL(fileURLWithPath: path) : root.appendingPathComponent(path)
            let data = try Data(contentsOf: url)
            try expect(sha(data) == expected, "input source identity")
            let summary = try PurelineSVGPreflight.validate(data, limits: .init())
            guard let plan = summary.composition else { throw TestFailure.assertion("missing composition plan") }
            let calls = Calls(), result = try await inspect(data, mime: "image/svg+xml", calls: calls)
            guard let png = result.output else { throw TestFailure.assertion("no normalized composition") }
            try expect(result.allowed && result.representationComplete && result.kind == "svg-raster"
                       && result.outputMIME == "image/png", "complete normalized delivery")
            let hashes = await calls.hashes
            try expect(hashes == [sha(png)], "classifier/delivery identity")
            let image = try raster(png)
            try expect(image.width == width && image.height == height, "exact composition dimensions")
            try png.write(to: output.appendingPathComponent(id + ".png"), options: .withoutOverwriting)
            return ["inputSHA256": expected, "outputSHA256": sha(png), "outputBytes": png.count,
                    "width": width, "height": height, "syntheticClassifierCalls": hashes.count,
                    "chunks": plan.chunks, "multiplyBoundaries": plan.multiplyBoundaries,
                    "compositionDepth": plan.compositionDepth, "generatedBytes": plan.generatedBytes,
                    "maximumLiveRasterPixels": width * height * plan.maximumLiveRasterCount]
        }
    }
    let multiply = "<rect x='8' y='8' width='64' height='64' fill='#80a0c0' style='mix-blend-mode:multiply'/>"
    let normal = "<rect x='4' y='4' width='72' height='72' fill='#c08060'/>"
    let negatives: [(String, String, Int)] = [
        ("unsupported-blend", "<rect width='64' height='64' style='mix-blend-mode:screen'/>", 128),
        ("unsupported-isolation", "<g style='isolation:inherit'>" + multiply + "</g>", 128),
        ("stylesheet-cascade", "<style>rect { fill:red }</style>" + multiply, 128),
        ("composition-stylesheet", "<style>rect { mix-blend-mode:multiply }</style><rect width='64' height='64'/>", 128),
        ("transformed-ancestor", "<g transform='translate(1 2)'>" + multiply + "</g>", 128),
        ("clipped-ancestor", "<defs><clipPath id='c'><rect width='64' height='64'/></clipPath></defs><g clip-path='url(#c)'>" + multiply + "</g>", 128),
        ("styled-clip-ancestor", "<defs><clipPath id='c'><rect width='64' height='64'/></clipPath></defs><g style='clip-path:url(#c)'>" + multiply + "</g>", 128),
        ("shadow-tree", "<defs><rect id='r' width='64' height='64'/></defs><use href='#r'/>" + multiply, 128),
        ("nested-definitions", "<g><defs><linearGradient id='g'><stop offset='0' stop-color='red'/></linearGradient></defs>" + multiply + "</g>", 128),
        ("composition-definition", "<defs><clipPath id='c'><rect width='64' height='64' style='isolation:isolate'/></clipPath></defs>" + multiply, 128),
        ("boundary-17", String(repeating: multiply, count: 17), 128),
        ("chunk-33", normal + String(repeating: multiply + normal, count: 16), 128),
        ("depth-5", String(repeating: "<g style='isolation:isolate'>", count: 4) + normal + multiply + String(repeating: "</g>", count: 4), 128),
        ("live-raster-bound", normal + multiply, 1536)
    ]
    for (name, body, size) in negatives {
        await record("composition-rejected-" + name) {
            let data = Data(("<svg xmlns='http://www.w3.org/2000/svg' width='\(size)' height='\(size)'>" + body + "</svg>").utf8)
            let calls = Calls()
            do { _ = try await inspect(data, mime: "image/svg+xml", calls: calls); throw TestFailure.expectedFailure }
            catch is PurelineSVGRasterizer.Failure { }
            let hashes = await calls.hashes
            try expect(hashes.isEmpty, "unsupported composition reached classifier")
            return ["syntheticClassifierCalls": 0, "inputSHA256": sha(data)]
        }
    }
    for (name, attribute) in [("root-multiply", "style='mix-blend-mode:multiply'"), ("root-transform", "transform='translate(1 2)'")] {
        await record("composition-rejected-" + name) {
            let data = Data(("<svg xmlns='http://www.w3.org/2000/svg' width='128' height='128' \(attribute)>" + normal + multiply + "</svg>").utf8)
            let calls = Calls()
            do { _ = try await inspect(data, mime: "image/svg+xml", calls: calls); throw TestFailure.expectedFailure }
            catch is PurelineSVGRasterizer.Failure { }
            let hashes = await calls.hashes
            try expect(hashes.isEmpty, "unsupported root reached classifier")
            return ["syntheticClassifierCalls": 0, "inputSHA256": sha(data)]
        }
    }
    await record("composition-admits-declared-depth-and-boundary-ceiling") {
        let body = String(repeating: "<g style='isolation:isolate'>", count: 3)
            + normal + String(repeating: multiply, count: 16) + String(repeating: "</g>", count: 3)
        let data = Data(("<svg xmlns='http://www.w3.org/2000/svg' width='128' height='128'>" + body + "</svg>").utf8)
        let summary = try PurelineSVGPreflight.validate(data, limits: .init())
        guard let plan = summary.composition else { throw TestFailure.identity }
        try expect(plan.compositionDepth == 4 && plan.multiplyBoundaries == 16 && plan.chunks == 17, "inclusive grammar ceilings")
        let calls = Calls(), result = try await inspect(data, mime: "image/svg+xml", calls: calls)
        try expect(result.allowed && result.representationComplete, "bounded maximum did not render")
        return ["syntheticClassifierCalls": await calls.hashes.count, "chunks": plan.chunks,
                "compositionDepth": plan.compositionDepth, "multiplyBoundaries": plan.multiplyBoundaries]
    }
    let report: [String: Any] = ["schema": 1, "manifestSHA256": sha(manifestData), "modelCalls": 0, "publicRequests": 0,
        "passed": tests.allSatisfy { $0["passed"] as? Bool == true }, "tests": tests,
        "scope": "complete rendering and rejection controls; independent WK pixel acceptance is a separate retained comparison",
        "classifierQualityClaim": false]
    try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys])
        .write(to: output.appendingPathComponent("controls.json"), options: .withoutOverwriting)
    print("composition controls=\(tests.count) failed=\(tests.filter { $0["passed"] as? Bool != true }.count)")
}
