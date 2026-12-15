import Foundation
import CoreGraphics

@main
struct CoreControlsMain {
    static func main() throws {
        var output = [Float](repeating: 0, count: 3549 * 85)
        func row(_ index: Int, _ x: Float, _ y: Float, _ w: Float, _ h: Float, _ confidence: Float, _ category: Int) {
            let i = index * 85
            output[i] = x; output[i + 1] = y; output[i + 2] = w; output[i + 3] = h; output[i + 4] = confidence; output[i + 5 + category] = 1
        }
        row(0, 2, 1, 4, 2, 0.9, 0); row(1, 1, 1, 2, 2, 0.8, 0); row(2, 2, 1, 4, 2, 0.99, 1)
        let detected = try NativeYOLOXCore.decode(output, width: 4, height: 4, scale: 1)
        guard detected.map(\.row) == [0], detected[0].visionBox == CGRect(x: 0, y: 0.5, width: 1, height: 0.5) else { fatalError("nms_or_coordinates") }
        let prepared = try NativeYOLOXCore.prepareRGB([10, 20, 30, 10, 20, 30], width: 2, height: 1)
        guard prepared.tensor[0] == 30, prepared.tensor[416 * 416] == 20, prepared.tensor[2 * 416 * 416] == 10,
              prepared.tensor[208 * 416] == 114, prepared.resizedHeight == 208 else { fatalError("bgr_or_padding") }
        let data = Data([UInt8](arrayLiteral: 255, 0, 0, 255, 0, 0, 255, 255))
        let provider = CGDataProvider(data: data as CFData)!
        let image = CGImage(width: 1, height: 2, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
            bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue), provider: provider,
            decode: nil, shouldInterpolate: false, intent: .defaultIntent)!
        let cg = try NativeYOLOXCore.prepare(image)
        guard cg.tensor[0] == 0, cg.tensor[2 * 416 * 416] == 255,
              cg.tensor[415 * 416] == 255, cg.tensor[2 * 416 * 416 + 415 * 416] == 0 else { fatalError("cg_row_orientation") }
        let input = try NativeYOLOXCore.inputArray(prepared.tensor)
        guard input.shape.map(\.intValue) == [1, 3, 416, 416] else { fatalError("shape") }
        var malformed = output; malformed[0] = .nan
        do { _ = try NativeYOLOXCore.decode(malformed, width: 4, height: 4, scale: 1); fatalError("nan_accepted") } catch NativeYOLOXCore.Failure.nonfinite { }
        var resizes: [[String: Any]] = []
        for (index, dimensions) in [(1, 1), (2, 1), (1, 2), (7, 11), (416, 416), (639, 427), (427, 639), (1000, 1), (1, 1000), (2048, 67)].enumerated() {
            let (width, height) = dimensions
            var rgb = [UInt8](repeating: 0, count: width * height * 3)
            for y in 0..<height { for x in 0..<width { for c in 0..<3 {
                rgb[(y * width + x) * 3 + c] = UInt8((x * 17 + y * 29 + c * 53 + (x * y) % 251) % 256)
            } } }
            let p = try NativeYOLOXCore.prepareRGB(rgb, width: width, height: height)
            let hash = p.tensor.withUnsafeBytes { NativeYOLOXCore.sha256(Data($0)) }
            resizes.append(["id": String(format: "resize-%02d", index), "width": width, "height": height, "tensor_sha256": hash])
        }
        let result: [String: Any] = ["schema": 1, "core_controls_passed": true, "controls": ["nms_equality", "other_class_isolation", "bottom_left_box", "BGR", "top_left_padding", "CGImage_row_orientation", "input_tensor_shape", "nonfinite_rejection"], "inference_calls": 0, "resize_cases": resizes]
        print(String(data: try JSONSerialization.data(withJSONObject: result, options: [.sortedKeys]), encoding: .utf8)!)
    }
}
