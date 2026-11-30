// Offline decoder calibration for bounded, independently hash-qualified fixtures.
// No candidate response may become a reference through this program.
import AppKit
import WebKit
import CryptoKit

struct CalibrationFailure: Error { let code: String }
struct Fixture: Decodable {
    let label: String
    let path: String
    let sha256: String
    let mime: String
    let width: Int
    let height: Int
    let background: String
    let repeats: Int
    let retainPixels: Bool
    let sizing: String?  // Default natural; explicit svg-viewport preserves source bytes.
}
struct Plan: Decodable { let fixtures: [Fixture] }
func digest(_ data: Data) -> String { SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined() }

@MainActor final class Calibrator: NSObject, NSApplicationDelegate, WKNavigationDelegate {
    let plan: Plan
    let planSHA: String
    let output: URL
    let encoded: [Data]
    var queue: [(Int, Int)] = []
    var rows: [[String: Any]] = []
    var webView: WKWebView!
    var window: NSWindow!
    var navigation: WKNavigation?
    var current: (Int, Int) = (0, 0)
    var generation = 0
    var completed = false
    var passed = false
    var blockedNavigations = 0
    init(planURL: URL, output: URL) throws {
        let raw = try Data(contentsOf: planURL)
        guard raw.count <= 32_768, !FileManager.default.fileExists(atPath: output.path) else { throw CalibrationFailure(code: "fresh_bounded_plan_required") }
        plan = try JSONDecoder().decode(Plan.self, from: raw)
        planSHA = digest(raw)
        self.output = output
        guard (1...8).contains(plan.fixtures.count), Set(plan.fixtures.map(\.label)).count == plan.fixtures.count else { throw CalibrationFailure(code: "invalid_fixture_count") }
        var data: [Data] = []
        for fixture in plan.fixtures {
            guard fixture.label.range(of: "^[a-z0-9-]{1,48}$", options: .regularExpression) != nil,
                  fixture.path.hasPrefix("/Users/m1/builds/"),
                  fixture.sha256.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil,
                  ["image/jpeg", "image/png", "image/svg+xml"].contains(fixture.mime),
                  ["natural", "svg-viewport"].contains(fixture.sizing ?? "natural"),
                  (fixture.sizing != "svg-viewport" || fixture.mime == "image/svg+xml"),
                  (1...1024).contains(fixture.width), (1...1024).contains(fixture.height),
                  ["transparent", "white"].contains(fixture.background),
                  (1...2).contains(fixture.repeats) else { throw CalibrationFailure(code: "invalid_fixture") }
            let bytes = try Data(contentsOf: URL(fileURLWithPath: fixture.path))
            guard (1...262_144).contains(bytes.count), digest(bytes) == fixture.sha256 else { throw CalibrationFailure(code: "encoded_fixture_hash_mismatch") }
            data.append(bytes)
        }
        encoded = data
        super.init()
        for index in plan.fixtures.indices {
            for repetition in 1...plan.fixtures[index].repeats { queue.append((index, repetition)) }
        }
        try FileManager.default.createDirectory(at: output, withIntermediateDirectories: false)
    }
    func write(_ failure: String? = nil) throws {
        var report: [String: Any] = [
            "schema": 1, "kind": "offline-decoder-calibration", "complete": completed, "passed": passed,
            "model_calls": 0, "remote_requests_permitted": false,
            "network_policy": "CSP default-src none; img-src data; all non-about navigations rejected",
            "blocked_navigations": blockedNavigations, "plan_sha256": planSHA,
            "os": ProcessInfo.processInfo.operatingSystemVersionString,
            "pixel_format": "RGBA8-sRGB", "rows": rows
        ]
        if let failure { report["failure"] = failure }
        try JSONSerialization.data(withJSONObject: report, options: [.sortedKeys, .prettyPrinted])
            .write(to: output.appendingPathComponent("receipt.json"), options: .atomic)
    }
    func finish(_ success: Bool, _ failure: String? = nil) {
        guard !completed else { return }
        completed = true; passed = success && blockedNavigations == 0
        do { try write(failure) } catch { passed = false }
        webView?.stopLoading()
        NSApplication.shared.stop(nil)
        let event = NSEvent.otherEvent(with: .applicationDefined, location: .zero, modifierFlags: [], timestamp: 0, windowNumber: 0, context: nil, subtype: 0, data1: 0, data2: 0)
        if let event { NSApplication.shared.postEvent(event, atStart: false) }
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        window = NSWindow(contentRect: NSRect(x: -4000, y: -4000, width: 640, height: 640),
                          styleMask: [.borderless], backing: .buffered, defer: false)
        window.title = "Pureline offline decoder calibration"; window.orderBack(nil)
        next()
    }
    func next() {
        guard !completed else { return }
        guard !queue.isEmpty else {
            let stable = plan.fixtures.allSatisfy { fixture in
                let selected = rows.filter { $0["label"] as? String == fixture.label }
                return selected.count == fixture.repeats
                    && Set(selected.compactMap { $0["pixel_sha256"] as? String }).count == 1
            }
            finish(stable, stable ? nil : "repeat_pixels_changed"); return
        }
        current = queue.removeFirst(); generation += 1
        let fixture = plan.fixtures[current.0]
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = WKWebsiteDataStore.nonPersistent()
        webView = WKWebView(frame: NSRect(x: 0, y: 0, width: 640, height: 640), configuration: configuration)
        webView.navigationDelegate = self; window.contentView = webView
        let sizeAttributes = fixture.sizing == "svg-viewport" ? " width=\(fixture.width) height=\(fixture.height)" : ""
        let html = "<!doctype html><meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; img-src data:\"><title>Offline fixed fixture</title><img id=reference\(sizeAttributes) src=\"data:\(fixture.mime);base64,\(encoded[current.0].base64EncodedString())\">"
        navigation = webView.loadHTMLString(html, baseURL: nil)
        let token = generation
        DispatchQueue.main.asyncAfter(deadline: .now() + 10) {
            guard !self.completed, self.generation == token else { return }
            self.finish(false, "offline_render_timeout")
        }
    }
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if action.request.url?.scheme == "about" { decisionHandler(.allow) }
        else { blockedNavigations += 1; decisionHandler(.cancel) }
    }
    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { finish(false, "offline_navigation_failed") }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { finish(false, "offline_navigation_failed") }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard !completed, self.navigation === navigation else { return }
        let fixture = plan.fixtures[current.0], repetition = current.1, token = generation
        let script = """
        (() => {
            const image = document.getElementById('reference');
            const viewport = \(fixture.sizing == "svg-viewport" ? "true" : "false");
            if (!image.complete || image.naturalWidth <= 0 || image.naturalHeight <= 0) return null;
            if (!viewport && (image.naturalWidth !== \(fixture.width) || image.naturalHeight !== \(fixture.height))) return null;
            if (viewport && (image.width !== \(fixture.width) || image.height !== \(fixture.height))) return null;
            const canvas = document.createElement('canvas');
            canvas.width = \(fixture.width); canvas.height = \(fixture.height);
            const context = canvas.getContext('2d', {colorSpace: 'srgb', willReadFrequently: true});
            if ('\(fixture.background)' === 'white') { context.fillStyle = '#ffffff'; context.fillRect(0, 0, canvas.width, canvas.height); }
            if (viewport) context.drawImage(image, 0, 0, canvas.width, canvas.height);
            else context.drawImage(image, 0, 0);
            const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
            let encoded = '';
            for (let i = 0; i < pixels.length; i += 8192) encoded += String.fromCharCode(...pixels.subarray(i, i + 8192));
            return {rgba: btoa(encoded), png: canvas.toDataURL('image/png').split(',')[1],
                    width: canvas.width, height: canvas.height,
                    intrinsicWidth: image.naturalWidth, intrinsicHeight: image.naturalHeight,
                    displayWidth: image.width, displayHeight: image.height,
                    resources: performance.getEntriesByType('resource').length};
        })()
        """
        webView.evaluateJavaScript(script) { value, error in
            guard !self.completed, self.generation == token else { return }
            guard error == nil, let result = value as? [String: Any],
                  let rgba = result["rgba"] as? String, let pixels = Data(base64Encoded: rgba),
                  pixels.count == fixture.width * fixture.height * 4,
                  result["width"] as? Int == fixture.width, result["height"] as? Int == fixture.height,
                  let pngString = result["png"] as? String, let png = Data(base64Encoded: pngString),
                  png.starts(with: [137, 80, 78, 71, 13, 10, 26, 10]) else { self.finish(false, "offline_pixels_unavailable"); return }
            var row: [String: Any] = ["label": fixture.label, "repeat": repetition, "encoded_sha256": fixture.sha256,
                                      "encoded_bytes": self.encoded[self.current.0].count, "mime": fixture.mime,
                                      "width": fixture.width, "height": fixture.height, "background": fixture.background,
                                      "pixel_sha256": digest(pixels), "png_sha256": digest(png),
                                      "resource_entries": result["resources"] ?? NSNull(), "passed": true,
                                      "sizing": fixture.sizing ?? "natural",
                                      "intrinsic_width": result["intrinsicWidth"] ?? NSNull(),
                                      "intrinsic_height": result["intrinsicHeight"] ?? NSNull(),
                                      "display_width": result["displayWidth"] ?? NSNull(),
                                      "display_height": result["displayHeight"] ?? NSNull()]
            do {
                if fixture.retainPixels {
                    let stem = fixture.label + "-" + String(repetition)
                    try pixels.write(to: self.output.appendingPathComponent(stem + ".rgba"), options: .withoutOverwriting)
                    try png.write(to: self.output.appendingPathComponent(stem + ".png"), options: .withoutOverwriting)
                    row["rgba_file"] = stem + ".rgba"; row["png_file"] = stem + ".png"
                }
                self.rows.append(row); try self.write(); self.next()
            } catch { self.finish(false, "offline_receipt_write_failed") }
        }
    }
}

@main struct Main {
    @MainActor static func main() {
        do {
            let args = Array(CommandLine.arguments.dropFirst())
            guard args.count == 4, args[0] == "--plan", args[2] == "--output",
                  args[1].hasPrefix("/"), args[3].hasPrefix("/") else { throw CalibrationFailure(code: "arguments_required") }
            let calibrator = try Calibrator(planURL: URL(fileURLWithPath: args[1]), output: URL(fileURLWithPath: args[3]))
            let app = NSApplication.shared
            app.setActivationPolicy(.prohibited); app.delegate = calibrator; app.run()
            exit(calibrator.passed ? 0 : 1)
        } catch {
            fputs("offline_calibration_error=\((error as? CalibrationFailure)?.code ?? "setup_failed")\n", stderr)
            exit(2)
        }
    }
}
