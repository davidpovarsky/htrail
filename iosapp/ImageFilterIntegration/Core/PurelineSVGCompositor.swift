import CoreGraphics
import Foundation

/// A downstream composition adapter, not a replacement SVG renderer.
/// The strict preflight owns XML, values, resource and reference validation.
/// Only complete ordinary subtrees reach the pinned public SVG renderer.
nonisolated enum PurelineSVGCompositor {
    enum Failure: Error { case unsupported, complexity, allocation }

    struct Node: Sendable {
        let element: String
        let attributes: [String: String]
        let children: [Int]
    }
    enum Blend: Sendable, Equatable { case normal, multiply }
    indirect enum Operation: Sendable {
        case chunk(Data, Blend)
        case isolated([Operation], Double, Blend)
    }
    struct Plan: Sendable {
        let operations: [Operation]
        let rootOpacity: Double
        let chunks: Int
        let multiplyBoundaries: Int
        let compositionDepth: Int
        let generatedBytes: Int
        // Conservatively charge both each context and its makeImage snapshot.
        let maximumLiveRasterCount: Int
    }

    private struct Style {
        struct Value { let text: String; let important: Bool }
        let fragments: [(key: String, raw: String)]
        let values: [String: Value]

        init(_ text: String?) throws {
            var fragments: [(String, String)] = []
            var values: [String: Value] = [:]
            for fragment in (text ?? "").split(separator: ";") {
                let raw = fragment.trimmingCharacters(in: .whitespacesAndNewlines)
                if raw.isEmpty { continue }
                let pair = raw.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false)
                guard pair.count == 2 else { throw Failure.unsupported }
                let key = pair[0].trimmingCharacters(in: .whitespacesAndNewlines)
                var value = pair[1].trimmingCharacters(in: .whitespacesAndNewlines)
                let important = value.hasSuffix("!important")
                if important { value = String(value.dropLast(10)).trimmingCharacters(in: .whitespacesAndNewlines) }
                fragments.append((key, raw))
                if values[key]?.important != true || important {
                    values[key] = Value(text: value, important: important)
                }
            }
            self.fragments = fragments
            self.values = values
        }
        func retaining(except excluded: Set<String>) -> String {
            fragments.filter { !excluded.contains($0.key) }.map { $0.raw }.joined(separator: ";")
        }
    }

    private struct Effects {
        let blend: Blend
        let isolate: Bool
        let opacity: Double
        let style: Style

        init(_ node: Node) throws {
            style = try Style(node.attributes["style"])
            switch style.values["mix-blend-mode"]?.text ?? "normal" {
            case "normal": blend = .normal
            case "multiply": blend = .multiply
            default: throw Failure.unsupported
            }
            switch style.values["isolation"]?.text ?? "auto" {
            case "auto": isolate = false
            case "isolate": isolate = true
            default: throw Failure.unsupported
            }
            var value = (style.values["opacity"]?.text ?? node.attributes["opacity"] ?? "1")
                .trimmingCharacters(in: .whitespacesAndNewlines)
            let percentage = value.hasSuffix("%")
            if percentage { value.removeLast() }
            guard let number = Double(value), number.isFinite else { throw Failure.unsupported }
            opacity = percentage ? number / 100 : number
            guard (0...1).contains(opacity) else { throw Failure.unsupported }
        }
    }

    static func plan(nodes: [Node], limits: PurelineImageRepresentation.Limits) throws -> Plan {
        try Planner(nodes: nodes, maximumBytes: min(4 * 1024 * 1024, limits.maximumInputBytes)).make()
    }

    private final class Planner {
        let nodes: [Node]
        let effects: [Effects]
        let maximumBytes: Int
        var descendantsMultiply: [Bool]
        var chunks = 0
        var generatedBytes = 0
        var maximumDepth = 1
        var multiplyBoundaries = 0
        var definitions = ""

        init(nodes: [Node], maximumBytes: Int) throws {
            guard nodes.first?.element == "svg" else { throw Failure.unsupported }
            self.nodes = nodes
            self.maximumBytes = maximumBytes
            effects = try nodes.map(Effects.init)
            descendantsMultiply = Array(repeating: false, count: nodes.count)
        }

        func make() throws -> Plan {
            // Shadow-tree expansion and CSS cascade would need a different
            // adapter. They remain supported by the original ordinary path.
            guard !nodes.contains(where: { $0.element == "style" || $0.element == "use" }),
                  effects[0].blend == .normal else { throw Failure.unsupported }
            let rootDefinitions = nodes[0].children.filter { nodes[$0].element == "defs" }
            for index in nodes.indices {
                if nodes[index].element == "defs", !rootDefinitions.contains(index) { throw Failure.unsupported }
                if effects[index].blend == .multiply { multiplyBoundaries += 1 }
            }
            guard multiplyBoundaries <= 16 else { throw Failure.complexity }
            for index in rootDefinitions {
                try rejectDefinitionComposition(index)
                definitions += try serialize(index)
            }
            _ = try mark(0)
            if !descendantsMultiply[0] {
                // With normal/source-over alone, introducing an isolated
                // transparent subgroup is invariant. Opacity is still kept in
                // the complete original subtree and handled by SwiftDraw.
                let body = try nodes[0].children.filter { nodes[$0].element != "defs" }
                    .map { try serialize($0) }.joined()
                let operation = try chunk(body: body, ancestors: [], removeRootOpacity: false, blend: .normal)
                return Plan(operations: [operation], rootOpacity: 1, chunks: chunks,
                    multiplyBoundaries: 0, compositionDepth: 1, generatedBytes: generatedBytes,
                    maximumLiveRasterCount: 4)
            }
            try validateSplitContainer(0)
            let operations = try children(nodes[0].children, ancestors: [], depth: 1)
            return Plan(operations: operations, rootOpacity: effects[0].opacity, chunks: chunks,
                multiplyBoundaries: multiplyBoundaries, compositionDepth: maximumDepth,
                generatedBytes: generatedBytes, maximumLiveRasterCount: 2 * (maximumDepth + 1))
        }

        func rejectDefinitionComposition(_ index: Int) throws {
            let effect = effects[index]
            guard effect.style.values["mix-blend-mode"] == nil,
                  effect.style.values["isolation"] == nil else { throw Failure.unsupported }
            for child in nodes[index].children { try rejectDefinitionComposition(child) }
        }

        @discardableResult func mark(_ index: Int) throws -> Bool {
            try Task.checkCancellation()
            var result = effects[index].blend == .multiply
            for child in nodes[index].children {
                let childResult = try mark(child)
                result = result || childResult
            }
            descendantsMultiply[index] = result
            return result
        }

        func validateSplitContainer(_ index: Int) throws {
            let node = nodes[index], effect = effects[index]
            guard node.element == "g" || index == 0,
                  node.attributes["transform"] == nil,
                  node.attributes["clip-path"] == nil,
                  effect.style.values["clip-path"] == nil,
                  node.attributes["mask"] == nil, node.attributes["filter"] == nil else {
                throw Failure.unsupported
            }
        }

        func children(_ indices: [Int], ancestors: [Int], depth: Int) throws -> [Operation] {
            guard depth <= 4 else { throw Failure.complexity }
            maximumDepth = max(maximumDepth, depth)
            var operations: [Operation] = [], run = ""
            func flush() throws {
                if !run.isEmpty {
                    operations.append(try chunk(body: run, ancestors: ancestors, removeRootOpacity: true, blend: .normal))
                    run = ""
                }
            }
            for index in indices {
                try Task.checkCancellation()
                let node = nodes[index], effect = effects[index]
                if ["defs", "title", "desc", "metadata"].contains(node.element) { continue }
                if !descendantsMultiply[index] {
                    run += try serialize(index)
                    guard run.utf8.count <= maximumBytes else { throw Failure.complexity }
                    continue
                }
                try flush()
                if node.element == "g" {
                    try validateSplitContainer(index)
                    let isolated = effect.isolate || effect.blend == .multiply || effect.opacity != 1
                    let content = try children(node.children, ancestors: ancestors + [index],
                                               depth: depth + (isolated ? 1 : 0))
                    if isolated { operations.append(.isolated(content, effect.opacity, effect.blend)) }
                    else { operations.append(contentsOf: content) }
                } else {
                    guard ["path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "image"].contains(node.element),
                          effect.blend == .multiply,
                          node.children.allSatisfy({ ["title", "desc"].contains(nodes[$0].element) }) else {
                        throw Failure.unsupported
                    }
                    // The primitive's fill/stroke, own clip/transform/opacity
                    // are rendered together before applying its outer blend.
                    operations.append(try chunk(body: serialize(index), ancestors: ancestors,
                                                removeRootOpacity: true, blend: .multiply))
                }
            }
            try flush()
            return operations
        }

        func chunk(body: String, ancestors: [Int], removeRootOpacity: Bool, blend: Blend) throws -> Operation {
            chunks += 1
            guard chunks <= 32 else { throw Failure.complexity }
            var body = body
            for ancestor in ancestors.reversed() {
                body = "<g" + attributes(ancestor, removeOpacity: true) + ">" + body + "</g>"
            }
            let text = "<svg" + attributes(0, removeOpacity: removeRootOpacity) + ">" + definitions + body + "</svg>"
            let data = Data(text.utf8)
            generatedBytes += data.count
            guard !data.isEmpty, data.count <= maximumBytes, generatedBytes <= maximumBytes else { throw Failure.complexity }
            // All generated chunks must still be complete, strict SVGs.
            // Consumed composition declarations are absent, so no recursion.
            _ = try PurelineSVGPreflight.validate(data, limits: .init())
            return .chunk(data, blend)
        }

        func serialize(_ index: Int) throws -> String {
            let node = nodes[index]
            if ["title", "desc", "metadata"].contains(node.element) { return "" }
            var result = "<" + node.element + attributes(index, removeOpacity: false) + ">"
            for child in node.children {
                result += try serialize(child)
                guard result.utf8.count <= maximumBytes else { throw Failure.complexity }
            }
            result += "</" + node.element + ">"
            return result
        }

        func attributes(_ index: Int, removeOpacity: Bool) -> String {
            var attributes = nodes[index].attributes
            var removed: Set<String> = ["mix-blend-mode", "isolation"]
            if removeOpacity { removed.insert("opacity"); attributes.removeValue(forKey: "opacity") }
            let style = effects[index].style.retaining(except: removed)
            if style.isEmpty { attributes.removeValue(forKey: "style") }
            else { attributes["style"] = style }
            return attributes.keys.sorted().map { " " + $0 + "=\"" + escape(attributes[$0]!) + "\"" }.joined()
        }
        func escape(_ value: String) -> String {
            value.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "\"", with: "&quot;")
                .replacingOccurrences(of: "<", with: "&lt;").replacingOccurrences(of: ">", with: "&gt;")
        }
    }

    static func render(_ plan: Plan, width: Int, height: Int, deadline: ContinuousClock.Instant,
                       draw: (Data, CGContext) throws -> Void) throws -> CGImage {
        guard width > 0, height > 0, width <= 1536, height <= 1536,
              width <= 8_000_000 / height / plan.maximumLiveRasterCount else { throw Failure.complexity }
        let rect = CGRect(x: 0, y: 0, width: width, height: height)
        func context() throws -> CGContext {
            guard let space = CGColorSpace(name: CGColorSpace.sRGB),
                  let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                      bytesPerRow: width * 4, space: space,
                      bitmapInfo: CGBitmapInfo.byteOrder32Big.rawValue | CGImageAlphaInfo.premultipliedLast.rawValue) else {
                throw Failure.allocation
            }
            context.clear(rect)
            context.interpolationQuality = .high
            return context
        }
        func blend(_ image: CGImage, into target: CGContext, opacity: Double, mode: Blend) {
            target.saveGState()
            target.setAlpha(CGFloat(opacity))
            target.setBlendMode(mode == .multiply ? .multiply : .normal)
            target.draw(image, in: rect)
            target.restoreGState()
        }
        func execute(_ operations: [Operation], in target: CGContext) throws {
            for operation in operations {
                try PurelineImageRepresentation.checkpoint(deadline)
                // Release chunk objects before the next operation; live memory
                // is bounded by depth, not by the number of rendered chunks.
                try autoreleasepool {
                    switch operation {
                    case let .chunk(data, mode):
                        let layer = try context()
                        try draw(data, layer)
                        guard let image = layer.makeImage() else { throw Failure.allocation }
                        blend(image, into: target, opacity: 1, mode: mode)
                    case let .isolated(children, opacity, mode):
                        let layer = try context()
                        try execute(children, in: layer)
                        guard let image = layer.makeImage() else { throw Failure.allocation }
                        blend(image, into: target, opacity: opacity, mode: mode)
                    }
                }
                try PurelineImageRepresentation.checkpoint(deadline)
            }
        }
        let canvas = try context()
        try execute(plan.operations, in: canvas)
        guard let content = canvas.makeImage() else { throw Failure.allocation }
        let white = try context()
        white.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
        white.fill(rect)
        blend(content, into: white, opacity: plan.rootOpacity, mode: .normal)
        guard let result = white.makeImage() else { throw Failure.allocation }
        return result
    }
}
