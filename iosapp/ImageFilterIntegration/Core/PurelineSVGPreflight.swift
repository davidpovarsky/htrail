import Foundation
import ImageIO
#if canImport(FoundationXML)
import FoundationXML
#endif

/// A strict gate in front of the pinned renderer's deliberately tolerant DOM.
/// A rejected feature is an unsupported representation, never a partial ALLOW.
nonisolated final class PurelineSVGPreflight: NSObject, XMLParserDelegate {
    enum Failure: String, Error, Sendable {
        case malformedXML, unsupportedElement, unsupportedAttribute, unsupportedStyle
        case externalResource, entities, complexityLimit, referenceCycle
        case missingReference, embeddedRaster, dimensions
    }

    struct Summary: Sendable {
        let width: Double
        let height: Double
        let nodes: Int
        let pathSegments: Int
        let references: Int
        let embeddedImages: Int
        let composition: PurelineSVGCompositor.Plan?
    }

    private struct Node {
        let element: String
        let id: String?
        let attributes: [String: String]
        var children: [Int] = []
        var references: [String] = []
    }
    private let limits: PurelineImageRepresentation.Limits
    private var nodes: [Node] = []
    private var stack: [Int] = []
    private var ids: [String: Int] = [:]
    private var ignoredDepth = 0
    private var failure: Failure?
    private var rootWidth: Double?
    private var rootHeight: Double?
    private var pathSegments = 0
    private var numericCount = 0
    private var referenceCount = 0
    private var embeddedImages = 0
    private var embeddedBytes = 0
    private var embeddedPixels = 0
    private var styleText = ""
    private var cssSelectors = 0
    private var compositionRequested = false

    private static let elements: Set<String> = [
        "svg", "g", "defs", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon",
        "linearGradient", "radialGradient", "stop", "clipPath", "use", "image", "style", "title", "desc", "metadata"
    ]
    private static let presentation: Set<String> = [
        "fill", "stroke", "color", "fill-rule", "clip-rule", "opacity", "fill-opacity", "stroke-opacity",
        "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-miterlimit", "stroke-dasharray",
        "stroke-dashoffset", "clip-path", "display", "visibility", "stop-color", "stop-opacity"
    ]
    private static let attributes: [String: Set<String>] = [
        "svg": ["width", "height", "viewBox", "preserveAspectRatio", "version"],
        "g": [], "defs": [], "path": ["d"],
        "rect": ["x", "y", "width", "height", "rx", "ry"],
        "circle": ["cx", "cy", "r"], "ellipse": ["cx", "cy", "rx", "ry"],
        "line": ["x1", "y1", "x2", "y2"], "polyline": ["points"], "polygon": ["points"],
        "linearGradient": ["x1", "y1", "x2", "y2", "gradientUnits", "gradientTransform", "spreadMethod", "href", "xlink:href"],
        "radialGradient": ["cx", "cy", "r", "fx", "fy", "gradientUnits", "gradientTransform", "spreadMethod", "href", "xlink:href"],
        "stop": ["offset"], "clipPath": ["clipPathUnits"],
        "use": ["x", "y", "width", "height", "href", "xlink:href"],
        "image": ["x", "y", "width", "height", "href", "xlink:href", "preserveAspectRatio"],
        "style": ["type"], "title": [], "desc": [], "metadata": []
    ]

    private init(limits: PurelineImageRepresentation.Limits) { self.limits = limits }

    static func validate(_ data: Data, limits: PurelineImageRepresentation.Limits) throws -> Summary {
        guard !data.isEmpty, data.count <= limits.maximumInputBytes,
              let text = String(data: data, encoding: .utf8) else { throw Failure.malformedXML }
        let lower = text.lowercased()
        // The XML delegate also refuses entity declarations/resolution. Reject
        // them before Foundation sees the declaration, including internal DTDs.
        guard !lower.contains("<!doctype"), !lower.contains("<!entity") else { throw Failure.entities }
        let gate = PurelineSVGPreflight(limits: limits)
        let parser = XMLParser(data: data)
        parser.shouldProcessNamespaces = false
        parser.shouldResolveExternalEntities = false
        parser.externalEntityResolvingPolicy = .never
        parser.delegate = gate
        guard parser.parse(), gate.failure == nil, gate.stack.isEmpty, gate.ignoredDepth == 0,
              gate.nodes.first?.element == "svg" else { throw gate.failure ?? Failure.malformedXML }
        try gate.verifyReferences()
        guard let width = gate.rootWidth, let height = gate.rootHeight,
              width.isFinite, height.isFinite, width > 0, height > 0, width <= 32768, height <= 32768 else {
            throw Failure.dimensions
        }
        return Summary(width: width, height: height, nodes: gate.nodes.count, pathSegments: gate.pathSegments,
                       references: gate.referenceCount, embeddedImages: gate.embeddedImages,
                       composition: gate.compositionRequested ? try PurelineSVGCompositor.plan(
                        nodes: gate.nodes.map { .init(element: $0.element, attributes: $0.attributes, children: $0.children) },
                        limits: limits) : nil)
    }

    private func reject(_ parser: XMLParser, _ error: Failure) {
        if failure == nil { failure = error }
        parser.abortParsing()
    }

    func parser(_ parser: XMLParser, didStartElement name: String, namespaceURI: String?, qualifiedName: String?,
                attributes: [String: String] = [:]) {
        do {
            try Task.checkCancellation()
            if ignoredDepth > 0 { ignoredDepth += 1; guard ignoredDepth <= 32 else { throw Failure.complexityLimit }; return }
            guard stack.count < 32, nodes.count < 1024, attributes.count <= 64 else { throw Failure.complexityLimit }
            if name == "metadata" || name == "sodipodi:namedview" {
                // Browser-inert editor metadata is not a visual subtree. All
                // other foreign namespaces/elements are rejected, not dropped.
                ignoredDepth = 1; return
            }
            guard Self.elements.contains(name) else { throw Failure.unsupportedElement }
            guard !nodes.isEmpty || name == "svg" else { throw Failure.malformedXML }
            if let parent = stack.last, ["title", "desc", "style"].contains(nodes[parent].element) {
                throw Failure.unsupportedElement
            }
            // Nested viewports have their own overflow/percentage semantics;
            // they are explicit unsupported input until separately qualified.
            guard name != "svg" || nodes.isEmpty else { throw Failure.unsupportedElement }
            let id = attributes["id"]
            if let id {
                guard validID(id), ids[id] == nil else { throw Failure.unsupportedAttribute }
            }
            let index = nodes.count
            nodes.append(Node(element: name, id: id, attributes: attributes))
            if let parent = stack.last { nodes[parent].children.append(index) }
            if let id { ids[id] = index }
            stack.append(index)
            for (key, value) in attributes {
                guard value.utf8.count <= limits.maximumInputBytes else { throw Failure.complexityLimit }
                if key == "xmlns" || key == "xmlns:svg" { guard value == "http://www.w3.org/2000/svg" else { throw Failure.unsupportedAttribute }; continue }
                if key == "xmlns:xlink" { guard value == "http://www.w3.org/1999/xlink" else { throw Failure.unsupportedAttribute }; continue }
                if key.hasPrefix("xmlns:") {
                    guard ["xmlns:inkscape", "xmlns:sodipodi", "xmlns:rdf", "xmlns:cc", "xmlns:dc"].contains(key) else { throw Failure.unsupportedAttribute }
                    continue
                }
                if key.hasPrefix("inkscape:") || key.hasPrefix("sodipodi:") { continue }
                guard !key.lowercased().hasPrefix("on"), key != "xml:base" else { throw Failure.externalResource }
                switch key {
                case "id": break
                case "class":
                    guard value.split(whereSeparator: \.isWhitespace).count <= 16,
                          value.split(whereSeparator: \.isWhitespace).allSatisfy({ validID(String($0)) }) else { throw Failure.unsupportedAttribute }
                case "style": try validateDeclarations(value, node: index)
                case "transform", "gradientTransform":
                    if key == "gradientTransform", !["linearGradient", "radialGradient"].contains(name) { throw Failure.unsupportedAttribute }
                    try validateTransform(value)
                default:
                    guard Self.presentation.contains(key) || Self.attributes[name, default: []].contains(key) else { throw Failure.unsupportedAttribute }
                    try validateValue(key, value, node: index)
                }
            }
            if name == "svg" {
                let view = try attributes["viewBox"].map { try numbers($0) }
                if let view { guard view.count == 4, view[2] > 0, view[3] > 0 else { throw Failure.dimensions } }
                rootWidth = try attributes["width"].map { try positiveLength($0) } ?? view?[2]
                rootHeight = try attributes["height"].map { try positiveLength($0) } ?? view?[3]
            }
            if name == "image" {
                guard let href = attributes["href"] ?? attributes["xlink:href"] else { throw Failure.embeddedRaster }
                if let a = attributes["href"], let b = attributes["xlink:href"], a != b { throw Failure.embeddedRaster }
                try validateEmbeddedImage(href)
            }
        } catch let error as Failure { reject(parser, error) }
        catch { reject(parser, .malformedXML) }
    }

    func parser(_ parser: XMLParser, didEndElement name: String, namespaceURI: String?, qualifiedName: String?) {
        if ignoredDepth > 0 { ignoredDepth -= 1; return }
        guard let index = stack.last, nodes[index].element == name else { reject(parser, .malformedXML); return }
        if name == "style" {
            do { try validateStylesheet(styleText, node: index) }
            catch let error as Failure { reject(parser, error) }
            catch { reject(parser, .unsupportedStyle) }
            styleText = ""
        }
        stack.removeLast()
    }

    func parser(_ parser: XMLParser, foundCharacters text: String) {
        guard ignoredDepth == 0 else { return }
        guard let index = stack.last else {
            if !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { reject(parser, .malformedXML) }
            return
        }
        switch nodes[index].element {
        case "style":
            guard styleText.utf8.count + text.utf8.count <= 65536 else { reject(parser, .complexityLimit); return }
            styleText += text
        case "title", "desc": break
        default:
            if !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { reject(parser, .unsupportedElement) }
        }
    }

    func parser(_ parser: XMLParser, foundCDATA block: Data) {
        guard let value = String(data: block, encoding: .utf8) else { reject(parser, .malformedXML); return }
        self.parser(parser, foundCharacters: value)
    }
    func parser(_ parser: XMLParser, foundProcessingInstructionWithTarget target: String, data: String?) { reject(parser, .externalResource) }
    func parser(_ parser: XMLParser, foundInternalEntityDeclarationWithName name: String, value: String?) { reject(parser, .entities) }
    func parser(_ parser: XMLParser, foundExternalEntityDeclarationWithName name: String, publicID: String?, systemID: String?) { reject(parser, .entities) }
    func parser(_ parser: XMLParser, resolveExternalEntityName name: String, systemID: String?) -> Data? { reject(parser, .entities); return nil }

    private func validID(_ value: String) -> Bool {
        value.utf8.count <= 128 && value.range(of: #"^[A-Za-z_][A-Za-z0-9_.-]*$"#, options: .regularExpression) != nil
    }

    private func numbers(_ value: String) throws -> [Double] {
        guard value.utf8.count <= 262144 else { throw Failure.complexityLimit }
        let expression = try NSRegularExpression(pattern: #"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"#)
        let string = value as NSString
        let matches = expression.matches(in: value, range: NSRange(location: 0, length: string.length))
        numericCount += matches.count
        guard numericCount <= 65536 else { throw Failure.complexityLimit }
        var offset = 0, output: [Double] = []
        for match in matches {
            let gap = string.substring(with: NSRange(location: offset, length: match.range.location - offset))
            guard gap.allSatisfy({ $0.isWhitespace || $0 == "," }),
                  let number = Double(string.substring(with: match.range)), number.isFinite, abs(number) <= 1_000_000 else { throw Failure.unsupportedAttribute }
            output.append(number); offset = NSMaxRange(match.range)
        }
        guard string.substring(from: offset).allSatisfy({ $0.isWhitespace || $0 == "," }) else { throw Failure.unsupportedAttribute }
        return output
    }

    private func scalar(_ value: String, percent: Bool = false, nonnegative: Bool = false) throws -> Double {
        var value = value.trimmingCharacters(in: .whitespacesAndNewlines)
        let percentage = value.hasSuffix("%")
        if percentage { guard percent else { throw Failure.unsupportedAttribute }; value.removeLast() }
        if value.hasSuffix("px") { value.removeLast(2) }
        let parsed = try numbers(value)
        guard parsed.count == 1, !nonnegative || parsed[0] >= 0 else { throw Failure.unsupportedAttribute }
        return percentage ? parsed[0] / 100 : parsed[0]
    }
    private func positiveLength(_ value: String) throws -> Double {
        let result = try scalar(value)
        guard result > 0, result <= 32768 else { throw Failure.dimensions }
        return result
    }

    private func validateValue(_ key: String, _ value: String, node: Int) throws {
        let value = value.trimmingCharacters(in: .whitespacesAndNewlines)
        switch key {
        case "fill", "stroke", "color", "stop-color": try validatePaint(value, node: node)
        case "clip-path":
            if value != "none" { try reference(value, wrapped: true, node: node) }
        case "href", "xlink:href":
            if nodes[node].element != "image" { try reference(value, wrapped: false, node: node) }
        case "fill-rule", "clip-rule": try oneOf(value, ["nonzero", "evenodd"])
        case "stroke-linecap": try oneOf(value, ["butt", "round", "square"])
        case "stroke-linejoin": try oneOf(value, ["miter", "round", "bevel"])
        case "display": try oneOf(value, ["inline", "none"])
        case "visibility": try oneOf(value, ["visible", "hidden", "collapse"])
        case "gradientUnits", "clipPathUnits": try oneOf(value, ["objectBoundingBox", "userSpaceOnUse"])
        case "spreadMethod": try oneOf(value, ["pad", "reflect", "repeat"])
        case "opacity", "fill-opacity", "stroke-opacity", "stop-opacity", "offset":
            let number = try scalar(value, percent: true); guard (0...1).contains(number) else { throw Failure.unsupportedAttribute }
        case "stroke-miterlimit": let n = try scalar(value); guard (1...100).contains(n) else { throw Failure.unsupportedAttribute }
        case "stroke-dasharray":
            if value != "none" {
                let list = try numbers(value)
                guard !list.isEmpty, list.count <= 64, list.allSatisfy({ $0 >= 0 }), list.contains(where: { $0 > 0 }) else { throw Failure.unsupportedAttribute }
            }
        case "viewBox":
            let values = try numbers(value); guard values.count == 4, values[2] > 0, values[3] > 0 else { throw Failure.dimensions }
        case "points":
            let values = try numbers(value); guard !values.isEmpty, values.count.isMultiple(of: 2) else { throw Failure.unsupportedAttribute }
            pathSegments += values.count / 2; guard pathSegments <= 16384 else { throw Failure.complexityLimit }
        case "d": try validatePath(value)
        case "preserveAspectRatio":
            guard value.range(of: #"^(?:none|x(?:Min|Mid|Max)Y(?:Min|Mid|Max))(?:\s+(?:meet|slice))?$"#, options: .regularExpression) != nil else { throw Failure.unsupportedAttribute }
        case "type": try oneOf(value, ["text/css"])
        case "version": try oneOf(value, ["1.0", "1.1", "2.0"])
        case "width", "height", "r", "rx", "ry", "stroke-width": _ = try scalar(value, percent: true, nonnegative: true)
        case "x", "y", "x1", "x2", "y1", "y2", "cx", "cy", "fx", "fy", "stroke-dashoffset": _ = try scalar(value, percent: true)
        default: throw Failure.unsupportedAttribute
        }
    }

    private func oneOf(_ value: String, _ values: Set<String>) throws { guard values.contains(value) else { throw Failure.unsupportedAttribute } }

    private func validatePaint(_ value: String, node: Int) throws {
        if value.hasPrefix("url(") { try reference(value, wrapped: true, node: node); return }
        if ["none", "currentColor", "transparent", "inherit"].contains(value) { return }
        if value.range(of: #"^#[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]{3})?$"#, options: .regularExpression) != nil { return }
        // Restrict named colours to the stable CSS basic set. Unsupported names
        // are explicit, never delegated to a tolerant unknown-colour fallback.
        if Set(["black", "silver", "gray", "grey", "white", "maroon", "red", "purple", "fuchsia", "green", "lime", "olive", "yellow", "navy", "blue", "teal", "aqua", "orange"]).contains(value.lowercased()) { return }
        if value.hasPrefix("rgb("), value.hasSuffix(")") {
            let body = String(value.dropFirst(4).dropLast())
            let components = body.split(separator: ",", omittingEmptySubsequences: false)
            guard components.count == 3 else { throw Failure.unsupportedStyle }
            for component in components {
                let text = String(component).trimmingCharacters(in: .whitespaces)
                let percent = text.hasSuffix("%")
                let number = try scalar(text, percent: true)
                guard (0...(percent ? 1 : 255)).contains(number) else { throw Failure.unsupportedStyle }
            }
            return
        }
        throw Failure.unsupportedStyle
    }

    private func reference(_ value: String, wrapped: Bool, node: Int) throws {
        var value = value
        if wrapped {
            guard value.hasPrefix("url("), value.hasSuffix(")") else { throw Failure.externalResource }
            value = String(value.dropFirst(4).dropLast()).trimmingCharacters(in: .whitespaces)
            if value.first == "'" || value.first == "\"" {
                guard value.count >= 2, value.first == value.last else { throw Failure.externalResource }
                value = String(value.dropFirst().dropLast())
            }
        }
        guard value.first == "#", validID(String(value.dropFirst())) else { throw Failure.externalResource }
        referenceCount += 1; guard referenceCount <= 256 else { throw Failure.complexityLimit }
        nodes[node].references.append(String(value.dropFirst()))
    }

    private func validateDeclarations(_ text: String, node: Int) throws {
        guard !text.contains("\\"), !text.contains("/*"), !text.contains("@"), !text.contains("{") else { throw Failure.unsupportedStyle }
        for fragment in text.split(separator: ";") {
            let declaration = fragment.trimmingCharacters(in: .whitespacesAndNewlines)
            if declaration.isEmpty { continue }
            let pair = declaration.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false)
            guard pair.count == 2 else { throw Failure.unsupportedStyle }
            let key = pair[0].trimmingCharacters(in: .whitespacesAndNewlines)
            var value = pair[1].trimmingCharacters(in: .whitespacesAndNewlines)
            if value.hasSuffix("!important") { value = String(value.dropLast(10)).trimmingCharacters(in: .whitespaces) }
            guard !value.isEmpty else { throw Failure.unsupportedStyle }
            if key == "mix-blend-mode" || key == "isolation" {
                guard ["svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "image"].contains(nodes[node].element) else {
                    throw Failure.unsupportedStyle
                }
                try oneOf(value, key == "mix-blend-mode" ? ["normal", "multiply"] : ["auto", "isolate"])
                compositionRequested = true
            } else {
                guard Self.presentation.contains(key) else { throw Failure.unsupportedStyle }
                try validateValue(key, value, node: node)
            }
        }
    }

    private func validateStylesheet(_ text: String, node: Int) throws {
        guard !text.contains("@"), !text.contains("\\"), !text.contains("/*") else { throw Failure.unsupportedStyle }
        var remaining = text[...]
        while !remaining.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            guard let begin = remaining.firstIndex(of: "{"), let end = remaining[begin...].firstIndex(of: "}") else { throw Failure.unsupportedStyle }
            let selectors = remaining[..<begin].split(separator: ",", omittingEmptySubsequences: false)
            guard !selectors.isEmpty else { throw Failure.unsupportedStyle }
            for selector in selectors {
                let value = selector.trimmingCharacters(in: .whitespacesAndNewlines)
                guard value.range(of: #"^(?:\*|[A-Za-z_][A-Za-z0-9_-]*|[.#][A-Za-z_][A-Za-z0-9_-]*)$"#, options: .regularExpression) != nil else { throw Failure.unsupportedStyle }
            }
            cssSelectors += selectors.count; guard cssSelectors <= 128 else { throw Failure.complexityLimit }
            try validateDeclarations(String(remaining[remaining.index(after: begin)..<end]), node: node)
            remaining = remaining[remaining.index(after: end)...]
        }
    }

    private func validateTransform(_ text: String) throws {
        var remaining = text.trimmingCharacters(in: .whitespacesAndNewlines)[...]
        var operations = 0
        while !remaining.isEmpty {
            guard let open = remaining.firstIndex(of: "("), let close = remaining[open...].firstIndex(of: ")") else { throw Failure.unsupportedAttribute }
            let name = remaining[..<open].trimmingCharacters(in: .whitespacesAndNewlines)
            let values = try numbers(String(remaining[remaining.index(after: open)..<close]))
            let valid = name == "matrix" && values.count == 6
                || ["translate", "scale"].contains(name) && (1...2).contains(values.count)
                || name == "rotate" && [1, 3].contains(values.count)
                || ["skewX", "skewY"].contains(name) && values.count == 1 && abs(values[0]) < 89
            guard valid else { throw Failure.unsupportedAttribute }
            operations += 1; guard operations <= 32 else { throw Failure.complexityLimit }
            remaining = remaining[remaining.index(after: close)...].trimmingCharacters(in: .whitespacesAndNewlines.union(CharacterSet(charactersIn: ",")))[...]
        }
    }

    private func validatePath(_ text: String) throws {
        let allowed = Set("MmZzLlHhVvCcSsQqTtAa")
        let string = text as NSString
        let commands = try NSRegularExpression(pattern: "[A-DF-Za-df-z]").matches(in: text, range: NSRange(location: 0, length: string.length))
        guard !commands.isEmpty else { throw Failure.unsupportedAttribute }
        let prefix = string.substring(to: commands[0].range.location)
        guard prefix.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { throw Failure.unsupportedAttribute }
        for (index, match) in commands.enumerated() {
            let command = string.substring(with: match.range).first!
            guard allowed.contains(command), index != 0 || command == "M" || command == "m" else { throw Failure.unsupportedAttribute }
            let start = NSMaxRange(match.range), end = index + 1 < commands.count ? commands[index + 1].range.location : string.length
            let values = try numbers(string.substring(with: NSRange(location: start, length: end - start)))
            let upper = command.uppercased()
            let arity: Int
            switch upper { case "Z": arity = 0; case "H", "V": arity = 1; case "M", "L", "T": arity = 2; case "S", "Q": arity = 4; case "C": arity = 6; default: arity = 7 }
            if arity == 0 { guard values.isEmpty else { throw Failure.unsupportedAttribute }; pathSegments += 1 }
            else {
                guard !values.isEmpty, values.count.isMultiple(of: arity) else { throw Failure.unsupportedAttribute }
                if upper == "A" {
                    for offset in stride(from: 0, to: values.count, by: 7) {
                        guard values[offset] >= 0, values[offset + 1] >= 0,
                              [0.0, 1.0].contains(values[offset + 3]), [0.0, 1.0].contains(values[offset + 4]) else { throw Failure.unsupportedAttribute }
                    }
                }
                pathSegments += values.count / arity
            }
            guard pathSegments <= 16384 else { throw Failure.complexityLimit }
        }
    }

    private func validateEmbeddedImage(_ value: String) throws {
        guard let comma = value.firstIndex(of: ",") else { throw Failure.externalResource }
        let prefix = value[..<comma].lowercased()
        guard String(value[..<comma]) == prefix else { throw Failure.externalResource }
        guard ["data:image/png;base64", "data:image/jpeg;base64", "data:image/jpg;base64"].contains(prefix) else { throw Failure.externalResource }
        let payload = String(value[value.index(after: comma)...])
        guard !payload.contains(where: \.isWhitespace) else { throw Failure.embeddedRaster }
        guard payload.utf8.count <= limits.maximumInputBytes * 4 / 3 + 4,
              let data = Data(base64Encoded: payload), !data.isEmpty else { throw Failure.embeddedRaster }
        embeddedImages += 1; embeddedBytes += data.count
        guard embeddedImages <= 16, embeddedBytes <= limits.maximumInputBytes,
              let source = CGImageSourceCreateWithData(data as CFData, [kCGImageSourceShouldCache: false] as CFDictionary),
              CGImageSourceGetStatus(source) == .statusComplete, CGImageSourceGetCount(source) == 1,
              let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
              let width = properties[kCGImagePropertyPixelWidth] as? NSNumber,
              let height = properties[kCGImagePropertyPixelHeight] as? NSNumber else { throw Failure.embeddedRaster }
        let type = CGImageSourceGetType(source).map { $0 as String }
        guard prefix.contains("png") ? type == "public.png" : type == "public.jpeg" else { throw Failure.embeddedRaster }
        if let orientation = properties[kCGImagePropertyOrientation] as? NSNumber, orientation.intValue != 1 {
            throw Failure.embeddedRaster
        }
        let w = width.intValue, h = height.intValue
        guard width.doubleValue.isFinite, height.doubleValue.isFinite, w > 0, h > 0,
              w <= limits.maximumDimension, h <= limits.maximumDimension, w <= limits.maximumFramePixels / h else { throw Failure.embeddedRaster }
        embeddedPixels += w * h
        guard embeddedPixels <= 8_000_000,
              let decoded = CGImageSourceCreateImageAtIndex(source, 0, [kCGImageSourceShouldCache: false] as CFDictionary),
              decoded.width == w, decoded.height == h else { throw Failure.embeddedRaster }
    }

    private func verifyReferences() throws {
        var visited = 0
        func walk(_ index: Int, stack: Set<Int>, referenceDepth: Int) throws {
            guard !stack.contains(index) else { throw Failure.referenceCycle }
            visited += 1
            guard visited <= 4096, referenceDepth <= 8, stack.count < 12 else { throw Failure.complexityLimit }
            let path = stack.union([index])
            for child in nodes[index].children { try walk(child, stack: path, referenceDepth: referenceDepth) }
            for id in nodes[index].references {
                guard let destination = ids[id] else { throw Failure.missingReference }
                try walk(destination, stack: path, referenceDepth: referenceDepth + 1)
            }
        }
        guard !nodes.isEmpty else { throw Failure.malformedXML }
        try walk(0, stack: [], referenceDepth: 0)
    }
}
