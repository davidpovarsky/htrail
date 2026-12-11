import Foundation
import HTTrailCore
import PurelineCapture

private func flow(_ name: String) -> Flow {
    let now = Date()
    let request = CapturedRequest(method: "POST", url: "https://\(name).invalid/", scheme: "https",
                                  host: "\(name).invalid", port: 443, path: "/", httpVersion: "HTTP/1.1",
                                  headers: [], body: Data(repeating: 7, count: 6), timestamp: now)
    return Flow(request: request, state: .completed, startedAt: now, secure: true)
}

private func waitFor(_ url: URL) throws {
    let deadline = Date().addingTimeInterval(10)
    while !FileManager.default.fileExists(atPath: url.path) {
        guard Date() < deadline else { throw NSError(domain: "FlowClearProbe.timeout", code: 1) }
        Thread.sleep(forTimeInterval: 0.005)
    }
}

@main
struct FlowClearProbe {
    static func main() throws {
        let args = CommandLine.arguments
        let command = args[1], url = URL(fileURLWithPath: args[2])
        let store = SharedFlowStore(url: url, capacity: 500)
        if command == "clear" {
            store.clear()
            guard store.readAll().isEmpty else { throw NSError(domain: "FlowClearProbe.clear", code: 2) }
        } else if command == "writer" {
            let kind = args[3]
            let ready = URL(fileURLWithPath: args[4]), resume = URL(fileURLWithPath: args[5])
            let sink: FlowSink
            if kind == "bounded" {
                sink = PurelineBoundedFlowSink(
                    limits: PurelineCaptureLimits(requestPreviewBytes: 8, responsePreviewBytes: 8,
                                                 totalBodyBytes: 10, flowCount: 4), store: store)
            } else { sink = SharedFlowSink(store: store) }
            sink.record(flow("before-clear"))
            try Data("ready".utf8).write(to: ready, options: .atomic)
            try waitFor(resume)
            sink.record(flow("after-clear"))
        } else if command == "batch" {
            let prefix = args[3], count = Int(args[4])!
            let ready = URL(fileURLWithPath: args[5]), start = URL(fileURLWithPath: args[6])
            try Data("ready".utf8).write(to: ready, options: .atomic)
            try waitFor(start)
            for index in 0..<count { store.record(flow("\(prefix)-\(index)")) }
        } else { throw NSError(domain: "FlowClearProbe.arguments", code: 3) }
        let proof: [String: Any] = ["pid": ProcessInfo.processInfo.processIdentifier, "command": command,
                                   "hosts": store.readAll().map { $0.request.host }]
        print(String(decoding: try JSONSerialization.data(withJSONObject: proof, options: [.sortedKeys]), as: UTF8.self))
    }
}
