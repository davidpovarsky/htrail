import Foundation
import HomomorphicEncryption
import Hummingbird
@testable import PIRService
@testable import PIRServiceTesting
import PrivateInformationRetrieval
import PrivateInformationRetrievalProtobuf
import SwiftProtobuf
import Testing
import Util

// Loopback-only integration proof; the inputs are public synthetic fixtures.
struct PurelineURLPolicyTests {
    @Test
    func generatedURLDatasetPrivacyPass() async throws {
        let path = try #require(ProcessInfo.processInfo.environment["PURELINE_TEST_DATASET"])
        let text = try String(contentsOfFile: path, encoding: .utf8)
        let database = try Apple_SwiftHomomorphicEncryption_Pir_V1_KeywordDatabase(textFormatString: text)
        let rows = database.rows.map { KeywordValuePair(keyword: Array($0.keyword), value: Array($0.value)) }
        #expect(rows.count == 3)
        typealias ServerType = KeywordPirServer<MulPirServer<Bfv<UInt32>>>
        let context: Context<ServerType.Scheme> =
            try .init(encryptionParameters: .init(from: .n_4096_logq_27_28_28_logt_4))
        let config = try KeywordPirConfig(
            dimensionCount: 2,
            cuckooTableConfig: .defaultKeywordPir(maxSerializedBucketSize: context.bytesPerPlaintext),
            unevenDimensions: false, keyCompression: .noCompression)
        let processed = try ServerType.process(database: rows, config: config, with: context)
        let shard = try ServerType(context: context, processed: processed)
        let store = UsecaseStore()
        let name = "com.davidpovarsky.pureline.url.filtering"
        try await store.set(name: name, usecase: PirUsecase(
            context: context, keywordParams: config.parameter, shards: [shard]))
        let auth = try PrivacyPassState()
        let token = UUID().uuidString
        await auth.add(token: token)
        let app = try await buildApplication(usecaseStore: store, privacyPassState: auth)
        try await app.test(.live) { connection in
            var client = PIRClient<MulPirClient<Bfv<UInt32>>>(connection: connection, platform: .iOS27_3, userToken: token)
            let blocked = ["example.com/pureline-urlfilter-test", "example.org/pureline-urlfilter-test", "www.apple.com/url-filter-test"]
            let keys = (blocked + ["example.net/not-in-policy"]).map { Array($0.utf8) }
            let response = try await client.request(keywords: keys, usecase: name)
            #expect(response.count == 4)
            #expect(response.prefix(3).allSatisfy { $0 == Array("1".utf8) })
            #expect(response.last! == nil)
        }
    }
}
