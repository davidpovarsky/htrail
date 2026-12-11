import Foundation

/// Exact prepared tensors establish model/decoder integration; synthetic RGB
/// fixtures qualify resize geometry independently of Apple's image decoding.
nonisolated enum NativeYOLOXReferenceParity {
    struct ExpectedPerson: Decodable { let row: Int; let confidence: Double; let box: [Double] }
    struct Row: Decodable {
        let id: String; let width: Int; let height: Int; let scale: Double
        let inputPath: String; let inputSHA256: String; let outputPath: String; let outputSHA256: String
        let expectedPeople: [ExpectedPerson]
    }
    struct ResizeCase: Decodable { let id: String; let width: Int; let height: Int; let path: String; let sha256: String; let tensorSHA256: String }
    struct Manifest: Decodable {
        let schema: Int; let scope: String; let checkpointSHA256: String; let upstreamCommit: String; let archiveSHA256: String
        let compiledFiles: [NativeYOLOXCore.FileIdentity]; let rows: [Row]; let resizeCases: [ResizeCase]; let pillowVersion: String
        let coordinateAtol: Double; let coordinateRtol: Double; let probabilityAtol: Double; let probabilityRtol: Double; let boxAtol: Double
    }
    static let archiveSHA256 = "160caa4dee4b3772bc3c95e71ee7dfe3159309b3a9896dc59e24f2dfedf182bd"
    static let fixtureIDs = [2, 6, 13, 14, 15, 16, 30, 34, 35, 39].map { String(format: "challenge-%02d", $0) }

    static func read(_ relative: String, from root: URL, sha: String, bytes: Int) throws -> Data {
        guard relative.range(of: "^[a-z0-9.-]{1,80}$", options: .regularExpression) != nil else { throw NativeYOLOXCore.Failure.assetIdentity }
        let url = root.appendingPathComponent(relative)
        let values = try url.resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey, .isSymbolicLinkKey])
        guard values.fileSize == bytes, values.isRegularFile == true, values.isSymbolicLink != true else { throw NativeYOLOXCore.Failure.assetIdentity }
        let data = try Data(contentsOf: url)
        guard NativeYOLOXCore.sha256(data) == sha else { throw NativeYOLOXCore.Failure.assetIdentity }
        return data
    }

    static func floats(_ data: Data) -> [Float] {
        data.withUnsafeBytes { memory in
            stride(from: 0, to: data.count, by: 4).map { Float(bitPattern: memory.loadUnaligned(fromByteOffset: $0, as: UInt32.self).littleEndian) }
        }
    }

    static func run(referenceRoot: URL, manifestSHA256: String, compiledModel: URL, receipt: URL) throws -> Bool {
        let manifestData = try Data(contentsOf: referenceRoot.appendingPathComponent("manifest.json"))
        guard manifestData.count <= 1_000_000, NativeYOLOXCore.sha256(manifestData) == manifestSHA256 else { throw NativeYOLOXCore.Failure.assetIdentity }
        let manifest = try JSONDecoder().decode(Manifest.self, from: manifestData)
        guard manifest.schema == 1, manifest.scope == "test-only-prepared-tensor-parity",
              manifest.checkpointSHA256 == NativeYOLOXCore.checkpointSHA256, manifest.upstreamCommit == NativeYOLOXCore.upstreamCommit,
              manifest.archiveSHA256 == archiveSHA256, manifest.rows.map(\.id) == fixtureIDs,
              manifest.pillowVersion == "11.2.1", manifest.resizeCases.count == 10,
              manifest.coordinateAtol == 0.05, manifest.coordinateRtol == 0.0005,
              manifest.probabilityAtol == 0.0001, manifest.probabilityRtol == 0.0001, manifest.boxAtol == 0.001 else { throw NativeYOLOXCore.Failure.assetIdentity }
        var rows: [[String: Any]] = [], resize: [[String: Any]] = []
        let started = Date()
        func save(complete: Bool) throws {
            let passed = complete && rows.count == 10 && resize.count == 10 && (rows + resize).allSatisfy { $0["passed"] as? Bool == true }
            let result: [String: Any] = ["schema": 1, "complete": complete, "passed": passed, "test_only": true,
                "started_utc": ISO8601DateFormatter().string(from: started), "updated_utc": ISO8601DateFormatter().string(from: Date()),
                "manifest_sha256": manifestSHA256, "archive_sha256": archiveSHA256, "checkpoint_sha256": NativeYOLOXCore.checkpointSHA256,
                "compute_units": "cpuOnly", "prepared_tensor_results": rows, "rgb_resize_results": resize,
                "not_apple_decoded_pixel_parity": true, "not_quality_acceptance": true, "product_activated": false]
            try JSONSerialization.data(withJSONObject: result, options: [.prettyPrinted, .sortedKeys]).write(to: receipt, options: .atomic)
        }
        try FileManager.default.createDirectory(at: receipt.deletingLastPathComponent(), withIntermediateDirectories: true)
        try save(complete: false)
        for item in manifest.resizeCases {
            let bytes = try read(item.path, from: referenceRoot, sha: item.sha256, bytes: item.width * item.height * 3)
            let prepared = try NativeYOLOXCore.prepareRGB(Array(bytes), width: item.width, height: item.height)
            let actual = prepared.tensor.withUnsafeBytes { NativeYOLOXCore.sha256(Data($0)) }
            resize.append(["id": item.id, "tensor_sha256": actual, "expected_sha256": item.tensorSHA256, "passed": actual == item.tensorSHA256])
            try save(complete: false)
        }
        let model = try NativeYOLOXExperimentalModel(compiledModel: compiledModel, expectedFiles: manifest.compiledFiles)
        for item in manifest.rows {
            let result: [String: Any] = try autoreleasepool {
                let input = floats(try read(item.inputPath, from: referenceRoot, sha: item.inputSHA256, bytes: 3 * 416 * 416 * 4))
                let expected = floats(try read(item.outputPath, from: referenceRoot, sha: item.outputSHA256, bytes: 3549 * 85 * 4))
                let now = ProcessInfo.processInfo.systemUptime
                let actual = try model.predictPrepared(input)
                let elapsed = (ProcessInfo.processInfo.systemUptime - now) * 1000
                var coordinatePass = true, probabilityPass = true, maxCoordinate = 0.0, maxProbability = 0.0
                for index in actual.indices {
                    let difference = abs(Double(actual[index]) - Double(expected[index]))
                    if index % 85 < 4 {
                        maxCoordinate = max(maxCoordinate, difference)
                        coordinatePass = coordinatePass && difference <= manifest.coordinateAtol + manifest.coordinateRtol * abs(Double(expected[index]))
                    } else {
                        maxProbability = max(maxProbability, difference)
                        probabilityPass = probabilityPass && difference <= manifest.probabilityAtol + manifest.probabilityRtol * abs(Double(expected[index]))
                    }
                }
                let decoded = try NativeYOLOXCore.decode(actual, width: item.width, height: item.height, scale: item.scale)
                var decoderPass = decoded.count == item.expectedPeople.count
                if decoderPass {
                    for (a, b) in zip(decoded, item.expectedPeople) {
                        decoderPass = decoderPass && a.row == b.row && b.box.count == 4 && abs(a.confidence - b.confidence) <= manifest.boxAtol
                        if b.box.count == 4 {
                            decoderPass = decoderPass && zip([a.x, a.y, a.width, a.height], b.box).allSatisfy { abs($0 - $1) <= manifest.boxAtol }
                        }
                    }
                }
                let encoded = try JSONEncoder().encode(decoded)
                return ["id": item.id, "input_sha256": item.inputSHA256, "inference_ms": elapsed,
                    "coordinate_passed": coordinatePass, "probability_passed": probabilityPass, "decoder_passed": decoderPass,
                    "max_coordinate_difference": maxCoordinate, "max_probability_difference": maxProbability,
                    "detections": try JSONSerialization.jsonObject(with: encoded), "passed": coordinatePass && probabilityPass && decoderPass]
            }
            rows.append(result); try save(complete: false)
        }
        try save(complete: true)
        return (rows + resize).allSatisfy { $0["passed"] as? Bool == true }
    }
}
