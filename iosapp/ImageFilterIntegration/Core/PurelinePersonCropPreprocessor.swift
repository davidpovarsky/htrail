import CoreGraphics
import Foundation

/// Protect only a face that the unchanged center crop would demonstrably remove.
/// Faceless, square and already-covered crops keep the exact vendor input image.
nonisolated enum PurelinePersonCropPreprocessor {
    enum Failure: Error { case invalidGeometry, allocationFailed }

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

    static func needsPadding(cropRect: CGRect, faceRects: [CGRect]) -> Bool {
        guard cropRect.width != cropRect.height, cropRect.width > 0, cropRect.height > 0 else { return false }
        let square = centerSquare(in: cropRect)
        return faceRects.contains { face in
            !face.isEmpty && !face.isNull
                && [face.minX, face.minY, face.width, face.height].allSatisfy(\.isFinite)
                && cropRect.contains(face) && !square.contains(face)
        }
    }

    /// Only a fixed 256-square destination is allocated, never a full-size square
    /// of a tall source image. NudeNet retains the unmodified original crop.
    static func prepare(_ crop: PersonCrop, sourceFaceRects: [CGRect], cropFaceRects: [CGRect]) throws -> (crop: PersonCrop, padded: Bool) {
        let localFaces = cropFaceRects.map { $0.offsetBy(dx: crop.pixelRect.minX, dy: crop.pixelRect.minY) }
        guard needsPadding(cropRect: crop.pixelRect, faceRects: sourceFaceRects + localFaces) else { return (crop, false) }
        guard crop.image.width > 0, crop.image.height > 0 else { throw Failure.invalidGeometry }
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
        return (PersonCrop(id: crop.id, image: image, sourceBoundingBox: crop.sourceBoundingBox,
            expandedBoundingBox: crop.expandedBoundingBox, pixelRect: crop.pixelRect,
            detectionConfidence: crop.detectionConfidence, detectionSource: crop.detectionSource), true)
    }
}
