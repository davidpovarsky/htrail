import CoreGraphics
import Foundation

/// Aggregate proof metadata only. It contains no images, source addresses or IDs.
public nonisolated struct PurelineImageSafetyCoverage: Equatable, Sendable {
    public let complete: Bool
    public let allowEvidenceComplete: Bool
    public let blockEvidenceSufficient: Bool
    public let personCount: Int
    public let selectedPersonCount: Int
    public let validCropCount: Int
    public let mobileClassifiedPersonCount: Int
    public let nudeClassifiedPersonCount: Int
    public let facePreservingCropCount: Int
    public let faceShiftedCropCount: Int
    public let wholeImagePreservingCropCount: Int
    public let uncoveredFaceCount: Int
    public let supplementalFaceRegionCount: Int
    public let fullImageNudeNetComplete: Bool
    public let personDetectionComplete: Bool
    public let faceGeometryComplete: Bool
    public let reasons: [String]

    static let disabled = Self(
        complete: false, allowEvidenceComplete: false, blockEvidenceSufficient: false,
        personCount: 0, selectedPersonCount: 0, validCropCount: 0,
        mobileClassifiedPersonCount: 0, nudeClassifiedPersonCount: 0,
        facePreservingCropCount: 0, faceShiftedCropCount: 0, wholeImagePreservingCropCount: 0,
        uncoveredFaceCount: 0, supplementalFaceRegionCount: 0,
        fullImageNudeNetComplete: false,
        personDetectionComplete: false, faceGeometryComplete: false,
        reasons: ["filter-disabled"]
    )
}

/// A bounded ledger for one decoded image. Only the selected (at most 24) crop
/// identities are retained. An overflow count is evidence of incomplete input;
/// it must never become an ALLOW, but valid policy-positive evidence can deny it.
nonisolated struct PurelineInspectionEvidence {
    enum Issue: String, Sendable {
        case invalidConfiguration = "invalid-configuration"
        case personDetectionFailed = "person-detection-failed"
        case invalidDetection = "invalid-detection"
        case personLimitExceeded = "person-limit-exceeded"
        case cropFailed = "crop-failed"
        case cropIdentityMismatch = "crop-identity-mismatch"
        case faceGeometryFailed = "face-geometry-failed"
        case faceGeometryLimit = "face-geometry-limit"
        case uncoveredFace = "known-face-outside-inspected-crops"
        case preprocessingFailed = "preprocessing-failed"
        case mobileUnavailable = "mobileclip-unavailable"
        case mobileInferenceFailed = "mobileclip-inference-failed"
        case mobileEvidenceInvalid = "mobileclip-evidence-invalid"
        case nudeUnavailable = "nudenet-unavailable"
        case nudeFullImageFailed = "nudenet-full-image-failed"
        case nudeCropFailed = "nudenet-crop-failed"
        case nudeEvidenceInvalid = "nudenet-evidence-invalid"
        case nudeEvidenceLimit = "nudenet-evidence-limit"
        case cancelled = "inspection-cancelled"
    }

    private let configuration: PurelineFilterConfiguration
    private var selected: [UUID: HumanDetection] = [:]
    private var crops: Set<UUID> = []
    private var mobile: Set<UUID> = []
    private var nude: Set<UUID> = []
    private var issues: Set<Issue> = []
    private(set) var personCount = 0
    private(set) var personDetectionComplete: Bool
    private(set) var faceGeometryComplete = true
    private(set) var fullImageNudeNetComplete = false
    private(set) var facePreservingCropCount = 0
    private(set) var faceShiftedCropCount = 0
    private(set) var wholeImagePreservingCropCount = 0
    private(set) var uncoveredFaceCount = 0
    private(set) var supplementalFaceRegionCount = 0

    init(configuration: PurelineFilterConfiguration) {
        self.configuration = configuration
        personDetectionComplete = !(configuration.models.mobileCLIP2
            || (configuration.models.nudeNet && configuration.nudeNet.runPersonCrops))
    }

    mutating func record(_ issue: Issue) { issues.insert(issue) }

    mutating func recordDetections(total: Int, selected values: [HumanDetection], complete: Bool) {
        personCount = max(0, total)
        personDetectionComplete = complete
        if total > configuration.personDetection.maximumPersonCrops { issues.insert(.personLimitExceeded) }
        for value in values {
            if selected.updateValue(value, forKey: value.id) != nil { issues.insert(.invalidDetection) }
        }
    }

    mutating func recordFaceGeometry(complete: Bool) {
        faceGeometryComplete = complete
        if !complete { issues.insert(.faceGeometryFailed) }
    }

    mutating func recordPreservedCrop(wholeImage: Bool = false, shifted: Bool = false) {
        if wholeImage { wholeImagePreservingCropCount += 1 }
        else {
            facePreservingCropCount += 1
            if shifted { faceShiftedCropCount += 1 }
        }
    }

    mutating func recordUncoveredFaces(_ count: Int) {
        uncoveredFaceCount = min(256, max(0, count))
        if uncoveredFaceCount > 0 { issues.insert(.uncoveredFace) }
    }

    /// A face outside every actual primary crop is an additional required
    /// inspection region. It uses the existing total person-crop budget; an
    /// overflow remains a witness that ALLOW evidence cannot be complete.
    mutating func selectSupplementalFace(_ detection: HumanDetection) -> Bool {
        guard selected[detection.id] == nil else { return false }
        personCount += 1
        supplementalFaceRegionCount += 1
        guard Self.validDetection(detection) else { issues.insert(.invalidDetection); return false }
        guard selected.count < configuration.personDetection.maximumPersonCrops else {
            issues.insert(.personLimitExceeded); return false
        }
        selected[detection.id] = detection
        return true
    }

    mutating func recordCrop(_ crop: PersonCrop, imageWidth: Int, imageHeight: Int) -> Bool {
        guard let detection = selected[crop.id], crop.detectionSource == detection.source,
              crop.image.width > 0, crop.image.height > 0,
              Self.validPixelRect(crop.pixelRect), Self.validNormalizedRect(crop.sourceBoundingBox),
              Self.validNormalizedRect(crop.expandedBoundingBox) else {
            issues.insert(.cropIdentityMismatch); return false
        }
        let box = detection.boundingBox.clampedToUnitSquare
        let horizontal = CGFloat(configuration.personDetection.horizontalCropPadding)
        let vertical = CGFloat(configuration.personDetection.verticalCropPadding)
        let expanded = CGRect(x: box.minX - box.width * horizontal, y: box.minY - box.height * vertical,
            width: box.width * (1 + 2 * horizontal), height: box.height * (1 + 2 * vertical)).clampedToUnitSquare
        guard Self.sameRect(crop.sourceBoundingBox, PersonCropService.topLeftBox(fromVisionBox: box)),
              Self.sameRect(crop.expandedBoundingBox, PersonCropService.topLeftBox(fromVisionBox: expanded)),
              Self.sameRect(crop.pixelRect, PersonCropService.pixelRect(forVisionBox: expanded,
                  imageWidth: imageWidth, imageHeight: imageHeight)),
              crop.detectionConfidence == detection.confidence else {
            issues.insert(.cropIdentityMismatch); return false
        }
        guard crops.insert(crop.id).inserted else {
            issues.insert(.cropIdentityMismatch); return false
        }
        return true
    }

    mutating func recordMobile(_ result: PersonClassification, crop: PersonCrop) -> Bool {
        let scores = [result.scores.woman, result.scores.man, result.scores.uncertain, result.scores.notPerson]
        guard crops.contains(crop.id), result.id == crop.id, result.detectionSource == crop.detectionSource,
              scores.allSatisfy({ $0.isFinite && (0...1).contains($0) }),
              result.confidence.isFinite, (0...1).contains(result.confidence),
              result.personDetectionConfidence.isFinite,
              result.personDetectionConfidence == crop.detectionConfidence,
              Self.validBox(result.boundingBox), Self.sameRect(Self.rect(result.boundingBox), crop.sourceBoundingBox) else {
            issues.insert(.mobileEvidenceInvalid); return false
        }
        guard mobile.insert(crop.id).inserted else {
            issues.insert(.mobileEvidenceInvalid); return false
        }
        return true
    }

    /// Keep valid individual policy-positive detections even if another row is
    /// malformed. The entire stage is complete only when every row is valid.
    mutating func recordNude(_ batch: NudeDetectionBatch, cropID: UUID?) -> [NudeDetection] {
        if let cropID, !crops.contains(cropID) {
            issues.insert(.nudeEvidenceInvalid); return []
        }
        let withinLimit = batch.detections.count <= 512
        if !withinLimit { issues.insert(.nudeEvidenceLimit) }
        let valid = batch.detections.prefix(512).filter {
            NudeNetLabels.all.indices.contains($0.classId)
                && NudeNetLabels.all[$0.classId] == $0.label
                && $0.confidence.isFinite && (0...1).contains($0.confidence)
                && Self.validBox($0.boundingBox)
        }
        if withinLimit && valid.count == batch.detections.count {
            if let cropID { nude.insert(cropID) } else { fullImageNudeNetComplete = true }
        } else { issues.insert(.nudeEvidenceInvalid) }
        return valid
    }

    func snapshot(blockEvidenceSufficient: Bool) -> PurelineImageSafetyCoverage {
        let requiresCrops = configuration.models.mobileCLIP2
            || (configuration.models.nudeNet && configuration.nudeNet.runPersonCrops)
        let allCrops = !requiresCrops || crops.count == personCount
        let allMobile = !configuration.models.mobileCLIP2 || mobile.count == personCount
        let allNudeCrops = !configuration.models.nudeNet || !configuration.nudeNet.runPersonCrops || nude.count == personCount
        let allNudeFull = !configuration.models.nudeNet || !configuration.nudeNet.runFullImage || fullImageNudeNetComplete
        let complete = issues.isEmpty && personDetectionComplete && faceGeometryComplete
            && allCrops && allMobile && allNudeCrops && allNudeFull
        var reasons = Set(issues.map(\.rawValue))
        if !allCrops { reasons.insert("person-crops-incomplete") }
        if !allMobile { reasons.insert("mobileclip-incomplete") }
        if !allNudeCrops { reasons.insert("nudenet-person-crops-incomplete") }
        if !allNudeFull { reasons.insert("nudenet-full-image-incomplete") }
        return PurelineImageSafetyCoverage(
            complete: complete, allowEvidenceComplete: complete, blockEvidenceSufficient: blockEvidenceSufficient,
            personCount: personCount, selectedPersonCount: selected.count, validCropCount: crops.count,
            mobileClassifiedPersonCount: mobile.count, nudeClassifiedPersonCount: nude.count,
            facePreservingCropCount: facePreservingCropCount,
            faceShiftedCropCount: faceShiftedCropCount,
            wholeImagePreservingCropCount: wholeImagePreservingCropCount, uncoveredFaceCount: uncoveredFaceCount,
            supplementalFaceRegionCount: supplementalFaceRegionCount,
            fullImageNudeNetComplete: fullImageNudeNetComplete,
            personDetectionComplete: personDetectionComplete, faceGeometryComplete: faceGeometryComplete,
            reasons: reasons.sorted()
        )
    }

    static func validDetection(_ value: HumanDetection) -> Bool {
        value.confidence.isFinite && (0...1).contains(value.confidence) && visibleImageRect(value.boundingBox) != nil
    }

    /// Vision can return a valid person or face that extends beyond the image.
    /// Preserve that observation's identity/raw box; only its visible source
    /// region is cropped, exactly as the existing PersonCropService does.
    static func visibleImageRect(_ rect: CGRect) -> CGRect? {
        guard validPixelRect(rect) else { return nil }
        let visible = rect.intersection(CGRect(x: 0, y: 0, width: 1, height: 1))
        guard !visible.isNull, validNormalizedRect(visible) else { return nil }
        return visible
    }

    static func validNormalizedRect(_ rect: CGRect) -> Bool {
        validPixelRect(rect) && rect.minX >= 0 && rect.minY >= 0 && rect.maxX <= 1.000001 && rect.maxY <= 1.000001
    }

    private static func validPixelRect(_ rect: CGRect) -> Bool {
        [rect.origin.x, rect.origin.y, rect.size.width, rect.size.height].allSatisfy(\.isFinite)
            && rect.width > 0 && rect.height > 0
    }

    private static func validBox(_ box: NormalizedBoundingBox) -> Bool {
        validNormalizedRect(rect(box))
    }

    private static func rect(_ box: NormalizedBoundingBox) -> CGRect {
        CGRect(x: box.x, y: box.y, width: box.width, height: box.height)
    }

    private static func sameRect(_ left: CGRect, _ right: CGRect) -> Bool {
        abs(left.minX - right.minX) <= 0.000001 && abs(left.minY - right.minY) <= 0.000001
            && abs(left.width - right.width) <= 0.000001 && abs(left.height - right.height) <= 0.000001
    }
}
