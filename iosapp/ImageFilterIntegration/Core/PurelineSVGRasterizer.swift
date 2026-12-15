import CoreGraphics
import Foundation
import SwiftDraw

/// Pinned SwiftDraw 0.30.0 / 184372f0b9ca3f2b416e51e869ca93cfaed5c8a9.
/// Data-only API: never fileURL/named/AsyncSVGView, system fonts or external
/// resource resolution. The strict preflight is mandatory, not an optimization.
public nonisolated enum PurelineSVGRasterizer {
    public enum Failure: String, Error, Sendable {
        case unsupportedSVG, rendererRejected, rendererWarning, dimensions, rasterAllocation
    }

    private static let owner = RenderOwner()

    public static func render(_ data: Data, limits: PurelineImageRepresentation.Limits) throws -> Data {
        try limits.validate()
        try Task.checkCancellation()
        let deadline = ContinuousClock.now.advanced(by: .seconds(2))
        let summary: PurelineSVGPreflight.Summary
        do { summary = try PurelineSVGPreflight.validate(data, limits: limits) }
        catch is CancellationError { throw CancellationError() }
        catch { throw Failure.unsupportedSVG }
        // This is a bounded synchronous operation. The checks below do not
        // claim to interrupt a running CoreGraphics call. No detached task can
        // outlive its response's ownership or accumulate on a timeout.
        owner.renderLock.lock(); defer { owner.renderLock.unlock() }
        try Task.checkCancellation()
        try PurelineImageRepresentation.checkpoint(deadline)
        owner.begin()
        let scale = min(1, Double(limits.maximumDimension) / max(summary.width, summary.height),
                        sqrt(Double(limits.maximumFramePixels) / (summary.width * summary.height)))
        let width = max(1, Int(floor(summary.width * scale)))
        let height = max(1, Int(floor(summary.height * scale)))
        try PurelineImageRepresentation.validatePixels(width, height, limits)
        let rect = CGRect(x: 0, y: 0, width: width, height: height)
        func draw(_ source: Data, in context: CGContext) throws {
            try PurelineImageRepresentation.checkpoint(deadline)
            guard let svg = SVG(data: source), svg.size.width.isFinite, svg.size.height.isFinite,
                  svg.size.width > 0, svg.size.height > 0,
                  abs(svg.size.width - summary.width) < 0.001,
                  abs(svg.size.height - summary.height) < 0.001 else { throw Failure.rendererRejected }
            guard !owner.degraded else { throw Failure.rendererWarning }
            context.saveGState()
            // SVG's y-down user coordinate space; bitmap storage starts y-up.
            context.translateBy(x: 0, y: CGFloat(height))
            context.scaleBy(x: 1, y: -1)
            context.draw(svg, in: rect)
            context.restoreGState()
            try PurelineImageRepresentation.checkpoint(deadline)
            guard !owner.degraded else { throw Failure.rendererWarning }
        }
        let image: CGImage
        if let plan = summary.composition {
            do {
                image = try PurelineSVGCompositor.render(plan, width: width, height: height,
                    deadline: deadline, draw: { try draw($0, in: $1) })
            } catch is PurelineSVGCompositor.Failure { throw Failure.unsupportedSVG }
        } else {
            guard let space = CGColorSpace(name: CGColorSpace.sRGB),
                  let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                    bytesPerRow: width * 4, space: space,
                    bitmapInfo: CGBitmapInfo.byteOrder32Big.rawValue | CGImageAlphaInfo.noneSkipLast.rawValue) else {
                throw Failure.rasterAllocation
            }
            context.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
            context.fill(rect)
            try draw(data, in: context)
            guard let result = context.makeImage() else { throw Failure.rasterAllocation }
            image = result
        }
        let output = try PurelineCanonicalRaster(image: image, limits: limits).png(maximumBytes: limits.maximumOutputBytes)
        try PurelineImageRepresentation.checkpoint(deadline)
        return output
    }

    /// SwiftDraw's diagnostic hook is process-global. This product has one
    /// serialized renderer owner; the installed handler never retains or emits
    /// message text, URLs, source snippets or filenames.
    private final class RenderOwner: @unchecked Sendable {
        let renderLock = NSLock()
        private let diagnosticLock = NSLock()
        private var rejected = false
        init() {
            Log.handler = { [weak self] level, _ in
                guard level != .info, let self else { return }
                self.diagnosticLock.lock(); self.rejected = true; self.diagnosticLock.unlock()
            }
        }
        func begin() { diagnosticLock.lock(); rejected = false; diagnosticLock.unlock() }
        var degraded: Bool { diagnosticLock.lock(); defer { diagnosticLock.unlock() }; return rejected }
    }
}
