import Foundation
import XCTest
import HTTrailCore
import PurelineCapture

final class BoundedFlowClearRegressionTests: XCTestCase {
    private func flow(_ name: String, bytes: Int = 6) -> Flow {
        let now = Date()
        let request = CapturedRequest(method: "POST", url: "https://\(name).invalid/", scheme: "https",
                                      host: "\(name).invalid", port: 443, path: "/", httpVersion: "HTTP/1.1",
                                      headers: [], body: Data(repeating: 7, count: bytes), timestamp: now)
        return Flow(request: request, state: .completed, startedAt: now, secure: true)
    }

    private func withSink(_ test: (PurelineBoundedFlowSink, SharedFlowStore, URL, URL) throws -> Void) throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent("bounded-clear-\(UUID())")
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
        defer {
            try? FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: directory.path)
            try? FileManager.default.removeItem(at: directory)
        }
        let url = directory.appendingPathComponent("flows.ndjson")
        let store = SharedFlowStore(url: url, capacity: 4)
        let limits = PurelineCaptureLimits(requestPreviewBytes: 8, responsePreviewBytes: 8,
                                          totalBodyBytes: 10, flowCount: 4)
        let sink = PurelineBoundedFlowSink(limits: limits, store: store)
        try test(sink, store, url, directory)
    }

    func testClearResetsBudgetAndRows() throws {
        try withSink { sink, store, url, _ in
            let a = flow("old"), b = flow("new")
            sink.record(a)
            SharedFlowStore(url: url).clear()
            sink.record(b)
            XCTAssertEqual(store.readAll().map(\.id), [b.id])
            XCTAssertEqual(sink.retainedFlowsNewestFirst().map(\.id), [b.id])
            XCTAssertEqual(sink.snapshot().flowCount, 1)
            XCTAssertEqual(sink.snapshot().retainedBodyBytes, 6)
            XCTAssertEqual(store.readAll().first?.request.body, b.request.body)
        }
    }

    func testFailedWriteKeepsSnapshotAndPreventsGhostRecord() throws {
        try withSink { sink, store, url, directory in
            let a = flow("a"), b = flow("failed", bytes: 20), c = flow("c")
            sink.record(a)
            let before = sink.snapshot()
            let original = try Data(contentsOf: url)
            try FileManager.default.setAttributes([.posixPermissions: 0o500], ofItemAtPath: directory.path)
            sink.record(b)
            XCTAssertEqual(try Data(contentsOf: url), original)
            XCTAssertEqual(sink.snapshot(), before)
            try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: directory.path)
            sink.record(c)
            XCTAssertEqual(store.readAll().map(\.id), [c.id, a.id])
            XCTAssertEqual(sink.retainedFlowsNewestFirst().map(\.id), [c.id, a.id])
        }
    }

    func testUpdatingSameFlowRetainsBudgetAndOrder() throws {
        try withSink { sink, store, _, _ in
            let a = flow("a")
            var b = flow("b")
            sink.record(a); sink.record(b)
            b.request.body = Data(repeating: 1, count: 4)
            sink.record(b)
            XCTAssertEqual(store.readAll().map(\.id), [b.id, a.id])
            XCTAssertEqual(store.readAll().last?.request.body.count, 0)
            XCTAssertEqual(sink.snapshot().retainedBodyBytes, 4)
            XCTAssertEqual(sink.snapshot().flowCount, 2)
        }
    }

    func testReadFailureDoesNotReplaceRetainedState() throws {
        try withSink { sink, store, url, _ in
            let a = flow("a"), c = flow("c")
            sink.record(a)
            let before = sink.snapshot(), original = try Data(contentsOf: url)
            let damaged = Data("malformed\n".utf8)
            try damaged.write(to: url, options: .atomic)
            sink.record(flow("failed"))
            XCTAssertEqual(try Data(contentsOf: url), damaged)
            XCTAssertEqual(sink.snapshot(), before)
            try original.write(to: url, options: .atomic)
            sink.record(c)
            XCTAssertEqual(store.readAll().map(\.id), [c.id, a.id])
        }
    }
}
