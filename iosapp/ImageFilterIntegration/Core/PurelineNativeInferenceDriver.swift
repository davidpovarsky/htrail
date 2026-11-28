import CoreGraphics
import Foundation
import UIKit

/// CGImage is immutable here. The wrapper makes the ownership at the actor seam
/// explicit; no mutable bitmap or image buffer is shared with a caller.
nonisolated struct PurelineInferenceImage: @unchecked Sendable {
    let image: CGImage
}

/// Internal injection seam for deterministic failure and omission tests. Product
/// construction always uses the same vendor models and native Vision wrappers.
nonisolated struct PurelineNativeInferenceDriver: Sendable {
    var detectPeople: @Sendable (PurelineInferenceImage) throws -> [HumanDetection]
    var detectFaces: @Sendable (PurelineInferenceImage) throws -> [PurelineFaceObservation]
    var crop: @Sendable (PurelineInferenceImage, HumanDetection, PurelineFilterConfiguration.PersonDetection) -> PersonCrop?
    var prepareMobile: @Sendable () async throws -> Void
    var classifyMobile: @Sendable (PersonCrop) async throws -> PersonClassification
    var prepareNude: @Sendable () async throws -> Void
    var classifyNude: @Sendable (PurelineInferenceImage) async throws -> NudeDetectionBatch

    static func live() -> Self {
        let detector = PurelineHumanDetectionService()
        let mobile = MobileCLIPService.shared, nude = NudeNetService.shared
        return Self(
            detectPeople: { try detector.detect(in: $0.image, orientation: .up) },
            detectFaces: { try detector.detectFaceObservations(in: $0.image, orientation: .up) },
            crop: { image, detection, configuration in
                PersonCropService(horizontalPaddingFraction: CGFloat(configuration.horizontalCropPadding),
                    verticalPaddingFraction: CGFloat(configuration.verticalCropPadding))
                    .crop(image: image.image, detection: detection)
            },
            prepareMobile: { try await mobile.loadIfNeeded() },
            classifyMobile: { try await mobile.classify($0) },
            prepareNude: { try await nude.warmUp() },
            classifyNude: { try await nude.detect(image: UIImage(cgImage: $0.image)) }
        )
    }
}
