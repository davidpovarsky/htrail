import Foundation
import CryptoKit

// All data comes from the signed app bundle. No browsing URLs are collected.
struct PurelineURLFilterPolicy: Decodable {
    let schema: Int
    let purpose: String
    let datasetID: String
    let bloomSHA256: String
    let pirInputSHA256: String
    let providerBundleIdentifier: String
    let applicationBundleIdentifier: String?
    let pirUsecase: String?
    let shardCount: Int?
    let pirServerURL: URL
    let privacyPassIssuerURL: URL
}

struct PurelineURLFilterBloom: Decodable {
    let itemCount: Int
    let bitCount: Int
    let hashCount: Int
    let murmurSeed: UInt32
    let byteCount: Int
    let data: Data
}

enum PurelineURLFilterSetupError: Error {
    case missingPolicy, invalidPolicy, invalidBloom, missingExtension, missingToken
}

struct PurelineURLFilterDataset {
    let policy: PurelineURLFilterPolicy
    let bloom: PurelineURLFilterBloom

    static func digest(_ data: Data) -> String {
        SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }

    static func validEndpoint(_ url: URL, production: Bool = false) -> Bool {
        guard let parts = URLComponents(url: url, resolvingAgainstBaseURL: false),
              parts.scheme == "https", let host = parts.host, !host.isEmpty,
              parts.user == nil, parts.password == nil, parts.fragment == nil,
              parts.query == nil else { return false }
        if production {
            guard parts.path.isEmpty, parts.port == nil, host == host.lowercased(),
                  url.absoluteString == "https://" + host else { return false }
        }
        return true
    }

    static func load(from bundle: Bundle, providerID: String, allowTest: Bool = false) throws -> Self {
        guard let manifest = bundle.url(forResource: "policy_manifest", withExtension: "json"),
              let bloomFile = bundle.url(forResource: "bloom_filter", withExtension: "plist") else {
            throw PurelineURLFilterSetupError.missingPolicy
        }
        let policy = try JSONDecoder().decode(PurelineURLFilterPolicy.self, from: Data(contentsOf: manifest))
        let isHex: (String) -> Bool = { $0.count == 64 && $0.utf8.allSatisfy { (48...57).contains($0) || (97...102).contains($0) } }
        guard policy.schema == 1,
              policy.purpose == "production" || (allowTest && policy.purpose == "test"),
              policy.providerBundleIdentifier == providerID,
              isHex(policy.datasetID), isHex(policy.bloomSHA256), isHex(policy.pirInputSHA256),
              validEndpoint(policy.pirServerURL, production: policy.purpose == "production"),
              validEndpoint(policy.privacyPassIssuerURL, production: policy.purpose == "production") else {
            throw PurelineURLFilterSetupError.invalidPolicy
        }
        if policy.purpose == "production" {
            guard providerID.hasSuffix(".URLFilter"),
                  let app = policy.applicationBundleIdentifier,
                  app == String(providerID.dropLast(".URLFilter".count)),
                  policy.pirUsecase == app + ".url.filtering",
                  let shards = policy.shardCount, (1...65536).contains(shards),
                  shards & (shards - 1) == 0 else {
                throw PurelineURLFilterSetupError.invalidPolicy
            }
        }
        let size = try bloomFile.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0
        guard size > 0, size <= 12 * 1024 * 1024 else { throw PurelineURLFilterSetupError.invalidBloom }
        let raw = try Data(contentsOf: bloomFile, options: .mappedIfSafe)
        guard digest(raw) == policy.bloomSHA256 else { throw PurelineURLFilterSetupError.invalidBloom }
        let bloom = try PropertyListDecoder().decode(PurelineURLFilterBloom.self, from: raw)
        guard bloom.itemCount > 0, bloom.bitCount > 0,
              bloom.bitCount <= 8 * 1024 * 1024 * 8,
              (1...32).contains(bloom.hashCount),
              bloom.byteCount == (bloom.bitCount + 7) / 8,
              bloom.data.count == bloom.byteCount,
              bloom.data.contains(where: { $0 != 0 }) else { throw PurelineURLFilterSetupError.invalidBloom }
        return Self(policy: policy, bloom: bloom)
    }
}
