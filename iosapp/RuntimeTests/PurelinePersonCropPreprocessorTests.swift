import CoreGraphics
import CoreFoundation
import Foundation
@testable import ImageFilterCore
import XCTest

final class PurelinePersonCropPreprocessorTests: XCTestCase {
    func testSquareBodyPreservesExactInputObject() throws {
        let crop = try makeCrop(width: 80, height: 80)
        let output = try PurelinePersonCropPreprocessor.prepare(crop, sourceFaceRects: [], cropFaceRects: [])
        XCTAssertEqual(output.adjustment, .unchanged)
        XCTAssertTrue(output.crop.image === crop.image)
    }

    func testFaceAlreadyInsideCenterSquareKeepsOriginalPreprocessing() throws {
        let crop = try makeCrop(width: 40, height: 120)
        let output = try PurelinePersonCropPreprocessor.prepare(crop,
            sourceFaceRects: [CGRect(x: 10, y: 50, width: 20, height: 20)], cropFaceRects: [])
        XCTAssertFalse(output.padded)
        XCTAssertTrue(output.crop.image === crop.image)
    }

    func testFaceElsewhereDoesNotTurnFacelessBodyFitIntoFaceEvidence() throws {
        let crop = try makeCrop(width: 23, height: 70, origin: CGPoint(x: 100, y: 0))
        let output = try PurelinePersonCropPreprocessor.prepare(crop,
            sourceFaceRects: [CGRect(x: 30, y: 10, width: 40, height: 40)], cropFaceRects: [])
        XCTAssertEqual(output.adjustment, .bodyAspectFit,
            "A face elsewhere is not a witness for this crop; the body still retains its own full extent")
        XCTAssertFalse(output.shifted)
    }

    func testPartiallyContainedFaceIsNotMisrepresentedAsWholeFaceProof() throws {
        let crop = try makeCrop(width: 40, height: 120)
        let output = try PurelinePersonCropPreprocessor.prepare(crop,
            sourceFaceRects: [CGRect(x: -5, y: 5, width: 20, height: 20)], cropFaceRects: [])
        XCTAssertEqual(output.adjustment, .bodyAspectFit)
        XCTAssertFalse(output.shifted)
    }

    func testSingleFaceUsesNearestContainingSquareAndPreservesSourceMetadata() throws {
        let crop = try makeCrop(width: 40, height: 120)
        let output = try PurelinePersonCropPreprocessor.prepare(crop,
            sourceFaceRects: [CGRect(x: 10, y: 39, width: 20, height: 20)], cropFaceRects: [])
        XCTAssertTrue(output.shifted)
        XCTAssertFalse(output.padded)
        XCTAssertEqual(output.crop.image.width, 40)
        XCTAssertEqual(output.crop.image.height, 40)
        XCTAssertEqual(PurelinePersonCropPreprocessor.minimumFacePreservingSquare(cropRect: crop.pixelRect,
            faceRects: [CGRect(x: 10, y: 39, width: 20, height: 20)]), CGRect(x: 0, y: 39, width: 40, height: 40))
        XCTAssertEqual(output.crop.id, crop.id)
        XCTAssertEqual(output.crop.sourceBoundingBox, crop.sourceBoundingBox)
        XCTAssertEqual(output.crop.pixelRect, crop.pixelRect)
        XCTAssertEqual(output.crop.detectionSource, crop.detectionSource)
    }

    func testPaddedPortraitKeepsBothImageEndsAndBlackSideMargins() throws {
        let crop = try makeCrop(width: 40, height: 120, coloredEnds: true)
        let output = try PurelinePersonCropPreprocessor.prepare(crop,
            sourceFaceRects: [CGRect(x: 10, y: 5, width: 20, height: 20),
                CGRect(x: 10, y: 95, width: 20, height: 20)], cropFaceRects: [])
        XCTAssertTrue(output.padded)
        XCTAssertFalse(output.shifted, "No square of the original short side can contain both faces")
        // The source has different colors at its two ends. Both survive with
        // their original ordering; a center crop would remove both markers.
        let topSource = try pixel(crop.image, x: 20, y: 5)
        let bottomSource = try pixel(crop.image, x: 20, y: 114)
        let topOutput = try pixel(output.crop.image, x: 128, y: 10)
        let bottomOutput = try pixel(output.crop.image, x: 128, y: 244)
        for channel in 0..<3 {
            XCTAssertEqual(Double(topOutput[channel]), Double(topSource[channel]), accuracy: 2)
            XCTAssertEqual(Double(bottomOutput[channel]), Double(bottomSource[channel]), accuracy: 2)
        }
        XCTAssertNotEqual(Array(topSource.prefix(3)), Array(bottomSource.prefix(3)))
        XCTAssertEqual(Array(try pixel(output.crop.image, x: 5, y: 128).prefix(3)), [0, 0, 0])
        XCTAssertEqual(Array(try pixel(output.crop.image, x: 250, y: 128).prefix(3)), [0, 0, 0])
    }

    func testVisionToTopLeftPixelMappingConservativelyIncludesFaceBounds() throws {
        let face = try XCTUnwrap(PurelinePersonCropPreprocessor.pixelFace(
            visionBox: CGRect(x: 0.101, y: 0.801, width: 0.199, height: 0.099), width: 100, height: 400))
        XCTAssertEqual(face.minX, 10)
        XCTAssertEqual(face.maxX, 30, accuracy: 1)
        XCTAssertLessThanOrEqual(face.minY, 40)
        XCTAssertGreaterThanOrEqual(face.maxY, 79)
        XCTAssertTrue(PurelinePersonCropPreprocessor.needsFacePreservation(
            cropRect: CGRect(x: 0, y: 0, width: 100, height: 400), faceRects: [face]))
    }

    func testEdgeFacePixelMappingClipsOnlyPixelsOutsideTheSourceImage() throws {
        let face = try XCTUnwrap(PurelinePersonCropPreprocessor.pixelFace(
            visionBox: CGRect(x: -0.1, y: 0.25, width: 0.3, height: 0.5), width: 100, height: 100))
        XCTAssertEqual(face.minX, 0)
        XCTAssertEqual(face.maxX, 20, accuracy: 1)
        XCTAssertEqual(face.minY, 25)
        XCTAssertEqual(face.maxY, 75)
        XCTAssertNil(PurelinePersonCropPreprocessor.pixelFace(
            visionBox: CGRect(x: -1, y: 0.25, width: 0.2, height: 0.5), width: 100, height: 100))
    }

    func testCropLocalFacesUseActualSourceCropOffset() throws {
        let crop = try makeCrop(width: 40, height: 120, origin: CGPoint(x: 300, y: 200))
        let output = try PurelinePersonCropPreprocessor.prepare(crop, sourceFaceRects: [],
            cropFaceRects: [CGRect(x: 5, y: 5, width: 20, height: 20)])
        XCTAssertTrue(output.shifted)
        XCTAssertFalse(output.padded)
        let centered = try PurelinePersonCropPreprocessor.prepare(crop, sourceFaceRects: [],
            cropFaceRects: [CGRect(x: 5, y: 50, width: 20, height: 20)])
        XCTAssertFalse(centered.padded)
    }

    func testPortraitAndLandscapeShiftsKeepExactSourcePixels() throws {
        for dimensions in [(40, 120), (120, 40)] {
            let crop = try makeCrop(width: dimensions.0, height: dimensions.1, coloredEnds: true)
            let portrait = dimensions.1 > dimensions.0
            let face = portrait ? CGRect(x: 10, y: 5, width: 20, height: 20)
                : CGRect(x: 95, y: 10, width: 20, height: 20)
            let square = try XCTUnwrap(PurelinePersonCropPreprocessor.minimumFacePreservingSquare(
                cropRect: crop.pixelRect, faceRects: [face]))
            XCTAssertEqual(square, portrait ? CGRect(x: 0, y: 5, width: 40, height: 40)
                : CGRect(x: 75, y: 0, width: 40, height: 40))
            let output = try PurelinePersonCropPreprocessor.prepare(crop, sourceFaceRects: [face], cropFaceRects: [])
            XCTAssertTrue(output.shifted)
            XCTAssertFalse(output.padded)
            for point in [(1, 1), (20, 20), (38, 38)] {
                let actual = try pixel(output.crop.image, x: point.0, y: point.1)
                let expected = try pixel(crop.image, x: Int(square.minX) + point.0, y: Int(square.minY) + point.1)
                XCTAssertEqual(Array(actual.prefix(3)), Array(expected.prefix(3)))
            }
        }
    }

    func testShiftRetainsAllKnownFacesIncludingThosePreviouslyCentered() throws {
        let crop = try makeCrop(width: 40, height: 120)
        let faces = [CGRect(x: 10, y: 20, width: 20, height: 10), CGRect(x: 10, y: 50, width: 20, height: 10)]
        let square = try XCTUnwrap(PurelinePersonCropPreprocessor.minimumFacePreservingSquare(cropRect: crop.pixelRect, faceRects: faces))
        XCTAssertEqual(square, CGRect(x: 0, y: 20, width: 40, height: 40))
        XCTAssertTrue(faces.allSatisfy { square.contains($0) })
        let output = try PurelinePersonCropPreprocessor.prepare(crop, sourceFaceRects: faces, cropFaceRects: [])
        XCTAssertTrue(output.shifted)
    }

    func testMovingToOneFaceCannotDiscardAnotherAlreadyVisibleFace() throws {
        let crop = try makeCrop(width: 40, height: 120)
        let faces = [CGRect(x: 10, y: 10, width: 20, height: 10), CGRect(x: 10, y: 45, width: 20, height: 10)]
        XCTAssertNil(PurelinePersonCropPreprocessor.minimumFacePreservingSquare(cropRect: crop.pixelRect, faceRects: faces))
        let output = try PurelinePersonCropPreprocessor.prepare(crop, sourceFaceRects: faces, cropFaceRects: [])
        XCTAssertTrue(output.padded)
        XCTAssertFalse(output.shifted)
    }

    func testWholeImageFallbackNeverTradesItsFrameForAFaceShift() throws {
        let crop = try makeCrop(width: 40, height: 120, source: .wholeImageFallback)
        let output = try PurelinePersonCropPreprocessor.prepare(crop,
            sourceFaceRects: [CGRect(x: 10, y: 5, width: 20, height: 20)], cropFaceRects: [])
        XCTAssertEqual(output.adjustment, .wholeImageAspectFit)
        XCTAssertTrue(output.padded)
        XCTAssertFalse(output.shifted)
        XCTAssertEqual(output.crop.image.width, 256)
        XCTAssertEqual(output.crop.image.height, 256)
    }

    func testWholeImageFallbackRetainsBothEndsWithoutARecognizedFace() throws {
        for dimensions in [(40, 120), (120, 40)] {
            let crop = try makeCrop(width: dimensions.0, height: dimensions.1,
                coloredEnds: true, source: .wholeImageFallback)
            let output = try PurelinePersonCropPreprocessor.prepare(crop, sourceFaceRects: [], cropFaceRects: [])
            XCTAssertTrue(output.padded)
            XCTAssertEqual(output.crop.image.width, 256)
            XCTAssertEqual(output.crop.image.height, 256)
            XCTAssertEqual(output.crop.id, crop.id)
            XCTAssertEqual(output.crop.detectionSource, .wholeImageFallback)
            XCTAssertEqual(output.crop.pixelRect, crop.pixelRect)
            XCTAssertEqual(output.crop.sourceBoundingBox, crop.sourceBoundingBox)
            let portrait = dimensions.1 > dimensions.0
            let firstSource = try pixel(crop.image, x: portrait ? 20 : 5, y: portrait ? 5 : 20)
            let lastSource = try pixel(crop.image, x: portrait ? 20 : 114, y: portrait ? 114 : 20)
            let firstOutput = try pixel(output.crop.image, x: portrait ? 128 : 10, y: portrait ? 10 : 128)
            let lastOutput = try pixel(output.crop.image, x: portrait ? 128 : 244, y: portrait ? 244 : 128)
            for channel in 0..<3 {
                XCTAssertEqual(Double(firstOutput[channel]), Double(firstSource[channel]), accuracy: 2)
                XCTAssertEqual(Double(lastOutput[channel]), Double(lastSource[channel]), accuracy: 2)
            }
            XCTAssertNotEqual(Array(firstSource.prefix(3)), Array(lastSource.prefix(3)))
        }
    }

    func testSquareWholeImageFallbackPreservesExactInput() throws {
        let crop = try makeCrop(width: 80, height: 80, source: .wholeImageFallback)
        let output = try PurelinePersonCropPreprocessor.prepare(crop, sourceFaceRects: [], cropFaceRects: [])
        XCTAssertFalse(output.padded)
        XCTAssertTrue(output.crop.image === crop.image)
    }

    func testBodyRuleDoesNotChangeFacelessFaceFallback() throws {
        let crop = try makeCrop(width: 120, height: 40, source: .faceFallback)
        let output = try PurelinePersonCropPreprocessor.prepare(crop, sourceFaceRects: [], cropFaceRects: [])
        XCTAssertEqual(output.adjustment, .unchanged)
        XCTAssertTrue(output.crop.image === crop.image)
    }

    func testFacelessBodyFitRetainsBothEndsAndOriginalIdentity() throws {
        for dimensions in [(40, 120), (120, 40)] {
            let crop = try makeCrop(width: dimensions.0, height: dimensions.1,
                origin: CGPoint(x: 300, y: 200), coloredEnds: true)
            let output = try PurelinePersonCropPreprocessor.prepare(crop, sourceFaceRects: [], cropFaceRects: [])
            XCTAssertEqual(output.adjustment, .bodyAspectFit)
            XCTAssertEqual(output.crop.image.width, 256)
            XCTAssertEqual(output.crop.image.height, 256)
            XCTAssertEqual(output.crop.id, crop.id)
            XCTAssertEqual(output.crop.detectionSource, .humanRectangle)
            XCTAssertEqual(output.crop.detectionConfidence, crop.detectionConfidence)
            XCTAssertEqual(output.crop.pixelRect, crop.pixelRect)
            XCTAssertEqual(output.crop.sourceBoundingBox, crop.sourceBoundingBox)
            XCTAssertEqual(output.crop.expandedBoundingBox, crop.expandedBoundingBox)
            let portrait = dimensions.1 > dimensions.0
            let firstSource = try pixel(crop.image, x: portrait ? 20 : 5, y: portrait ? 5 : 20)
            let lastSource = try pixel(crop.image, x: portrait ? 20 : 114, y: portrait ? 114 : 20)
            let firstOutput = try pixel(output.crop.image, x: portrait ? 128 : 10, y: portrait ? 10 : 128)
            let lastOutput = try pixel(output.crop.image, x: portrait ? 128 : 244, y: portrait ? 244 : 128)
            for channel in 0..<3 {
                XCTAssertEqual(Double(firstOutput[channel]), Double(firstSource[channel]), accuracy: 2)
                XCTAssertEqual(Double(lastOutput[channel]), Double(lastSource[channel]), accuracy: 2)
            }
            XCTAssertNotEqual(Array(firstSource.prefix(3)), Array(lastSource.prefix(3)))
            let margin = try pixel(output.crop.image, x: portrait ? 5 : 128, y: portrait ? 128 : 5)
            XCTAssertEqual(Array(margin.prefix(3)), [0, 0, 0])
        }
    }

    func testExistingCropLocalNudeFaceWitnessPreventsFacelessBodyRule() throws {
        let crop = try makeCrop(width: 40, height: 120, origin: CGPoint(x: 300, y: 200))
        let output = try PurelinePersonCropPreprocessor.prepare(crop, sourceFaceRects: [],
            cropFaceRects: [CGRect(x: 10, y: 50, width: 20, height: 20)])
        XCTAssertEqual(output.adjustment, .unchanged)
        XCTAssertTrue(output.crop.image === crop.image)
    }

    private func makeCrop(width: Int, height: Int, origin: CGPoint = .zero, coloredEnds: Bool = false,
                          source: DetectionSource = .humanRectangle) throws -> PersonCrop {
        let context = try XCTUnwrap(CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
            bytesPerRow: width * 4, space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue))
        context.setFillColor(CGColor(gray: 0.5, alpha: 1))
        context.fill(CGRect(x: 0, y: 0, width: width, height: height))
        if coloredEnds {
            context.setFillColor(CGColor(red: 1, green: 0, blue: 0, alpha: 1))
            context.fill(width > height ? CGRect(x: 0, y: 0, width: 20, height: height)
                : CGRect(x: 0, y: 0, width: width, height: 20))
            context.setFillColor(CGColor(red: 0, green: 0, blue: 1, alpha: 1))
            context.fill(width > height ? CGRect(x: width - 20, y: 0, width: 20, height: height)
                : CGRect(x: 0, y: height - 20, width: width, height: 20))
        }
        return PersonCrop(id: UUID(), image: try XCTUnwrap(context.makeImage()),
            sourceBoundingBox: CGRect(x: 0, y: 0, width: 1, height: 1),
            expandedBoundingBox: CGRect(x: 0, y: 0, width: 1, height: 1),
            pixelRect: CGRect(x: origin.x, y: origin.y, width: CGFloat(width), height: CGFloat(height)),
            detectionConfidence: 0.9, detectionSource: source)
    }

    private func pixel(_ image: CGImage, x: Int, y: Int) throws -> [UInt8] {
        // Cropped CGImages may share a provider with a larger source. Render
        // their visible pixels before reading, so this checks image content
        // rather than assumptions about the provider's storage layout.
        let context = try XCTUnwrap(CGContext(data: nil, width: image.width, height: image.height,
            bitsPerComponent: 8, bytesPerRow: image.width * 4, space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue))
        context.interpolationQuality = .none
        context.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
        let rendered = try XCTUnwrap(context.makeImage())
        let data = try XCTUnwrap(rendered.dataProvider?.data)
        let bytes = try XCTUnwrap(CFDataGetBytePtr(data))
        let offset = y * rendered.bytesPerRow + x * 4
        XCTAssertEqual(rendered.bitsPerPixel, 32)
        return (0..<4).map { bytes[offset + $0] }
    }
}
