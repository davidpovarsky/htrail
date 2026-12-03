import CoreGraphics
import Foundation

/// Whole-image and faceless body crops retain their complete source frame.
/// Known-face crops keep the established minimal shift/aspect-fit behavior;
/// square and already-centered known-face crops retain their original input.
nonisolated enum PurelinePersonCropPreprocessor {
    enum Failure: Error { case invalidGeometry, allocationFailed }
    nonisolated enum Adjustment: Equatable, Sendable { case unchanged, faceShift, faceAspectFit, wholeImageAspectFit, bodyAspectFit }
    nonisolated struct Prepared: Sendable {
        let crop: PersonCrop
        let adjustment: Adjustment
        var padded: Bool { adjustment == .faceAspectFit || adjustment == .wholeImageAspectFit || adjustment == .bodyAspectFit }
        var shifted: Bool { adjustment == .faceShift }
        var changed: Bool { adjustment != .unchanged }
    }

    static func centerSquare(in rect: CGRect) -> CGRect {
        let side = min(rect.width, rect.height)
        return CGRect(x: rect.midX - side / 2, y: rect.midY - side / 2, width: side, height: side)
    }

    /// Vision uses a lower-left normalized origin; CGImage crop rectangles use
    /// source pixels with the top-left mapping used by the existing cropper.
    static func pixelFace(visionBox: CGRect, width: Int, height: Int) -> CGRect? {
        guard width > 0, height > 0, let visible = PurelineInspectionEvidence.visibleImageRect(visionBox) else { return nil }
        let left = floor(visible.minX * CGFloat(width))
        let top = floor((1 - visible.maxY) * CGFloat(height))
        let right = ceil(visible.maxX * CGFloat(width))
        let bottom = ceil((1 - visible.minY) * CGFloat(height))
        let rect = CGRect(x: left, y: top, width: right - left, height: bottom - top)
        return rect.isEmpty ? nil : rect
    }

    static func needsFacePreservation(cropRect: CGRect, faceRects: [CGRect]) -> Bool {
        guard cropRect.width != cropRect.height, cropRect.width > 0, cropRect.height > 0 else { return false }
        let square = centerSquare(in: cropRect)
        return containedFaces(cropRect: cropRect, faceRects: faceRects).contains { !square.contains($0) }
    }

    /// Keep the original square size and move it only as far as needed to
    /// contain every known face in the source crop. Pixel-aligned bounds avoid
    /// a later raster rounding operation clipping a face at the chosen edge.
    static func minimumFacePreservingSquare(cropRect: CGRect, faceRects: [CGRect]) -> CGRect? {
        let faces = containedFaces(cropRect: cropRect, faceRects: faceRects)
        guard !faces.isEmpty, cropRect.width > 0, cropRect.height > 0 else { return nil }
        let side = min(cropRect.width, cropRect.height)
        let lowX = ceil(max(cropRect.minX, faces.map(\.maxX).max()! - side))
        let highX = floor(min(cropRect.maxX - side, faces.map(\.minX).min()!))
        let lowY = ceil(max(cropRect.minY, faces.map(\.maxY).max()! - side))
        let highY = floor(min(cropRect.maxY - side, faces.map(\.minY).min()!))
        guard lowX <= highX, lowY <= highY else { return nil }
        let center = centerSquare(in: cropRect)
        let square = CGRect(x: floor(min(highX, max(lowX, center.minX))),
            y: floor(min(highY, max(lowY, center.minY))), width: side, height: side)
        guard cropRect.contains(square), faces.allSatisfy({ square.contains($0) }) else { return nil }
        return square
    }

    private static func containedFaces(cropRect: CGRect, faceRects: [CGRect]) -> [CGRect] {
        faceRects.filter { face in
            !face.isEmpty && !face.isNull
                && [face.minX, face.minY, face.width, face.height].allSatisfy(\.isFinite)
                && cropRect.contains(face)
        }
    }

    /// Only a fixed 256-square destination is allocated, never a full-size square
    /// of a tall source image. NudeNet retains the unmodified original crop.
    static func prepare(_ crop: PersonCrop, sourceFaceRects: [CGRect], cropFaceRects: [CGRect]) throws -> Prepared {
        let localFaces = cropFaceRects.map { $0.offsetBy(dx: crop.pixelRect.minX, dy: crop.pixelRect.minY) }
        let faces = sourceFaceRects + localFaces
        let wholeFrameRequiresFit = crop.detectionSource == .wholeImageFallback
            && crop.image.width != crop.image.height
        let facelessBodyRequiresFit = crop.detectionSource == .humanRectangle
            && crop.image.width != crop.image.height
            && containedFaces(cropRect: crop.pixelRect, faceRects: faces).isEmpty
        guard wholeFrameRequiresFit || facelessBodyRequiresFit
            || needsFacePreservation(cropRect: crop.pixelRect, faceRects: faces)
        else { return Prepared(crop: crop, adjustment: .unchanged) }
        guard crop.image.width > 0, crop.image.height > 0 else { throw Failure.invalidGeometry }
        if !wholeFrameRequiresFit, !facelessBodyRequiresFit,
           let square = minimumFacePreservingSquare(cropRect: crop.pixelRect, faceRects: faces) {
            let localSquare = square.offsetBy(dx: -crop.pixelRect.minX, dy: -crop.pixelRect.minY)
            guard let image = crop.image.cropping(to: localSquare), image.width == image.height,
                  image.width == Int(square.width) else { throw Failure.allocationFailed }
            return replacedImage(image, in: crop, adjustment: .faceShift)
        }
        let size = 256
        guard let context = CGContext(data: nil, width: size, height: size, bitsPerComponent: 8,
            bytesPerRow: size * 4, space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { throw Failure.allocationFailed }
        context.setFillColor(CGColor(gray: 0, alpha: 1))
        context.fill(CGRect(x: 0, y: 0, width: size, height: size))
        let scale = CGFloat(size) / CGFloat(max(crop.image.width, crop.image.height))
        let width = CGFloat(crop.image.width) * scale, height = CGFloat(crop.image.height) * scale
        let destination = CGRect(x: (CGFloat(size) - width) / 2, y: (CGFloat(size) - height) / 2, width: width, height: height)
        context.interpolationQuality = .high
        context.draw(crop.image, in: destination)
        guard let image = context.makeImage() else { throw Failure.allocationFailed }
        let adjustment: Adjustment = wholeFrameRequiresFit ? .wholeImageAspectFit
            : facelessBodyRequiresFit ? .bodyAspectFit : .faceAspectFit
        return replacedImage(image, in: crop, adjustment: adjustment)
    }

    private static func replacedImage(_ image: CGImage, in crop: PersonCrop, adjustment: Adjustment) -> Prepared {
        Prepared(crop: PersonCrop(id: crop.id, image: image, sourceBoundingBox: crop.sourceBoundingBox,
            expandedBoundingBox: crop.expandedBoundingBox, pixelRect: crop.pixelRect,
            detectionConfidence: crop.detectionConfidence, detectionSource: crop.detectionSource), adjustment: adjustment)
    }
}
