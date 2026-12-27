import CommonCrypto
import CryptoKit
import Foundation

struct PurelineCodeLock: Codable, Equatable, Sendable {
    enum Failure: String, LocalizedError {
        case short, held, notReady, wrong, wait, storage
        var errorDescription: String? { PurelineJoinL10n.text("lock." + rawValue) }
    }

    let salt: Data
    let hash: Data
    private(set) var wrong = 0
    private(set) var until: Date?

    static func create(code: String) throws -> Self {
        guard (4...64).contains(code.utf16.count) else { throw Failure.short }
        let salt = Data((0..<16).map { _ in UInt8.random(in: .min ... .max) })
        return try Self(salt: salt, hash: derive(code, salt))
    }

    func validate() throws {
        guard salt.count == 16, hash.count == 32, wrong >= 0, wrong < Int.max,
              (wrong >= 5) == (until != nil) else { throw Failure.storage }
    }

    func opens(_ code: String) throws -> Bool {
        // CryptoKit compares equal-sized keys in constant time.
        try SymmetricKey(data: Self.derive(code, salt)) == SymmetricKey(data: hash)
    }

    /// Nil when the wait is over. A longer wait than the rules allow means the clock was wrong when it began or is wrong now:
    /// it starts again as the longest allowed one, so a corrected clock costs an hour and a moved one gives no free guesses.
    func waiting(at now: Date) -> Self? {
        guard let until, until > now else { return nil }
        var next = self
        next.until = min(until, now.addingTimeInterval(3600))
        return next
    }

    func afterWrong(at now: Date) -> Self {
        var next = self
        next.wrong += 1
        if next.wrong >= 5 {
            let minutes = min(60, 1 << min(6, next.wrong - 5))
            next.until = now.addingTimeInterval(TimeInterval(60 * minutes))
        }
        return next
    }

    private static func derive(_ code: String, _ salt: Data) throws -> Data {
        var bytes = [UInt8](repeating: 0, count: 32)
        let status = code.withCString { password in
            CCKeyDerivationPBKDF(CCPBKDFAlgorithm(kCCPBKDF2), password, code.utf8.count,
                                 [UInt8](salt), salt.count, CCPseudoRandomAlgorithm(kCCPRFHmacAlgSHA256),
                                 200_000, &bytes, 32)
        }
        guard status == kCCSuccess else { throw Failure.storage }
        return Data(bytes)
    }
}
