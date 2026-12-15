import Foundation
import XCTest
import HTTrailCore

final class FlowClearProcessTests: XCTestCase {
    private func start(_ arguments: [String]) throws -> Process {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: try XCTUnwrap(ProcessInfo.processInfo.environment["FLOW_CLEAR_PROBE"]))
        process.arguments = arguments
        try process.run()
        return process
    }

    private func waitFor(_ condition: () -> Bool) throws {
        let deadline = Date().addingTimeInterval(12)
        while !condition() {
            guard Date() < deadline else { throw NSError(domain: "FlowClearProcessTests.timeout", code: 1) }
            Thread.sleep(forTimeInterval: 0.005)
        }
    }

    private func withDirectory(_ test: (URL) throws -> Void) throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent("flow-process-\(UUID())")
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: directory) }
        try test(directory)
    }

    private func checkClear(_ kind: String) throws {
        try withDirectory { directory in
            let url = directory.appendingPathComponent("flows.ndjson")
            let ready = directory.appendingPathComponent("ready"), resume = directory.appendingPathComponent("resume")
            let writer = try start(["writer", url.path, kind, ready.path, resume.path])
            defer { if writer.isRunning { writer.terminate() } }
            try waitFor { FileManager.default.fileExists(atPath: ready.path) || !writer.isRunning }
            XCTAssertTrue(writer.isRunning)
            XCTAssertEqual(SharedFlowStore(url: url).readAll().map { $0.request.host }, ["before-clear.invalid"])
            let clearer = try start(["clear", url.path])
            defer { if clearer.isRunning { clearer.terminate() } }
            try waitFor { !clearer.isRunning }
            XCTAssertEqual(clearer.terminationStatus, 0)
            XCTAssertTrue(SharedFlowStore(url: url).readAll().isEmpty)
            try Data("resume".utf8).write(to: resume, options: .atomic)
            try waitFor { !writer.isRunning }
            XCTAssertEqual(writer.terminationStatus, 0)
            let rows = SharedFlowStore(url: url).readAll()
            print("PROCESS_CLEAR_PROOF kind=\(kind) writer=\(writer.processIdentifier) clearer=\(clearer.processIdentifier) hosts=\(rows.map { $0.request.host })")
            XCTAssertEqual(rows.map { $0.request.host }, ["after-clear.invalid"])
            XCTAssertEqual(rows.first?.request.body.count, 6)
        }
    }

    func testSeparateProcessesClearSharedCache() throws { try checkClear("shared") }
    func testSeparateProcessesClearBoundedCache() throws { try checkClear("bounded") }

    func testConcurrentProcessesPreserveBothWriters() throws {
        try withDirectory { directory in
            let url = directory.appendingPathComponent("flows.ndjson"), gate = directory.appendingPathComponent("start")
            let readyA = directory.appendingPathComponent("ready-a"), readyB = directory.appendingPathComponent("ready-b")
            let a = try start(["batch", url.path, "a", "40", readyA.path, gate.path])
            let b = try start(["batch", url.path, "b", "40", readyB.path, gate.path])
            defer { if a.isRunning { a.terminate() }; if b.isRunning { b.terminate() } }
            try waitFor { FileManager.default.fileExists(atPath: readyA.path) && FileManager.default.fileExists(atPath: readyB.path) }
            try Data("start".utf8).write(to: gate, options: .atomic)
            try waitFor { !a.isRunning && !b.isRunning }
            XCTAssertEqual(a.terminationStatus, 0); XCTAssertEqual(b.terminationStatus, 0)
            let hosts = SharedFlowStore(url: url).readAll().map { $0.request.host }
            let expected = Set(["a", "b"].flatMap { prefix in (0..<40).map { "\(prefix)-\($0).invalid" } })
            print("PROCESS_CONCURRENT_PROOF first=\(a.processIdentifier) second=\(b.processIdentifier) count=\(hosts.count)")
            XCTAssertEqual(hosts.count, 80)
            XCTAssertEqual(Set(hosts), expected)
        }
    }
}
