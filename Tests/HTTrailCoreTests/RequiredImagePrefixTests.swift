import Foundation
import XCTest
@testable import HTTrailCore

/// Fixed synthetic bytes, system decoder only. No model or public network.
final class RequiredImagePrefixTests: XCTestCase {
    func testEverySplitOfRasterAndSVGSignaturesRequiresInspection() throws {
        let samples: [(Data, String)] = [
            (Data([0xff, 0xd8, 0xff, 0xe0]), "image/jpeg"),
            (Data([0x89,0x50,0x4e,0x47,0x0d,0x0a,0x1a,0x0a]), "image/png"),
            (Data("GIF89a".utf8), "image/gif"),
            (Data("RIFF0000WEBP".utf8), "image/webp"),
            (Data([0,0,0,32]) + Data("ftypmif1".utf8), "image/heif"),
            (Data([0,0,0,32]) + Data("ftypisom0000avif00000000".utf8), "image/avif"),
            (Data("<?xml version='1.0'?><!--ok--><svg width='1'/>".utf8), "image/svg+xml"),
            (Data([0xef,0xbb,0xbf]) + Data(" \n<x:svg xmlns:x='http://www.w3.org/2000/svg'/>".utf8), "image/svg+xml")
        ]
        for (data, mime) in samples {
            for split in 0...data.count {
                let budget = RequiredImagePrefixBudget()
                let owner = try RequiredImagePrefix(headers: [], budget: budget)
                var kind = try owner.append(Data(data.prefix(split)))
                if kind == .pending { kind = try owner.append(Data(data.dropFirst(split)), final: true) }
                XCTAssertEqual(kind, .image(mime), "split=\(split)")
                owner.release()
                XCTAssertEqual(budget.snapshot.owners, 0); XCTAssertEqual(budget.snapshot.bytes, 0)
            }
        }
    }

    func testLateISOImageBrandCannotBeReleasedAfterThirtyTwoBytes() throws {
        let data = Data([0, 0, 0, 80]) + Data("ftypisom".utf8) + Data(repeating: 0, count: 4)
            + Data(repeating: 120, count: 60) + Data("avif".utf8)
        XCTAssertEqual(data.count, 80)
        for split in 12..<80 {
            let owner = try RequiredImagePrefix(headers: [])
            XCTAssertEqual(try owner.append(Data(data.prefix(split))), .pending)
            XCTAssertEqual(try owner.append(Data(data.dropFirst(split)), final: true), .image("image/avif"))
            owner.release()
        }
    }

    func testFinalTransportChunkDoesNotMakeTruncatedDecodedPrefixComplete() throws {
        let budget = RequiredImagePrefixBudget()
        let owner = try RequiredImagePrefix(headers: [], budget: budget)
        XCTAssertThrowsError(try owner.append(Data(repeating: 32, count: 512) + Data("<svg/>".utf8), final: true))
        owner.release()
        XCTAssertEqual(budget.snapshot.owners, 0)
        XCTAssertEqual(budget.snapshot.bytes, 0)
    }

    func testNonImageEncodedPrefixIsByteIdenticalAndNotAnImageVerdict() throws {
        for encoding in ["gzip", "deflate"] {
            let data = fixture("text", encoding)
            let owner = try RequiredImagePrefix(headers: [HeaderPair(name: "Content-Encoding", value: encoding)])
            let kind = try owner.append(data, final: true)
            XCTAssertEqual(kind, .nonImage)
            XCTAssertEqual(owner.takeNonImageBytes(), data)
        }
    }

    func testCompressedImageDecodedBodyAndEndIntegrityAreBounded() throws {
        for encoding in ["gzip", "deflate"] {
            let data = fixture("image", encoding), expected = fixture("image", "raw")
            for split in [1, 9, 16, data.count / 2, data.count] {
                let owner = try RequiredImagePrefix(headers: [HeaderPair(name: "Content-Encoding", value: encoding)])
                var offset = min(split, data.count)
                var kind = try owner.append(Data(data.prefix(offset)))
                while kind == .pending && offset < data.count {
                    kind = try owner.append(Data(data[offset...offset])); offset += 1
                }
                XCTAssertEqual(kind, .image("image/jpeg"))
                var decoded = try owner.startImage(maximumBytes: 4096)
                decoded.append(try owner.appendImage(Data(data.dropFirst(offset)), remainingOutputBytes: 4096 - decoded.count))
                decoded.append(try owner.finishImage(remainingOutputBytes: 4096 - decoded.count))
                XCTAssertEqual(decoded, expected)
            }
        }
    }

    func testTruncatedAndConcatenatedCompressedImagesCannotComplete() throws {
        for bytes in [fixture("image", "gzip").dropLast(3), fixture("image", "gzip") + fixture("text", "gzip")] {
            let owner = try RequiredImagePrefix(headers: [HeaderPair(name: "Content-Encoding", value: "gzip")])
            XCTAssertThrowsError(try {
                let data = Data(bytes)
                _ = try owner.append(Data(data.prefix(16)))
                var output = try owner.startImage(maximumBytes: 4096)
                output.append(try owner.appendImage(Data(data.dropFirst(16)), remainingOutputBytes: 4096 - output.count))
                _ = try owner.finishImage(remainingOutputBytes: 4096 - output.count)
            }())
        }
    }

    func testCompressedBombAndUnknownEncodingDoNotBecomeOriginalStreams() throws {
        let owner = try RequiredImagePrefix(headers: [HeaderPair(name: "Content-Encoding", value: "gzip")])
        XCTAssertThrowsError(try owner.append(fixture("prolog", "gzip"), final: true))
        for encoding in ["br", "zstd", "gzip, deflate", "unknown"] {
            XCTAssertThrowsError(try RequiredImagePrefix(headers: [HeaderPair(name: "Content-Encoding", value: encoding)]))
        }
        let image = try RequiredImagePrefix(headers: [HeaderPair(name: "Content-Encoding", value: "gzip")])
        XCTAssertEqual(try image.append(fixture("image", "gzip")), .image("image/jpeg"))
        XCTAssertThrowsError(try image.startImage(maximumBytes: 20))
    }

    func testAggregateAndOwnerCapsReleaseOnAllOwnedDestructionPaths() throws {
        let budget = RequiredImagePrefixBudget(maximumOwners: 128, maximumBytes: 128)
        var owners: [RequiredImagePrefix] = []
        for _ in 0..<128 { owners.append(try RequiredImagePrefix(headers: [], budget: budget)) }
        XCTAssertThrowsError(try RequiredImagePrefix(headers: [], budget: budget))
        XCTAssertEqual(budget.snapshot.owners, 128)
        for owner in owners { XCTAssertEqual(try owner.append(Data([32])), .pending) }
        XCTAssertThrowsError(try owners[0].append(Data([32])))
        XCTAssertEqual(budget.snapshot.bytes, 128)
        owners.removeAll()
        XCTAssertEqual(budget.snapshot.owners, 0); XCTAssertEqual(budget.snapshot.bytes, 0)
        let again = try RequiredImagePrefix(headers: [], budget: budget)
        again.release(); again.release()
        XCTAssertEqual(budget.snapshot.owners, 0)
    }

    func testDeadlineIsImmutableAcrossProgressAndTinyPrefixFragments() throws {
        let owner = try RequiredImagePrefix(headers: [], now: 100, maximumSeconds: 18)
        XCTAssertEqual(try owner.append(Data([32]), now: 100 + 17_000_000_000), .pending)
        XCTAssertThrowsError(try owner.append(Data([32]), now: 100 + 18_000_000_000))
        owner.release()
    }

    func testPrologLimitAndMalformedUTF16CannotReleaseUnclassifiedOriginal() throws {
        for bytes in [Data(repeating: 32, count: 512), Data("<!--".utf8) + Data(repeating: 120, count: 508), Data([0xff,0xfe,60,0])] {
            let owner = try RequiredImagePrefix(headers: [])
            XCTAssertThrowsError(try owner.append(bytes))
            owner.release()
        }
    }

    func testCodecIntersectionRespectsQValuesAndOffCallerCanPreserveOriginal() {
        let cases: [(String?, String)] = [
            (nil, "identity"), ("", "identity"), ("identity", "identity"),
            ("gzip;q=0.4, br;q=1, deflate;q=0", "gzip;q=0.4, deflate;q=0.0, identity"),
            ("br, zstd, identity;q=0", "identity;q=0.0"),
            ("*;q=0", "identity;q=0"),
            ("gzip;q=0, gzip;q=1, identity;q=0", "gzip;q=0.0, identity;q=0.0"),
            ("*;q=0.5, identity;q=0.1", "gzip;q=0.5, x-gzip;q=0.5, deflate;q=0.5, identity;q=0.1"),
            ("gzip;q=NaN", "identity;q=0")
        ]
        for (value, expected) in cases {
            let headers = value.map { [HeaderPair(name: "Accept-Encoding", value: $0)] } ?? []
            XCTAssertEqual(RequiredImageAcceptEncoding.supported(headers), expected)
        }
    }

    private func fixture(_ name: String, _ encoding: String) -> Data {
        Data(base64Encoded: Self.fixtures[name]![encoding]!)!
    }
    private static let fixtures: [String: [String: String]] = [
        "text": ["raw": "Ym9keSB7IGNvbG9yOiBibHVlOyB9Cm5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQgbm9ybWFsLWNzcy1jb250ZW50IG5vcm1hbC1jc3MtY29udGVudCBub3JtYWwtY3NzLWNvbnRlbnQg", "gzip": "H4sIAAAAAAACA0vKT6lUqFZIzs/JL7JSSMopTbVWqOXKyy/KTczRTS4u1k3OzytJzStRGBUaFRoVGhUaFRqGQgCqZ7Q0BgYAAA==", "deflate": "eJxLyk+pVKhWSM7PyS+yUkjKKU21Vqjlyssvyk3M0U0uLtZNzs8rSc0rURgVGhUaFRoVGhUahkIA+eFNuw=="],
        "image": ["raw": "/9j/UkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkVSRVFVSVJFRC1JTUFHRS1GSVhUVVJFUkVRVUlSRUQtSU1BR0UtRklYVFVSRVJFUVVJUkVELUlNQUdFLUZJWFRVUkU=", "gzip": "H4sIAAAAAAACA/t/43+Qa2CoZ5Cri66nr6O7q66bZ0RIaJDrqOio6KjoqOio6KjoqOio6KjoqOjwFAUA0ulX9AMLAAA=", "deflate": "eJz7f+N/kGtgqGeQq4uup6+ju6uum2dESGiQ66joqOio6KjoqOio6KjoqOio6Kjo8BQFAIZAJYQ="],
        "prolog": ["raw": "ICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgPHN2Zz48L3N2Zz4=", "gzip": "H4sIAAAAAAACA1NQGAUjGtgUl6Xb2eiDSAB/WCA5DAIAAA==", "deflate": "eJxTUBgFIxrYFJel29nog0gAPihD5A=="],
        "xml": ["raw": "PD94bWwgdmVyc2lvbj0iMS4wIj8+PCEtLWZpeHR1cmUtLT48c3ZnIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+PC9zdmc+", "gzip": "H4sIAAAAAAACAxXKMQ6AIAwAwK8gO7TqZkp9DSKJggEEni9Otxzt/b5EtSn7GIycNcqdaVLq8L28ySrFlKsTY4Vs5FnKswG01nRbdUwOFkSEMSTTD3998y7nUQAAAA==", "deflate": "eJwVyjEOgCAMAMCvIDu06mZKfQ0iiYIBBJ4vTrcc7f2+RLUp+xiMnDXKnWlS6vC9vMkqxZSrE2OFbORZyrMBtNZ0W3VMDhZEhDEk0w9/LR0Z5w=="]
    ]
}
