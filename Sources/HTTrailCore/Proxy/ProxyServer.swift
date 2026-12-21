import Foundation
import NIOCore
import NIOPosix
import NIOHTTP1
import NIOSSL

/// Reliability tuning shared by the proxy data path.
public enum ProxyTuning {
    /// Max response-body bytes retained for capture. The client still receives
    /// the full body; only what we keep for the recorded ``Flow`` is capped, so a
    /// large download can't exhaust the iOS extension's tight memory budget.
    public static let defaultCaptureBodyCap = 10 * 1024 * 1024
    /// Tear down an upstream connection that goes this long without sending any
    /// bytes (stalled origin) so the client gets a prompt 502 instead of hanging.
    public static let defaultIdleTimeout: TimeAmount = .seconds(30)
    /// Give up establishing the upstream TCP/TLS connection after this long.
    public static let defaultConnectTimeout: TimeAmount = .seconds(15)
}

/// Where an intercepted request should ultimately be sent.
public struct UpstreamTarget: Sendable {
    public var host: String
    public var port: Int
    public var tls: Bool
    public init(host: String, port: Int, tls: Bool) {
        self.host = host; self.port = port; self.tls = tls
    }
}

public struct StreamingResponseMetadata: Sendable {
    public let statusCode: Int
    public let reasonPhrase: String
    public let httpVersion: String
    public let headers: [HeaderPair]
    public init(statusCode: Int, reasonPhrase: String, httpVersion: String, headers: [HeaderPair]) {
        self.statusCode = statusCode; self.reasonPhrase = reasonPhrase
        self.httpVersion = httpVersion; self.headers = headers
    }
    public func header(_ name: String) -> String? {
        headers.first { $0.name.caseInsensitiveCompare(name) == .orderedSame }?.value
    }
}

public typealias StreamingResponseInspectionPolicy = @Sendable (CapturedRequest, StreamingResponseMetadata) -> Int?
/// Optional downstream policy applied before any origin response bytes reach
/// the client. An inspection fallback is used for a size overflow, incomplete
/// origin response, or inspector error; nil retains transparent fail-open.
public enum StreamingResponseDisposition: Sendable {
    case stream
    /// Append response fields before forwarding the head, then stream every
    /// original body byte. Existing fields (including duplicate policies) are
    /// preserved. This does not reserve an inspection buffer or call an inspector.
    case streamAppendingHeaders([HeaderPair])
    /// Required filtering: withhold the head while a bounded decoded prefix
    /// distinguishes a nonimage stream from an image that needs inspection.
    /// These additions are applied only after a nonimage decision.
    case probeImage(failureResponse: CapturedResponse, nonImageHeaders: [HeaderPair] = [], requiresImage: Bool = false)
    case inspect(maximumBytes: Int, failureResponse: CapturedResponse? = nil)
    case respond(CapturedResponse)
}
public typealias StreamingResponseDispositionPolicy = @Sendable (CapturedRequest, StreamingResponseMetadata) -> StreamingResponseDisposition
/// Fixed causes for an opt-in response safety fallback. Callers can expose the
/// cause without retaining a URL, header value, or response content.
public enum StreamingResponseSafetyFailure: String, Sendable {
    case advancedResponseEditing = "advanced-response-editing"
    case inspectionUnavailable = "inspection-unavailable"
    case inspectionIncomplete = "inspection-incomplete"
    case inspectionFailed = "inspection-failed"
    case prefixCapacity = "prefix-capacity"
    case prefixLimit = "prefix-limit"
    case prefixEncoding = "prefix-encoding"
    case prefixDeadline = "prefix-deadline"
}
/// Returning a response requires safety for this request at the time of the
/// call. Nil preserves Capture's existing editing/fail-open behavior.
public typealias StreamingResponseFallbackPolicy = @Sendable (CapturedRequest, StreamingResponseSafetyFailure) -> CapturedResponse?
public typealias StreamingResponseInspector = @Sendable (CapturedRequest, CapturedResponse) async throws -> CapturedResponse?
public typealias StreamingResponseObserver = @Sendable (CapturedRequest, CapturedResponse) -> Void

/// A Charles-style intercepting HTTP/HTTPS proxy.
///
/// Plain HTTP requests (absolute-form URI) are proxied directly. HTTPS requests
/// arrive as `CONNECT host:443`; we answer `200`, terminate TLS using a leaf
/// certificate minted by ``CertificateAuthority`` for that host, read the
/// decrypted HTTP, forward it to the real origin over a fresh TLS connection,
/// and emit a ``Flow`` for both directions.
public final class ProxyServer: @unchecked Sendable {
    public let port: Int
    private let ca: CertificateAuthority
    private let sink: FlowSink
    private let group: EventLoopGroup
    /// True when we created `group` ourselves (and must shut it down on stop).
    /// False when a caller passed in a shared group we don't own.
    private let ownsGroup: Bool
    private var channel: Channel?
    private var upstreamPool: UpstreamConnectionPool?
    private let stateLock = NSLock()

    /// Rule engine (block / map / rewrite / throttle / breakpoint). Shared so the
    /// UI can update rules live while the proxy runs.
    public let engine: InterceptEngine

    /// If false, upstream TLS certs are not verified (captures self-signed /
    /// pinned-bypassed endpoints — the Charles default for a debugging proxy).
    public var verifyUpstreamCertificates: Bool = false

    /// Scoped to this server. Verified connections use platform roots unless explicitly configured.
    var upstreamTrustRoots: NIOSSLTrustRoots = .default

    /// Interface to bind. `0.0.0.0` lets other devices on the LAN (e.g. an
    /// iPhone pointed at this Mac) reach the proxy; `127.0.0.1` is Mac-only.
    public var bindHost: String = "0.0.0.0"

    /// Reliability tuning (see ``ProxyTuning``). Read at `start()`.
    public var captureBodyCap: Int = ProxyTuning.defaultCaptureBodyCap
    /// Opt-in request streaming for constrained runtimes. Disabled by default to
    /// preserve HTTrail's existing rule-processing behavior.
    public var streamRequestBodies: Bool = false
    /// Maximum body that an opt-in streaming caller will buffer for a rule that
    /// genuinely needs complete request content.
    public var requestInspectionBodyCap: Int = ProxyTuning.defaultCaptureBodyCap
    public var requestCaptureBodyCap: Int = ProxyTuning.defaultCaptureBodyCap
    /// Optional bounded response-inspection seam. A positive policy result is
    /// the maximum body bytes that may be held; nil streams immediately.
    public var streamingResponseInspectionPolicy: StreamingResponseInspectionPolicy?
    /// Takes precedence over the legacy inspection policy when present. The
    /// default is nil, preserving HTTrail's existing transparent behavior.
    public var streamingResponseDispositionPolicy: StreamingResponseDispositionPolicy?
    public var streamingResponseFallbackPolicy: StreamingResponseFallbackPolicy?
    public var streamingResponseInspector: StreamingResponseInspector?
    public var streamingResponseObserver: StreamingResponseObserver?
    public var runtimeEventHandler: (@Sendable (ProxyRuntimeEvent) -> Void)?
    public var upstreamIdleTimeout: TimeAmount = ProxyTuning.defaultIdleTimeout
    public var upstreamConnectTimeout: TimeAmount = ProxyTuning.defaultConnectTimeout
    /// Nil preserves HTTrail's historical fresh-connection behavior.
    public var upstreamConnectionPoolConfiguration: UpstreamConnectionPoolConfiguration?

    public init(port: Int, certificateAuthority: CertificateAuthority, sink: FlowSink,
                engine: InterceptEngine = InterceptEngine(), group: EventLoopGroup? = nil) {
        self.port = port
        self.ca = certificateAuthority
        self.sink = sink
        self.engine = engine
        if let group {
            self.group = group
            self.ownsGroup = false
        } else {
            self.group = MultiThreadedEventLoopGroup(numberOfThreads: max(2, System.coreCount))
            self.ownsGroup = true
        }
    }

    public var isRunning: Bool {
        stateLock.lock(); defer { stateLock.unlock() }
        return channel != nil
    }

    /// The port the listener is actually bound to. When constructed with
    /// `port: 0` the OS assigns an ephemeral port; read this after `start()`.
    public var boundPort: Int {
        stateLock.lock(); defer { stateLock.unlock() }
        return channel?.localAddress?.port ?? port
    }

    private func setChannel(_ ch: Channel?) {
        stateLock.lock(); defer { stateLock.unlock() }
        channel = ch
    }

    private func takeChannel() -> Channel? {
        stateLock.lock(); defer { stateLock.unlock() }
        let ch = channel; channel = nil; return ch
    }

    public func start() async throws {
        let ca = self.ca
        let sink = self.sink
        let group = self.group
        let verify: ProxyTLS.Verification = verifyUpstreamCertificates ? .full(upstreamTrustRoots) : .disabled
        let engine = self.engine
        let captureBodyCap = self.captureBodyCap
        let streamRequestBodies = self.streamRequestBodies
        let requestInspectionBodyCap = self.requestInspectionBodyCap
        let requestCaptureBodyCap = self.requestCaptureBodyCap
        let responseInspectionPolicy = self.streamingResponseInspectionPolicy
        let responseDispositionPolicy = self.streamingResponseDispositionPolicy
        let responseFallbackPolicy = self.streamingResponseFallbackPolicy
        let responseInspector = self.streamingResponseInspector
        let responseObserver = self.streamingResponseObserver
        let runtimeEventHandler = self.runtimeEventHandler
        let idleTimeout = self.upstreamIdleTimeout
        let connectTimeout = self.upstreamConnectTimeout
        let upstreamPool = upstreamConnectionPoolConfiguration.map { UpstreamConnectionPool(configuration: $0) }
        stateLock.lock(); self.upstreamPool = upstreamPool; stateLock.unlock()

        let bootstrap = ServerBootstrap(group: group)
            .serverChannelOption(ChannelOptions.backlog, value: 256)
            .serverChannelOption(ChannelOptions.socketOption(.so_reuseaddr), value: 1)
            .childChannelOption(ChannelOptions.socketOption(.so_reuseaddr), value: 1)
            .childChannelInitializer { channel in
                // Named handlers so the CONNECT handler can swap them out for TLS.
                let encoder = HTTPResponseEncoder()
                let decoder = ByteToMessageHandler(HTTPRequestDecoder(leftOverBytesStrategy: .forwardBytes))
                let connect = ProxyConnectHandler(ca: ca, sink: sink, group: group,
                                                  verifyUpstream: verify, engine: engine,
                                                  captureBodyCap: captureBodyCap,
                                                  streamRequestBodies: streamRequestBodies,
                                                  requestInspectionBodyCap: requestInspectionBodyCap,
                                                  requestCaptureBodyCap: requestCaptureBodyCap,
                                                  responseInspectionPolicy: responseInspectionPolicy,
                                                  responseDispositionPolicy: responseDispositionPolicy,
                                                  responseFallbackPolicy: responseFallbackPolicy,
                                                   responseInspector: responseInspector,
                                                   responseObserver: responseObserver,
                                                   runtimeEventHandler: runtimeEventHandler,
                                                   upstreamPool: upstreamPool,
                                                  idleTimeout: idleTimeout,
                                                  connectTimeout: connectTimeout)
                return channel.pipeline.addHandler(encoder, name: ProxyHandlerName.httpEncoder)
                    .flatMap { channel.pipeline.addHandler(decoder, name: ProxyHandlerName.httpDecoder) }
                    .flatMap { channel.pipeline.addHandler(connect, name: ProxyHandlerName.connect) }
            }

        let ch = try await bootstrap.bind(host: bindHost, port: port).get()
        setChannel(ch)
    }

    public func stop() async throws {
        let ch = takeChannel()
        try await ch?.close().get()
        stateLock.lock(); let pool = upstreamPool; upstreamPool = nil; stateLock.unlock()
        pool?.shutdown()
        // Only shut down the event-loop group if we created it; a caller-owned
        // group must outlive us. Without this each pair/unpair cycle leaks an
        // OS thread pool.
        if ownsGroup {
            try await group.shutdownGracefully()
        }
    }
}
