import CoreGraphics
import Foundation

/// Geometric inspection ownership, not a claim that every person was detected.
/// Native face regions keep their policy identity. Padding never establishes
/// that one person's classification also classified a different known face.
nonisolated enum PurelinePersonRegionPlanner {
    static func requiredNativeFaces(bodies: [HumanDetection], faces: [PurelineFaceObservation],
                                    configuration: PurelineFilterConfiguration.PersonDetection,
                                    width: Int, height: Int) -> [PurelineFaceObservation] {
        let geometry = faceGeometry(faces, width: width, height: height)
        let rectangles = geometry.map { $0.1 }
        return geometry.compactMap { face, pixels in
            let represented = bodies.contains { body in
                guard body.source == .humanRectangle,
                      let visible = PurelineInspectionEvidence.visibleImageRect(body.boundingBox) else { return false }
                let expanded = CGRect(x: visible.minX - visible.width * CGFloat(configuration.horizontalCropPadding),
                    y: visible.minY - visible.height * CGFloat(configuration.verticalCropPadding),
                    width: visible.width * (1 + 2 * CGFloat(configuration.horizontalCropPadding)),
                    height: visible.height * (1 + 2 * CGFloat(configuration.verticalCropPadding))).clampedToUnitSquare
                let actual = PersonCropService.pixelRect(forVisionBox: expanded, imageWidth: width, imageHeight: height)
                return bodyIndependentlyContains(body, facePixels: pixels, cropPixels: actual,
                    allFacePixels: rectangles, width: width, height: height)
            }
            return represented ? nil : face
        }
    }

    static func independentlyCovered(_ face: PurelineFaceObservation, pixels: CGRect,
                                     by crops: [PersonCrop], nativeBodies: [HumanDetection],
                                     allFacePixels: [CGRect], width: Int, height: Int) -> Bool {
        crops.contains { crop in
            guard crop.pixelRect.contains(pixels) else { return false }
            if crop.detectionSource == .faceFallback {
                // Only the face that owns this fallback is independently
                // represented. Another face incidentally inside it is not.
                return crop.id == face.id
            }
            guard let body = nativeBodies.first(where: { $0.id == crop.id }) else { return false }
            return bodyIndependentlyContains(body, facePixels: pixels, cropPixels: crop.pixelRect,
                allFacePixels: allFacePixels, width: width, height: height)
        }
    }

    private static func bodyIndependentlyContains(_ body: HumanDetection, facePixels: CGRect,
                                                 cropPixels: CGRect, allFacePixels: [CGRect],
                                                 width: Int, height: Int) -> Bool {
        guard body.source == .humanRectangle,
              let visible = PurelineInspectionEvidence.visibleImageRect(body.boundingBox) else { return false }
        let raw = PersonCropService.pixelRect(forVisionBox: visible, imageWidth: width, imageHeight: height)
        guard raw.contains(facePixels), cropPixels.contains(facePixels) else { return false }
        // Include partial intersections too: a crop containing one whole face
        // plus a portion of another remains mixed evidence.
        return allFacePixels.filter { rectangle in
            let overlap = cropPixels.intersection(rectangle)
            return !overlap.isNull && overlap.width > 0 && overlap.height > 0
        }.count == 1
    }

    private static func faceGeometry(_ faces: [PurelineFaceObservation], width: Int,
                                     height: Int) -> [(PurelineFaceObservation, CGRect)] {
        faces.compactMap { face in
            PurelinePersonCropPreprocessor.pixelFace(visionBox: face.boundingBox,
                width: width, height: height).map { (face, $0) }
        }
    }

    /// Deduplicate cross-detector body proposals at the already pinned YOLOX
    /// IoU boundary. Prefer the existing native body; detector confidences are
    /// not calibrated against each other. Never delete a proposal merely for
    /// being small/contained, and never suppress a newly represented known face.
    static func additionalBodies(native: [HumanDetection], supplemental: [HumanDetection],
                                 faces: [PurelineFaceObservation]) -> [HumanDetection] {
        let faceBoxes = faces.compactMap { face -> (UUID, CGRect)? in
            PurelineInspectionEvidence.visibleImageRect(face.boundingBox).map { (face.id, $0) }
        }
        func faceIDs(_ box: CGRect) -> Set<UUID> {
            Set(faceBoxes.compactMap { box.contains($0.1) ? $0.0 : nil })
        }
        let primary = native.compactMap { body -> (CGRect, Set<UUID>)? in
            guard body.source == .humanRectangle,
                  let box = PurelineInspectionEvidence.visibleImageRect(body.boundingBox) else { return nil }
            return (box, faceIDs(box))
        }
        return supplemental.filter { body in
            guard let box = PurelineInspectionEvidence.visibleImageRect(body.boundingBox) else { return true }
            let ownedFaces = faceIDs(box)
            return !primary.contains { previous, previousFaces in
                intersectionOverUnion(box, previous) >= PurelineYOLOXCore.iouThreshold
                    && ownedFaces.isSubset(of: previousFaces)
            }
        }
    }

    private static func intersectionOverUnion(_ left: CGRect, _ right: CGRect) -> Double {
        let overlap = left.intersection(right)
        let intersection = overlap.isNull ? 0 : max(0, overlap.width) * max(0, overlap.height)
        let union = left.width * left.height + right.width * right.height - intersection
        return union > 0 ? Double(intersection / union) : 0
    }
}
