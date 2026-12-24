import CryptoKit
import Foundation

/// Talks to the join service (`server/pureline-devices/service.py`): turns a one-time
/// code into this Mac's own connection, and reads the level chosen for its person.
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

    enum Failure: LocalizedError, Equatable {
        case notOpen, badCode, rejected, unreachable, removed
        var errorDescription: String? {
            switch self {
            case .notOpen: MacL10n.text("join.notOpen")
            case .badCode: MacL10n.text("join.badCode")
            case .rejected: MacL10n.text("join.rejected")
            case .unreachable: MacL10n.text("join.unreachable")
            case .removed: MacL10n.text("join.removed")
            }
        }
    }

    let base: URL
    var session = URLSession(configuration: .ephemeral)

    /// Only HTTPS: the answer holds the certificate this Mac is asked to trust.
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

    /// Returns the answer and the full profile. The private key never leaves this Mac.
    func join(code: String, name: String) async throws -> (Joined, profile: String) {
        let key = Curve25519.KeyAgreement.PrivateKey()
        let body = ["code": Self.clean(code: code), "name": Self.clean(name: name), "platform": "macos",
                    "public_key": key.publicKey.rawRepresentation.base64EncodedString()]
        let data = try await send("POST", "v1/enroll", body: JSONEncoder().encode(body))
        guard let joined = try? JSONDecoder().decode(Joined.self, from: data) else { throw Failure.rejected }
        return (joined, Self.profile(joined, privateKey: key.rawRepresentation.base64EncodedString()))
    }

    func device(token: String) async throws -> Device {
        guard let device = try? JSONDecoder().decode(Device.self, from: try await send("GET", "v1/device", token: token)) else {
            throw Failure.rejected
        }
        return device
    }

    func leave(token: String) async throws {
        _ = try await send("DELETE", "v1/device", token: token)
    }

    static func profile(_ joined: Joined, privateKey: String) -> String {
        """
        [Interface]
        PrivateKey = \(privateKey)
        Address = \(joined.address)/32
        DNS = \(joined.dns)
        MTU = 1280
        [Peer]
        PublicKey = \(joined.server_public_key)
        AllowedIPs = \(joined.allowed_ips.joined(separator: ", "))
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
        return text.isEmpty ? "Mac" : String(text)
    }

    private func send(_ method: String, _ path: String, body: Data? = nil, token: String? = nil) async throws -> Data {
        var request = URLRequest(url: base.appending(path: path), cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 15)
        request.httpMethod = method
        request.httpBody = body
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let token { request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        let data: Data, response: URLResponse
        do { (data, response) = try await session.data(for: request) } catch { throw Failure.unreachable }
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
