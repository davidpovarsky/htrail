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

    init() throws {
        var values: [String: String] = [:]
        var args = Array(CommandLine.arguments.dropFirst())
        while !args.isEmpty {
            let key = args.removeFirst()
            guard key.hasPrefix("--"), !args.isEmpty, values[key] == nil else { throw LabFailure(code: "invalid_arguments") }
            values[key] = args.removeFirst()
        }
        let allowed: Set<String> = ["--mode", "--receipt", "--ca", "--manifest", "--trust-plan", "--proxy-port", "--timeout", "--tests", "--repeats"]
        guard Set(values.keys).isSubset(of: allowed), let output = values["--receipt"], output.hasPrefix("/") else { throw LabFailure(code: "receipt_required") }
        receipt = URL(fileURLWithPath: output)
        mode = values["--mode"] ?? "browse"
        guard ["browse", "offline", "proxy-negative", "stale-navigation", "trust"].contains(mode) else { throw LabFailure(code: "invalid_mode") }
        ca = values["--ca"].map { URL(fileURLWithPath: $0) }
        manifest = values["--manifest"]
        trustPlan = values["--trust-plan"].map { URL(fileURLWithPath: $0) }
        guard let proxyPort = UInt16(values["--proxy-port"] ?? "18720"), proxyPort > 1024 else { throw LabFailure(code: "invalid_proxy_port") }
        port = proxyPort
        timeout = Double(values["--timeout"] ?? "50") ?? 50
        guard (5...120).contains(timeout) else { throw LabFailure(code: "invalid_timeout") }
        labels = (values["--tests"] ?? "example,neverssl,wikipedia,google_images,google_images_query,commons").split(separator: ",").map(String.init)
        guard !labels.isEmpty, labels.count <= 10, labels.allSatisfy({ testURLs[$0] != nil }) else { throw LabFailure(code: "invalid_test_labels") }
        repeats = Int(values["--repeats"] ?? "1") ?? 0
        guard (1...2).contains(repeats) else { throw LabFailure(code: "invalid_repeat_count") }
        if mode == "browse" {
            guard ca != nil, let manifest, manifest.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil else { throw LabFailure(code: "browse_requires_lab_ca_and_manifest") }
        }
    }
}

// Only fixed public pages; no supplied browsing history, accounts, or queries.
let testURLs: [String: String] = [
    "example": "https://example.com/",
    "neverssl": "http://neverssl.com/",
    "wikipedia": "https://en.wikipedia.org/wiki/Nature",
    "google_images": "https://www.google.com/imghp?hl=en",
    "google_images_query": "https://www.google.com/search?tbm=isch&q=nature&hl=en",
    "commons": "https://commons.wikimedia.org/wiki/Category:Landscapes"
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

// Aggregate numbers only; this code never exports DOM text, URLs, or cookies.
let observationScript = #"""
(() => {
  const s = {started: performance.now(), errors: 0, rejectedPromises: 0,
    firstDOMContentMs: null, firstVisibleImageMs: null, firstImageMs: null,
    observedImages: new WeakSet(), paintSupported: false};
  window.__purelineLab = s;
  addEventListener('error', () => s.errors++, true);
  addEventListener('unhandledrejection', () => s.rejectedPromises++);
  const check = () => {
    if (s.firstDOMContentMs === null && document.body && document.body.innerText.trim().length > 20)
      s.firstDOMContentMs = performance.now();
    for (const img of document.images) {
      const loaded = () => {
        if (!img.naturalWidth) return;
        const now = performance.now(), r = img.getBoundingClientRect();
        if (s.firstImageMs === null) s.firstImageMs = now;
        if (s.firstVisibleImageMs === null && r.width > 0 && r.height > 0 && r.top < innerHeight && r.bottom > 0)
          s.firstVisibleImageMs = now;
      };
      if (img.complete) loaded();
      if (!s.observedImages.has(img)) { s.observedImages.add(img); img.addEventListener('load', loaded, {once: true}); }
    }
  };
  let scheduled = false;
  const schedule = () => { if (!scheduled) { scheduled = true; setTimeout(() => { scheduled = false; check(); }, 50); } };
  new MutationObserver(schedule).observe(document, {childList: true, subtree: true});
  addEventListener('DOMContentLoaded', schedule); addEventListener('load', schedule); addEventListener('scroll', schedule);
  try { s.paintSupported = PerformanceObserver.supportedEntryTypes.includes('paint'); } catch (_) {}
  performance.setResourceTimingBufferSize(3000);
})();
"""#

let collectScript = #"""
(() => {
  const s = window.__purelineLab || {}, n = performance.getEntriesByType('navigation')[0];
  const resources = performance.getEntriesByType('resource'), types = {}, protocols = {}, status = {};
  const allowedTypes = new Set(['script','css','img','fetch','xmlhttprequest','link','iframe','other']);
  for (const r of resources) {
    const type = allowedTypes.has(r.initiatorType) ? r.initiatorType : 'other';
    if (!types[type]) types[type] = {count: 0, durationSumMs: 0, maxDurationMs: 0, transferBytes: 0};
    types[type].count++; types[type].durationSumMs += r.duration;
    types[type].maxDurationMs = Math.max(types[type].maxDurationMs, r.duration);
    types[type].transferBytes += r.transferSize || 0;
    const p = ['h2','http/1.1','h3'].includes(r.nextHopProtocol) ? r.nextHopProtocol : 'unknown';
    protocols[p] = (protocols[p] || 0) + 1;
    if (typeof r.responseStatus === 'number') {
      const bucket = r.responseStatus === 0 ? 'unknown' : String(Math.floor(r.responseStatus / 100)) + 'xx';
      status[bucket] = (status[bucket] || 0) + 1;
    }
  }
  const images = [...document.images], complete = images.filter(i => i.complete && i.naturalWidth > 0);
  const visible = images.filter(i => { const r=i.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.top < innerHeight && r.bottom > 0; });
  const body = document.body ? document.body.innerText : '';
  const captcha = /our systems have detected unusual traffic|not a robot|verify you are human|unusual traffic from your computer/i.test(body)
    || !!document.querySelector('iframe[src*="recaptcha"],#captcha-form,form[action*="sorry"]');
  const consent = /before you continue to google/i.test(body);
  const fcp = performance.getEntriesByName('first-contentful-paint')[0];
  const finite = x => typeof x === 'number' && Number.isFinite(x) ? x : null;
  return {
    javascriptEvaluated: true, readyState: document.readyState,
    bodyCharacters: body.length, linkCount: document.links.length,
    inlineScriptCount: [...document.scripts].filter(x => !x.src).length,
    externalScriptElements: [...document.scripts].filter(x => !!x.src).length,
    stylesheetCount: document.styleSheets.length, captchaDetected: captcha, consentDetected: consent,
    imageCount: images.length, imagesComplete: complete.length,
    imagesFailed: images.filter(i => i.complete && !i.naturalWidth).length,
    imagesPending: images.filter(i => !i.complete).length,
    visibleImages: visible.length, visibleImagesComplete: visible.filter(i => i.complete && i.naturalWidth > 0).length,
    firstDOMContentObservedMs: finite(s.firstDOMContentMs), firstImageObservedMs: finite(s.firstImageMs),
    firstVisibleImageObservedMs: finite(s.firstVisibleImageMs), firstContentfulPaintMs: fcp ? finite(fcp.startTime) : null,
    paintTimingSupported: s.paintSupported === true,
    errorEvents: s.errors || 0, unhandledRejections: s.rejectedPromises || 0,
    scrollY, scrollHeight: document.documentElement.scrollHeight, viewportHeight: innerHeight,
    resourceCount: resources.length, resourceTypes: types, resourceProtocols: protocols, resourceStatusClasses: status,
    navigation: n ? {responseStartMs: finite(n.responseStart), domInteractiveMs: finite(n.domInteractive),
      domContentLoadedMs: finite(n.domContentLoadedEventEnd), loadEventMs: finite(n.loadEventEnd),
      responseEndMs: finite(n.responseEnd), nextHopProtocol: ['h2','http/1.1','h3'].includes(n.nextHopProtocol) ? n.nextHopProtocol : 'unknown',
      transferBytes: n.transferSize || 0} : null,
    offlineMarker: window.purelineOfflineMarker === 42
  };
})();
"""#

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
    var rows: [[String: Any]] = []
    var trustCounts = ["accepted": 0, "rejected": 0, "other_challenge_rejected": 0]
    var pageTrustBefore = [String: Int]()
    var trustErrorCodes: [String: Int] = [:]
    var health: [String: Any] = [:]
    var nonce = ""
    var didComplete = false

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
        if options.mode != "offline" {
            var proxy = ProxyConfiguration(httpCONNECTProxy: .hostPort(host: "127.0.0.1", port: NWEndpoint.Port(rawValue: options.port)!))
            proxy.allowFailover = false
            proxy.excludedDomains = []
            store.proxyConfigurations = [proxy]
        }
        configuration.websiteDataStore = store
        configuration.defaultWebpagePreferences.allowsContentJavaScript = true
        configuration.userContentController.addUserScript(WKUserScript(source: observationScript, injectionTime: .atDocumentStart, forMainFrameOnly: true))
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
        } else if options.mode == "stale-navigation" {
            phase = "stale-seed"; serial += 1; currentLabel = "stale_seed"; currentStarted = Date()
            setDeadline()
            currentNavigation = webView.loadHTMLString("<!doctype html><h1>Verify you are human</h1><p>Local stale-document negative control.</p><script>window.purelineStaleSeed=true;</script>", baseURL: nil)
        } else if options.mode == "proxy-negative" {
            pending = [("example", 1)]
            startNextPage()
        } else {
            for label in options.labels { for repetition in 1...options.repeats { pending.append((label, repetition)) } }
            startHealth()
        }
    }

    func setDeadline() {
        timer?.invalidate()
        let expected = serial
        timer = Timer.scheduledTimer(withTimeInterval: options.timeout, repeats: false) { [weak self] _ in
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
        let url = URL(string: "http://192.0.2.2/.well-known/pureline/health?nonce=\(nonce)")!
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData)
        request.timeoutInterval = options.timeout
        currentDocumentCommitted = false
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
        currentStarted = Date(); currentStatus = nil; currentDocumentCommitted = false; pageTrustBefore = trustCounts
        setDeadline()
        // Repetition 2 intentionally permits the in-memory WebKit cache.
        let policy: URLRequest.CachePolicy = currentRepeat == 1 ? .reloadIgnoringLocalCacheData : .useProtocolCachePolicy
        var request = URLRequest(url: URL(string: testURLs[currentLabel]!)!, cachePolicy: policy)
        request.timeoutInterval = options.timeout
        currentNavigation = webView.load(request)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let scheme = navigationAction.request.url?.scheme ?? ""
        decisionHandler(["http", "https", "about", "data"].contains(scheme) ? .allow : .cancel)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationResponse: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        if navigationResponse.isForMainFrame, let response = navigationResponse.response as? HTTPURLResponse { currentStatus = response.statusCode }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, didReceive challenge: URLAuthenticationChallenge, completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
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
                self.pending = [("example", 1)]
                self.startNextPage()
            }
        } else if phase == "health" {
            webView.evaluateJavaScript("document.body.innerText") { value, error in
                let text = value as? String
                let data = text?.data(using: .utf8)
                let result = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
                let timestamp = result?["timestamp"] as? Double
                let age = timestamp.map { Date().timeIntervalSince1970 - $0 }
                self.health["diagnostics"] = ["http_status": self.currentStatus.map { $0 as Any } ?? NSNull(),
                    "javascript_error": error != nil, "body_bytes": data?.count ?? 0, "json_object": result != nil,
                    "schema_matches": result?["schema"] as? Int == 1, "nonce_matches": result?["nonce"] as? String == self.nonce,
                    "ready": result?["ready"] as? Bool == true, "manifest_matches": result?["runtime_manifest"] as? String == self.options.manifest,
                    "timestamp_age_seconds": age.map { $0 as Any } ?? NSNull()]
                guard error == nil, let data, data.count <= 512, let result,
                      result["schema"] as? Int == 1, result["nonce"] as? String == self.nonce,
                      result["ready"] as? Bool == true, result["runtime_manifest"] as? String == self.options.manifest,
                      let timestamp, let age, abs(age) < 120,
                      self.currentStatus == 200 else { self.finish(passed: false, failure: "health_validation_failed"); return }
                self.timer?.invalidate()
                self.health = ["verified": true, "runtime_manifest": self.options.manifest!, "schema": 1,
                               "ready": true, "timestamp": timestamp, "coverage": result["coverage"] ?? [:]]
                self.nonce = ""
                self.startNextPage()
            }
        } else if phase == "page" && !collecting {
            let expected = serial
            DispatchQueue.main.asyncAfter(deadline: .now() + 2) {
                guard self.serial == expected, !self.collecting else { return }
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

    func collect(timedOut: Bool, error: NSError?) {
        guard !collecting, !didComplete else { return }
        collecting = true; timer?.invalidate()
        // Failed provisional navigation leaves the previous document in WKWebView.
        // Never evaluate, scroll, or classify that document as the new target.
        guard currentDocumentCommitted else {
            let negativeControl = ["proxy-negative", "stale-navigation"].contains(options.mode)
            let passed = negativeControl && !timedOut && error != nil && currentStatus == nil && trustCounts["accepted", default: 0] == 0
            var row: [String: Any] = ["label": currentLabel, "repeat": currentRepeat, "passed": passed,
                "navigation_status": currentStatus.map { $0 as Any } ?? NSNull(), "timed_out": timedOut,
                "navigation_committed": false, "stale_document_not_inspected": true,
                "elapsed_ms": Date().timeIntervalSince(currentStarted) * 1000,
                "before_scroll": [:] as [String: Any], "after_scroll": [:] as [String: Any],
                "captcha": false, "consent_interstitial": false,
                "classification": passed ? "negative_control_passed" : "navigation_not_committed"]
            if let error { row["navigation_error"] = ["domain": safeDomain(error), "code": error.code] }
            rows.append(row)
            webView.stopLoading()
            startNextPage()
            return
        }
        let expected = serial
        DispatchQueue.main.asyncAfter(deadline: .now() + 15) {
            guard self.serial == expected, self.collecting, !self.didComplete else { return }
            self.finish(passed: false, failure: "metrics_collection_timeout")
        }
        webView.evaluateJavaScript(collectScript) { beforeValue, beforeError in
            guard self.serial == expected, !self.didComplete else { return }
            let before = beforeValue as? [String: Any] ?? [:]
            let scrollScript = "(() => { const maximum = Math.max(0, document.documentElement.scrollHeight - innerHeight); const next = scrollY >= maximum - 1 ? 0 : Math.min(maximum, scrollY + Math.max(600, innerHeight * 2)); window.scrollTo(0, next); return true; })();"
            self.webView.evaluateJavaScript(scrollScript) { _, _ in
                DispatchQueue.main.asyncAfter(deadline: .now() + (error == nil ? 3 : 0.1)) {
                    guard self.serial == expected, !self.didComplete else { return }
                    self.webView.evaluateJavaScript(collectScript) { afterValue, afterError in
                        guard self.serial == expected, !self.didComplete else { return }
                        let after = afterValue as? [String: Any] ?? [:]
                        let captcha = after["captchaDetected"] as? Bool == true
                        let consent = after["consentDetected"] as? Bool == true
                        let js = after["javascriptEvaluated"] as? Bool == true
                        let body = after["bodyCharacters"] as? Int ?? 0
                        let successfulStatus = (200..<400).contains(self.currentStatus ?? 0)
                        let trustRejected = self.trustCounts["rejected", default: 0] - self.pageTrustBefore["rejected", default: 0]
                        let imagePage = ["wikipedia", "google_images", "google_images_query", "commons"].contains(self.currentLabel)
                        let someImageLoaded = (after["imagesComplete"] as? Int ?? 0) > 0
                        let stylesPresent = (after["stylesheetCount"] as? Int ?? 0) > 0
                        let scrollNeeded = (before["scrollHeight"] as? Double ?? 0) > (before["viewportHeight"] as? Double ?? 0)
                        let scrolled = abs((after["scrollY"] as? Double ?? 0) - (before["scrollY"] as? Double ?? 0)) > 0.5
                        let criticalContent = !imagePage || (someImageLoaded && stylesPresent)
                        var passed = !timedOut && error == nil && beforeError == nil && afterError == nil && successfulStatus && js && body > 20 && !captcha && !consent && trustRejected == 0 && criticalContent && (!scrollNeeded || scrolled)
                        if self.options.mode == "offline" {
                            passed = passed && after["offlineMarker"] as? Bool == true && (after["imagesComplete"] as? Int ?? 0) == 1 && (after["scrollY"] as? Double ?? 0) > 0
                        }
                        if self.options.mode == "proxy-negative" {
                            // A closed scoped proxy must fail rather than silently fetch the reachable public page directly.
                            passed = error != nil && !successfulStatus && body == 0 && self.trustCounts["accepted", default: 0] == 0
                        }
                        var row: [String: Any] = ["label": self.currentLabel, "repeat": self.currentRepeat, "passed": passed,
                            "navigation_status": self.currentStatus.map { $0 as Any } ?? NSNull(), "timed_out": timedOut,
                            "navigation_committed": true, "stale_document_not_inspected": false,
                            "elapsed_ms": Date().timeIntervalSince(self.currentStarted) * 1000,
                            "before_scroll": before, "after_scroll": after,
                            "captcha": captcha, "consent_interstitial": consent, "trust_rejections": trustRejected,
                            "content_checks": ["image_page": imagePage, "some_image_loaded": someImageLoaded,
                                "stylesheet_present": stylesPresent, "scroll_needed": scrollNeeded, "scroll_moved": scrolled],
                            "classification": captcha ? "captcha" : consent ? "consent_interstitial" : passed ? "content_checks_passed" : "content_checks_failed"]
                        if let error { row["navigation_error"] = ["domain": safeDomain(error), "code": error.code] }
                        if beforeError != nil || afterError != nil { row["metrics_evaluation_failed"] = true }
                        self.rows.append(row)
                        self.webView.stopLoading()
                        self.startNextPage()
                    }
                }
            }
        }
    }

    func finish(passed: Bool, failure: String?) {
        guard !didComplete else { return }
        didComplete = true; phase = "finished"; timer?.invalidate(); webView?.stopLoading()
        var receipt: [String: Any] = [
            "schema": 1, "mode": options.mode, "passed": passed, "timestamp": ISO8601DateFormatter().string(from: Date()),
            "engine": "Native macOS WKWebView", "os": ProcessInfo.processInfo.operatingSystemVersionString,
            "transport_scope": options.mode == "browse" ? "Per-data-store HTTP CONNECT proxy into isolated real WireGuard; TCP compatibility only" : "Local harness control",
            "not_physical_ipad_or_safari": true, "http3_browser_coverage": false,
            "persistent_store": false, "proxy_failover": false, "global_trust_modified": false,
            "lab_ca_sha256": anchorHash.map { $0 as Any } ?? NSNull(), "health": health,
            "trust_challenges": trustCounts, "trust_error_codes": trustErrorCodes, "results": rows,
            "privacy": "Only fixed public test labels and aggregate timings/counts; no URLs, DOM text, cookies, or raw errors recorded"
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
