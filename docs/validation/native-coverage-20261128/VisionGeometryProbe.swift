import Foundation
import CoreGraphics
import ImageIO
import Vision
import CoreML
import CryptoKit

func configure(_ request: VNRequest) throws {
    for (stage, devices) in try request.supportedComputeStageDevices {
        guard let cpu = devices.first(where: { if case .cpu = $0 { return true }; return false }) else {
            throw NSError(domain: "NativeVisionProbe", code: 1)
        }
        request.setComputeDevice(cpu, for: stage)
    }
}
func rect(_ value: CGRect) -> [Any] {
    [value.minX, value.minY, value.width, value.height].map { $0.isFinite ? Double($0) as Any : "nonfinite" as Any }
}
let root = URL(fileURLWithPath: "/Users/m1/builds/pureline-wireguard-app-20261127/iosapp/RuntimeFixtures/NativeCoverage20261128")
let data = try Data(contentsOf: root.appendingPathComponent("manifest.json"))
let manifest = try JSONSerialization.jsonObject(with: data) as! [String: Any]
let selected: Set<String> = ["challenge-05", "challenge-06", "challenge-14", "challenge-15", "challenge-25", "challenge-30", "challenge-33", "challenge-34", "challenge-35", "challenge-39", "postfix-08", "randomuser-men-03"]
var output: [[String: Any]] = []
for row in manifest["rows"] as! [[String: Any]] where selected.contains(row["id"] as! String) {
    let bytes = try Data(contentsOf: root.appendingPathComponent(row["path"] as! String))
    let sha = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
    guard sha == row["sha256"] as! String else { throw NSError(domain: "NativeVisionProbe", code: 2) }
    let source = CGImageSourceCreateWithData(bytes as CFData, [kCGImageSourceShouldCache: false] as CFDictionary)!
    let props = CGImageSourceCopyPropertiesAtIndex(source, 0, nil)! as NSDictionary
    let longest = max((props[kCGImagePropertyPixelWidth] as! NSNumber).intValue, (props[kCGImagePropertyPixelHeight] as! NSNumber).intValue)
    let image = CGImageSourceCreateThumbnailAtIndex(source, 0, [
        kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true,
        kCGImageSourceThumbnailMaxPixelSize: min(longest, 2048), kCGImageSourceShouldCacheImmediately: true,
        kCGImageSourceShouldAllowFloat: false
    ] as CFDictionary)!
    let human = VNDetectHumanRectanglesRequest(); human.upperBodyOnly = false
    let face = VNDetectFaceRectanglesRequest()
    try configure(human); try configure(face)
    try VNImageRequestHandler(cgImage: image, orientation: .up).perform([human])
    try VNImageRequestHandler(cgImage: image, orientation: .up).perform([face])
    let unit = CGRect(x: 0, y: 0, width: 1, height: 1)
    let people: [[String: Any]] = (human.results ?? []).map {
        let b = $0.boundingBox
        let strict = $0.confidence.isFinite && (0...1).contains($0.confidence)
            && [b.minX, b.minY, b.width, b.height].allSatisfy(\.isFinite)
            && b.width > 0 && b.height > 0 && b.minX >= 0 && b.minY >= 0 && b.maxX <= 1.000001 && b.maxY <= 1.000001
        return ["rawBox": rect(b), "clippedBox": rect(b.intersection(unit)), "confidence": Double($0.confidence),
                "acceptedByCurrentCheck": strict, "visibleIntersection": !b.intersection(unit).isEmpty]
    }
    let faces: [[String: Any]] = (face.results ?? []).map {
        ["rawBox": rect($0.boundingBox), "clippedBox": rect($0.boundingBox.intersection(unit)), "confidence": Double($0.confidence)]
    }
    output.append(["id": row["id"]!, "sha256": sha, "width": image.width, "height": image.height, "people": people, "faces": faces])
}
let result: [String: Any] = ["scope": "Standalone macOS27 Vision CPU geometry; not an iOS simulator quality result",
    "os": ProcessInfo.processInfo.operatingSystemVersionString, "rows": output]
print(String(data: try JSONSerialization.data(withJSONObject: result, options: [.sortedKeys]), encoding: .utf8)!)
