import Foundation

struct PurelineCatalogApp: Identifiable, Equatable, Sendable, Decodable {
    let name: String
    let bundleID: String
    let publisher: String
    let icon: URL?
    let genre: Int?
    var id: String { bundleID }

    private enum CodingKeys: String, CodingKey {
        case name = "trackName", bundleID = "bundleId", publisher = "artistName", icon = "artworkUrl100"
        case genre = "primaryGenreId"
    }
}

/// Apple's public App Store search. iOS does not let an app read which apps are
/// installed or their icons, so names and icons come from the store by bundle ID.
enum PurelineAppCatalog {
    private struct Response: Decodable { let results: [PurelineCatalogApp] }

    static func decode(_ data: Data) throws -> [PurelineCatalogApp] {
        try JSONDecoder().decode(Response.self, from: data).results
    }

    static func search(_ term: String) async throws -> [PurelineCatalogApp] {
        try await request("search", [.init(name: "term", value: term), .init(name: "entity", value: "software"),
                                     .init(name: "limit", value: "20")])
    }

    static func app(bundleID: String) async throws -> PurelineCatalogApp? {
        try await request("lookup", [.init(name: "bundleId", value: bundleID)]).first
    }

    private static func request(_ path: String, _ query: [URLQueryItem]) async throws -> [PurelineCatalogApp] {
        var parts = URLComponents()
        parts.scheme = "https"
        parts.host = "itunes.apple.com"
        parts.path = "/" + path
        parts.queryItems = query + [.init(name: "country", value: Locale.current.region?.identifier ?? "IL")]
        guard let url = parts.url else { throw URLError(.badURL) }
        let (data, response) = try await PurelineIconStore.session.data(from: url)
        guard (response as? HTTPURLResponse)?.statusCode == 200 else { throw URLError(.badServerResponse) }
        return try decode(data)
    }
}
