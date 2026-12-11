import CoreGraphics
import Foundation
@testable import ImageFilterCore
import XCTest

@MainActor
final class PurelineNativeAssetContractTests: XCTestCase {
    func testProductIdentityAndDistinctBankWithoutInference() async throws {
        let before = await PurelineMobileCLIPService.shared.snapshot()
        let value = try PurelineNativeAssets.shared.verified()
        XCTAssertEqual(value.identity.sourceManifestSHA256, PurelineNativeAssets.sourceSHA256)
        XCTAssertEqual(value.identity.promptBankSHA256, NativePromptExperiment.experimentalSHA)
        XCTAssertNotEqual(value.identity.promptBankSHA256, NativePromptExperiment.originalSHA)
        let categories = try PurelineMobileCLIPService.decodeBank(value.bankData)
        let qualified = try NativePromptExperiment.Bank(data: value.bankData, kind: .experimental)
        for key in PersonVisualClass.allCases { XCTAssertEqual(categories[key], qualified.categories[key]) }
        let after = await PurelineMobileCLIPService.shared.snapshot()
        XCTAssertEqual(before.inferenceCalls, after.inferenceCalls)
        XCTAssertEqual(before.modelLoads, after.modelLoads)
        XCTAssertNotNil(PurelineNativeInferenceDriver.live().detectSupplementalPeople)
    }

    func testCompiledResourceIntegrityRejectsMutationExtraMissingAndSymlink() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let file = root.appendingPathComponent("weight.bin"), data = Data([1, 2, 3])
        try data.write(to: file)
        let expected = [PurelineNativeAssets.FileIdentity(path: "weight.bin", bytes: 3, sha256: PurelineNativeAssets.sha256(data))]
        var total = 0
        try PurelineNativeAssets.verifyDirectory(root, files: expected, totalBytes: &total)
        XCTAssertEqual(total, 3)
        try Data([1, 2, 4]).write(to: file)
        total = 0; XCTAssertThrowsError(try PurelineNativeAssets.verifyDirectory(root, files: expected, totalBytes: &total))
        try data.write(to: file)
        let extra = root.appendingPathComponent("extra.bin")
        try Data([0]).write(to: extra)
        total = 0; XCTAssertThrowsError(try PurelineNativeAssets.verifyDirectory(root, files: expected, totalBytes: &total))
        try FileManager.default.removeItem(at: extra)
        try FileManager.default.removeItem(at: file)
        total = 0; XCTAssertThrowsError(try PurelineNativeAssets.verifyDirectory(root, files: expected, totalBytes: &total))
        try FileManager.default.createSymbolicLink(at: file, withDestinationURL: Bundle.main.bundleURL)
        total = 0; XCTAssertThrowsError(try PurelineNativeAssets.verifyDirectory(root, files: expected, totalBytes: &total))
    }

    func testCompiledResourceRejectsDuplicateAndTraversal() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let data = Data([1]); try data.write(to: root.appendingPathComponent("weight.bin"))
        let value = PurelineNativeAssets.FileIdentity(path: "weight.bin", bytes: 1, sha256: PurelineNativeAssets.sha256(data))
        var total = 0
        XCTAssertThrowsError(try PurelineNativeAssets.verifyDirectory(root, files: [value, value], totalBytes: &total))
        let unsafe = PurelineNativeAssets.FileIdentity(path: "../weight.bin", bytes: 1, sha256: value.sha256)
        total = 0; XCTAssertThrowsError(try PurelineNativeAssets.verifyDirectory(root, files: [unsafe], totalBytes: &total))
    }

    func testProductBankRejectsOriginalAndAlteredData() async throws {
        let original = try XCTUnwrap(Bundle.main.url(forResource: "MobileCLIP2S2PromptEmbeddings", withExtension: "json"))
        do { _ = try PurelineMobileCLIPService.decodeBank(Data(contentsOf: original)); XCTFail("Accepted Vendor bank") }
        catch { }
        var data = try PurelineNativeAssets.shared.verified().bankData
        data[data.startIndex] ^= 1
        do { _ = try PurelineMobileCLIPService.decodeBank(data); XCTFail("Accepted altered bank") }
        catch { }
    }

    func testPromotedGeometryMatchesQualifiedAdapterWithoutModelCalls() throws {
        for (width, height) in [(1, 1), (17, 9), (9, 17), (433, 231)] {
            let pixels = (0..<(width * height * 3)).map { UInt8(($0 * 31 + 17) % 256) }
            let expected = try NativeYOLOXCore.prepareRGB(pixels, width: width, height: height)
            let actual = try PurelineYOLOXCore.prepareRGB(pixels, width: width, height: height)
            XCTAssertEqual(actual.tensor, expected.tensor)
            XCTAssertEqual(actual.scale, expected.scale)
            XCTAssertEqual(actual.resizedWidth, expected.resizedWidth)
            XCTAssertEqual(actual.resizedHeight, expected.resizedHeight)
        }
        var output = [Float](repeating: 0, count: 3549 * 85)
        for (row, center) in [(0, Float(208)), (1, Float(209)), (2, Float(40))] {
            let p = row * 85; output[p] = center; output[p + 1] = center
            output[p + 2] = 60; output[p + 3] = 80; output[p + 4] = 0.9; output[p + 5] = 0.8
        }
        let expected = try NativeYOLOXCore.decode(output, width: 416, height: 416, scale: 1)
        let actual = try PurelineYOLOXCore.decode(output, width: 416, height: 416, scale: 1)
        let encoder = JSONEncoder(); encoder.outputFormatting = [.sortedKeys]
        XCTAssertEqual(try encoder.encode(actual), try encoder.encode(expected))
    }
}
