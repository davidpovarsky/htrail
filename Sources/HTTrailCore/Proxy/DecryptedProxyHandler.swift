import Foundation
import NIOCore
import NIOPosix
import NIOHTTP1
import NIOSSL

/// Handles a single cleartext HTTP stream (either a plain-HTTP client, or the
/// decrypted side of an HTTPS MITM tunnel). For each request it runs the
/// ``InterceptEngine`` (block / map / rewrite / throttle / breakpoint), forwards
/// the (possibly modified) request to the origin, runs the engine over the
/// response, relays it, and records a ``Flow``.
final class DecryptedProxyHandler: ChannelInboundHandler, RemovableChannelHandler {
    typealias InboundIn = HTTPServerRequestPart
    typealias OutboundOut = HTTPServerResponsePart

    private let fixedTarget: UpstreamTarget?
    private let sink: FlowSink
    private let group: EventLoopGroup
    private let verifyUpstream: ProxyTLS.Verification
    private let engine: InterceptEngine
    private let captureBodyCap: Int
    private let idleTimeout: TimeAmount
    private let connectTimeout: TimeAmount
    private let streamRequestBodies: Bool
    private let requestInspectionBodyCap: Int
    private let requestCaptureBodyCap: Int
    private let responseInspectionPolicy: StreamingResponseInspectionPolicy?
    private let responseDispositionPolicy: StreamingResponseDispositionPolicy?
    private let responseFallbackPolicy: StreamingResponseFallbackPolicy?
    private let responseInspector: StreamingResponseInspector?
    private let responseObserver: StreamingResponseObserver?
    private let runtimeEventHandler: (@Sendable (ProxyRuntimeEvent) -> Void)?
    private let upstreamPool: UpstreamConnectionPool?

    private var requestHead: HTTPRequestHead?
    private var requestBody = ByteBuffer()
    private var startedAt = Date()
    private var keepAlive = true
    private var streamingUpload = false
    private var streamingUpstream: Channel?
    private var streamingCapture: StreamingRequestCapture?
    private var pendingUploadChunks: [ByteBuffer] = []
    private var streamingEndPending = false

    init(fixedTarget: UpstreamTarget?, sink: FlowSink, group: EventLoopGroup,
         verifyUpstream: ProxyTLS.Verification, engine: InterceptEngine,
         captureBodyCap: Int = ProxyTuning.defaultCaptureBodyCap,
         idleTimeout: TimeAmount = ProxyTuning.defaultIdleTimeout,
         connectTimeout: TimeAmount = ProxyTuning.defaultConnectTimeout,
         streamRequestBodies: Bool = false,
         requestInspectionBodyCap: Int = ProxyTuning.defaultCaptureBodyCap,
         requestCaptureBodyCap: Int = ProxyTuning.defaultCaptureBodyCap,
         responseInspectionPolicy: StreamingResponseInspectionPolicy? = nil,
         responseDispositionPolicy: StreamingResponseDispositionPolicy? = nil,
         responseFallbackPolicy: StreamingResponseFallbackPolicy? = nil,
          responseInspector: StreamingResponseInspector? = nil,
          responseObserver: StreamingResponseObserver? = nil,
          runtimeEventHandler: (@Sendable (ProxyRuntimeEvent) -> Void)? = nil,
          upstreamPool: UpstreamConnectionPool? = nil) {
        self.fixedTarget = fixedTarget
        self.sink = sink
        self.group = group
        self.verifyUpstream = verifyUpstream
        self.engine = engine
        self.captureBodyCap = captureBodyCap
        self.idleTimeout = idleTimeout
        self.connectTimeout = connectTimeout
        self.streamRequestBodies = streamRequestBodies
        self.requestInspectionBodyCap = requestInspectionBodyCap
        self.requestCaptureBodyCap = requestCaptureBodyCap
        self.responseInspectionPolicy = responseInspectionPolicy
        self.responseDispositionPolicy = responseDispositionPolicy
        self.responseFallbackPolicy = responseFallbackPolicy
        self.responseInspector = responseInspector
        self.responseObserver = responseObserver
        self.runtimeEventHandler = runtimeEventHandler
        self.upstreamPool = upstreamPool
    }

    func channelRead(context: ChannelHandlerContext, data: NIOAny) {
        switch unwrapInboundIn(data) {
        case .head(let head):
            requestHead = head
            requestBody = context.channel.allocator.buffer(capacity: 0)
            startedAt = Date()
            keepAlive = head.isKeepAlive
            // Streaming is a request-body policy, not a separate route for every
            // request. Bodyless requests must reach forward() so they retain
            // connection pooling and WebSocket upgrade handling.
            if streamRequestBodies, requestHasBody(head), !isWebSocketUpgrade(head),
               let provisional = makeRequest(head: head, body: ByteBuffer()),
               !engine.requiresBufferedRequest(for: provisional) {
                startStreamingUpload(context: context, head: head, initialBody: nil, inspectBody: true)
            }
        case .body(var chunk):
            if streamingUpload {
                streamUploadChunk(context: context, chunk: chunk)
                return
            }
            requestBody.writeBuffer(&chunk)
            if streamRequestBodies, requestBody.readableBytes > requestInspectionBodyCap,
               let head = requestHead {
                startStreamingUpload(context: context, head: head, initialBody: requestBody, inspectBody: false)
                requestBody = context.channel.allocator.buffer(capacity: 0)
            }
        case .end:
            if streamingUpload {
                if let upstream = streamingUpstream {
                    upstream.writeAndFlush(NIOAny(HTTPClientRequestPart.end(nil)), promise: nil)
                    finishStreamingUploadState()
                    _ = context.channel.setOption(ChannelOptions.autoRead, value: true)
                    context.read()
                } else {
                    streamingEndPending = true
                }
                return
            }
            guard let head = requestHead else { return }
            forward(context: context, head: head, body: requestBody)
            requestHead = nil
        }
    }

    private func makeRequest(head: HTTPRequestHead, body: ByteBuffer) -> CapturedRequest? {
        guard let target = resolveTarget(head) else { return nil }
        let scheme = target.tls ? "https" : "http"
        let path = originForm(head.uri)
        let url = "\(scheme)://\(target.host)\(target.port == (target.tls ? 443 : 80) ? "" : ":\(target.port)")\(path)"
        return CapturedRequest(
            method: head.method.rawValue, url: url, scheme: scheme, host: target.host,
            port: target.port, path: path,
            httpVersion: "HTTP/\(head.version.major).\(head.version.minor)",
            headers: head.headers.map { HeaderPair(name: $0.name, value: $0.value) },
            body: Data(body.readableBytesView), timestamp: startedAt
        )
    }

    private func startStreamingUpload(context: ChannelHandlerContext, head: HTTPRequestHead,
                                      initialBody: ByteBuffer?, inspectBody: Bool) {
        guard let target = resolveTarget(head), let request = makeRequest(head: head, body: ByteBuffer()) else { return }
        streamingUpload = true
        _ = context.channel.setOption(ChannelOptions.autoRead, value: false)
        let capture = StreamingRequestCapture(request: request, cap: requestCaptureBodyCap)
        streamingCapture = capture
        if var initialBody { capture.append(initialBody) }

        let flowID = UUID()
        let clientChannel = context.channel
        let clientEventLoop = context.eventLoop
        let started = startedAt
        let secure = target.tls
        let keepAlive = self.keepAlive
        Task {
            let outcome = await engine.processRequest(request, target: target, inspectBody: inspectBody,
                localFileResponseFallback: { [responseFallbackPolicy] request in
                    responseFallbackPolicy?(request, .advancedResponseEditing)
                })
            guard case .forward(let finalRequest, let finalTarget, let throttle) = outcome else {
                if case .respond(let response) = outcome {
                    await finishFinalResponse(response, request: capture.snapshot(), channel: clientChannel,
                        flowID: flowID, startedAt: started, secure: secure, keepAlive: false)
                }
                clientEventLoop.execute { self.finishStreamingUploadState() }
                return
            }
            capture.replaceMetadata(with: finalRequest)
            if (throttle.isActive || engine.requiresBufferedResponse(for: finalRequest)),
               let fallback = responseFallbackPolicy?(finalRequest, .advancedResponseEditing) {
                await finishFinalResponse(fallback, request: capture.snapshot(), channel: clientChannel,
                    flowID: flowID, startedAt: started, secure: secure, keepAlive: false)
                clientEventLoop.execute { self.finishStreamingUploadState() }
                return
            }
            if throttle.delayMS > 0 {
                try? await Task.sleep(nanoseconds: UInt64(throttle.delayMS) * 1_000_000)
            }
            clientEventLoop.execute {
                self.connectStreamingUpload(
                    clientChannel: clientChannel, clientEventLoop: clientEventLoop,
                    target: finalTarget, capture: capture,
                    flowID: flowID, startedAt: started, secure: secure,
                    keepAlive: keepAlive, initialBody: initialBody
                )
            }
        }
    }

    private func connectStreamingUpload(clientChannel: Channel, clientEventLoop: EventLoop,
                                        target: UpstreamTarget,
                                        capture: StreamingRequestCapture, flowID: UUID,
                                        startedAt: Date, secure: Bool, keepAlive: Bool,
                                        initialBody: ByteBuffer?) {
        let request = capture.snapshot()
        var head = HTTPRequestHead(version: .http1_1, method: HTTPMethod(rawValue: request.method), uri: request.path)
        var headers = HTTPHeaders()
        for header in request.headers
        where header.name.caseInsensitiveCompare("Proxy-Connection") != .orderedSame
            && header.name.caseInsensitiveCompare("Connection") != .orderedSame
            && header.name.caseInsensitiveCompare("Host") != .orderedSame {
            headers.add(name: header.name, value: header.value)
        }
        headers.replaceOrAdd(name: "Host", value: hostHeader(target))
        headers.replaceOrAdd(name: "Connection", value: "close")
        head.headers = headers
        let handler = StreamingProxyHandler(
            clientChannel: clientChannel, requestHead: head,
            requestBody: initialBody ?? clientChannel.allocator.buffer(capacity: 0),
            captured: request, flowID: flowID, startedAt: startedAt, secure: secure,
            keepAlive: keepAlive, captureCap: captureBodyCap, sink: sink,
            completeRequestOnActive: false, capturedRequestProvider: { capture.snapshot() },
            responseInspectionPolicy: responseInspectionPolicy,
            responseDispositionPolicy: responseDispositionPolicy,
            responseFallbackPolicy: responseFallbackPolicy,
            responseInspector: responseInspector,
            responseObserver: responseObserver,
            targetHost: target.host, targetUsesTLS: target.tls,
            runtimeEventHandler: runtimeEventHandler
        )
        let verify = verifyUpstream
        let idleTimeout = self.idleTimeout
        ClientBootstrap(group: group)
            .connectTimeout(connectTimeout)
            .channelOption(ChannelOptions.autoRead, value: false)
            .channelInitializer { channel in
                do {
                    var handlers: [ChannelHandler] = [IdleStateHandler(readTimeout: idleTimeout), IdleCloseHandler(host: target.host, events: self.runtimeEventHandler)]
                    if target.tls { handlers.append(try ProxyTLS.clientHandler(host: target.host, verify: verify)) }
                    handlers.append(HTTPRequestEncoder())
                    handlers.append(ByteToMessageHandler(HTTPResponseDecoder(leftOverBytesStrategy: .dropBytes)))
                    handlers.append(handler)
                    return channel.pipeline.addHandlers(handlers)
                } catch { return channel.eventLoop.makeFailedFuture(error) }
            }
            .connect(host: target.host, port: target.port).hop(to: clientEventLoop)
            .whenComplete { result in
                switch result {
                case .success(let upstream):
                    self.streamingUpstream = upstream
                    for chunk in self.pendingUploadChunks {
                        upstream.write(NIOAny(HTTPClientRequestPart.body(.byteBuffer(chunk))), promise: nil)
                    }
                    self.pendingUploadChunks.removeAll(keepingCapacity: false)
                    if self.streamingEndPending {
                        upstream.writeAndFlush(NIOAny(HTTPClientRequestPart.end(nil)), promise: nil)
                        self.finishStreamingUploadState()
                        _ = clientChannel.setOption(ChannelOptions.autoRead, value: true)
                        clientChannel.read()
                        return
                    }
                    upstream.flush()
                    _ = clientChannel.setOption(ChannelOptions.autoRead, value: true)
                    clientChannel.read()
                case .failure(let error):
                    self.runtimeEventHandler?(ProxyFailureClassifier.event(
                        error: error, host: target.host, tls: target.tls
                    ))
                    self.streamingUpload = false
                    self.sink.record(Flow(id: flowID, request: capture.snapshot(), response: nil,
                                          state: .failed, error: String(describing: error),
                                          startedAt: startedAt, endedAt: Date(), secure: secure))
                    self.respondError(channel: clientChannel, status: .badGateway, message: "Upstream error")
                }
            }
    }

    private func streamUploadChunk(context: ChannelHandlerContext, chunk: ByteBuffer) {
        streamingCapture?.append(chunk)
        guard let upstream = streamingUpstream else {
            pendingUploadChunks.append(chunk)
            return
        }
        _ = context.channel.setOption(ChannelOptions.autoRead, value: false)
        upstream.writeAndFlush(NIOAny(HTTPClientRequestPart.body(.byteBuffer(chunk))))
            .hop(to: context.eventLoop).whenComplete { result in
                if case .success = result { context.read() }
                else { context.close(promise: nil) }
            }
    }

    private func finishStreamingUploadState() {
        streamingUpload = false
        streamingUpstream = nil
        streamingCapture = nil
        streamingEndPending = false
        pendingUploadChunks.removeAll(keepingCapacity: false)
        requestHead = nil
    }

    private func forward(context: ChannelHandlerContext, head: HTTPRequestHead, body: ByteBuffer) {
        guard let target = resolveTarget(head) else {
            respondError(channel: context.channel, status: .badRequest, message: "Cannot resolve target host")
            return
        }

        let scheme = target.tls ? "https" : "http"
        let path = originForm(head.uri)
        let url = "\(scheme)://\(target.host)\(target.port == (target.tls ? 443 : 80) ? "" : ":\(target.port)")\(path)"
        let request = CapturedRequest(
            method: head.method.rawValue, url: url, scheme: scheme, host: target.host,
            port: target.port, path: path,
            httpVersion: "HTTP/\(head.version.major).\(head.version.minor)",
            headers: head.headers.map { HeaderPair(name: $0.name, value: $0.value) },
            body: Data(body.readableBytesView), timestamp: startedAt
        )

        let flowID = UUID()
        let started = startedAt
        let secure = target.tls
        let keepAlive = self.keepAlive
        let engine = self.engine
        let sink = self.sink
        let channel = context.channel
        let allocator = context.channel.allocator
        let isWebSocket = isWebSocketUpgrade(head)

        Task {
            let outcome = await engine.processRequest(request, target: target, inspectBody: true,
                localFileResponseFallback: { [responseFallbackPolicy] request in
                    responseFallbackPolicy?(request, .advancedResponseEditing)
                })
            switch outcome {
            case .respond(let response):
                await self.finishFinalResponse(response, request: request, channel: channel,
                    flowID: flowID, startedAt: started, secure: secure, keepAlive: keepAlive)

            case .forward(let finalRequest, let finalTarget, let throttle):
                // A WebSocket upgrade leaves the HTTP request/response model behind:
                // hand both channels to the frame-capturing tunnel and stop here.
                if isWebSocket {
                    WebSocketTunnel.start(
                        clientChannel: channel, clientProxyHandler: self,
                        request: finalRequest, target: finalTarget, flowID: flowID,
                        startedAt: started, secure: secure, sink: sink, group: self.group,
                        verifyUpstream: self.verifyUpstream, connectTimeout: self.connectTimeout,
                        perMessageCap: min(self.captureBodyCap, WebSocketTunnel.defaultPerMessageCap))
                    return
                }
                if (throttle.isActive || engine.requiresBufferedResponse(for: finalRequest)),
                   let fallback = self.responseFallbackPolicy?(finalRequest, .advancedResponseEditing) {
                    await self.finishFinalResponse(fallback, request: finalRequest, channel: channel,
                        flowID: flowID, startedAt: started, secure: secure, keepAlive: keepAlive)
                    return
                }
                if throttle.delayMS > 0 {
                    try? await Task.sleep(nanoseconds: UInt64(throttle.delayMS) * 1_000_000)
                }
                // Stream the response straight through (bounded memory) unless a
                // throttle is active or a rule needs the whole body in hand
                // (rewriteResponse / response breakpoint) — those take the
                // buffered path below.
                if !throttle.isActive, !engine.requiresBufferedResponse(for: finalRequest) {
                    self.startStreaming(clientChannel: channel, target: finalTarget,
                                        request: finalRequest, flowID: flowID,
                                        startedAt: started, secure: secure, keepAlive: keepAlive)
                    return
                }
                if let fallback = self.responseFallbackPolicy?(finalRequest, .advancedResponseEditing) {
                    await self.finishFinalResponse(fallback, request: finalRequest, channel: channel,
                        flowID: flowID, startedAt: started, secure: secure, keepAlive: keepAlive)
                    return
                }
                do {
                    let (head, bodyBuffer) = try await self.performUpstream(
                        target: finalTarget, request: finalRequest, allocator: allocator).get()
                    var response = CapturedResponse(
                        statusCode: Int(head.status.code), reasonPhrase: head.status.reasonPhrase,
                        httpVersion: "HTTP/\(head.version.major).\(head.version.minor)",
                        headers: head.headers.map { HeaderPair(name: $0.name, value: $0.value) },
                        body: Data(bodyBuffer.readableBytesView), timestamp: Date()
                    )
                    var responseThrottle = throttle
                    if let fallback = self.responseFallbackPolicy?(finalRequest, .advancedResponseEditing) {
                        response = fallback
                        responseThrottle = ThrottleConfig()
                    } else {
                        response = await engine.processResponse(response, for: finalRequest)
                        // A suspended editor may outlive an OFF -> ON transition.
                        if let fallback = self.responseFallbackPolicy?(finalRequest, .advancedResponseEditing) {
                            response = fallback
                            responseThrottle = ThrottleConfig()
                        }
                    }
                    await self.finishFinalResponse(response, request: finalRequest, channel: channel,
                        flowID: flowID, startedAt: started, secure: secure, keepAlive: keepAlive, throttle: responseThrottle)
                } catch let rejection as BufferedResponseSafetyRejection {
                    await self.finishFinalResponse(rejection.response, request: finalRequest, channel: channel,
                        flowID: flowID, startedAt: started, secure: secure, keepAlive: keepAlive)
                } catch {
                    self.runtimeEventHandler?(ProxyFailureClassifier.event(
                        error: error, host: finalTarget.host, tls: finalTarget.tls
                    ))
                    sink.record(Flow(id: flowID, request: finalRequest, response: nil, state: .failed,
                                     error: "\(error)", startedAt: started, endedAt: Date(), secure: secure))
                    self.respondError(channel: channel, status: .badGateway, message: "Upstream error: \(error)")
                }
            }
        }
    }

    // MARK: Upstream request

    private func performUpstream(target: UpstreamTarget, request: CapturedRequest, allocator: ByteBufferAllocator)
        -> EventLoopFuture<(HTTPResponseHead, ByteBuffer)> {
        let promise = group.next().makePromise(of: (HTTPResponseHead, ByteBuffer).self)
        let verify = verifyUpstream

        let method = HTTPMethod(rawValue: request.method)
        var head = HTTPRequestHead(version: .http1_1, method: method, uri: request.path)
        var headers = HTTPHeaders()
        for header in request.headers
        where header.name.caseInsensitiveCompare("Proxy-Connection") != .orderedSame
            && header.name.caseInsensitiveCompare("Connection") != .orderedSame
            && header.name.caseInsensitiveCompare("Host") != .orderedSame
            && header.name.caseInsensitiveCompare("Content-Length") != .orderedSame
            && header.name.caseInsensitiveCompare("Transfer-Encoding") != .orderedSame {
            headers.add(name: header.name, value: header.value)
        }
        headers.replaceOrAdd(name: "Host", value: hostHeader(target))
        headers.replaceOrAdd(name: "Connection", value: upstreamPool == nil ? "close" : "keep-alive")
        headers.replaceOrAdd(name: "Content-Length", value: "\(request.body.count)")
        head.headers = headers

        var bodyBuffer = allocator.buffer(capacity: request.body.count)
        bodyBuffer.writeBytes(request.body)

        let idleTimeout = self.idleTimeout
        let bootstrap = ClientBootstrap(group: group)
            .connectTimeout(connectTimeout)
            .channelInitializer { channel in
                do {
                    var handlers: [ChannelHandler] = [
                        IdleStateHandler(readTimeout: idleTimeout),
                        IdleCloseHandler(host: target.host, events: self.runtimeEventHandler)
                    ]
                    if target.tls {
                        handlers.append(try ProxyTLS.clientHandler(host: target.host, verify: verify))
                    }
                    handlers.append(HTTPRequestEncoder())
                    handlers.append(ByteToMessageHandler(HTTPResponseDecoder(leftOverBytesStrategy: .dropBytes)))
                    handlers.append(UpstreamCollector(head: head, body: bodyBuffer, promise: promise,
                        responseFallback: { [responseFallbackPolicy = self.responseFallbackPolicy] in
                            responseFallbackPolicy?(request, .advancedResponseEditing)
                        }))
                    return channel.pipeline.addHandlers(handlers)
                } catch {
                    return channel.eventLoop.makeFailedFuture(error)
                }
            }

        bootstrap.connect(host: target.host, port: target.port).whenFailure { promise.fail($0) }
        return promise.futureResult
    }

    // MARK: Streaming upstream (bounded memory)

    /// Connects to the origin and hands the response off to a ``StreamingProxyHandler``
    /// that pipes it straight back to `clientChannel` while capturing at most
    /// `captureBodyCap` bytes. Used for the common case (no response-modifying
    /// rule, no throttle).
    private func startStreaming(clientChannel: Channel, target: UpstreamTarget,
                               request: CapturedRequest, flowID: UUID,
                               startedAt: Date, secure: Bool, keepAlive: Bool) {
        let method = HTTPMethod(rawValue: request.method)
        var head = HTTPRequestHead(version: .http1_1, method: method, uri: request.path)
        var headers = HTTPHeaders()
        for header in request.headers
        where header.name.caseInsensitiveCompare("Proxy-Connection") != .orderedSame
            && header.name.caseInsensitiveCompare("Connection") != .orderedSame
            && header.name.caseInsensitiveCompare("Host") != .orderedSame
            && header.name.caseInsensitiveCompare("Content-Length") != .orderedSame
            && header.name.caseInsensitiveCompare("Transfer-Encoding") != .orderedSame {
            headers.add(name: header.name, value: header.value)
        }
        headers.replaceOrAdd(name: "Host", value: hostHeader(target))
        headers.replaceOrAdd(name: "Connection", value: upstreamPool == nil ? "close" : "keep-alive")
        headers.replaceOrAdd(name: "Content-Length", value: "\(request.body.count)")
        head.headers = headers

        var bodyBuffer = clientChannel.allocator.buffer(capacity: request.body.count)
        bodyBuffer.writeBytes(request.body)

        let handler = StreamingProxyHandler(
            clientChannel: clientChannel, requestHead: head, requestBody: bodyBuffer,
            captured: request, flowID: flowID, startedAt: startedAt, secure: secure,
            keepAlive: keepAlive, captureCap: captureBodyCap, sink: sink,
            responseInspectionPolicy: responseInspectionPolicy,
            responseDispositionPolicy: responseDispositionPolicy,
            responseFallbackPolicy: responseFallbackPolicy,
            responseInspector: responseInspector,
            responseObserver: responseObserver,
            targetHost: target.host, targetUsesTLS: target.tls,
            runtimeEventHandler: runtimeEventHandler,
            upstreamTarget: target, upstreamPool: upstreamPool)

        if let reused = upstreamPool?.checkout(target: target, events: runtimeEventHandler) {
            handler.markReused()
            reused.pipeline.addHandler(handler).whenFailure { error in
                self.upstreamPool?.discard(reused, target: target, reason: "handler-install-failure", events: self.runtimeEventHandler)
                self.runtimeEventHandler?(ProxyFailureClassifier.event(error: error, host: target.host, tls: target.tls))
            }
            return
        }

        let verify = verifyUpstream
        let idleTimeout = self.idleTimeout
        let sink = self.sink
        let connectStarted = DispatchTime.now().uptimeNanoseconds
        let bootstrap = ClientBootstrap(group: group)
            .connectTimeout(connectTimeout)
            // autoRead off: StreamingProxyHandler paces reads against client writes.
            .channelOption(ChannelOptions.autoRead, value: false)
            .channelInitializer { channel in
                do {
                    var handlers: [ChannelHandler] = [
                        IdleStateHandler(readTimeout: idleTimeout),
                        IdleCloseHandler(host: target.host, events: self.runtimeEventHandler)
                    ]
                    if target.tls {
                        handlers.append(try ProxyTLS.clientHandler(host: target.host, verify: verify))
                        handlers.append(UpstreamTLSHandshakeTimingHandler(host: target.host, started: connectStarted, events: self.runtimeEventHandler))
                    }
                    handlers.append(HTTPRequestEncoder())
                    handlers.append(ByteToMessageHandler(HTTPResponseDecoder(leftOverBytesStrategy: .dropBytes)))
                    handlers.append(handler)
                    return channel.pipeline.addHandlers(handlers)
                } catch {
                    return channel.eventLoop.makeFailedFuture(error)
                }
            }

        bootstrap.connect(host: target.host, port: target.port).whenComplete { result in
            switch result {
            case .success:
                self.runtimeEventHandler?(ProxyRuntimeEvent(kind: .upstreamTiming, host: target.host,
                    detail: "tcpConnectMs=\((DispatchTime.now().uptimeNanoseconds - connectStarted) / 1_000_000) protocol=http/1.1 reused=false"))
            case .failure(let error):
                self.runtimeEventHandler?(ProxyFailureClassifier.event(error: error, host: target.host, tls: target.tls))
                sink.record(Flow(id: flowID, request: request, response: nil, state: .failed,
                                 error: "\(error)", startedAt: startedAt, endedAt: Date(), secure: secure))
                self.respondError(channel: clientChannel, status: .badGateway, message: "Upstream error: \(error)")
            }
        }
    }

    // MARK: Relay & errors

    /// The final gate for responses already materialized by Capture. Streaming
    /// uses the same disposition/inspector contract at its response head. This
    /// function runs before any client response bytes, including synthetic data
    /// and a rule edited while filtering was OFF.
    private func finishFinalResponse(_ response: CapturedResponse, request: CapturedRequest,
                                     channel: Channel, flowID: UUID, startedAt: Date,
                                     secure: Bool, keepAlive: Bool,
                                     throttle: ThrottleConfig = ThrottleConfig()) async {
        let output = await prepareFinalResponse(response, request: request)
        sink.record(Flow(id: flowID, request: request, response: output,
                         state: .completed, startedAt: startedAt, endedAt: Date(), secure: secure))
        responseObserver?(request, output)
        await relay(channel: channel, allocator: channel.allocator, response: output,
                    keepAlive: keepAlive, throttle: throttle,
                    isHeadRequest: request.method.caseInsensitiveCompare("HEAD") == .orderedSame)
    }

    private func prepareFinalResponse(_ response: CapturedResponse,
                                      request: CapturedRequest) async -> CapturedResponse {
        let metadata = StreamingResponseMetadata(statusCode: response.statusCode,
            reasonPhrase: response.reasonPhrase, httpVersion: response.httpVersion, headers: response.headers)
        let disposition: StreamingResponseDisposition
        if let policy = responseDispositionPolicy { disposition = policy(request, metadata) }
        else if let limit = responseInspectionPolicy?(request, metadata) { disposition = .inspect(maximumBytes: limit) }
        else { disposition = .stream }
        switch disposition {
        case .stream:
            return response
        case .streamAppendingHeaders(let additions):
            var output = response
            output.headers.append(contentsOf: additions)
            return output
        case .probeImage(let failureResponse, let additions, let requiresImage):
            if request.method.caseInsensitiveCompare("HEAD") == .orderedSame
                || response.statusCode == 204 || response.statusCode == 304
                || (100..<200).contains(response.statusCode) {
                var output = response; output.headers.append(contentsOf: additions); return output
            }
            do {
                let prefix = try RequiredImagePrefix(headers: response.headers)
                defer { prefix.release() }
                var offset = 0
                var kind = RequiredImagePrefixKind.pending
                repeat {
                    let size = min(4096, min(response.body.count - offset, prefix.remainingEncodedBytes))
                    let end = offset + size
                    kind = try prefix.append(Data(response.body[offset..<end]), final: end == response.body.count)
                    offset = end
                } while kind == .pending
                if kind == .nonImage {
                    guard !requiresImage else { return failureResponse }
                    var output = response; output.headers.append(contentsOf: additions); return output
                }
                guard case .image(let mime) = kind else { return failureResponse }
                let headers = RequiredImagePrefix.inspectionHeaders(response.headers, mime: mime)
                let actualMetadata = StreamingResponseMetadata(statusCode: response.statusCode,
                    reasonPhrase: response.reasonPhrase, httpVersion: response.httpVersion, headers: headers)
                let imageDisposition = responseDispositionPolicy?(request, actualMetadata) ?? .respond(failureResponse)
                switch imageDisposition {
                case .respond(let output): return output
                case .inspect(let maximumBytes, let inspectionFailure):
                    let fallback = inspectionFailure ?? failureResponse
                    guard response.bodyTruncated != true, let inspector = responseInspector else { return fallback }
                    var body = try prefix.startImage(maximumBytes: maximumBytes)
                    while offset < response.body.count {
                        let end = min(response.body.count, offset + 16384)
                        body.append(try prefix.appendImage(Data(response.body[offset..<end]),
                                                          remainingOutputBytes: maximumBytes - body.count))
                        offset = end
                    }
                    body.append(try prefix.finishImage(remainingOutputBytes: maximumBytes - body.count))
                    var output = response; output.headers = headers; output.body = body
                    do { return try await inspector(request, output) ?? fallback }
                    catch { return fallback }
                case .stream, .streamAppendingHeaders, .probeImage:
                    return responseFallbackPolicy?(request, .inspectionUnavailable) == nil ? response : failureResponse
                }
            } catch {
                let cause: StreamingResponseSafetyFailure
                switch error as? RequiredImagePrefixFailure {
                case .capacity: cause = .prefixCapacity
                case .deadline: cause = .prefixDeadline
                case .unsupportedEncoding, .invalidEncoding, .incompleteEncoding: cause = .prefixEncoding
                default: cause = .prefixLimit
                }
                _ = responseFallbackPolicy?(request, cause)
                return failureResponse
            }
        case .respond(let replacement):
            return replacement
        case .inspect(let maximumBytes, let failureResponse):
            if request.method.caseInsensitiveCompare("HEAD") == .orderedSame
                || response.statusCode == 204 || response.statusCode == 304 { return response }
            guard maximumBytes > 0, response.body.count <= maximumBytes else {
                return failureResponse ?? responseFallbackPolicy?(request, .inspectionIncomplete) ?? response
            }
            guard let inspector = responseInspector else {
                return failureResponse ?? responseFallbackPolicy?(request, .inspectionUnavailable) ?? response
            }
            do { return try await inspector(request, response) ?? failureResponse ?? responseFallbackPolicy?(request, .inspectionUnavailable) ?? response }
            catch { return failureResponse ?? responseFallbackPolicy?(request, .inspectionFailed) ?? response }
        }
    }

    private func relay(channel: Channel, allocator: ByteBufferAllocator,
                       response: CapturedResponse, keepAlive: Bool,
                       throttle: ThrottleConfig = ThrottleConfig(), isHeadRequest: Bool = false) async {
        let bodyless = isHeadRequest || response.statusCode == 204 || response.statusCode == 304
            || (100..<200).contains(response.statusCode)
        var headers = HTTPHeaders()
        for header in response.headers
        where header.name.caseInsensitiveCompare("Transfer-Encoding") != .orderedSame
            && header.name.caseInsensitiveCompare("Content-Length") != .orderedSame
            && header.name.caseInsensitiveCompare("Connection") != .orderedSame {
            headers.add(name: header.name, value: header.value)
        }
        if !bodyless {
            headers.replaceOrAdd(name: "Content-Length", value: "\(response.body.count)")
        } else if isHeadRequest {
            headers.replaceOrAdd(name: "Content-Length", value: response.header("Content-Length") ?? "\(response.body.count)")
        } else if response.statusCode == 304, let length = response.header("Content-Length") {
            headers.replaceOrAdd(name: "Content-Length", value: length)
        }
        headers.replaceOrAdd(name: "Connection", value: keepAlive ? "keep-alive" : "close")

        let status = HTTPResponseStatus(statusCode: response.statusCode, reasonPhrase: response.reasonPhrase)
        let head = HTTPResponseHead(version: .http1_1, status: status, headers: headers)
        channel.write(HTTPServerResponsePart.head(head), promise: nil)

        if !bodyless, throttle.bytesPerSecond > 0, response.body.count > 0 {
            // Bandwidth simulation: drip the body in ~100ms slices.
            let chunkSize = max(256, throttle.bytesPerSecond / 10)
            var offset = 0
            while offset < response.body.count {
                let end = min(offset + chunkSize, response.body.count)
                let slice = response.body[offset..<end]
                var buffer = allocator.buffer(capacity: slice.count)
                buffer.writeBytes(slice)
                channel.write(HTTPServerResponsePart.body(.byteBuffer(buffer)), promise: nil)
                channel.flush()
                let seconds = Double(slice.count) / Double(throttle.bytesPerSecond)
                try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
                offset = end
            }
        } else if !bodyless {
            var buffer = allocator.buffer(capacity: response.body.count)
            buffer.writeBytes(response.body)
            if buffer.readableBytes > 0 {
                channel.write(HTTPServerResponsePart.body(.byteBuffer(buffer)), promise: nil)
            }
        }

        try? await channel.writeAndFlush(HTTPServerResponsePart.end(nil))
        if !keepAlive { try? await channel.close() }
    }

    private func respondError(channel: Channel, status: HTTPResponseStatus, message: String) {
        let response = CapturedResponse(
            statusCode: Int(status.code), reasonPhrase: status.reasonPhrase, httpVersion: "HTTP/1.1",
            headers: [HeaderPair(name: "Content-Type", value: "text/plain; charset=utf-8")],
            body: Data(message.utf8), timestamp: Date()
        )
        Task { await relay(channel: channel, allocator: channel.allocator, response: response, keepAlive: false) }
    }

    /// HTTP/1 request framing determines whether an upload exists, regardless of
    /// method (GET can carry a body, and POST can have Content-Length: 0).
    private func requestHasBody(_ head: HTTPRequestHead) -> Bool {
        if !head.headers[canonicalForm: "transfer-encoding"].isEmpty { return true }
        return head.headers.first(name: "Content-Length").flatMap(Int.init).map { $0 > 0 } ?? false
    }

    /// True for an RFC 6455 upgrade handshake (`GET` + `Upgrade: websocket` +
    /// `Connection: upgrade`). `canonicalForm` splits comma-separated list headers.
    private func isWebSocketUpgrade(_ head: HTTPRequestHead) -> Bool {
        guard head.method == .GET else { return false }
        let upgrade = head.headers[canonicalForm: "upgrade"].map { $0.lowercased() }
        let connection = head.headers[canonicalForm: "connection"].map { $0.lowercased() }
        return upgrade.contains("websocket") && connection.contains { $0.contains("upgrade") }
    }

    // MARK: Target resolution

    private func resolveTarget(_ head: HTTPRequestHead) -> UpstreamTarget? {
        if let fixedTarget { return fixedTarget }
        guard let comps = URLComponents(string: head.uri), let host = comps.host else {
            if let hostHeader = head.headers.first(name: "Host") {
                let (h, p) = splitHostPort(hostHeader, defaultPort: 80)
                return UpstreamTarget(host: h, port: p, tls: false)
            }
            return nil
        }
        let tls = comps.scheme?.lowercased() == "https"
        return UpstreamTarget(host: host, port: comps.port ?? (tls ? 443 : 80), tls: tls)
    }

    private func originForm(_ uri: String) -> String {
        guard uri.lowercased().hasPrefix("http://") || uri.lowercased().hasPrefix("https://"),
              let comps = URLComponents(string: uri) else {
            return uri.isEmpty ? "/" : uri
        }
        var path = comps.percentEncodedPath.isEmpty ? "/" : comps.percentEncodedPath
        if let query = comps.percentEncodedQuery { path += "?" + query }
        return path
    }

    private func hostHeader(_ target: UpstreamTarget) -> String {
        let isDefault = (target.tls && target.port == 443) || (!target.tls && target.port == 80)
        return isDefault ? target.host : "\(target.host):\(target.port)"
    }

    private func splitHostPort(_ value: String, defaultPort: Int) -> (String, Int) {
        if let colon = value.lastIndex(of: ":"), let port = Int(value[value.index(after: colon)...]) {
            return (String(value[..<colon]), port)
        }
        return (value, defaultPort)
    }

    func errorCaught(context: ChannelHandlerContext, error: Error) {
        runtimeEventHandler?(ProxyRuntimeEvent(
            kind: .parserOrProtocolFailure, host: fixedTarget?.host,
            detail: String(describing: error)
        ))
        context.close(promise: nil)
    }
}

private final class StreamingRequestCapture: @unchecked Sendable {
    private let lock = NSLock()
    private let cap: Int
    private var request: CapturedRequest
    private var totalBytes = 0

    init(request: CapturedRequest, cap: Int) { self.request = request; self.cap = max(0, cap) }

    func append(_ buffer: ByteBuffer) {
        lock.lock(); defer { lock.unlock() }
        let available = buffer.readableBytes
        let room = max(0, cap - request.body.count)
        if room > 0, let bytes = buffer.getBytes(at: buffer.readerIndex, length: min(room, available)) {
            request.body.append(contentsOf: bytes)
        }
        totalBytes += available
        if totalBytes > request.body.count { request.bodyTruncated = true }
    }

    func replaceMetadata(with value: CapturedRequest) {
        lock.lock(); defer { lock.unlock() }
        let body = request.body, truncated = request.bodyTruncated
        request = value; request.body = body; request.bodyTruncated = truncated
    }

    func snapshot() -> CapturedRequest { lock.lock(); defer { lock.unlock() }; return request }
}

/// Drives a single upstream request: sends head+body on connect, accumulates the
/// response, and fulfils the promise on `.end`.
private struct BufferedResponseSafetyRejection: Error {
    let response: CapturedResponse
}

final class UpstreamCollector: ChannelInboundHandler {
    typealias InboundIn = HTTPClientResponsePart
    typealias OutboundOut = HTTPClientRequestPart

    private let head: HTTPRequestHead
    private let body: ByteBuffer
    private let promise: EventLoopPromise<(HTTPResponseHead, ByteBuffer)>
    private var responseHead: HTTPResponseHead?
    private var responseBody = ByteBuffer()
    private var completed = false
    private let responseFallback: (@Sendable () -> CapturedResponse?)?

    init(head: HTTPRequestHead, body: ByteBuffer, promise: EventLoopPromise<(HTTPResponseHead, ByteBuffer)>,
         responseFallback: (@Sendable () -> CapturedResponse?)? = nil) {
        self.head = head
        self.body = body
        self.promise = promise
        self.responseFallback = responseFallback
    }

    func channelActive(context: ChannelHandlerContext) {
        context.write(wrapOutboundOut(.head(head)), promise: nil)
        if body.readableBytes > 0 {
            context.write(wrapOutboundOut(.body(.byteBuffer(body))), promise: nil)
        }
        context.writeAndFlush(wrapOutboundOut(.end(nil)), promise: nil)
    }

    func channelRead(context: ChannelHandlerContext, data: NIOAny) {
        guard !completed else { return }
        if let response = responseFallback?() {
            completed = true
            responseBody.clear()
            promise.fail(BufferedResponseSafetyRejection(response: response))
            context.close(promise: nil)
            return
        }
        switch unwrapInboundIn(data) {
        case .head(let head):
            responseHead = head
            responseBody = context.channel.allocator.buffer(capacity: 0)
        case .body(var chunk):
            responseBody.writeBuffer(&chunk)
        case .end:
            succeed(context: context)
        }
    }

    func errorCaught(context: ChannelHandlerContext, error: Error) {
        if !completed { completed = true; promise.fail(error) }
        context.close(promise: nil)
    }

    func channelInactive(context: ChannelHandlerContext) {
        if !completed {
            completed = true
            if let head = responseHead { promise.succeed((head, responseBody)) }
            else { promise.fail(ChannelError.eof) }
        }
    }

    private func succeed(context: ChannelHandlerContext) {
        guard !completed, let head = responseHead else { return }
        completed = true
        promise.succeed((head, responseBody))
        context.close(promise: nil)
    }
}
