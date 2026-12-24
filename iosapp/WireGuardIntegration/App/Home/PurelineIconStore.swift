import UIKit

enum PurelineIconSource: Hashable, Sendable {
    case app(bundleID: String)
    case site(host: String)
}

/// Real icons for apps and websites. A site's icon is read from the site itself:
/// a third-party icon service would learn which sites a family lists.
actor PurelineIconStore {
    static let shared = PurelineIconStore()
    /// No cookies or identifiers, with an ordinary response cache.
    static let session: URLSession = {
        let configuration = URLSessionConfiguration.default
        configuration.httpShouldSetCookies = false
        configuration.httpCookieAcceptPolicy = .never
        configuration.httpCookieStorage = nil
        configuration.timeoutIntervalForRequest = 10
        return URLSession(configuration: configuration)
    }()

    private var loads: [PurelineIconSource: Task<UIImage?, Never>] = [:]

    private var addresses: [String: URL] = [:]

    /// Search answers already hold the icon addresses. A lookup per result would
    /// use up Apple's request limit after one or two searches.
    func remember(_ apps: [PurelineCatalogApp]) {
        for app in apps { addresses[app.bundleID] = app.icon }
    }

    func icon(for source: PurelineIconSource) async -> UIImage? {
        if let load = loads[source] { return await load.value }
        var address: URL?
        if case .app(let bundleID) = source { address = addresses[bundleID] }
        let load = Task { [address] in
            if let address { return await Self.image(at: address) }
            return await Self.load(source)
        }
        loads[source] = load
        let image = await load.value
        // A failure is not remembered, so the icon can appear once online again.
        if image == nil { loads[source] = nil }
        return image
    }

    private static func load(_ source: PurelineIconSource) async -> UIImage? {
        switch source {
        case .app(let bundleID):
            guard let url = try? await PurelineAppCatalog.app(bundleID: bundleID)?.icon else { return nil }
            return await image(at: url)
        case .site(let host):
            for name in [host, "www." + host] {
                guard let home = URL(string: "https://\(name)/") else { continue }
                var links: [URL] = []
                if let (data, response) = try? await session.data(from: home) {
                    links = PurelineWebsite.iconLinks(in: String(decoding: data.prefix(500_000), as: UTF8.self),
                                                      base: response.url ?? home)
                }
                links += [home.appending(path: "apple-touch-icon.png"), home.appending(path: "favicon.ico")]
                for link in links.prefix(6) {
                    if let image = await image(at: link) { return image }
                }
            }
            return nil
        }
    }

    private static func image(at url: URL) async -> UIImage? {
        guard let (data, response) = try? await session.data(from: url),
              (response as? HTTPURLResponse)?.statusCode == 200, data.count < 2_000_000 else { return nil }
        return UIImage(data: data)
    }
}
