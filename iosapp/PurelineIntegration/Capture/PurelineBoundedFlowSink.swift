import Foundation
import HTTrailCore

/// Completes request-scoped resources even when an upstream fails before a
/// response can be emitted. Response observers alone cannot see that case.
public struct PurelineCompletionFlowSink: FlowSink {
    private let downstream: FlowSink
    private let completion: @Sendable (CapturedRequest) -> Void

    public init(downstream: FlowSink, completion: @escaping @Sendable (CapturedRequest) -> Void) {
        self.downstream = downstream
        self.completion = completion
    }

    public func record(_ flow: Flow) {
        if flow.state == .completed || flow.state == .failed { completion(flow.request) }
        downstream.record(flow)
    }
}

public struct PurelineCaptureLimits: Sendable, Equatable {
    public var requestPreviewBytes: Int
    public var responsePreviewBytes: Int
    public var totalBodyBytes: Int
    public var flowCount: Int

    public init(
        requestPreviewBytes: Int = PurelineRuntimePolicy.requestPreviewBytes,
        responsePreviewBytes: Int = PurelineRuntimePolicy.responsePreviewBytes,
        totalBodyBytes: Int = PurelineRuntimePolicy.totalCaptureBodyBytes,
        flowCount: Int = PurelineRuntimePolicy.recentFlowCount
    ) {
        self.requestPreviewBytes = max(0, requestPreviewBytes)
        self.responsePreviewBytes = max(0, responsePreviewBytes)
        self.totalBodyBytes = max(0, totalBodyBytes)
        self.flowCount = max(1, flowCount)
    }

    public static let packetTunnel = PurelineCaptureLimits()
}

public struct PurelineCaptureSnapshot: Sendable, Equatable {
    public let flowCount: Int
    public let retainedBodyBytes: Int
    public let truncatedRequestCount: Int
    public let truncatedResponseCount: Int
}

/// Pureline-only capture sink. It never changes bytes on the network; it trims
/// only copies retained for diagnostics/UI and evicts the oldest retained bodies
/// before the configured aggregate budget can be exceeded.
public final class PurelineBoundedFlowSink: FlowSink, @unchecked Sendable {
    private let limits: PurelineCaptureLimits
    private let store: SharedFlowStore?
    private let lock = NSLock()
    private var order: [UUID] = []
    private var flows: [UUID: Flow] = [:]
    private var retainedBodyBytes = 0
    private var truncatedRequestCount = 0
    private var truncatedResponseCount = 0
    private var recordCount = 0
    public var onSnapshot: (@Sendable (PurelineCaptureSnapshot) -> Void)?

    public init(limits: PurelineCaptureLimits, store: SharedFlowStore?) {
        self.limits = limits
        self.store = store
    }

    public convenience init?(limits: PurelineCaptureLimits = .packetTunnel) {
        guard let store = SharedFlowStore(capacity: limits.flowCount) else { return nil }
        self.init(limits: limits, store: store)
    }

    public func record(_ flow: Flow) {
        lock.lock(); defer { lock.unlock() }
        let retained: [Flow]
        if let store {
            // A separate process can clear the store at any time. Apply the
            // budget to its current rows under the same cross-process lock as
            // the write; never replay our local diagnostic snapshot into it.
            guard let committed = store.update({ rows in
                rows = retaining(flow, with: rows)
            }) else { return }
            retained = committed
        } else {
            retained = retaining(flow, with: order.compactMap { flows[$0] })
        }
        order = retained.map(\.id)
        flows = Dictionary(uniqueKeysWithValues: retained.map { ($0.id, $0) })
        retainedBodyBytes = retained.reduce(0) { $0 + bodyBytes($1) }
        if flow.request.body.count > limits.requestPreviewBytes { truncatedRequestCount += 1 }
        if let response = flow.response, response.body.count > limits.responsePreviewBytes { truncatedResponseCount += 1 }
        recordCount += 1
        if recordCount == 1 || recordCount.isMultiple(of: 20) { onSnapshot?(snapshotLocked()) }
    }

    private func retaining(_ flow: Flow, with previous: [Flow]) -> [Flow] {
        let bounded = bound(flow)
        var retained = previous
        if let index = retained.firstIndex(where: { $0.id == bounded.id }) { retained[index] = bounded }
        else { retained.append(bounded) }
        if retained.count > limits.flowCount { retained.removeFirst(retained.count - limits.flowCount) }
        var bytes = retained.reduce(0) { $0 + bodyBytes($1) }
        for index in retained.indices where bytes > limits.totalBodyBytes {
            guard retained[index].id != bounded.id else { continue }
            bytes -= bodyBytes(retained[index])
            truncateAllBodies(&retained[index])
            bytes += bodyBytes(retained[index])
        }
        if bytes > limits.totalBodyBytes, let index = retained.firstIndex(where: { $0.id == bounded.id }) {
            let allowed = max(0, limits.totalBodyBytes - (bytes - bodyBytes(bounded)))
            retained[index] = fit(bounded, within: allowed)
        }
        return retained
    }

    public func snapshot() -> PurelineCaptureSnapshot {
        lock.lock(); defer { lock.unlock() }
        return snapshotLocked()
    }

    public func retainedFlowsNewestFirst() -> [Flow] {
        lock.lock(); defer { lock.unlock() }
        return order.reversed().compactMap { flows[$0] }
    }

    private func bound(_ flow: Flow) -> Flow {
        var result = flow
        if result.request.body.count > limits.requestPreviewBytes {
            result.request.body = Data(result.request.body.prefix(limits.requestPreviewBytes))
            result.request.bodyTruncated = true
        }
        if var response = result.response, response.body.count > limits.responsePreviewBytes {
            response.body = Data(response.body.prefix(limits.responsePreviewBytes))
            response.bodyTruncated = true
            result.response = response
        }
        return result
    }

    private func fit(_ flow: Flow, within budget: Int) -> Flow {
        var result = flow
        var remaining = budget
        if result.request.body.count > remaining {
            result.request.body = Data(result.request.body.prefix(remaining)); result.request.bodyTruncated = true
        }
        remaining -= result.request.body.count
        if var response = result.response, response.body.count > remaining {
            response.body = Data(response.body.prefix(remaining)); response.bodyTruncated = true; result.response = response
        }
        return result
    }

    private func truncateAllBodies(_ flow: inout Flow) {
        if !flow.request.body.isEmpty { flow.request.body = Data(); flow.request.bodyTruncated = true }
        if var response = flow.response, !response.body.isEmpty {
            response.body = Data(); response.bodyTruncated = true; flow.response = response
        }
        if flow.webSocketMessages != nil {
            flow.webSocketMessages = flow.webSocketMessages?.map {
                WebSocketMessage(id: $0.id, direction: $0.direction, kind: $0.kind,
                                 data: Data(), timestamp: $0.timestamp, truncated: true)
            }
        }
    }

    private func bodyBytes(_ flow: Flow) -> Int {
        flow.request.body.count + (flow.response?.body.count ?? 0)
            + (flow.webSocketMessages?.reduce(0) { $0 + $1.data.count } ?? 0)
    }

    private func snapshotLocked() -> PurelineCaptureSnapshot {
        PurelineCaptureSnapshot(
            flowCount: flows.count, retainedBodyBytes: retainedBodyBytes,
            truncatedRequestCount: truncatedRequestCount,
            truncatedResponseCount: truncatedResponseCount
        )
    }
}
