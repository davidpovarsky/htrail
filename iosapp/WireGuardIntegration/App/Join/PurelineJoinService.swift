import CryptoKit
import Foundation

/// Talks to the join service (`server/pureline-devices/service.py`): turns a one-time
/// code into this device's own connection, and reads the level chosen for its person.
struct PurelineJoinService {
    struct Joined: Decodable, Equatable {
        let address, token, dns, endpoint, server_public_key, certificate: String
        let allowed_ips: [String]
    }

    struct Device: Codable, Equatable {
        let name, person, level: String
        /// Nil for a level this version does not know; it must not be shown as another one.
        var access: PurelineAppAccess? {
            switch level {
            case "high": .high
            case "none": .unfiltered
            case "blocked": .blocked
            default: nil
            }
        }
    }

    /// The apps that cannot be filtered. `undecided` is what happens to one nobody chose for.
    struct AppList: Decodable, Equatable {
        struct App: Decodable, Equatable, Identifiable {
            let id: String
            let name: [String: String]
            var choice: String?
            /// Chosen by whoever manages filtering, so this device cannot change it.
            let managed: Bool
        }
        let undecided: String
        var apps: [App]
    }

    private struct Enrollment: Encodable {
        let code, name, platform, public_key: String
        /// Only an app that shows the list may ask for it: undecided apps then start blocked.
        let app_choices = true
    }

    enum Failure: LocalizedError, Equatable {
        case notOpen, badCode, rejected, unreachable, removed
        var errorDescription: String? {
            switch self {
            case .notOpen: PurelineJoinL10n.text("join.notOpen")
            case .badCode: PurelineJoinL10n.text("join.badCode")
            case .rejected: PurelineJoinL10n.text("join.rejected")
            case .unreachable: PurelineJoinL10n.text("join.unreachable")
            case .removed: PurelineJoinL10n.text("join.removed")
            }
        }
    }

    let base: URL
    var session = URLSession(configuration: .ephemeral)

    /// Only HTTPS: the answer holds the certificate this device is asked to trust.
    init(address: String?, session: URLSession = URLSession(configuration: .ephemeral)) throws {
        guard let address, let url = URL(string: address), let host = url.host, !host.isEmpty else { throw Failure.notOpen }
        var allowed = url.scheme == "https"
        #if DEBUG
        allowed = allowed || (url.scheme == "http" && host == "127.0.0.1")
        #endif
        guard allowed else { throw Failure.notOpen }
        base = url
        self.session = session
    }

    static func configured() throws -> Self {
        try Self(address: Bundle.main.object(forInfoDictionaryKey: "PurelineJoinURL") as? String)
    }

    /// Returns the answer and the full profile. The private key never leaves this device.
    func join(code: String, name: String) async throws -> (Joined, profile: String) {
        let key = Curve25519.KeyAgreement.PrivateKey()
        #if os(macOS)
        let platform = "macos"
        #else
        let platform = "ios"
        #endif
        let body = Enrollment(code: Self.clean(code: code), name: Self.clean(name: name), platform: platform,
                              public_key: key.publicKey.rawRepresentation.base64EncodedString())
        let data = try await send("POST", "v1/enroll", body: JSONEncoder().encode(body))
        guard let joined = try? JSONDecoder().decode(Joined.self, from: data) else { throw Failure.rejected }
        return (joined, Self.profile(joined, privateKey: key.rawRepresentation.base64EncodedString()))
    }

    func device(token: String) async throws -> Device {
        let data = try await send("GET", "v1/device", token: token)
        guard let device = try? JSONDecoder().decode(Device.self, from: data) else {
            throw Failure.rejected
        }
        return device
    }

    func apps(token: String) async throws -> AppList {
        let data = try await send("GET", "v1/apps", token: token)
        guard let list = try? JSONDecoder().decode(AppList.self, from: data) else {
            throw Failure.rejected
        }
        return list
    }

    func choose(_ choice: String, app: String, token: String) async throws {
        _ = try await send("PUT", "v1/apps/" + app, body: JSONEncoder().encode(["choice": choice]), token: token)
    }

    func leave(token: String) async throws {
        _ = try await send("DELETE", "v1/device", token: token)
    }

    /// The name server also gets a route of its own: on a home network of 10.0.0.x the nearer route would send
    /// every name lookup to the home router, and nothing would open.
    static func profile(_ joined: Joined, privateKey: String) -> String {
        """
        [Interface]
        PrivateKey = \(privateKey)
        Address = \(joined.address)/32
        DNS = \(joined.dns)
        MTU = 1280
        [Peer]
        PublicKey = \(joined.server_public_key)
        AllowedIPs = \((joined.allowed_ips + [joined.dns + "/32"]).joined(separator: ", "))
        Endpoint = \(joined.endpoint)
        PersistentKeepalive = 25
        """
    }

    static func clean(code: String) -> String {
        code.uppercased().filter { $0.isASCII && ($0.isLetter || $0.isNumber) }
    }

    static func clean(name: String) -> String {
        let text = String(name.unicodeScalars.filter { !CharacterSet.controlCharacters.contains($0) })
            .trimmingCharacters(in: .whitespacesAndNewlines).prefix(60)
        #if os(macOS)
        let fallback = "Mac"
        #else
        let fallback = "iPad"
        #endif
        return text.isEmpty ? fallback : String(text)
    }

    private func send(_ method: String, _ path: String, body: Data? = nil, token: String? = nil) async throws -> Data {
        var request = URLRequest(url: base.appending(path: path), cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 15)
        request.httpMethod = method
        request.httpBody = body
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let token { request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        let data: Data, response: URLResponse
        do { (data, response) = try await session.data(for: request, delegate: PurelineRemovalCheck.NoRedirect()) }
        catch { throw Failure.unreachable }
        // A login page or another service reached by a redirect cannot revoke this membership.
        guard response.url == request.url else { throw Failure.unreachable }
        switch (response as? HTTPURLResponse)?.statusCode {
        case 200: return data
        case 401: throw Failure.removed
        case 400:
            let reason = (try? JSONDecoder().decode([String: String].self, from: data))?["error"]
            throw reason == "bad_code" ? Failure.badCode : .rejected
        default: throw Failure.unreachable
        }
    }
}
