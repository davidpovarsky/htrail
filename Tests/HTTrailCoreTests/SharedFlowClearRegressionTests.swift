import Foundation
import XCTest
@testable import HTTrailCore

final class SharedFlowClearRegressionTests: XCTestCase {
    private func flow(_ name: String) -> Flow {
        let now = Date()
        let request = CapturedRequest(method: "GET", url: "https://\(name).invalid/", scheme: "https",
                                      host: "\(name).invalid", port: 443, path: "/", httpVersion: "HTTP/1.1",
                                      headers: [], body: Data(), timestamp: now)
        return Flow(request: request, state: .completed, startedAt: now, secure: true)
    }

    private func withStore(_ test: (URL, URL) throws -> Void) throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent("flow-clear-\(UUID())")
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
        defer {
            try? FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: directory.path)
            try? FileManager.default.removeItem(at: directory)
        }
        try test(directory.appendingPathComponent("flows.ndjson"), directory)
    }

    func testIndependentClearDoesNotReplayCachedFlows() throws {
        try withStore { url, _ in
            let writer = SharedFlowStore(url: url)
            let reader = SharedFlowStore(url: url)
            let old = flow("old"), new = flow("new")
            writer.record(old)
            reader.clear()
            XCTAssertTrue(reader.readAll().isEmpty)
            writer.record(new)
            XCTAssertEqual(reader.readAll().map(\.id), [new.id])
        }
    }

    func testIndependentWritersRetainExistingRows() throws {
        try withStore { url, _ in
            let first = SharedFlowStore(url: url), second = SharedFlowStore(url: url)
            let a = flow("a"), b = flow("b"), c = flow("c")
            first.record(a); second.record(b); first.record(c)
            XCTAssertEqual(first.readAll().map(\.id), [c.id, b.id, a.id])
        }
    }

    func testPostClearUpdateForInFlightFlowIsANewEvent() throws {
        try withStore { url, _ in
            let writer = SharedFlowStore(url: url), reader = SharedFlowStore(url: url)
            var inFlight = flow("in-flight")
            inFlight.state = .pending
            writer.record(inFlight)
            writer.record(flow("unrelated-old"))
            reader.clear()
            inFlight.state = .completed
            writer.record(inFlight)
            XCTAssertEqual(reader.readAll().map(\.id), [inFlight.id])
            XCTAssertEqual(reader.readAll().first?.state, .completed)
        }
    }

    func testReopenedWriterUpsertsAndPreservesPriorHistory() throws {
        try withStore { url, _ in
            let a = flow("a")
            var b = flow("b")
            let first = SharedFlowStore(url: url)
            first.record(a); first.record(b)
            b.state = .failed
            b.error = "synthetic terminal update"
            SharedFlowStore(url: url).record(b)
            XCTAssertEqual(first.readAll().map(\.id), [b.id, a.id])
            XCTAssertEqual(first.readAll().first?.state, .failed)
        }
    }

    func testCorruptSourceIsNotOverwritten() throws {
        try withStore { url, _ in
            let store = SharedFlowStore(url: url)
            let a = flow("a")
            store.record(a)
            var damaged = try Data(contentsOf: url)
            damaged.append(Data("not valid JSON\n".utf8))
            try damaged.write(to: url, options: .atomic)
            store.record(flow("b"))
            XCTAssertEqual(try Data(contentsOf: url), damaged)
            XCTAssertEqual(store.readAll().map(\.id), [a.id], "read compatibility may recover valid lines")
            store.clear()
            XCTAssertEqual(try Data(contentsOf: url), Data(), "an explicit clear can recover a malformed file")
        }
    }

    func testFailedWriteDoesNotReappearAfterRecovery() throws {
        try withStore { url, directory in
            let store = SharedFlowStore(url: url)
            let a = flow("a"), b = flow("failed"), c = flow("c")
            store.record(a)
            let original = try Data(contentsOf: url)
            try FileManager.default.setAttributes([.posixPermissions: 0o500], ofItemAtPath: directory.path)
            store.record(b)
            XCTAssertEqual(try Data(contentsOf: url), original)
            try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: directory.path)
            store.record(c)
            XCTAssertEqual(store.readAll().map(\.id), [c.id, a.id])
        }
    }

    func testZeroCapacityStaysEmpty() throws {
        try withStore { url, _ in
            let store = SharedFlowStore(url: url, capacity: 0)
            store.record(flow("a"))
            XCTAssertTrue(store.readAll().isEmpty)
        }
    }

    func testLockFailureDoesNotMutateFileOrPublishFailedFlow() throws {
        try withStore { url, _ in
            let store = SharedFlowStore(url: url)
            let a = flow("a"), c = flow("c")
            store.record(a)
            let original = try Data(contentsOf: url), lock = url.appendingPathExtension("lock")
            defer { try? FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: lock.path) }
            try FileManager.default.setAttributes([.posixPermissions: 0], ofItemAtPath: lock.path)
            store.record(flow("failed"))
            store.clear()
            XCTAssertEqual(try Data(contentsOf: url), original)
            try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: lock.path)
            store.record(c)
            XCTAssertEqual(store.readAll().map(\.id), [c.id, a.id])
        }
    }

    func testLockIdentitySurvivesAtomicWriteAndClear() throws {
        try withStore { url, _ in
            let writer = SharedFlowStore(url: url), reader = SharedFlowStore(url: url)
            writer.record(flow("a"))
            let lock = url.appendingPathExtension("lock")
            let first = try FileManager.default.attributesOfItem(atPath: lock.path)[.systemFileNumber] as? NSNumber
            XCTAssertNotNil(first)
            reader.clear()
            writer.record(flow("b"))
            let last = try FileManager.default.attributesOfItem(atPath: lock.path)[.systemFileNumber] as? NSNumber
            XCTAssertEqual(first, last)
        }
    }
}
