import Foundation
import NetworkExtension
import ExtensionFoundation

@main
final class PurelineURLFilterProvider: NEURLFilterControlProvider {
    required init() {}
    func start() async throws {
        _ = try dataset()
    }
    func stop(reason: NEProviderStopReason) async throws {}
    func fetchPrefilter(existingPrefilterTag: String?) async throws -> NEURLFilterPrefilter? {
        let value = try dataset()
        // Stable across extension launches. Includes endpoint, database and Bloom identity.
        let tag = value.policy.datasetID
        if existingPrefilterTag == tag { return nil }
        let data: NEURLFilterPrefilter.PrefilterData
        if value.bloom.data.count <= 64 * 1024 {
            data = .smallFilter(value.bloom.data)
        } else {
            let url = FileManager.default.temporaryDirectory.appendingPathComponent("pureline-bloom-" + UUID().uuidString)
            try value.bloom.data.write(to: url, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
            data = .temporaryFilepath(url)
        }
        return NEURLFilterPrefilter(data: data, tag: tag, bitCount: value.bloom.bitCount,
                                    hashCount: value.bloom.hashCount, murmurSeed: value.bloom.murmurSeed)
    }
    private func dataset() throws -> PurelineURLFilterDataset {
        guard let id = Bundle.main.bundleIdentifier else { throw PurelineURLFilterSetupError.missingExtension }
        #if PURELINE_URL_FILTER_LAB
        return try PurelineURLFilterDataset.load(from: .main, providerID: id, allowTest: true)
        #else
        return try PurelineURLFilterDataset.load(from: .main, providerID: id)
        #endif
    }
}
