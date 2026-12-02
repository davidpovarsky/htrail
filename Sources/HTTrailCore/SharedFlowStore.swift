import Foundation
import Darwin

/// Bridges captured flows across the process boundary between the iOS Packet
/// Tunnel extension (which runs the proxy in the background) and the app (which
/// renders them). The extension writes; the app reads. Backed by a single
/// newline-delimited-JSON file in the shared App Group container.
///
/// Flows are keyed by `id`: a flow appears first as `.pending`, then again as
/// `.completed`, so writes replace the prior entry for that id. The store is
/// bounded to `capacity` most-recent flows so the file can't grow without limit.
public final class SharedFlowStore: @unchecked Sendable {
    private let url: URL
    private let capacity: Int
    private let queue = DispatchQueue(label: "com.httrail.sharedflowstore")

    public init?(capacity: Int = 500) {
        guard let url = AppGroup.capturedFlowsURL() else { return nil }
        self.url = url
        self.capacity = max(0, capacity)
    }

    /// Test/explicit-path initialiser (also used when no App Group is present).
    public init(url: URL, capacity: Int = 500) {
        self.url = url
        self.capacity = max(0, capacity)
    }

    // MARK: - Writer (extension side)

    /// Upserts a flow and rewrites the shared file atomically.
    public func record(_ flow: Flow) {
        update { flows in
            if let index = flows.firstIndex(where: { $0.id == flow.id }) { flows[index] = flow }
            else { flows.append(flow) }
        }
    }

    /// Performs one read/modify/write transaction against the current shared
    /// file, oldest first. Returns the committed rows, or nil on lock, load,
    /// encoding or write failure. No cached rows are used to recover a failure.
    /// The transform runs under the store lock and must not reenter this store.
    /// Capture adapters can apply their bounds in this same transaction, so a
    /// clear in the app cannot race with their own previously retained rows.
    @discardableResult
    public func update(_ transform: (inout [Flow]) -> Void) -> [Flow]? {
        queue.sync {
            try? withExclusiveLock {
                var flows = normalized(try loadForMutation())
                transform(&flows)
                let retained = normalized(flows)
                try persistLocked(retained)
                return retained
            }
        }
    }

    private func normalized(_ flows: [Flow]) -> [Flow] {
        var order: [UUID] = []
        var byID: [UUID: Flow] = [:]
        for flow in flows {
            if byID[flow.id] == nil { order.append(flow.id) }
            byID[flow.id] = flow
        }
        return order.suffix(capacity).compactMap { byID[$0] }
    }

    private func loadForMutation() throws -> [Flow] {
        let data: Data
        do { data = try Data(contentsOf: url) }
        catch let error as CocoaError where error.code == .fileReadNoSuchFile { return [] }
        let decoder = JSONDecoder()
        // An unreadable/malformed existing file is not an empty store. Preserve
        // it on mutation failure; explicit clear can still discard it.
        return try data.split(separator: 0x0A).map { try decoder.decode(Flow.self, from: Data($0)) }
    }

    private func persistLocked(_ flows: [Flow]) throws {
        let encoder = JSONEncoder()
        var data = Data()
        for flow in flows {
            data.append(try encoder.encode(flow))
            data.append(0x0A) // \n
        }
        try data.write(to: url, options: .atomic)
    }

    private func withExclusiveLock<T>(_ operation: () throws -> T) throws -> T {
        // Lock a stable sibling, never the data file: atomic replacement changes
        // the data inode. Neither writes nor clear may replace/remove this lock.
        let descriptor = url.appendingPathExtension("lock").withUnsafeFileSystemRepresentation { path -> Int32 in
            guard let path else { errno = EINVAL; return -1 }
            return open(path, O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW, mode_t(0o600))
        }
        guard descriptor >= 0 else { throw NSError(domain: NSPOSIXErrorDomain, code: Int(errno)) }
        defer { close(descriptor) }
        while flock(descriptor, LOCK_EX) != 0 {
            if errno == EINTR { continue }
            throw NSError(domain: NSPOSIXErrorDomain, code: Int(errno))
        }
        defer { flock(descriptor, LOCK_UN) }
        return try operation()
    }

    // MARK: - Reader (app side)

    /// Reads all currently-shared flows, newest first (matching the in-app list).
    public func readAll() -> [Flow] {
        guard let data = try? Data(contentsOf: url), !data.isEmpty else { return [] }
        let decoder = JSONDecoder()
        var result: [Flow] = []
        for line in data.split(separator: 0x0A) where !line.isEmpty {
            if let flow = try? decoder.decode(Flow.self, from: Data(line)) {
                result.append(flow)
            }
        }
        return result.reversed()
    }

    /// Clears the shared file (used by the app's "Clear" action).
    public func clear() {
        queue.sync {
            try? withExclusiveLock { try Data().write(to: url, options: .atomic) }
        }
    }
}

/// `FlowSink` adapter so `ProxyServer` in the extension can emit straight into
/// the shared store.
public final class SharedFlowSink: FlowSink, @unchecked Sendable {
    private let store: SharedFlowStore
    public init(store: SharedFlowStore) { self.store = store }
    public func record(_ flow: Flow) { store.record(flow) }
}
