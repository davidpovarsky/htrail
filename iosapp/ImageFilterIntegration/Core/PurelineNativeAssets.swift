import CryptoKit
import Foundation

/// This identity describes the Pureline-owned direct pipeline. The original
/// Vendor prompt bank remains separately bundled for its unchanged embedded UI.
public nonisolated struct PurelineNativeRuntimeIdentity: Codable, Equatable, Sendable {
    public let identity: String
    public let sourceManifestSHA256: String
    public let compiledManifestSHA256: String
    public let promptBankSHA256: String
    public let supplementalBackend: String
    public let mobileComputeUnits: String
    public let supplementalComputeUnits: String
    public let nudeComputeUnits: String
}

nonisolated final class PurelineNativeAssets: @unchecked Sendable {
    static let shared = PurelineNativeAssets()
    static let sourceSHA256 = "5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db"
    static let bankSHA256 = "98d2860be89003c83360874db4c507c02edcdcddc6d78b5b8f7701951e1b8d38"
    static let bankIdentity = "experimental-balanced-domain-bank-v1:sha256:228145ebd18dd243c245ff7a0d21634b99fc988baf34849480314e71b473f959:equal-domain-mean-v1"
    static let identity = "pureline-native-balanced-yolox-v2-20261128"
    static let modelNames: Set<String> = ["MobileCLIP2S2ImageEncoder", "NudeNet320n", "PurelineYOLOXNanoDecoded416"]

    enum Failure: Error { case missing, sourceIdentity, compiledIdentity, path, size, bank }
    struct FileIdentity: Codable, Equatable, Sendable { let path: String; let bytes: Int; let sha256: String }
    struct ModelIdentity: Codable, Sendable { let resource: String; let files: [FileIdentity] }
    struct CompiledManifest: Codable, Sendable {
        let schema: Int; let identity: String; let sourceManifestSHA256: String
        let models: [ModelIdentity]
    }
    struct Verified: Sendable {
        let root: URL
        let bankData: Data
        let identity: PurelineNativeRuntimeIdentity
        func model(_ name: String) throws -> URL {
            guard PurelineNativeAssets.modelNames.contains(name) else { throw Failure.missing }
            return root.appendingPathComponent(name + ".mlmodelc", isDirectory: true)
        }
    }
    private let lock = NSLock()
    private var cached: Verified?

    /// App resources are immutable after signing. Successful verification is
    /// shared by the bounded model owners; a failure is never cached as ready.
    func verified() throws -> Verified {
        lock.lock(); defer { lock.unlock() }
        if let cached { return cached }
        guard let root = Bundle.main.resourceURL else { throw Failure.missing }
        let result = try Self.verifyBundle(at: root)
        cached = result
        return result
    }

    static func verifyBundle(at root: URL) throws -> Verified {
        let source = try boundedData(root.appendingPathComponent("PurelineNativeSourceManifest.json"), maximum: 128 * 1024)
        guard sha256(source) == sourceSHA256 else { throw Failure.sourceIdentity }
        let bank = try boundedData(root.appendingPathComponent("PurelineBalancedDomainPromptEmbeddings.json"), maximum: 128 * 1024)
        guard bank.count == 59_448, sha256(bank) == bankSHA256 else { throw Failure.bank }
        let data = try boundedData(root.appendingPathComponent("PurelineNativeCompiledAssets.json"), maximum: 1024 * 1024)
        let manifest = try JSONDecoder().decode(CompiledManifest.self, from: data)
        guard manifest.schema == 1, manifest.identity == identity,
              manifest.sourceManifestSHA256 == sourceSHA256,
              manifest.models.count == modelNames.count,
              Set(manifest.models.map(\.resource)) == modelNames else { throw Failure.compiledIdentity }
        var total = 0
        for model in manifest.models {
            try verifyDirectory(root.appendingPathComponent(model.resource + ".mlmodelc", isDirectory: true),
                                files: model.files, totalBytes: &total)
        }
        return Verified(root: root, bankData: bank, identity: .init(identity: identity,
            sourceManifestSHA256: sourceSHA256, compiledManifestSHA256: sha256(data),
            promptBankSHA256: bankSHA256, supplementalBackend: "YOLOX-Nano",
            mobileComputeUnits: "cpuOnly", supplementalComputeUnits: "cpuOnly", nudeComputeUnits: "all"))
    }

    static func verifyDirectory(_ root: URL, files: [FileIdentity], totalBytes: inout Int) throws {
        let properties = try root.resourceValues(forKeys: [.isDirectoryKey, .isSymbolicLinkKey])
        guard properties.isDirectory == true, properties.isSymbolicLink != true,
              !files.isEmpty, files.count <= 128, Set(files.map(\.path)).count == files.count else { throw Failure.path }
        guard let enumerator = FileManager.default.enumerator(at: root,
            includingPropertiesForKeys: [.isRegularFileKey, .isDirectoryKey, .isSymbolicLinkKey]) else { throw Failure.missing }
        var actual = Set<String>()
        for case let url as URL in enumerator {
            let values = try url.resourceValues(forKeys: [.isRegularFileKey, .isDirectoryKey, .isSymbolicLinkKey])
            guard values.isSymbolicLink != true else { throw Failure.path }
            if values.isDirectory == true { continue }
            guard values.isRegularFile == true else { throw Failure.path }
            actual.insert(String(url.path.dropFirst(root.path.count + 1)))
            guard actual.count <= 128 else { throw Failure.size }
        }
        guard actual == Set(files.map(\.path)) else { throw Failure.compiledIdentity }
        for file in files {
            let parts = file.path.split(separator: "/", omittingEmptySubsequences: false)
            guard !parts.isEmpty, parts.allSatisfy({ !$0.isEmpty && $0 != "." && $0 != ".." }),
                  !file.path.contains("\\"), (0...96 * 1024 * 1024).contains(file.bytes),
                  file.sha256.count == 64, file.sha256.allSatisfy({ "0123456789abcdef".contains($0) }) else { throw Failure.path }
            let url = root.appendingPathComponent(file.path)
            guard try url.resourceValues(forKeys: [.fileSizeKey]).fileSize == file.bytes else { throw Failure.size }
            totalBytes += file.bytes
            guard totalBytes <= 256 * 1024 * 1024 else { throw Failure.size }
            let handle = try FileHandle(forReadingFrom: url)
            defer { try? handle.close() }
            var hasher = SHA256(), count = 0
            while let chunk = try handle.read(upToCount: 64 * 1024), !chunk.isEmpty {
                count += chunk.count
                guard count <= file.bytes else { throw Failure.size }
                hasher.update(data: chunk)
            }
            guard count == file.bytes, hex(hasher.finalize()) == file.sha256 else { throw Failure.compiledIdentity }
        }
    }

    static func boundedData(_ url: URL, maximum: Int) throws -> Data {
        let properties = try url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
        guard properties.isRegularFile == true, properties.isSymbolicLink != true,
              let size = properties.fileSize, (0...maximum).contains(size) else { throw Failure.size }
        let data = try Data(contentsOf: url)
        guard data.count == size else { throw Failure.size }
        return data
    }
    static func sha256(_ data: Data) -> String { hex(SHA256.hash(data: data)) }
    private static func hex(_ value: SHA256.Digest) -> String { value.map { String(format: "%02x", $0) }.joined() }
}
