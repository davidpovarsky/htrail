import Foundation
import Security

/// The filter opens encrypted pages with its own certificate. On iOS the person installs it (`PurelineApprovalView`). macOS itself asks the
/// person for permission before trusting it, only for this user and only for websites.
enum PurelineCertificate {
    static func read(pem: String) -> SecCertificate? {
        let body = pem.split(whereSeparator: \.isNewline).filter { !$0.hasPrefix("-----") }.joined()
        return Data(base64Encoded: body).flatMap { SecCertificateCreateWithData(nil, $0 as CFData) }
    }

    #if os(macOS)
    static func isTrusted(_ certificate: SecCertificate) -> Bool {
        var settings: CFArray?
        guard SecTrustSettingsCopyTrustSettings(certificate, .user, &settings) == errSecSuccess,
              let entries = settings as? [[String: Any]] else { return false }
        return entries.contains { $0[kSecTrustSettingsResult as String] as? UInt32 == SecTrustSettingsResult.trustRoot.rawValue }
    }

    /// Blocks while macOS shows its own dialog, so call it away from the main actor.
    static func trust(_ certificate: SecCertificate) throws {
        let added = SecItemAdd([kSecClass: kSecClassCertificate, kSecValueRef: certificate] as CFDictionary, nil)
        guard added == errSecSuccess || added == errSecDuplicateItem else { throw failure(added) }
        // Limited to TLS: this certificate must not vouch for software or mail.
        let rule: [String: Any] = [kSecTrustSettingsPolicy as String: SecPolicyCreateSSL(true, nil),
                                   kSecTrustSettingsResult as String: NSNumber(value: SecTrustSettingsResult.trustRoot.rawValue)]
        let status = SecTrustSettingsSetTrustSettings(certificate, .user, [rule] as CFArray)
        guard status == errSecSuccess else { throw failure(status) }
    }

    static func remove(_ certificate: SecCertificate) {
        // macOS may ask for the password here, so skip it when there is nothing to undo.
        if isTrusted(certificate) { SecTrustSettingsRemoveTrustSettings(certificate, .user) }
        SecItemDelete([kSecClass: kSecClassCertificate, kSecMatchItemList: [certificate]] as CFDictionary)
    }

    private static func failure(_ status: OSStatus) -> Error {
        status == errAuthorizationCanceled || status == errSecUserCanceled ? CancellationError()
            : PurelineVPNFailure.message(PurelineJoinL10n.text("certificate.failed"))
    }
    #endif
}
