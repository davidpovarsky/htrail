import Foundation

/// A removed peer may get no packets through the tunnel. The provider can ask
/// the account service itself, without stopping the VPN or accepting a caller's URL.
struct PurelineRemovalCheck: Codable {
    let token: String
    static let confirmed = Data("pureline-account-401".utf8)

    func answer(base: String?, session: URLSession) async -> Data? {
        guard let base, let url = URL(string: base)?.appending(path: "v1/device"),
              url.scheme == "https", url.host != nil, !token.isEmpty else { return nil }
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 15)
        request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        guard let (_, response) = try? await session.data(for: request, delegate: NoRedirect()),
              response.url == url, (response as? HTTPURLResponse)?.statusCode == 401 else { return nil }
        return Self.confirmed
    }

    final class NoRedirect: NSObject, URLSessionTaskDelegate {
        func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                        newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
            completionHandler(nil)
        }
    }
}
