import Foundation

struct PurelineRemoteHealth: Decodable, Equatable {
    struct Coverage: Decodable, Equatable { let ipv4: String; let ipv6: String }
    let schema: Int
    let nonce: String
    let ready: Bool
    let runtime_manifest: String?
    let timestamp: Int
    let coverage: Coverage

    static func validate(data: Data, status: Int, nonce: String, now: Date) throws -> Self {
        guard data.count <= 512, status == 200 else {
            throw PurelineVPNFailure.message(PurelineL10n.text("The filtering server is not ready."))
        }
        let value = try JSONDecoder().decode(Self.self, from: data)
        let hex = CharacterSet(charactersIn: "0123456789abcdef")
        guard value.schema == 1, value.nonce == nonce, nonce.count == 32,
              nonce.unicodeScalars.allSatisfy(hex.contains), value.ready,
              let manifest = value.runtime_manifest, manifest.count == 64,
              manifest.unicodeScalars.allSatisfy(hex.contains),
              abs(now.timeIntervalSince1970 - Double(value.timestamp)) <= 15,
              value.coverage.ipv4 == "filtered" else {
            throw PurelineVPNFailure.message(PurelineL10n.text("A fresh filtering-server response could not be verified."))
        }
        return value
    }

    static func fetch() async throws -> Self {
        let nonce = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        let url = URL(string: "http://192.0.2.2/.well-known/pureline/health?nonce=\(nonce)")!
        let configuration = URLSessionConfiguration.ephemeral
        configuration.urlCache = nil
        configuration.httpCookieStorage = nil
        configuration.httpShouldSetCookies = false
        configuration.timeoutIntervalForRequest = 6
        configuration.timeoutIntervalForResource = 8
        configuration.waitsForConnectivity = false
        let session = URLSession(configuration: configuration)
        defer { session.invalidateAndCancel() }
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData)
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("no-store", forHTTPHeaderField: "Cache-Control")
        let (bytes, response) = try await session.bytes(for: request)
        guard let http = response as? HTTPURLResponse, response.url == url,
              http.value(forHTTPHeaderField: "Cache-Control")?.lowercased().contains("no-store") == true else {
            throw PurelineVPNFailure.message(PurelineL10n.text("The filtering-server response was not fresh."))
        }
        var data = Data()
        for try await byte in bytes {
            guard data.count < 512 else { throw PurelineVPNFailure.message(PurelineL10n.text("Unexpected filtering-server response.")) }
            data.append(byte)
        }
        return try validate(data: data, status: http.statusCode, nonce: nonce, now: Date())
    }
}

enum PurelineFilteringState: Equatable {
    case off
    case checking
    case remoteReady(Date)
    case unavailable(String)
    case localPolicyApplied(Date)
    case localPending(String)

    var title: String {
        switch self {
        case .off: return PurelineL10n.text("Filtering is not connected")
        case .checking: return PurelineL10n.text("Checking the filtering server…")
        case .remoteReady: return PurelineL10n.text("Filter server ready")
        case .unavailable: return PurelineL10n.text("Filtering could not be verified")
        case .localPolicyApplied: return PurelineL10n.text("Local policy applied · engine responding")
        case .localPending: return PurelineL10n.text("Local filtering needs attention")
        }
    }
    var detail: String {
        switch self {
        case .off: return PurelineL10n.text("Connect to check the filtering path.")
        case .checking: return PurelineL10n.text("The tunnel is connected. Waiting for a fresh server response.")
        case .remoteReady: return PurelineL10n.text("A fresh response confirms that the configured server's filter workers are available.")
        case .unavailable(let reason), .localPending(let reason): return reason
        case .localPolicyApplied: return PurelineL10n.text("The extension acknowledged the current policy. Models load as images arrive; this status does not certify model readiness or every app's coverage.")
        }
    }
    var symbol: String {
        switch self {
        case .off: return "shield.slash"
        case .checking: return "hourglass"
        case .remoteReady, .localPolicyApplied: return "checkmark.shield"
        case .unavailable, .localPending: return "exclamationmark.shield"
        }
    }
}
