import Foundation

enum PurelineWebsite {
    /// Turns what a person types or pastes into the site it belongs to, so that
    /// "https://www.example.com/page" and "example.com" are one entry.
    static func host(from text: String) -> String? {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.contains(where: \.isWhitespace),
              let url = URL(string: text.contains("://") ? text : "https://" + text),
              ["http", "https"].contains(url.scheme?.lowercased() ?? ""),
              var host = url.host(percentEncoded: false)?.lowercased() else { return nil }
        if host.hasPrefix("www.") { host.removeFirst(4) }
        let labels = host.split(separator: ".", omittingEmptySubsequences: false)
        guard labels.count > 1, (labels.last?.count ?? 0) > 1, labels.allSatisfy({ label in
            !label.isEmpty && label.allSatisfy { $0.isLetter || $0.isNumber || $0 == "-" }
        }) else { return nil }
        return host
    }

    /// Icon addresses a page declares, best first. Touch icons are large and
    /// opaque; the small tab icon is only a fallback.
    static func iconLinks(in html: String, base: URL) -> [URL] {
        var touch: [URL] = [], tab: [URL] = []
        for match in html.matches(of: /<link\b[^>]*>/.ignoresCase()) {
            let tag = String(match.output)
            guard let rel = attribute("rel", in: tag)?.lowercased(), rel.contains("icon"), !rel.contains("mask"),
                  let href = attribute("href", in: tag),
                  let url = URL(string: href.replacing("&amp;", with: "&"), relativeTo: base)?.absoluteURL,
                  url.scheme == "https" else { continue }
            if rel.contains("apple-touch") { touch.append(url) } else { tab.append(url) }
        }
        return touch + tab.reversed()
    }

    private static func attribute(_ name: String, in tag: String) -> String? {
        guard let regex = try? Regex("\\s\(name)\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)'|([^\\s>]+))", as: (Substring, Substring?, Substring?, Substring?).self)
            .ignoresCase(), let found = tag.firstMatch(of: regex)?.output else { return nil }
        return (found.1 ?? found.2 ?? found.3).map(String.init)
    }
}
