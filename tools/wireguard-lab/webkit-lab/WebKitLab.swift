// Isolated macOS WebKit compatibility probe; never installs trust or routes.
import AppKit
import WebKit
import Network
@preconcurrency import Security
import CryptoKit

struct LabFailure: Error { let code: String }

struct Options {
    let mode: String
    let receipt: URL
    let ca: URL?
    let manifest: String?
    let trustPlan: URL?
    let port: UInt16
    let timeout: Double
    let labels: [String]
    let repeats: Int
    let galleryTimeout: Double
    let healthCase: String
    let comparison: String

    var directBaseline: Bool { mode == "browse" && comparison == "direct" }
    var proxyConfigured: Bool {
        (mode == "browse" && !directBaseline) || ["proxy-negative", "proxy-health-control"].contains(mode)
    }
    var healthPurpose: String {
        directBaseline ? "none" : mode != "browse" ? "synthetic" : comparison == "wireguard_no_inference" ? "transport-only-control" : "filter-workers"
    }

    init(arguments: [String] = Array(CommandLine.arguments.dropFirst())) throws {
        var values: [String: String] = [:]
        var args = arguments
        while !args.isEmpty {
            let key = args.removeFirst()
            guard key.hasPrefix("--"), !args.isEmpty, values[key] == nil else { throw LabFailure(code: "invalid_arguments") }
            values[key] = args.removeFirst()
        }
        let allowed: Set<String> = ["--mode", "--receipt", "--ca", "--manifest", "--trust-plan", "--proxy-port", "--timeout", "--tests", "--repeats", "--gallery-timeout", "--health-case", "--comparison"]
        guard Set(values.keys).isSubset(of: allowed), let output = values["--receipt"], output.hasPrefix("/") else { throw LabFailure(code: "receipt_required") }
        receipt = URL(fileURLWithPath: output)
        mode = values["--mode"] ?? "browse"
        comparison = values["--comparison"] ?? "local-control"
        let comparisons = ["direct", "wireguard_no_inference", "wireguard_full_cold", "wireguard_full_warm"]
        guard (mode == "browse" ? comparisons.contains(comparison) : comparison == "local-control") else { throw LabFailure(code: "explicit_comparison_required") }
        guard ["browse", "offline", "image-audit-control", "gallery-control", "gallery-limit-control", "gallery-version-control", "document-token-control", "navigation-replacement-control", "health-control", "proxy-health-control", "proxy-negative", "origin-negative", "stale-navigation", "trust", "comparison-controls"].contains(mode) else { throw LabFailure(code: "invalid_mode") }
        ca = values["--ca"].map { URL(fileURLWithPath: $0) }
        manifest = values["--manifest"] ?? (["health-control", "proxy-health-control"].contains(mode) ? String(repeating: "a", count: 64) : nil)
        healthCase = values["--health-case"] ?? "valid"
        guard ["valid", "wrong_nonce", "wrong_manifest", "not_ready", "stale", "future", "wrong_schema", "boolean_schema", "number_ready", "boolean_timestamp", "oversized", "http_error"].contains(healthCase) else { throw LabFailure(code: "invalid_health_case") }
        trustPlan = values["--trust-plan"].map { URL(fileURLWithPath: $0) }
        guard let proxyPort = UInt16(values["--proxy-port"] ?? "18720"), proxyPort > 1024 else { throw LabFailure(code: "invalid_proxy_port") }
        port = proxyPort
        timeout = Double(values["--timeout"] ?? "50") ?? 50
        guard (5...120).contains(timeout) else { throw LabFailure(code: "invalid_timeout") }
        galleryTimeout = Double(values["--gallery-timeout"] ?? "120") ?? 0
        guard (10...180).contains(galleryTimeout) else { throw LabFailure(code: "invalid_gallery_timeout") }
        labels = (values["--tests"] ?? "example,neverssl,wikipedia,google_images,google_images_query,commons").split(separator: ",").map(String.init)
        guard !labels.isEmpty, labels.count <= 10, labels.allSatisfy({ testURLs[$0] != nil }) else { throw LabFailure(code: "invalid_test_labels") }
        if labels.contains(where: { ["inline_blocked", "misdeclared_blocked"].contains($0) }) && !["wireguard_full_cold", "wireguard_full_warm"].contains(comparison) {
            throw LabFailure(code: "embedded_fixture_requires_full_filter")
        }
        repeats = Int(values["--repeats"] ?? "1") ?? 0
        guard (1...2).contains(repeats) else { throw LabFailure(code: "invalid_repeat_count") }
        if mode == "browse" && comparison == "direct" {
            guard ca == nil && manifest == nil && values["--proxy-port"] == nil else { throw LabFailure(code: "direct_requires_system_trust_and_no_proxy_identity") }
        } else if mode == "browse" {
            guard ca != nil, let manifest, manifest.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil else { throw LabFailure(code: "browse_requires_lab_ca_and_manifest") }
        }
    }
}

// Only fixed public pages; no supplied browsing history, accounts, or queries.
let testURLs: [String: String] = [
    "example": "https://example.com/",
    "neverssl": "http://neverssl.com/",
    "wikipedia": "https://en.wikipedia.org/wiki/Nature",
    "google_search": "https://www.google.com/search?q=mountain+lake+nature",
    "google_images": "https://images.google.com/",
    "google_images_query": "https://www.google.com/search?tbm=isch&q=mountain+lake+nature",
    "commons": "https://commons.wikimedia.org/wiki/Category:Mountain_lakes",
    "nature": "https://unsplash.com/s/photos/nature",
    "inline_blocked": "http://192.0.2.1/pureline-acceptance-20261128/inline-blocked.html",
    "misdeclared_blocked": "http://192.0.2.1/pureline-acceptance-20261128/misdeclared-blocked.html"
]

func safeDomain(_ error: NSError) -> String {
    let allowed = [NSURLErrorDomain, "WebKitErrorDomain", NSOSStatusErrorDomain, "NSCocoaErrorDomain", "kCFErrorDomainCFNetwork", "WKErrorDomain"]
    return allowed.contains(error.domain) ? error.domain : "other"
}

func readCertificate(_ url: URL) throws -> (SecCertificate, String) {
    let raw = try Data(contentsOf: url)
    guard raw.count < 16_384 else { throw LabFailure(code: "certificate_too_large") }
    var data = raw
    if let text = String(data: raw, encoding: .utf8), text.contains("-----BEGIN") {
        guard !text.contains("PRIVATE KEY"), let begin = text.range(of: "-----BEGIN CERTIFICATE-----"), let end = text.range(of: "-----END CERTIFICATE-----"), begin.upperBound < end.lowerBound else { throw LabFailure(code: "public_certificate_required") }
        let encoded = text[begin.upperBound..<end.lowerBound].filter { !$0.isWhitespace }
        guard let decoded = Data(base64Encoded: String(encoded)) else { throw LabFailure(code: "invalid_certificate_encoding") }
        data = decoded
    }
    guard let certificate = SecCertificateCreateWithData(nil, data as CFData) else { throw LabFailure(code: "invalid_certificate") }
    return (certificate, SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined())
}

func evaluateLabTrust(_ trust: SecTrust, anchor: SecCertificate, hostname: String) -> (Bool, Int) {
    // Hostname, validity dates, chain signatures, and server-auth policy stay enabled.
    guard SecTrustSetPolicies(trust, SecPolicyCreateSSL(true, hostname as CFString)) == errSecSuccess,
          SecTrustSetAnchorCertificates(trust, [anchor] as CFArray) == errSecSuccess,
          SecTrustSetAnchorCertificatesOnly(trust, true) == errSecSuccess,
          SecTrustSetNetworkFetchAllowed(trust, false) == errSecSuccess else { return (false, Int(errSecParam)) }
    var error: CFError?
    let accepted = SecTrustEvaluateWithError(trust, &error)
    return (accepted, error.map { CFErrorGetCode($0) } ?? 0)
}

func writeReceipt(_ value: [String: Any], to url: URL) throws {
    let bytes = try JSONSerialization.data(withJSONObject: value, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes])
    try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
    try bytes.write(to: url, options: .atomic)
    try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)
}

struct HealthValidation {
    let accepted: Bool
    let value: [String: Any]?
    let diagnostics: [String: Any]
}

func validateHealthDocument(_ data: Data?, status: Int?, nonce: String, manifest: String?, now: Double, purpose: String) -> HealthValidation {
    let bounded = data.flatMap { $0.count <= 512 ? $0 : nil }
    let value = bounded.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
    let schema = value?["schema"] as? NSNumber, ready = value?["ready"] as? NSNumber
    let timestamp = value?["timestamp"] as? NSNumber
    let schemaMatches = schema.map { CFGetTypeID($0) != CFBooleanGetTypeID() && $0.doubleValue == 1 } ?? false
    let readyMatches = ready.map { CFGetTypeID($0) == CFBooleanGetTypeID() && $0.boolValue } ?? false
    let timeValue = timestamp.flatMap { CFGetTypeID($0) != CFBooleanGetTypeID() && $0.doubleValue.isFinite ? $0.doubleValue : nil }
    let age = timeValue.map { now - $0 }
    let nonceMatches = nonce.range(of: "^[a-f0-9]{32}$", options: .regularExpression) != nil && value?["nonce"] as? String == nonce
    let manifestMatches = manifest != nil && value?["runtime_manifest"] as? String == manifest
    let coverage = value?["coverage"] as? [String: Any]
    let purposeMatches: Bool
    switch purpose {
    case "filter-workers": purposeMatches = coverage?["ipv4"] as? String == "filtered" && value?["purpose"] == nil
    case "transport-only-control": purposeMatches = coverage?["ipv4"] as? String == "unfiltered-control" && value?["purpose"] as? String == purpose
    case "synthetic": purposeMatches = coverage?["ipv4"] as? String == "synthetic"
    default: purposeMatches = false
    }
    let accepted = status == 200 && schemaMatches && readyMatches && nonceMatches && manifestMatches && purposeMatches && age.map { abs($0) < 15 } == true
    return HealthValidation(accepted: accepted, value: value, diagnostics: [
        "http_status": status.map { $0 as Any } ?? NSNull(), "body_bytes": data?.count ?? 0,
        "json_object": value != nil, "schema_matches": schemaMatches, "nonce_matches": nonceMatches,
        "ready": readyMatches, "manifest_matches": manifestMatches,
        "purpose": purpose, "purpose_matches": purposeMatches,
        "timestamp_age_seconds": age.map { $0 as Any } ?? NSNull()])
}

func runTrustControls(_ options: Options) throws -> Bool {
    guard let planURL = options.trustPlan,
          let plan = try JSONSerialization.jsonObject(with: Data(contentsOf: planURL)) as? [[String: Any]],
          plan.count <= 12 else { throw LabFailure(code: "invalid_trust_plan") }
    var results: [[String: Any]] = []
    for item in plan {
        guard let label = item["label"] as? String, label.range(of: "^[a-z_]{1,40}$", options: .regularExpression) != nil,
              let leafPath = item["leaf"] as? String, let anchorPath = item["anchor"] as? String,
              let host = item["hostname"] as? String, host == "pureline.test" || host == "wrong.pureline.test",
              let expected = item["expected"] as? Bool else { throw LabFailure(code: "invalid_trust_case") }
        let (leaf, _) = try readCertificate(URL(fileURLWithPath: leafPath))
        let (anchor, _) = try readCertificate(URL(fileURLWithPath: anchorPath))
        var trust: SecTrust?
        guard SecTrustCreateWithCertificates(leaf, SecPolicyCreateSSL(true, host as CFString), &trust) == errSecSuccess, let trust else { throw LabFailure(code: "trust_create_failed") }
        let (accepted, errorCode) = evaluateLabTrust(trust, anchor: anchor, hostname: host)
        results.append(["label": label, "expected": expected, "accepted": accepted, "error_code": errorCode, "passed": accepted == expected])
    }
    let passed = results.allSatisfy { $0["passed"] as? Bool == true } && !results.isEmpty
    try writeReceipt(["schema": 1, "scope": "Local SecTrust controls; no network, installed trust, or GPU", "mode": "trust", "passed": passed, "results": results, "timestamp": ISO8601DateFormatter().string(from: Date())], to: options.receipt)
    return passed
}

// Versioned functional predicate. Existing navigation, image/gallery and
// trust checks remain independent. Audit values contain no page text or URLs.
let searchFunctionalPredicateVersion = 1

func searchFunctionalEvidence(label: String, audit: [String: Any]) -> [String: Any] {
    let role: String
    switch label {
    case "google_search": role = "text_results"
    case "google_images": role = "image_landing"
    case "google_images_query": role = "image_results"
    default: role = "not_search"
    }
    let required = role != "not_search"
    let visibleControl = audit["searchControlVisible"] as? Bool == true
    let styles = (audit["stylesheetCount"] as? Int ?? 0) > 0
    let imageRequired = role == "image_results"
    let imageLoaded = (audit["activeImagesLoaded"] as? Int ?? 0) > 0
    let accepted = !required || (visibleControl && styles && (!imageRequired || imageLoaded))
    return ["version": searchFunctionalPredicateVersion, "role": role, "required": required,
            "visible_search_control": visibleControl, "stylesheet_present": styles,
            "image_required": imageRequired, "image_loaded": imageLoaded, "accepted": accepted]
}

func runComparisonControls(_ options: Options) throws -> Bool {
    let nonce = String(repeating: "b", count: 32), manifest = String(repeating: "a", count: 64)
    let common = ["--mode", "browse", "--receipt", options.receipt.path, "--tests", "example"]
    var rows: [[String: Any]] = []
    let direct = try Options(arguments: common + ["--comparison", "direct"])
    rows.append(["label": "direct_without_proxy_anchor_or_health", "passed": direct.directBaseline && !direct.proxyConfigured && direct.ca == nil && direct.manifest == nil && direct.healthPurpose == "none"])
    for extra in [["--ca", "/unused-public-ca.pem"], ["--manifest", manifest], ["--proxy-port", "18720"]] {
        var rejected = false
        do { _ = try Options(arguments: common + ["--comparison", "direct"] + extra) }
        catch { rejected = true }
        rows.append(["label": "direct_rejects_" + String(extra[0].dropFirst(2)), "passed": rejected])
    }
    for comparison in ["wireguard_no_inference", "wireguard_full_cold", "wireguard_full_warm"] {
        let configured = try Options(arguments: common + ["--comparison", comparison, "--ca", "/unused-public-ca.pem", "--manifest", manifest])
        rows.append(["label": comparison + "_scoped_proxy", "passed": configured.proxyConfigured && !configured.directBaseline && configured.healthPurpose == (comparison == "wireguard_no_inference" ? "transport-only-control" : "filter-workers")])
        var rejected = false
        do { _ = try Options(arguments: common + ["--comparison", comparison]) }
        catch { rejected = true }
        rows.append(["label": comparison + "_requires_ca_and_manifest", "passed": rejected])
    }
    for fixture in ["inline_blocked", "misdeclared_blocked"] {
        for comparison in ["direct", "wireguard_no_inference", "wireguard_full_cold", "wireguard_full_warm"] {
            var arguments = ["--mode", "browse", "--receipt", options.receipt.path, "--tests", fixture, "--comparison", comparison]
            if comparison != "direct" { arguments += ["--ca", "/unused-public-ca.pem", "--manifest", manifest] }
            var accepted = false
            do { _ = try Options(arguments: arguments); accepted = true } catch { }
            rows.append(["label": fixture + "_scope_" + comparison, "passed": accepted == comparison.hasPrefix("wireguard_full_")])
        }
    }
    for documentPurpose in ["filter-workers", "transport-only-control", "synthetic"] {
        var value: [String: Any] = ["schema": 1, "ready": true, "nonce": nonce, "runtime_manifest": manifest, "timestamp": 1000]
        value["coverage"] = ["ipv4": documentPurpose == "filter-workers" ? "filtered" : documentPurpose == "synthetic" ? "synthetic" : "unfiltered-control", "ipv6": "unsupported"]
        if documentPurpose == "transport-only-control" { value["purpose"] = documentPurpose }
        let data = try JSONSerialization.data(withJSONObject: value)
        for expectedPurpose in ["filter-workers", "transport-only-control", "synthetic"] {
            let result = validateHealthDocument(data, status: 200, nonce: nonce, manifest: manifest, now: 1001, purpose: expectedPurpose)
            rows.append(["label": documentPurpose + "_as_" + expectedPurpose, "passed": result.accepted == (expectedPurpose == documentPurpose)])
        }
    }
    let navigationCases: [(String, String, String?, String?)] = [
        ("google_content", "google_images_query", "https://www.google.com/search?q=fixture", "google_content"),
        ("google_consent", "google_search", "https://consent.google.com/m", "google_consent"),
        ("google_challenge", "google_images_query", "https://www.google.com/sorry/index", "google_challenge"),
        ("google_landing", "google_images", "https://images.google.com/", "google_content"),
        ("explicit_https_port", "google_search", "https://www.google.com:443/search", "google_content"),
        ("wrong_case", "wikipedia", "https://www.google.com/search", nil),
        ("insecure_scheme", "google_search", "http://www.google.com/search", nil),
        ("wrong_host", "google_search", "https://google.com.attacker.invalid/search", nil),
        ("unknown_google_host", "google_search", "https://accounts.google.com/", nil),
        ("credentials", "google_search", "https://user:secret@www.google.com/search", nil),
        ("wrong_port", "google_search", "https://www.google.com:444/search", nil),
        ("unknown_path", "google_search", "https://www.google.com/settings", nil),
        ("neverssl_owned_hop", "neverssl", "http://uniquepublic.neverssl.com/online", "neverssl_connectivity"),
        ("neverssl_explicit_port", "neverssl", "http://uniquepublic.neverssl.com:80/online", "neverssl_connectivity"),
        ("neverssl_https_unobserved", "neverssl", "https://uniquepublic.neverssl.com/online", nil),
        ("neverssl_nested_host", "neverssl", "http://extra.uniquepublic.neverssl.com/online", nil),
        ("neverssl_wrong_domain", "neverssl", "http://uniquepublic.neverssl.com.attacker.invalid/online", nil),
        ("neverssl_unobserved_path", "neverssl", "http://uniquepublic.neverssl.com/online/", nil),
        ("neverssl_encoded_path", "neverssl", "http://uniquepublic.neverssl.com/%6fnline", nil),
        ("neverssl_fragment", "neverssl", "http://uniquepublic.neverssl.com/online#next", nil),
        ("neverssl_wrong_port", "neverssl", "http://uniquepublic.neverssl.com:81/online", nil),
        ("neverssl_query", "neverssl", "http://uniquepublic.neverssl.com/online?next=elsewhere", nil),
        ("neverssl_userinfo", "neverssl", "http://user@uniquepublic.neverssl.com/online", nil),
        ("neverssl_wrong_case", "wikipedia", "http://uniquepublic.neverssl.com/online", nil),
        ("empty_target", "google_search", nil, nil)
    ]
    for (label, target, raw, expected) in navigationCases {
        rows.append(["label": "navigation_" + label,
                     "passed": permittedServiceNavigation(label: target, url: raw.flatMap(URL.init(string:))) == expected])
    }
    // A loaded error placeholder is not a qualified positive replacement.
    // These controls exercise the bounded pixel oracle without a model/network.
    let pixels = Data(repeating: 37, count: 128 * 128 * 4)
    let pixelHash = SHA256.hash(data: pixels).map { String(format: "%02x", $0) }.joined()
    let validPixels: [String: Any] = ["width": 128, "height": 128, "format": "RGBA8-sRGB", "rgba": pixels.base64EncodedString()]
    var changedPixels = validPixels; changedPixels["rgba"] = Data(repeating: 38, count: pixels.count).base64EncodedString()
    var wrongSize = validPixels; wrongSize["width"] = 129
    var wrongFormat = validPixels; wrongFormat["format"] = "unknown"
    var shortPixels = validPixels; shortPixels["rgba"] = Data(repeating: 37, count: 4).base64EncodedString()
    var invalidPixels = validPixels; invalidPixels["rgba"] = "not base64!"
    var oversizedPixels = validPixels; oversizedPixels["rgba"] = String(repeating: "A", count: 87_388)
    let pixelCases: [(String, Any?, String, Bool)] = [
        ("exact", validPixels, pixelHash, true),
        ("different_expected_hash", validPixels, String(repeating: "0", count: 64), false),
        ("different_pixels", changedPixels, pixelHash, false),
        ("wrong_dimensions", wrongSize, pixelHash, false),
        ("wrong_format", wrongFormat, pixelHash, false),
        ("short", shortPixels, pixelHash, false),
        ("invalid", invalidPixels, pixelHash, false),
        ("oversized", oversizedPixels, pixelHash, false),
        ("unavailable", nil, pixelHash, false)
    ]
    for (label, value, expected, accepted) in pixelCases {
        let result = fixturePixelEvidence(value, expectedSHA: expected)
        rows.append(["label": "fixed_fixture_pixels_" + label,
                     "passed": (result["qualified_replacement_verified"] as? Bool == true) == accepted && result["rgba"] == nil])
    }
    // Retained public8 google_search repeat1 was a raw pass without a control.
    // Exact original browser receipt SHA256:
    // b898f4172327202eee14266ae4294721e586d595b7894f3130c8425e15d080e0
    let retainedNoControl: [String: Any] = [
        "bodyCharacters": 44, "searchControlVisible": false, "stylesheetCount": 1,
        "activeImagesLoaded": 0, "linkCount": 0, "externalScriptElements": 0,
        "inlineScriptCount": 3, "resourceCount": 0, "javascriptEvaluated": true
    ]
    var visibleSearch = retainedNoControl; visibleSearch["searchControlVisible"] = true
    var imageResults = visibleSearch; imageResults["activeImagesLoaded"] = 1
    var noStyles = visibleSearch; noStyles["stylesheetCount"] = 0
    var wrongControlType = visibleSearch; wrongControlType["searchControlVisible"] = "true"
    let searchCases: [(String, String, [String: Any], Bool)] = [
        ("retained_text_search_without_control", "google_search", retainedNoControl, false),
        ("retained_image_landing_without_control", "google_images", retainedNoControl, false),
        ("retained_image_results_without_control", "google_images_query", retainedNoControl, false),
        ("text_search_control_present", "google_search", visibleSearch, true),
        ("image_landing_control_present", "google_images", visibleSearch, true),
        ("image_results_still_require_image", "google_images_query", visibleSearch, false),
        ("image_results_with_control_and_image", "google_images_query", imageResults, true),
        ("search_still_requires_styles", "google_search", noStyles, false),
        ("search_rejects_wrong_control_type", "google_search", wrongControlType, false),
        ("search_rejects_missing_audit", "google_search", [:], false),
        ("nonsearch_keeps_other_predicates", "wikipedia", [:], true)
    ]
    for (label, target, audit, expected) in searchCases {
        let evidence = searchFunctionalEvidence(label: target, audit: audit)
        rows.append(["label": "search_functional_v1_" + label,
                     "passed": (evidence["accepted"] as? Bool == true) == expected,
                     "expected": expected, "evidence": evidence])
    }
    let passed = rows.allSatisfy { $0["passed"] as? Bool == true }
    try writeReceipt(["schema": 1, "mode": "comparison-controls", "passed": passed, "count": rows.count,
        "network_requests": 0, "model_calls": 0, "results": rows], to: options.receipt)
    return passed
}

// Fixed public positive fixture only. This is never run on an arbitrary page.
// Independently decode the previously qualified JPEG with WebKit itself.
// Its encoded SHA256 remains c3780d9a4324d90a15f89d20ac76a75ea16790044e60ece184d585668190f2cd.
// The offline calibration receipt (20261130-webkit-decoder) binds input bytes,
// source, SDK and two fresh renders; candidate output is never an oracle input.
let qualifiedFixturePixelSHA256 = "e634926833bbfe5da641f8db508b39108eb6209d47362f1294122c1b59932675"

func fixturePixelEvidence(_ raw: Any?, expectedSHA: String = qualifiedFixturePixelSHA256) -> [String: Any] {
    guard let value = raw as? [String: Any],
          value["width"] as? Int == 128, value["height"] as? Int == 128,
          value["format"] as? String == "RGBA8-sRGB",
          let encoded = value["rgba"] as? String, encoded.utf8.count == 87_384,
          let pixels = Data(base64Encoded: encoded), pixels.count == 65_536 else {
        return ["qualified_replacement_verified": false, "reason": "fixed_fixture_pixels_unavailable"]
    }
    let hash = SHA256.hash(data: pixels).map { String(format: "%02x", $0) }.joined()
    return ["qualified_replacement_verified": hash == expectedSHA,
            "pixel_sha256": hash, "expected_pixel_sha256": expectedSHA,
            "width": 128, "height": 128, "format": "RGBA8-sRGB",
            "reason": hash == expectedSHA ? "qualified_fixture_pixels" : "fixed_fixture_pixels_mismatch"]
}

// The checked source is bundled with this isolated harness and hashed in build receipts.
func readObservationScript() throws -> String {
    guard let url = Bundle.main.url(forResource: "WebAudit", withExtension: "js") else { throw LabFailure(code: "audit_script_missing") }
    let data = try Data(contentsOf: url)
    guard data.count <= 40_000, let value = String(data: data, encoding: .utf8) else { throw LabFailure(code: "audit_script_invalid") }
    return value
}

let offlineImage = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jB9kAAAAASUVORK5CYII="

// Some public services replace the document through JavaScript. Only the fixed
// Google and the source-verified NeverSSL connectivity hop may adopt a
// separately identified, bounded service hop.
// Unknown origins and health/control navigation retain the strict failure path.
func permittedServiceNavigation(label: String, url: URL?) -> String? {
    guard let url, url.user == nil, url.password == nil else { return nil }
    let host = (url.host ?? "").lowercased()
    if label == "neverssl" {
        guard url.scheme == "http", url.port == nil || url.port == 80,
              url.query == nil, url.fragment == nil,
              URLComponents(url: url, resolvingAgainstBaseURL: false)?.percentEncodedPath == "/online",
              host.range(of: "^[a-z]{1,63}\\.neverssl\\.com$", options: .regularExpression) != nil else { return nil }
        return "neverssl_connectivity"
    }
    guard ["google_search", "google_images", "google_images_query"].contains(label),
          url.scheme == "https", url.port == nil || url.port == 443 else { return nil }
    guard ["google.com", "www.google.com", "images.google.com", "consent.google.com"].contains(host),
          ["/", "/search", "/imghp", "/webhp", "/m", "/ml", "/sorry/index", "/sorry/"].contains(url.path) else { return nil }
    if host == "consent.google.com" { return "google_consent" }
    if url.path.hasPrefix("/sorry/") { return "google_challenge" }
    return "google_content"
}

@MainActor
final class BrowserLab: NSObject, NSApplicationDelegate, WKNavigationDelegate {
    let options: Options
    let anchor: SecCertificate?
    let anchorHash: String?
    var window: NSWindow!
    var webView: WKWebView!
    var timer: Timer?
    var phase = "initial"
    var serial = 0
    var pending: [(String, Int)] = []
    var currentLabel = ""
    var currentRepeat = 0
    var currentStatus: Int?
    var currentNavigation: WKNavigation?
    var currentDocumentCommitted = false
    var currentStarted = Date()
    var collecting = false
    var currentDocumentToken: String?
    var navigationIdentityLost = false
    var collectionGeneration = 0
    var scrollSteps = 0
    var rows: [[String: Any]] = []
    var trustCounts = ["accepted": 0, "rejected": 0, "other_challenge_rejected": 0, "system_default_handled": 0]
    var pageTrustBefore = [String: Int]()
    var trustErrorCodes: [String: Int] = [:]
    var health: [String: Any] = [:]
    var nonce = ""
    var didComplete = false
    var localControlStarted = false
    var permittedReplacementCategory: String?
    var serviceNavigations: [String] = []

    init(options: Options) throws {
        self.options = options
        if let ca = options.ca {
            let (certificate, hash) = try readCertificate(ca)
            anchor = certificate
            anchorHash = hash
        } else { anchor = nil; anchorHash = nil }
        super.init()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let configuration = WKWebViewConfiguration()
        let store = WKWebsiteDataStore.nonPersistent()
        if options.proxyConfigured {
            var proxy = ProxyConfiguration(httpCONNECTProxy: .hostPort(host: "127.0.0.1", port: NWEndpoint.Port(rawValue: options.port)!))
            proxy.allowFailover = false
            proxy.excludedDomains = []
            store.proxyConfigurations = [proxy]
        }
        configuration.websiteDataStore = store
        configuration.defaultWebpagePreferences.allowsContentJavaScript = true
        do {
            let observationScript = try readObservationScript()
            configuration.userContentController.addUserScript(WKUserScript(source: observationScript, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        } catch { finish(passed: false, failure: "audit_script_unavailable"); return }
        webView = WKWebView(frame: NSRect(x: 0, y: 0, width: 1180, height: 820), configuration: configuration)
        webView.navigationDelegate = self
        // An owned off-screen window supports layout/scroll without disturbing the app test UI.
        window = NSWindow(contentRect: NSRect(x: -4000, y: -4000, width: 1180, height: 820), styleMask: [.borderless], backing: .buffered, defer: false)
        window.title = "Pureline isolated WebKit validation"
        window.contentView = webView
        window.orderBack(nil)
        if options.mode == "offline" {
            phase = "page"; currentLabel = "offline"; currentRepeat = 1; currentStarted = Date(); currentStatus = 200
            setDeadline()
            currentNavigation = webView.loadHTMLString("<!doctype html><meta charset=utf-8><title>Pureline offline control</title><style>body{min-height:4000px;background:#fff}</style><h1>Isolated WebKit control</h1><p>Fixed public-free offline fixture.</p><img width=16 height=16 src='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jB9kAAAAASUVORK5CYII='><script>window.purelineOfflineMarker=42;</script>", baseURL: nil)
        } else if ["image-audit-control", "gallery-control", "gallery-limit-control"].contains(options.mode) {
            phase = "page"; currentLabel = options.mode; currentRepeat = 1; currentStarted = Date(); currentStatus = 200
            let count = options.mode == "gallery-limit-control" ? 201 : 180
            let images: String
            if options.mode == "image-audit-control" {
                images = "<img width=32 height=32 src='\(offlineImage)'><img width=32 height=32 src='\(offlineImage)'>" + String(repeating: "<img>", count: 6) + "<img width=32 height=32 src='data:image/png;base64,invalid'>"
            } else {
                images = (0..<count).map { _ in "<div class='gallerybox'><img loading=lazy width=64 height=64 src='\(offlineImage)'></div>" }.joined()
            }
            let html = "<!doctype html><meta charset=utf-8><style>body{background:#fff}.gallerybox{display:inline-block;width:90px;height:140px}</style><h1>Owned offline image control</h1>" + images
            setDeadline(); currentNavigation = webView.loadHTMLString(html, baseURL: nil)
        } else if ["gallery-version-control", "document-token-control", "navigation-replacement-control"].contains(options.mode) {
            phase = "page"; currentLabel = options.mode; currentRepeat = 1; currentStarted = Date(); currentStatus = 200
            let html = "<!doctype html><style>body{background:white}.gallerybox{width:80px;height:80px}</style><h1>Owned native observation control</h1><div class='gallerybox'><img id='version-slot' width=64 height=64></div>"
            setDeadline(); currentNavigation = webView.loadHTMLString(html, baseURL: nil)
        } else if ["health-control", "proxy-health-control"].contains(options.mode) {
            startHealth()
        } else if options.mode == "stale-navigation" {
            phase = "stale-seed"; serial += 1; currentLabel = "stale_seed"; currentStarted = Date()
            setDeadline()
            currentNavigation = webView.loadHTMLString("<!doctype html><h1>Verify you are human</h1><p>Local stale-document negative control.</p><script>window.purelineStaleSeed=true;</script>", baseURL: nil)
        } else if ["proxy-negative", "origin-negative"].contains(options.mode) {
            pending = [(options.mode == "origin-negative" ? "local_closed_fixture" : "local_proxy_fixture", 1)]
            startNextPage()
        } else {
            for label in options.labels { for repetition in 1...options.repeats { pending.append((label, repetition)) } }
            if options.directBaseline {
                health = ["required": false, "verified": false, "purpose": "direct-baseline"]
                startNextPage()
            } else { startHealth() }
        }
    }

    func setDeadline(remaining: Double? = nil) {
        timer?.invalidate()
        let expected = serial
        timer = Timer.scheduledTimer(withTimeInterval: max(0.05, min(options.timeout, remaining ?? options.timeout)), repeats: false) { [weak self] _ in
            Task { @MainActor in
                guard let self, self.serial == expected else { return }
                if self.phase == "health" { self.finish(passed: false, failure: "health_timeout") }
                else { self.collect(timedOut: true, error: nil) }
            }
        }
    }

    func startHealth() {
        phase = "health"; serial += 1
        nonce = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        setDeadline()
        let base = options.mode == "health-control" ? "http://127.0.0.1:18697/health" : options.mode == "proxy-health-control" ? "http://pureline.invalid/health" : "http://192.0.2.2/.well-known/pureline/health"
        let url = URL(string: "\(base)?nonce=\(nonce)")!
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData)
        request.timeoutInterval = options.timeout
        currentDocumentCommitted = false; currentStatus = nil; navigationIdentityLost = false
        currentNavigation = webView.load(request)
    }

    func startNextPage() {
        guard !pending.isEmpty else {
            let passed = rows.allSatisfy { $0["passed"] as? Bool == true }
            finish(passed: passed, failure: nil)
            return
        }
        serial += 1; phase = "page"; collecting = false
        (currentLabel, currentRepeat) = pending.removeFirst()
        currentStarted = Date(); currentStatus = nil; currentDocumentCommitted = false; currentDocumentToken = nil; navigationIdentityLost = false; scrollSteps = 0; pageTrustBefore = trustCounts
        permittedReplacementCategory = nil; serviceNavigations = []
        setDeadline()
        // Repetition 2 intentionally permits the in-memory WebKit cache.
        let policy: URLRequest.CachePolicy = currentRepeat == 1 ? .reloadIgnoringLocalCacheData : .useProtocolCachePolicy
        let target = currentLabel == "local_proxy_fixture" ? "http://pureline.invalid/negative" : currentLabel == "local_closed_fixture" ? "http://127.0.0.1:18699/negative" : currentLabel == "local_fixture" ? "http://127.0.0.1:18697/negative" : testURLs[currentLabel]!
        var request = URLRequest(url: URL(string: target)!, cachePolicy: policy)
        request.timeoutInterval = options.timeout
        currentNavigation = webView.load(request)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let scheme = navigationAction.request.url?.scheme ?? ""
        if options.mode == "browse", phase == "page", navigationAction.targetFrame?.isMainFrame == true {
            permittedReplacementCategory = permittedServiceNavigation(label: currentLabel, url: navigationAction.request.url)
        }
        if options.mode != "browse", ["http", "https"].contains(scheme) {
            let url = navigationAction.request.url
            let loopback = url?.host == "127.0.0.1" && [18697, 18699].contains(url?.port ?? 0)
            let ownedProxy = url?.host == "pureline.invalid" && (url?.port == nil || url?.port == 80)
                && ["proxy-negative", "proxy-health-control"].contains(options.mode)
            decisionHandler(loopback || ownedProxy ? .allow : .cancel)
            return
        }
        decisionHandler(["http", "https", "about", "data"].contains(scheme) ? .allow : .cancel)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationResponse: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        if navigationResponse.isForMainFrame, let response = navigationResponse.response as? HTTPURLResponse { currentStatus = response.statusCode }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, didReceive challenge: URLAuthenticationChallenge, completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        if options.directBaseline && challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust {
            // Delegate to WebKit's normal system verification, never accept a trust object ourselves.
            trustCounts["system_default_handled", default: 0] += 1
            completionHandler(.performDefaultHandling, nil)
            return
        }
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              let trust = challenge.protectionSpace.serverTrust, let anchor else {
            trustCounts["other_challenge_rejected", default: 0] += 1
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        let hostname = challenge.protectionSpace.host
        // Avoid blocking the WebKit/UI run loop during Security.framework evaluation.
        DispatchQueue.global(qos: .userInitiated).async {
            let (accepted, code) = evaluateLabTrust(trust, anchor: anchor, hostname: hostname)
            DispatchQueue.main.async {
                self.trustCounts[accepted ? "accepted" : "rejected", default: 0] += 1
                if !accepted { self.trustErrorCodes[String(code), default: 0] += 1 }
                completionHandler(accepted ? .useCredential : .cancelAuthenticationChallenge, accepted ? URLCredential(trust: trust) : nil)
            }
        }
    }

    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        guard let navigation, !didComplete else { return }
        if navigation === currentNavigation {
            permittedReplacementCategory = nil; currentDocumentCommitted = false; currentDocumentToken = nil; return
        }
        let category = permittedReplacementCategory
        permittedReplacementCategory = nil
        if options.mode == "browse", phase == "page", let category,
           serviceNavigations.count < 4, Date().timeIntervalSince(currentStarted) < options.timeout {
            // A new document has its own identity and measurement state. The
            // original page deadline and total elapsed time are not extended.
            serviceNavigations.append(category)
            currentNavigation = navigation; currentDocumentCommitted = false
            currentDocumentToken = nil; currentStatus = nil; navigationIdentityLost = false
            collecting = false; collectionGeneration += 1; scrollSteps = 0
            setDeadline(remaining: options.timeout - Date().timeIntervalSince(currentStarted))
            return
        }
        // JS-initiated top-level navigation is not silently attributed to the original target.
        // Ordinary HTTP redirects retain the WKNavigation identity. A new identity needs a new case.
        if phase == "health" { finish(passed: false, failure: "health_navigation_identity_changed"); return }
        guard phase == "page" else { return }
        navigationIdentityLost = true; currentDocumentCommitted = false; currentDocumentToken = nil; currentStatus = nil
        webView.stopLoading()
        if collecting { recordPage(before: [:], after: [:], timedOut: false, error: nil, collectionFailure: "navigation_identity_changed") }
        else { collect(timedOut: false, error: nil) }
    }

    func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
        guard let navigation, navigation === currentNavigation, !didComplete else { return }
        currentDocumentCommitted = true
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard let navigation, navigation === currentNavigation, !didComplete else { return }
        if phase == "stale-seed" {
            let expected = serial
            webView.evaluateJavaScript("window.purelineStaleSeed === true && /verify you are human/i.test(document.body.innerText)") { value, error in
                guard self.serial == expected, !self.didComplete else { return }
                guard error == nil, value as? Bool == true, self.currentDocumentCommitted else { self.finish(passed: false, failure: "stale_seed_failed"); return }
                self.timer?.invalidate()
                self.pending = [("local_closed_fixture", 1)]
                self.startNextPage()
            }
        } else if phase == "health" {
            let expected = serial
            webView.evaluateJavaScript("document.body.innerText") { value, error in
                guard self.serial == expected, !self.didComplete, self.currentDocumentCommitted,
                      navigation === self.currentNavigation, !self.navigationIdentityLost else { return }
                let text = value as? String
                let data = text?.data(using: .utf8)
                let validation = validateHealthDocument(data, status: self.currentStatus, nonce: self.nonce,
                    manifest: self.options.manifest, now: Date().timeIntervalSince1970, purpose: self.options.healthPurpose)
                self.health["diagnostics"] = validation.diagnostics
                self.health["javascript_error"] = error != nil
                if ["health-control", "proxy-health-control"].contains(self.options.mode) {
                    let accepted = validation.accepted && error == nil
                    let expectedAcceptance = self.options.healthCase == "valid"
                    self.health["synthetic_owned_fixture"] = true
                    self.health["via_owned_proxy"] = self.options.mode == "proxy-health-control"
                    self.health["case"] = self.options.healthCase
                    self.health["accepted"] = accepted
                    self.nonce = ""
                    self.finish(passed: accepted == expectedAcceptance, failure: accepted == expectedAcceptance ? nil : "health_control_mismatch")
                    return
                }
                guard error == nil, validation.accepted, let result = validation.value,
                      let timestamp = result["timestamp"] as? Double else { self.finish(passed: false, failure: "health_validation_failed"); return }
                self.timer?.invalidate()
                self.health = ["verified": true, "runtime_manifest": self.options.manifest!, "schema": 1,
                               "ready": true, "purpose": self.options.healthPurpose,
                               "filter_workers_verified": self.options.healthPurpose == "filter-workers",
                               "timestamp": timestamp, "coverage": result["coverage"] ?? [:]]
                self.nonce = ""
                self.startNextPage()
            }
        } else if phase == "page" && !collecting {
            if options.mode == "gallery-version-control" { runGalleryVersionControl(); return }
            if options.mode == "document-token-control" { runDocumentTokenControl(); return }
            if options.mode == "navigation-replacement-control" {
                guard !localControlStarted else { return }; localControlStarted = true
                webView.evaluateJavaScript("location.href='http://127.0.0.1:18697/replacement';true") { _, _ in }
                return
            }
            let expected = serial
            DispatchQueue.main.asyncAfter(deadline: .now() + 2) {
                guard self.serial == expected, navigation === self.currentNavigation,
                      self.currentDocumentCommitted, !self.collecting else { return }
                self.collect(timedOut: false, error: nil)
            }
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        guard let navigation, navigation === currentNavigation else { return }
        failed(error)
    }
    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        guard let navigation, navigation === currentNavigation else { return }
        failed(error)
    }
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        if phase == "health" { finish(passed: false, failure: "web_process_terminated") }
        else { collect(timedOut: false, error: NSError(domain: "WKErrorDomain", code: 2)) }
    }

    func failed(_ error: Error) {
        let err = error as NSError
        guard err.code != NSURLErrorCancelled, !didComplete else { return }
        if phase == "health" { finish(passed: false, failure: "health_navigation_failed_\(err.code)") }
        else { collect(timedOut: false, error: err) }
    }

    var galleryMode: Bool { ["commons", "wikipedia"].contains(currentLabel) || ["gallery-control", "gallery-limit-control", "gallery-version-control"].contains(options.mode) }

    func beginLocalControl() -> Bool {
        guard !localControlStarted else { return false }
        localControlStarted = true; collecting = true; timer?.invalidate()
        let expected = serial
        DispatchQueue.main.asyncAfter(deadline: .now() + 18) {
            guard self.serial == expected, !self.didComplete else { return }
            self.finish(passed: false, failure: "local_control_deadline")
        }
        return true
    }

    func runDocumentTokenControl() {
        guard beginLocalControl() else { return }
        evaluateSnapshot { before, failure in
            guard before != nil, failure == nil else { self.finish(passed: false, failure: failure ?? "initial_snapshot_failed"); return }
            self.webView.evaluateJavaScript("window.__purelineLab.documentToken='owned-control-replacement';true") { _, error in
                guard error == nil else { self.finish(passed: false, failure: "control_mutation_failed"); return }
                self.evaluateSnapshot { after, rejected in
                    let passed = after == nil && rejected == "document_token_changed"
                    self.rows.append(["label": "document-token-control", "passed": passed,
                        "first_snapshot_valid": true, "replacement_snapshot_rejected": after == nil,
                        "rejection": rejected.map { $0 as Any } ?? NSNull()])
                    self.finish(passed: passed, failure: passed ? nil : "document_token_control_mismatch")
                }
            }
        }
    }

    func runGalleryVersionControl() {
        guard beginLocalControl() else { return }
        evaluateSnapshot { before, failure in
            guard before != nil, failure == nil else { self.finish(passed: false, failure: failure ?? "initial_snapshot_failed"); return }
            guard let url = Bundle.main.url(forResource: "OfflineControls", withExtension: "js"),
                  let data = try? Data(contentsOf: url), data.count < 20_000,
                  let script = String(data: data, encoding: .utf8) else { self.finish(passed: false, failure: "offline_control_script_missing"); return }
            self.webView.evaluateJavaScript(script) { _, error in
                guard error == nil else { self.finish(passed: false, failure: "offline_control_script_start_failed"); return }
                self.pollGalleryVersionControl(expected: self.serial, deadline: Date().addingTimeInterval(15))
            }
        }
    }

    func pollGalleryVersionControl(expected: Int, deadline: Date) {
        guard serial == expected, !didComplete else { return }
        guard Date() < deadline else { finish(passed: false, failure: "offline_version_control_timeout"); return }
        webView.evaluateJavaScript("window.__purelineOfflineControl") { value, error in
            guard self.serial == expected, !self.didComplete else { return }
            guard error == nil, let result = value as? [String: Any] else { self.finish(passed: false, failure: "offline_version_control_read_failed"); return }
            if result["finished"] as? Bool != true {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) { self.pollGalleryVersionControl(expected: expected, deadline: deadline) }
                return
            }
            self.evaluateSnapshot { after, failure in
                let gallery = after?["gallery"] as? [String: Any] ?? [:]
                let checks = result["checks"] as? [[String: Any]] ?? []
                let passed = failure == nil && checks.count == 4 && checks.allSatisfy { $0["passed"] as? Bool == true }
                    && result["passed"] as? Bool == true && gallery["discovered"] as? Int == 200
                    && gallery["exceededLimit"] as? Bool == true && gallery["complete"] as? Bool == false
                self.rows.append(["label": "gallery-version-control", "passed": passed, "control": result,
                    "final_gallery": gallery, "same_document_verified": failure == nil])
                self.finish(passed: passed, failure: passed ? nil : "gallery_version_control_mismatch")
            }
        }
    }

    func evaluateSnapshot(_ completion: @escaping ([String: Any]?, String?) -> Void) {
        let expected = serial
        let expectedNavigation = currentNavigation
        guard currentDocumentCommitted, !navigationIdentityLost else { completion(nil, "navigation_not_committed"); return }
        let script: String
        if options.mode == "gallery-control" {
            script = "(() => { const s=window.__purelineLab; const old=s.galleryLastSignature ? JSON.parse(s.galleryLastSignature) : null; const r=s.snapshot(true); const now=JSON.parse(s.galleryLastSignature); r.localStabilityDiagnostic={now:performance.now(),since:s.galleryStableSince,changed:old===null || JSON.stringify(old)!==JSON.stringify(now),heightChanged:old!==null && old[0]!==now[0],resourcesChanged:old!==null && old[2]!==now[2],imageRowsChanged:old===null ? -1 : now[1].filter((x,i)=>JSON.stringify(x)!==JSON.stringify(old[1][i])).length};return r;})()"
        } else if ["inline_blocked", "misdeclared_blocked"].contains(currentLabel) {
            script = """
            (() => {
                const state = window.__purelineLab;
                if (!state) return null;
                const result = state.snapshot(false, 'gallery');
                try {
                    const images = Array.from(document.images);
                    if (images.length !== 1 || !images[0].complete || images[0].naturalWidth !== 128 || images[0].naturalHeight !== 128) {
                        result.fixedFixturePixels = {failure: 'image_unavailable'};
                        return result;
                    }
                    const canvas = document.createElement('canvas');
                    canvas.width = 128; canvas.height = 128;
                    const context = canvas.getContext('2d', {colorSpace: 'srgb', willReadFrequently: true});
                    context.drawImage(images[0], 0, 0);
                    const pixels = context.getImageData(0, 0, 128, 128).data;
                    let encoded = '';
                    for (let i = 0; i < pixels.length; i += 8192) encoded += String.fromCharCode(...pixels.subarray(i, i + 8192));
                    result.fixedFixturePixels = {width: 128, height: 128, format: 'RGBA8-sRGB', rgba: btoa(encoded)};
                } catch (_) { result.fixedFixturePixels = {failure: 'canvas_unavailable'}; }
                return result;
            })()
            """
        } else {
            let imageScope = currentLabel == "wikipedia" ? "article" : "gallery"
            script = "window.__purelineLab && window.__purelineLab.snapshot(\(galleryMode ? "true" : "false"), '\(imageScope)')"
        }
        webView.evaluateJavaScript(script) { value, error in
            guard self.serial == expected, self.currentNavigation === expectedNavigation,
                  !self.didComplete, self.currentDocumentCommitted, !self.navigationIdentityLost else { completion(nil, "navigation_identity_changed"); return }
            guard error == nil, var result = value as? [String: Any], let token = result.removeValue(forKey: "documentToken") as? String else { completion(nil, "metrics_evaluation_failed"); return }
            if let previous = self.currentDocumentToken, previous != token { completion(nil, "document_token_changed"); return }
            self.currentDocumentToken = token
            if ["inline_blocked", "misdeclared_blocked"].contains(self.currentLabel) {
                // Discard the bounded public pixel buffer before receipts. Only
                // its digest and comparison result may leave this callback.
                result["fixedFixtureEvidence"] = fixturePixelEvidence(result.removeValue(forKey: "fixedFixturePixels"))
            }
            completion(result, nil)
        }
    }

    func collect(timedOut: Bool, error: NSError?) {
        guard !collecting, !didComplete else { return }
        collecting = true; timer?.invalidate(); collectionGeneration += 1
        let expected = serial, generation = collectionGeneration
        guard currentDocumentCommitted, !navigationIdentityLost else {
            recordPage(before: [:], after: [:], timedOut: timedOut, error: error,
                       collectionFailure: navigationIdentityLost ? "navigation_identity_changed" : "navigation_not_committed")
            return
        }
        evaluateSnapshot { before, failure in
            guard self.serial == expected, self.collectionGeneration == generation, self.collecting, !self.didComplete else { return }
            guard let before, failure == nil else { self.recordPage(before: [:], after: [:], timedOut: timedOut, error: error, collectionFailure: failure); return }
            if timedOut || error != nil || before["captchaDetected"] as? Bool == true || before["consentDetected"] as? Bool == true {
                self.recordPage(before: before, after: before, timedOut: timedOut, error: error, collectionFailure: nil); return
            }
            let budget = self.galleryMode ? self.options.galleryTimeout : 10.0
            let deadline = Date().addingTimeInterval(budget)
            DispatchQueue.main.asyncAfter(deadline: .now() + budget + 2) {
                guard self.serial == expected, self.collectionGeneration == generation, self.collecting, !self.didComplete else { return }
                self.recordPage(before: before, after: [:], timedOut: false, error: nil, collectionFailure: "metrics_collection_timeout")
            }
            self.auditStep(before: before, last: before, deadline: deadline, expected: expected, generation: generation)
        }
    }

    func auditStep(before: [String: Any], last: [String: Any], deadline: Date, expected: Int, generation: Int) {
        guard serial == expected, collectionGeneration == generation, collecting, !didComplete else { return }
        let gallery = last["gallery"] as? [String: Any] ?? [:]
        if galleryMode {
            let progress: [String: Any] = ["label": currentLabel, "gallery": gallery,
                "scrollY": last["scrollY"] ?? NSNull(), "scrollHeight": last["scrollHeight"] ?? NSNull(),
                "viewportHeight": last["viewportHeight"] ?? NSNull(), "scrollSteps": scrollSteps,
                "activeImagesLoaded": last["activeImagesLoaded"] ?? NSNull(),
                "activeImagesPending": last["activeImagesPending"] ?? NSNull(),
                "localStabilityDiagnostic": last["localStabilityDiagnostic"] ?? NSNull()]
            do { try writeReceipt(["schema": 2, "complete": false, "passed": false,
                "mode": options.mode, "health": health, "results": rows, "active_page": progress], to: options.receipt) }
            catch { finish(passed: false, failure: "progress_receipt_write_failed"); return }
        }
        if galleryMode && (gallery["complete"] as? Bool == true || gallery["exceededLimit"] as? Bool == true) {
            recordPage(before: before, after: last, timedOut: false, error: nil, collectionFailure: nil); return
        }
        if Date() >= deadline {
            recordPage(before: before, after: last, timedOut: false, error: nil, collectionFailure: galleryMode ? "gallery_time_budget" : "active_image_time_budget"); return
        }
        let shouldScroll = galleryMode ? last["atDocumentBottom"] as? Bool != true : scrollSteps == 0
        if shouldScroll {
            // Overlapping viewports visit all lazy-load regions; never jump straight to the bottom.
            let script = "(() => { const maxY=Math.max(0,Math.max(document.documentElement.scrollHeight,document.body ? document.body.scrollHeight:0)-innerHeight); const y=Math.min(maxY,scrollY+Math.max(200,innerHeight*0.8)); scrollTo(0,y); return true; })()"
            webView.evaluateJavaScript(script) { _, _ in }
            scrollSteps += 1
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + (self.galleryMode ? 0.75 : 1.0)) {
            guard self.serial == expected, self.collectionGeneration == generation, self.collecting, !self.didComplete else { return }
            self.evaluateSnapshot { after, failure in
                guard self.serial == expected, self.collectionGeneration == generation, self.collecting, !self.didComplete else { return }
                guard let after, failure == nil else { self.recordPage(before: before, after: [:], timedOut: false, error: nil, collectionFailure: failure); return }
                if after["captchaDetected"] as? Bool == true || after["consentDetected"] as? Bool == true {
                    self.recordPage(before: before, after: after, timedOut: false, error: nil, collectionFailure: nil); return
                }
                if !self.galleryMode && (after["displayedActiveImagesPending"] as? Int ?? 0) == 0 {
                    self.recordPage(before: before, after: after, timedOut: false, error: nil, collectionFailure: nil); return
                }
                self.auditStep(before: before, last: after, deadline: deadline, expected: expected, generation: generation)
            }
        }
    }

    func recordPage(before: [String: Any], after: [String: Any], timedOut: Bool, error: NSError?, collectionFailure: String?) {
        guard collecting, !didComplete else { return }
        collecting = false; collectionGeneration += 1
        let committed = currentDocumentCommitted && !navigationIdentityLost
        let captcha = after["captchaDetected"] as? Bool == true, consent = after["consentDetected"] as? Bool == true
        let successfulStatus = (200..<400).contains(currentStatus ?? 0)
        let trustRejected = trustCounts["rejected", default: 0] - pageTrustBefore["rejected", default: 0]
        let otherRejected = trustCounts["other_challenge_rejected", default: 0] - pageTrustBefore["other_challenge_rejected", default: 0]
        let styles = (after["stylesheetCount"] as? Int ?? 0) > 0
        let imagePage = ["wikipedia", "google_images_query", "commons", "nature"].contains(currentLabel)
        let someImage = (after["activeImagesLoaded"] as? Int ?? 0) > 0
        let search = after["searchControlVisible"] as? Bool == true
        let imageFailures = (after["displayedActiveImagesFailed"] as? Int ?? 0) > 0
        let pendingImages = (after["displayedActiveImagesPending"] as? Int ?? 0) > 0
        let resourceErrors = after["resourceErrorEvents"] as? [String: Int] ?? [:]
        let criticalErrors = resourceErrors["script", default: 0] + resourceErrors["stylesheet", default: 0]
        let scrollNeeded = (before["scrollHeight"] as? Double ?? 0) > (before["viewportHeight"] as? Double ?? 0)
        let scrolled = abs((after["scrollY"] as? Double ?? 0) - (before["scrollY"] as? Double ?? 0)) > 0.5
        let gallery = after["gallery"] as? [String: Any] ?? [:]
        let galleryComplete = gallery["complete"] as? Bool == true
        let searchEvidence = searchFunctionalEvidence(label: currentLabel, audit: after)
        let criticalContent = (!imagePage || (someImage && styles)) && (searchEvidence["accepted"] as? Bool == true)
        let transportPassed = committed && successfulStatus && trustRejected == 0 && otherRejected == 0 && error == nil && !timedOut
        var passed = transportPassed && collectionFailure == nil && after["javascriptEvaluated"] as? Bool == true
            && (after["bodyCharacters"] as? Int ?? 0) > 20 && !captcha && !consent && criticalContent
            && !imageFailures && !pendingImages && criticalErrors == 0 && (!scrollNeeded || scrolled) && (!galleryMode || galleryComplete)
        if ["inline_blocked", "misdeclared_blocked"].contains(currentLabel) {
            let images = after["imageAudit"] as? [[String: Any]] ?? []
            let evidence = after["fixedFixtureEvidence"] as? [String: Any] ?? [:]
            // Verify the pixels actually displayed. A timeout placeholder or
            // unchecked original must fail even if the image loaded normally.
            passed = passed && images.count == 1 && images[0]["sourceKind"] as? String == "http"
                && images[0]["loaded"] as? Bool == true && images[0]["requestObserved"] as? Bool == true
                && evidence["qualified_replacement_verified"] as? Bool == true
        }
        if options.mode == "offline" { passed = passed && after["offlineMarker"] as? Bool == true && after["activeImagesLoaded"] as? Int == 1 }
        if options.mode == "image-audit-control" {
            passed = transportPassed && collectionFailure == nil && after["imageCount"] as? Int == 9
                && after["emptySourceImages"] as? Int == 6 && after["activeImages"] as? Int == 3
                && after["activeImagesLoaded"] as? Int == 2 && after["activeImagesFailed"] as? Int == 1
        }
        if options.mode == "gallery-control" { passed = passed && gallery["discovered"] as? Int == 180 }
        if options.mode == "gallery-limit-control" {
            passed = transportPassed && collectionFailure == nil && gallery["exceededLimit"] as? Bool == true && !galleryComplete
                && gallery["stopReason"] as? String == "image_limit" && gallery["discovered"] as? Int == 200
        }
        if ["proxy-negative", "origin-negative", "stale-navigation"].contains(options.mode) {
            passed = !committed && !timedOut && error != nil && currentStatus == nil && trustCounts["accepted", default: 0] == 0 && before.isEmpty && after.isEmpty
        }
        if options.mode == "navigation-replacement-control" {
            passed = navigationIdentityLost && !committed && !timedOut && currentStatus == nil
                && before.isEmpty && after.isEmpty && collectionFailure == "navigation_identity_changed"
        }
        let classification = captcha ? "captcha" : consent ? "consent_interstitial" : collectionFailure ?? (gallery["exceededLimit"] as? Bool == true ? "image_limit" : passed ? "content_checks_passed" : "content_checks_failed")
        let rowComparison = options.comparison == "wireguard_full_cold" && currentRepeat == 2 ? "wireguard_full_warm" : options.comparison
        var row: [String: Any] = ["label": currentLabel, "repeat": currentRepeat, "comparison": rowComparison,
            "browser_cache_scope": currentRepeat == 2 ? "same-store repeat; browser and server cache effects may both contribute" : "fresh nonpersistent store at process start",
            "passed": passed, "search_functional_evidence": searchEvidence,
            "transport_passed": transportPassed, "navigation_status": currentStatus.map { $0 as Any } ?? NSNull(), "timed_out": timedOut,
            "navigation_committed": committed, "stale_document_not_inspected": !committed,
            "permitted_service_navigations": serviceNavigations, "final_document_metrics_only": true,
            "started_utc": ISO8601DateFormatter().string(from: currentStarted), "finished_utc": ISO8601DateFormatter().string(from: Date()),
            "elapsed_ms": Date().timeIntervalSince(currentStarted) * 1000, "before_scroll": committed ? before : [:], "after_scroll": committed ? after : [:],
            "captcha": committed && captcha, "consent_interstitial": committed && consent, "trust_rejections": trustRejected,
            "content_checks": ["image_page": imagePage, "some_active_image_loaded": someImage, "stylesheet_present": styles,
                "search_control_visible": search, "displayed_image_failure": imageFailures, "displayed_image_pending": pendingImages,
                "critical_resource_errors": criticalErrors, "scroll_needed": scrollNeeded, "scroll_moved": scrolled,
                "gallery_required": galleryMode, "gallery_complete": galleryComplete, "scroll_steps": scrollSteps], "classification": classification]
        if let error { row["navigation_error"] = ["domain": safeDomain(error), "code": error.code] }
        if let collectionFailure { row["collection_failure"] = collectionFailure }
        rows.append(row)
        // Preserve every completed row even if the process/host is interrupted later.
        do { try writeReceipt(["schema": 2, "complete": false, "passed": false, "mode": options.mode, "health": health, "results": rows], to: options.receipt) }
        catch { finish(passed: false, failure: "partial_receipt_write_failed"); return }
        webView.stopLoading(); startNextPage()
    }

    func finish(passed: Bool, failure: String?) {
        guard !didComplete else { return }
        didComplete = true; phase = "finished"; timer?.invalidate(); webView?.stopLoading()
        var receipt: [String: Any] = [
            "schema": 2, "complete": true, "mode": options.mode, "passed": passed, "timestamp": ISO8601DateFormatter().string(from: Date()),
            "engine": "Native macOS WKWebView", "os": ProcessInfo.processInfo.operatingSystemVersionString,
            "comparison": options.comparison,
            "transport_scope": options.directBaseline ? "Mac normal direct route; WebKit system certificate validation" : options.mode == "browse" ? "Per-data-store HTTP CONNECT proxy into isolated real WireGuard; TCP compatibility only" : "Local harness control",
            "not_physical_ipad_or_safari": true, "http3_browser_coverage": false,
            "persistent_store": false, "proxy_failover": false, "global_trust_modified": false,
            "proxy_configured": options.proxyConfigured,
            "trust_policy": options.directBaseline ? "WebKit system default" : "scoped lab CA with SecTrust hostname/time/chain validation",
            "lab_ca_sha256": anchorHash.map { $0 as Any } ?? NSNull(), "health": health,
            "trust_challenges": trustCounts, "trust_error_codes": trustErrorCodes, "results": rows,
            "gallery_limit": 200, "gallery_budget_seconds": options.galleryTimeout,
            "functional_predicate_versions": ["search": searchFunctionalPredicateVersion],
            "timing_scope": "Observed timings and native FCP only when WebKit exposes Paint Timing; no FCP substitution",
            "privacy": "Fixed public labels, counts, timings and bounded per-image booleans/statuses; no URLs, DOM text, document tokens, cookies or raw errors"
        ]
        if let failure { receipt["failure"] = failure }
        do { try writeReceipt(receipt, to: options.receipt) }
        catch { fputs("receipt_write_failed\n", stderr); exit(3) }
        print("webkit_lab_complete passed=\(passed) cases=\(rows.count)")
        window?.close()
        exit(passed ? 0 : 1)
    }
}

MainActor.assumeIsolated {
do {
    let options = try Options()
    if options.mode == "trust" { exit(try runTrustControls(options) ? 0 : 1) }
    if options.mode == "comparison-controls" { exit(try runComparisonControls(options) ? 0 : 1) }
    let app = NSApplication.shared
    app.setActivationPolicy(.accessory)
    let delegate = try BrowserLab(options: options)
    app.delegate = delegate
    withExtendedLifetime(delegate) { app.run() }
} catch {
    let code = (error as? LabFailure)?.code ?? "setup_failed"
    fputs("webkit_lab_error=\(code)\n", stderr)
    exit(2)
}
}
