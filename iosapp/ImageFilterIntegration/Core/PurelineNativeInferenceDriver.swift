import CoreGraphics
import Foundation
import ImageIO

/// CGImage is immutable here. The wrapper makes the ownership at the actor seam
/// explicit; no mutable bitmap or image buffer is shared with a caller.
nonisolated struct PurelineInferenceImage: @unchecked Sendable {
    let image: CGImage
}

/// Internal injection seam for deterministic failure and omission tests. Product
/// construction uses the qualified Pureline bank and the native Vision wrappers.
nonisolated struct PurelineNativeInferenceDriver: Sendable {
    var detectPeople: @Sendable (PurelineInferenceImage) throws -> [HumanDetection]
    var detectFaces: @Sendable (PurelineInferenceImage) throws -> [PurelineFaceObservation]
    /// After both native passes succeed, the analyzer may discover additional
    /// bodies even when Vision found some. Native bodies and face ownership are
    /// retained; this closure never replaces a native failure with empty success.
    var detectSupplementalPeople: (@Sendable (PurelineInferenceImage) throws -> [HumanDetection])? = nil
    var supplementalModelName: String? = nil
    var crop: @Sendable (PurelineInferenceImage, HumanDetection, PurelineFilterConfiguration.PersonDetection) -> PersonCrop?
    var prepareMobile: @Sendable () async throws -> Void
    var classifyMobile: @Sendable (PersonCrop) async throws -> PersonClassification
    var prepareNude: @Sendable () async throws -> Void
    var classifyNude: @Sendable (PurelineInferenceImage) async throws -> NudeDetectionBatch

    static func live() -> Self {
        let detector = PurelineHumanDetectionService()
        let mobile = PurelineMobileCLIPService.shared, nude = PurelineNudeNetService.shared
        let supplemental = PurelineSupplementalPersonService.shared
        return Self(
            detectPeople: { try detector.detect(in: $0.image, orientation: .up) },
            detectFaces: { try detector.detectFaceObservations(in: $0.image, orientation: .up) },
            detectSupplementalPeople: { try supplemental.detect($0) },
            supplementalModelName: "YOLOX-Nano",
            crop: { image, detection, configuration in
                PersonCropService(horizontalPaddingFraction: CGFloat(configuration.horizontalCropPadding),
                    verticalPaddingFraction: CGFloat(configuration.verticalCropPadding))
                    .crop(image: image.image, detection: detection)
            },
            prepareMobile: { try await mobile.prepare() },
            classifyMobile: { try await mobile.classify($0) },
            prepareNude: { _ = try PurelineNativeAssets.shared.verified(); try await nude.warmUp() },
            classifyNude: { try await nude.detect(image: $0) }
        )
    }
}
