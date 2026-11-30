import Foundation
import NIOCore
import NIOHTTP1
import NIOTLS

/// Closes the channel when an `IdleStateHandler` reports inactivity. Used on
/// upstream connections so an origin that accepts the socket but never (or no
/// longer) sends data is torn down instead of hanging the client forever.
final class IdleCloseHandler: ChannelInboundHandler {
    typealias InboundIn = NIOAny
    private let host: String?
    private let events: (@Sendable (ProxyRuntimeEvent) -> Void)?
    init(host: String? = nil, events: (@Sendable (ProxyRuntimeEvent) -> Void)? = nil) {
        self.host = host; self.events = events
    }

    func userInboundEventTriggered(context: ChannelHandlerContext, event: Any) {
        if event is IdleStateHandler.IdleStateEvent {
            events?(ProxyRuntimeEvent(kind: .upstreamReadTimeout, host: host, detail: "upstream read idle timeout"))
            context.close(promise: nil)
        } else {
            context.fireUserInboundEventTriggered(event)
        }
    }
}

/// Relays an upstream HTTP response straight back to the client channel **without
/// buffering the whole body**. This bounds memory — essential inside the iOS
/// Packet Tunnel extension's hard ~50 MB limit, where buffering a large download
/// gets the extension jetsam-killed (which looks like the VPN "flapping").
///
/// - Body bytes are forwarded chunk-by-chunk to the client as they arrive.
/// - Only up to `captureCap` bytes are retained for the recorded ``Flow``; beyond
///   that the captured body is flagged `bodyTruncated` (the client still gets
///   every byte).
/// - Backpressure: the upstream channel runs with `autoRead` off and each next
///   read is gated on the client write completing, so at most ~one socket read is
///   in flight regardless of how fast the origin pushes or how slow the client
///   drains.
///
/// Lives on the **upstream** channel. All client I/O goes through the thread-safe
/// `Channel` API (never the client's handler context), so crossing event loops is
/// safe.
final class StreamingProxyHandler: ChannelInboundHandler, RemovableChannelHandler {
    typealias InboundIn = HTTPClientResponsePart
    typealias OutboundOut = HTTPClientRequestPart

    private let clientChannel: Channel
    private let requestHead: HTTPRequestHead
    private let requestBody: ByteBuffer
    private let captured: CapturedRequest
    private let capturedRequestProvider: (() -> CapturedRequest)?
    private let completeRequestOnActive: Bool
    private let responseInspectionPolicy: StreamingResponseInspectionPolicy?
    private let responseDispositionPolicy: StreamingResponseDispositionPolicy?
    private let responseFallbackPolicy: StreamingResponseFallbackPolicy?
    private let responseInspector: StreamingResponseInspector?
    private let responseObserver: StreamingResponseObserver?
    private let targetHost: String?
    private let targetUsesTLS: Bool
    private let runtimeEventHandler: (@Sendable (ProxyRuntimeEvent) -> Void)?
    private let upstreamTarget: UpstreamTarget?
    private let upstreamPool: UpstreamConnectionPool?
    private let flowID: UUID
    private let startedAt: Date
    private let secure: Bool
    private let keepAlive: Bool
    private let captureCap: Int
    private let sink: FlowSink
    private let isHeadRequest: Bool

    private var status: HTTPResponseStatus = .ok
    private var version: HTTPVersion = .http1_1
    private var capturedHeaders: [HeaderPair] = []
    private var captureBuffer = Data()
    private var capturedBytes = 0
    private var truncated = false
    private var headSent = false
    private var completed = false
    private var lastWrite: EventLoopFuture<Void>?
    private var inspectionLimit: Int?
    private var inspectionFailureResponse: CapturedResponse?
    private var inspectionBuffer = Data()
    private var imagePrefix: RequiredImagePrefix?
    private var prefixFailureResponse: CapturedResponse?
    private var prefixNonImageHeaders: [HeaderPair] = []
    private var prefixRequiresImage = false
    private var prefixDeadline: Scheduled<Void>?
    private var prefixIsDecodingImage = false
    private var requiredAtHead = false
    private var nonImagePrefixVerified = false
    private var upstreamHead: HTTPResponseHead?
    private var requestSent = false
    private var responseBytes = 0
    private var responseEnded = false
    private var reused = false
    private let requestStarted = DispatchTime.now().uptimeNanoseconds

    init(clientChannel: Channel, requestHead: HTTPRequestHead, requestBody: ByteBuffer,
         captured: CapturedRequest, flowID: UUID, startedAt: Date, secure: Bool,
         keepAlive: Bool, captureCap: Int, sink: FlowSink,
         completeRequestOnActive: Bool = true,
         capturedRequestProvider: (() -> CapturedRequest)? = nil,
         responseInspectionPolicy: StreamingResponseInspectionPolicy? = nil,
         responseDispositionPolicy: StreamingResponseDispositionPolicy? = nil,
         responseFallbackPolicy: StreamingResponseFallbackPolicy? = nil,
         responseInspector: StreamingResponseInspector? = nil,
         responseObserver: StreamingResponseObserver? = nil,
         targetHost: String? = nil, targetUsesTLS: Bool = false,
         runtimeEventHandler: (@Sendable (ProxyRuntimeEvent) -> Void)? = nil,
         upstreamTarget: UpstreamTarget? = nil, upstreamPool: UpstreamConnectionPool? = nil) {
        self.clientChannel = clientChannel
        self.requestHead = requestHead
        self.requestBody = requestBody
        self.captured = captured
        self.capturedRequestProvider = capturedRequestProvider
        self.completeRequestOnActive = completeRequestOnActive
        self.responseInspectionPolicy = responseInspectionPolicy
        self.responseDispositionPolicy = responseDispositionPolicy
        self.responseFallbackPolicy = responseFallbackPolicy
        self.responseInspector = responseInspector
        self.responseObserver = responseObserver
        self.targetHost = targetHost
        self.targetUsesTLS = targetUsesTLS
        self.runtimeEventHandler = runtimeEventHandler
        self.upstreamTarget = upstreamTarget
        self.upstreamPool = upstreamPool
        self.flowID = flowID
        self.startedAt = startedAt
        self.secure = secure
        self.keepAlive = keepAlive
        self.captureCap = captureCap
        self.sink = sink
        self.isHeadRequest = captured.method.caseInsensitiveCompare("HEAD") == .orderedSame
    }

    func handlerAdded(context: ChannelHandlerContext) {
        clientChannel.closeFuture.hop(to: context.eventLoop).whenComplete { [weak self] _ in
            guard let self, !self.completed else { return }
            self.finish(context: context, success: false)
        }
        if context.channel.isActive { sendRequest(context: context) }
    }

    func handlerRemoved(context: ChannelHandlerContext) { clearPrefix() }

    func channelActive(context: ChannelHandlerContext) { sendRequest(context: context) }

    func markReused() { reused = true }

    private func sendRequest(context: ChannelHandlerContext) {
        guard !requestSent else { return }
        requestSent = true
        var outboundHead = requestHead
        let request = capturedRequestProvider?() ?? captured
        if responseFallbackPolicy?(request, .inspectionUnavailable) != nil {
            let headers = outboundHead.headers.map { HeaderPair(name: $0.name, value: $0.value) }
            outboundHead.headers.replaceOrAdd(name: "Accept-Encoding", value: RequiredImageAcceptEncoding.supported(headers))
        }
        context.write(wrapOutboundOut(.head(outboundHead)), promise: nil)
        if requestBody.readableBytes > 0 {
            context.write(wrapOutboundOut(.body(.byteBuffer(requestBody))), promise: nil)
        }
        if completeRequestOnActive {
            context.writeAndFlush(wrapOutboundOut(.end(nil)), promise: nil)
        } else {
            context.flush()
        }
        // autoRead is off (set on the bootstrap); start the response read loop.
        context.read()
    }

    func channelRead(context: ChannelHandlerContext, data: NIOAny) {
        guard !completed else { return }
        switch unwrapInboundIn(data) {
        case .head(let head):
            status = head.status
            version = head.version
            capturedHeaders = head.headers.map { HeaderPair(name: $0.name, value: $0.value) }
            upstreamHead = head
            runtimeEventHandler?(ProxyRuntimeEvent(kind: .upstreamTiming, host: targetHost,
                detail: "ttfbMs=\((DispatchTime.now().uptimeNanoseconds - requestStarted) / 1_000_000) protocol=http/1.1 reused=\(reused)"))
            if head.status.code >= 400 {
                runtimeEventHandler?(ProxyRuntimeEvent(
                    kind: .originHTTPStatus, host: targetHost,
                    detail: head.status.reasonPhrase, statusCode: Int(head.status.code)
                ))
            }
            let metadata = StreamingResponseMetadata(
                statusCode: Int(head.status.code), reasonPhrase: head.status.reasonPhrase,
                httpVersion: "HTTP/\(head.version.major).\(head.version.minor)", headers: capturedHeaders
            )
            let request = capturedRequestProvider?() ?? captured
            requiredAtHead = responseFallbackPolicy?(request, .inspectionUnavailable) != nil
            let disposition: StreamingResponseDisposition
            if let policy = responseDispositionPolicy { disposition = policy(request, metadata) }
            else if let limit = responseInspectionPolicy?(request, metadata) { disposition = .inspect(maximumBytes: limit) }
            else { disposition = .stream }
            switch disposition {
            case .stream:
                sendHead(head)
            case .streamAppendingHeaders(let additions):
                var clientHead = head
                for header in additions {
                    clientHead.headers.add(name: header.name, value: header.value)
                }
                capturedHeaders = clientHead.headers.map { HeaderPair(name: $0.name, value: $0.value) }
                // Keep upstreamHead unchanged for origin framing/reuse checks.
                // The next body part follows the normal bounded streaming path.
                sendHead(clientHead)
            case .probeImage(let fallback, let additions, let requiresImage):
                if isHeadRequest || head.status.code == 204 || head.status.code == 304 || (100..<200).contains(Int(head.status.code)) {
                    var clientHead = head
                    for header in additions { clientHead.headers.add(name: header.name, value: header.value) }
                    sendHead(clientHead)
                } else {
                    prefixFailureResponse = fallback; prefixNonImageHeaders = additions; prefixRequiresImage = requiresImage
                    do {
                        imagePrefix = try RequiredImagePrefix(headers: capturedHeaders)
                        prefixDeadline = context.eventLoop.scheduleTask(in: .seconds(18)) { [weak self] in
                            guard let self, self.imagePrefix != nil, !self.prefixIsDecodingImage, !self.completed else { return }
                            self.failPrefix(RequiredImagePrefixFailure.deadline, context: context)
                        }
                    } catch { failPrefix(error, context: context) }
                }
            case .respond(let response):
                finishReplacement(response, context: context)
            case .inspect(let limit, let failureResponse):
                if isHeadRequest || head.status.code == 204 || head.status.code == 304 {
                    sendHead(head)
                } else if limit > 0, responseInspector != nil {
                    inspectionLimit = limit
                    inspectionFailureResponse = failureResponse
                    inspectionBuffer.reserveCapacity(min(limit, 512 * 1024))
                } else if let failureResponse = failureResponse ?? responseFallbackPolicy?(request, .inspectionUnavailable) {
                    finishReplacement(failureResponse, context: context)
                } else {
                    sendHead(head)
                }
            }

        case .body(var chunk):
            responseBytes += chunk.readableBytes
            if headSent, !requiredAtHead, !nonImagePrefixVerified,
               responseFallbackPolicy?(capturedRequestProvider?() ?? captured, .inspectionIncomplete) != nil {
                // Bytes sent while OFF cannot be recalled. Once ON, do not
                // continue a body whose prefix was never checked.
                finish(context: context, success: false); return
            }
            if imagePrefix != nil && !prefixIsDecodingImage {
                resolvePrefix(chunk: &chunk, final: false, context: context)
                if completed || (imagePrefix != nil && !prefixIsDecodingImage) { return }
            }
            if let limit = inspectionLimit, prefixIsDecodingImage, let imagePrefix {
                do {
                    let bytes = Data(chunk.readBytes(length: chunk.readableBytes) ?? [])
                    inspectionBuffer.append(try imagePrefix.appendImage(bytes, remainingOutputBytes: limit - inspectionBuffer.count))
                } catch { failPrefix(error, context: context) }
                return
            }
            if let limit = inspectionLimit {
                if chunk.readableBytes <= limit - inspectionBuffer.count {
                    if let bytes = chunk.readBytes(length: chunk.readableBytes) { inspectionBuffer.append(contentsOf: bytes) }
                    break
                }
                if let failureResponse = inspectionFailureResponse ?? responseFallbackPolicy?(capturedRequestProvider?() ?? captured, .inspectionIncomplete) {
                    finishReplacement(failureResponse, context: context)
                    return
                }
                // Legacy/explicit fail-open: release the prefix at the cap.
                inspectionLimit = nil
                if let head = upstreamHead { sendHead(head) }
                if !inspectionBuffer.isEmpty {
                    captureInspectionPrefix()
                    var prefix = clientChannel.allocator.buffer(capacity: inspectionBuffer.count)
                    prefix.writeBytes(inspectionBuffer)
                    lastWrite = clientChannel.write(NIOAny(HTTPServerResponsePart.body(.byteBuffer(prefix))))
                    inspectionBuffer.removeAll(keepingCapacity: false)
                }
            }
            let available = chunk.readableBytes
            if capturedBytes < captureCap, available > 0 {
                let room = captureCap - capturedBytes
                let take = min(room, available)
                if let bytes = chunk.getBytes(at: chunk.readerIndex, length: take) {
                    captureBuffer.append(contentsOf: bytes)
                }
                if available > room { truncated = true }
            } else if available > 0 {
                truncated = true
            }
            capturedBytes += available
            lastWrite = clientChannel.write(NIOAny(HTTPServerResponsePart.body(.byteBuffer(chunk))))

        case .end:
            responseEnded = true
            if imagePrefix != nil && !prefixIsDecodingImage {
                var empty = context.channel.allocator.buffer(capacity: 0)
                resolvePrefix(chunk: &empty, final: true, context: context)
                if completed { return }
            }
            if prefixIsDecodingImage, let imagePrefix, let limit = inspectionLimit {
                do { inspectionBuffer.append(try imagePrefix.finishImage(remainingOutputBytes: limit - inspectionBuffer.count)) }
                catch { failPrefix(error, context: context); return }
            }
            if inspectionLimit != nil { finishInspection(context: context) }
            else { finish(context: context, success: true) }
        }
    }

    private func resolvePrefix(chunk: inout ByteBuffer, final: Bool, context: ChannelHandlerContext) {
        guard let prefix = imagePrefix, let originalHead = upstreamHead else { return }
        do {
            repeat {
                let count = min(chunk.readableBytes, min(4096, prefix.remainingEncodedBytes))
                let input = Data(chunk.readBytes(length: count) ?? [])
                let result = try prefix.append(input, final: final && chunk.readableBytes == 0)
                switch result {
                case .pending:
                    if chunk.readableBytes == 0 { return }
                case .nonImage:
                    guard !prefixRequiresImage else {
                        failPrefix(RequiredImagePrefixFailure.undecidedLimit, context: context); return
                    }
                    let bytes = prefix.takeNonImageBytes()
                    var head = originalHead
                    for field in prefixNonImageHeaders { head.headers.add(name: field.name, value: field.value) }
                    capturedHeaders = head.headers.map { HeaderPair(name: $0.name, value: $0.value) }
                    clearPrefix(); nonImagePrefixVerified = true
                    sendHead(head); forwardPrefix(bytes)
                    return
                case .image(let mime):
                    prefixDeadline?.cancel(); prefixDeadline = nil
                    let request = capturedRequestProvider?() ?? captured
                    let headers = RequiredImagePrefix.inspectionHeaders(capturedHeaders, mime: mime)
                    let metadata = StreamingResponseMetadata(statusCode: Int(status.code), reasonPhrase: status.reasonPhrase,
                        httpVersion: "HTTP/\(version.major).\(version.minor)", headers: headers)
                    let disposition = responseDispositionPolicy?(request, metadata)
                        ?? .respond(prefixFailureResponse!)
                    switch disposition {
                    case .respond(let response): finishReplacement(response, context: context)
                    case .inspect(let limit, let failure):
                        guard limit > 0, responseInspector != nil else {
                            failPrefix(RequiredImagePrefixFailure.imageSize, context: context); return
                        }
                        inspectionLimit = limit
                        inspectionFailureResponse = failure ?? prefixFailureResponse
                        capturedHeaders = headers
                        inspectionBuffer = try prefix.startImage(maximumBytes: limit)
                        prefixIsDecodingImage = true
                    case .stream, .streamAppendingHeaders, .probeImage:
                        if responseFallbackPolicy?(request, .inspectionUnavailable) == nil {
                            // The explicit product OFF state can stop filtering
                            // while this prefix is in flight. Preserve bytes.
                            let bytes = prefix.takeOriginalBytes()
                            clearPrefix(); requiredAtHead = false
                            sendHead(originalHead); forwardPrefix(bytes)
                        } else {
                            failPrefix(RequiredImagePrefixFailure.undecidedLimit, context: context)
                        }
                    }
                    return
                }
            } while !completed
        } catch { failPrefix(error, context: context) }
    }

    private func forwardPrefix(_ bytes: Data) {
        guard !bytes.isEmpty else { return }
        let room = max(0, captureCap - capturedBytes)
        captureBuffer.append(bytes.prefix(room)); capturedBytes += bytes.count
        if bytes.count > room { truncated = true }
        var buffer = clientChannel.allocator.buffer(capacity: bytes.count)
        buffer.writeBytes(bytes)
        lastWrite = clientChannel.write(NIOAny(HTTPServerResponsePart.body(.byteBuffer(buffer))))
    }

    private func failPrefix(_ error: Error, context: ChannelHandlerContext) {
        let cause: StreamingResponseSafetyFailure
        switch error as? RequiredImagePrefixFailure {
        case .capacity: cause = .prefixCapacity
        case .deadline: cause = .prefixDeadline
        case .unsupportedEncoding, .invalidEncoding, .incompleteEncoding: cause = .prefixEncoding
        default: cause = .prefixLimit
        }
        let currentFallback = responseFallbackPolicy?(capturedRequestProvider?() ?? captured, cause)
        guard let response = inspectionFailureResponse ?? prefixFailureResponse ?? currentFallback else {
            clearPrefix(); finish(context: context, success: false); return
        }
        finishReplacement(response, context: context)
    }

    private func clearPrefix() {
        prefixDeadline?.cancel(); prefixDeadline = nil
        imagePrefix?.release(); imagePrefix = nil
        prefixNonImageHeaders = []; prefixIsDecodingImage = false; prefixRequiresImage = false
    }

    func channelReadComplete(context: ChannelHandlerContext) {
        clientChannel.flush()
        guard !completed else { return }
        // Gate the next upstream read on the client accepting what we just wrote.
        // If the client is slow/backpressured the write future stays pending, so
        // we stop pulling from the origin — memory stays bounded.
        let loop = context.eventLoop
        if let lastWrite {
            lastWrite.hop(to: loop).whenComplete { [weak self] result in
                guard let self, !self.completed else { return }
                if case .failure = result {
                    self.finish(context: context, success: false)
                } else {
                    context.read()
                }
            }
        } else {
            context.read()
        }
    }

    func errorCaught(context: ChannelHandlerContext, error: Error) {
        if isUncleanShutdown(error), framingComplete {
            runtimeEventHandler?(ProxyRuntimeEvent(kind: .benignTLSPeerClose, host: targetHost,
                                                    detail: "complete response followed by uncleanShutdown"))
            finish(context: context, success: true)
            return
        }
        runtimeEventHandler?(ProxyFailureClassifier.event(error: error, host: targetHost, tls: targetUsesTLS))
        finish(context: context, success: false)
    }

    func channelInactive(context: ChannelHandlerContext) {
        // A clean close after the head (HTTP/1.0 / close-delimited bodies) is a
        // successful completion; a close before any head is an upstream failure.
        finish(context: context, success: framingComplete)
    }

    // MARK: - Finalisation

    private func finish(context: ChannelHandlerContext, success: Bool) {
        guard !completed else { return }
        if imagePrefix != nil && !prefixIsDecodingImage {
            failPrefix(RequiredImagePrefixFailure.incompleteEncoding, context: context); return
        }
        if inspectionLimit != nil {
            if success {
                if prefixIsDecodingImage, let imagePrefix, let limit = inspectionLimit {
                    do { inspectionBuffer.append(try imagePrefix.finishImage(remainingOutputBytes: limit - inspectionBuffer.count)) }
                    catch { failPrefix(error, context: context); return }
                }
                finishInspection(context: context); return
            }
            if let failureResponse = inspectionFailureResponse ?? responseFallbackPolicy?(capturedRequestProvider?() ?? captured, .inspectionIncomplete) {
                finishReplacement(failureResponse, context: context)
                return
            }
        }
        completed = true

        if success && headSent {
            let clientKeepAlive = keepAlive
            recordFlow(failed: false, error: nil)
            finishUpstream(context: context, reusable: responseEnded) { [clientChannel] in
                let endFuture = clientChannel.writeAndFlush(NIOAny(HTTPServerResponsePart.end(nil)))
                if !clientKeepAlive {
                    endFuture.whenComplete { [clientChannel] _ in clientChannel.close(promise: nil) }
                }
            }
            return
        } else if headSent {
            // Failure mid-stream: we already committed a response head, so we
            // can't synthesise an error status — just drop the client connection
            // and record what we captured as a failed flow.
            clientChannel.close(promise: nil)
            recordFlow(failed: true, error: "Upstream stream interrupted")
        } else {
            // Upstream died before sending any response: tell the client 502.
            sendBadGateway()
            recordFlow(failed: true, error: "Upstream did not respond")
        }
        finishUpstream(context: context, reusable: false)
    }

    private func finishInspection(context: ChannelHandlerContext) {
        guard !completed, let head = upstreamHead, let inspector = responseInspector else {
            finish(context: context, success: true); return
        }
        completed = true
        inspectionLimit = nil
        clearPrefix()
        let original = CapturedResponse(
            statusCode: Int(head.status.code), reasonPhrase: head.status.reasonPhrase,
            httpVersion: "HTTP/\(head.version.major).\(head.version.minor)",
            headers: capturedHeaders.filter { $0.name.caseInsensitiveCompare("Content-Length") != .orderedSame },
            body: inspectionBuffer, timestamp: Date()
        )
        let request = capturedRequestProvider?() ?? captured
        let upstreamChannel = context.channel
        let failureResponse = inspectionFailureResponse
        let reusable = responseEnded
        inspectionBuffer.removeAll(keepingCapacity: false)
        Task {
            let output: CapturedResponse
            do { output = try await inspector(request, original) ?? failureResponse ?? self.responseFallbackPolicy?(request, .inspectionUnavailable) ?? original }
            catch { output = failureResponse ?? self.responseFallbackPolicy?(request, .inspectionFailed) ?? original }
            self.sink.record(Flow(id: self.flowID, request: request, response: self.captureVersion(output),
                                  state: .completed, startedAt: self.startedAt, endedAt: Date(), secure: self.secure))
            self.responseObserver?(request, self.captureVersion(output))
            self.finishUpstream(channel: upstreamChannel, reusable: reusable) {
                self.sendInspected(output)
            }
        }
    }

    /// Discard an origin whose body was not fully consumed. Returning that
    /// channel to the pool could mix the unread bytes into a later response.
    private func finishReplacement(_ response: CapturedResponse, context: ChannelHandlerContext) {
        guard !completed else { return }
        completed = true
        inspectionLimit = nil
        clearPrefix()
        inspectionBuffer.removeAll(keepingCapacity: false)
        let request = capturedRequestProvider?() ?? captured
        let preview = captureVersion(response)
        sink.record(Flow(id: flowID, request: request, response: preview,
                         state: .completed, startedAt: startedAt, endedAt: Date(), secure: secure))
        responseObserver?(request, preview)
        finishUpstream(context: context, reusable: false) { self.sendInspected(response) }
    }

    private var framingComplete: Bool {
        guard let head = upstreamHead else { return false }
        if responseEnded { return true }
        if isHeadRequest || head.status.code == 204 || head.status.code == 304 || (100..<200).contains(Int(head.status.code)) { return true }
        if let value = head.headers.first(name: "Content-Length"), let expected = Int(value) { return responseBytes == expected }
        return !head.isKeepAlive // close-delimited HTTP/1.x body completes at peer close
    }

    private func finishUpstream(context: ChannelHandlerContext, reusable: Bool,
                                completion: @escaping () -> Void = {}) {
        finishUpstream(channel: context.channel, reusable: reusable, completion: completion)
    }

    private func finishUpstream(channel: Channel, reusable: Bool,
                                completion: @escaping () -> Void = {}) {
        let elapsed = (DispatchTime.now().uptimeNanoseconds - requestStarted) / 1_000_000
        runtimeEventHandler?(ProxyRuntimeEvent(kind: .upstreamTiming, host: targetHost,
                                               detail: "totalMs=\(elapsed) bytes=\(responseBytes) protocol=http/1.1 reused=\(reused)"))
        guard reusable, let pool = upstreamPool, let target = upstreamTarget,
              responseAllowsReuse else {
            if let pool = upstreamPool, let target = upstreamTarget {
                let reason = responseAllowsReuse ? "response-not-reusable" : "origin-connection-close"
                pool.discard(channel, target: target, reason: reason, events: runtimeEventHandler)
            } else { channel.close(promise: nil) }
            completion()
            return
        }
        channel.pipeline.removeHandler(self).whenComplete { result in
            channel.eventLoop.execute {
                switch result {
                case .success: pool.release(channel, target: target, events: self.runtimeEventHandler)
                case .failure: pool.discard(channel, target: target, reason: "handler-removal-failure", events: self.runtimeEventHandler)
                }
                completion()
            }
        }
    }

    private var responseAllowsReuse: Bool {
        guard let head = upstreamHead else { return false }
        return permitsPersistentConnection(version: head.version, headers: head.headers)
    }

    private func permitsPersistentConnection(version: HTTPVersion, headers: HTTPHeaders) -> Bool {
        let connectionTokens = headers[canonicalForm: "connection"].map { $0.lowercased() }
        if connectionTokens.contains("close") { return false }
        if version.major > 1 || (version.major == 1 && version.minor >= 1) { return true }
        return connectionTokens.contains("keep-alive")
    }

    private func isUncleanShutdown(_ error: Error) -> Bool {
        String(describing: error).localizedCaseInsensitiveContains("uncleanShutdown")
    }

    private func sendHead(_ head: HTTPResponseHead) {
        guard !headSent else { return }
        lastWrite = clientChannel.write(NIOAny(HTTPServerResponsePart.head(makeClientHead(from: head))))
        headSent = true
    }

    private func sendInspected(_ response: CapturedResponse) {
        var headers = HTTPHeaders()
        for header in response.headers
        where header.name.caseInsensitiveCompare("Transfer-Encoding") != .orderedSame
            && header.name.caseInsensitiveCompare("Content-Length") != .orderedSame
            && header.name.caseInsensitiveCompare("Connection") != .orderedSame {
            headers.add(name: header.name, value: header.value)
        }
        headers.replaceOrAdd(name: "Content-Length", value: String(response.body.count))
        headers.replaceOrAdd(name: "Connection", value: keepAlive ? "keep-alive" : "close")
        let status = HTTPResponseStatus(statusCode: response.statusCode, reasonPhrase: response.reasonPhrase)
        clientChannel.write(NIOAny(HTTPServerResponsePart.head(HTTPResponseHead(version: .http1_1, status: status, headers: headers))), promise: nil)
        if !isHeadRequest && response.statusCode != 204 && response.statusCode != 304 && !response.body.isEmpty {
            var body = clientChannel.allocator.buffer(capacity: response.body.count); body.writeBytes(response.body)
            clientChannel.write(NIOAny(HTTPServerResponsePart.body(.byteBuffer(body))), promise: nil)
        }
        let end = clientChannel.writeAndFlush(NIOAny(HTTPServerResponsePart.end(nil)))
        if !keepAlive { end.whenComplete { [clientChannel] _ in clientChannel.close(promise: nil) } }
    }

    private func captureInspectionPrefix() {
        let room = max(0, captureCap - captureBuffer.count)
        if room > 0 { captureBuffer.append(inspectionBuffer.prefix(room)) }
        capturedBytes += inspectionBuffer.count
        if inspectionBuffer.count > room { truncated = true }
    }

    private func captureVersion(_ response: CapturedResponse) -> CapturedResponse {
        guard response.body.count > captureCap else { return response }
        var result = response
        result.body = Data(response.body.prefix(captureCap)); result.bodyTruncated = true
        return result
    }

    private func recordFlow(failed: Bool, error: String?) {
        let response: CapturedResponse? = headSent ? CapturedResponse(
            statusCode: Int(status.code), reasonPhrase: status.reasonPhrase,
            httpVersion: "HTTP/\(version.major).\(version.minor)",
            headers: capturedHeaders, body: captureBuffer, timestamp: Date(),
            bodyTruncated: truncated ? true : nil
        ) : nil
        let request = capturedRequestProvider?() ?? captured
        sink.record(Flow(id: flowID, request: request, response: response,
                         state: failed ? .failed : .completed, error: error,
                         startedAt: startedAt, endedAt: Date(), secure: secure))
        if let response { responseObserver?(request, response) }
    }

    private func sendBadGateway() {
        let message = "Upstream error"
        var headers = HTTPHeaders()
        headers.add(name: "Content-Type", value: "text/plain; charset=utf-8")
        headers.add(name: "Content-Length", value: "\(message.utf8.count)")
        headers.add(name: "Connection", value: "close")
        let head = HTTPResponseHead(version: .http1_1, status: .badGateway, headers: headers)
        clientChannel.write(NIOAny(HTTPServerResponsePart.head(head)), promise: nil)
        var buffer = clientChannel.allocator.buffer(capacity: message.utf8.count)
        buffer.writeString(message)
        clientChannel.write(NIOAny(HTTPServerResponsePart.body(.byteBuffer(buffer))), promise: nil)
        let endFuture = clientChannel.writeAndFlush(NIOAny(HTTPServerResponsePart.end(nil)))
        endFuture.whenComplete { [clientChannel] _ in clientChannel.close(promise: nil) }
    }

    /// Re-frame the response head for the client: drop hop-by-hop headers and pick
    /// a framing the client can trust. Keep an explicit Content-Length when the
    /// origin gave one (we forward the exact same bytes); otherwise stream with
    /// chunked transfer-encoding. Bodyless responses keep their headers as-is.
    private func makeClientHead(from upstream: HTTPResponseHead) -> HTTPResponseHead {
        let bodyless = isHeadRequest || status.code == 204 || status.code == 304 || (100..<200).contains(Int(status.code))
        var headers = HTTPHeaders()
        for header in upstream.headers
        where header.name.caseInsensitiveCompare("Transfer-Encoding") != .orderedSame
            && header.name.caseInsensitiveCompare("Connection") != .orderedSame
            && header.name.caseInsensitiveCompare("Proxy-Connection") != .orderedSame
            && header.name.caseInsensitiveCompare("Keep-Alive") != .orderedSame {
            headers.add(name: header.name, value: header.value)
        }
        if !bodyless {
            if upstream.headers.first(name: "Content-Length") == nil {
                headers.replaceOrAdd(name: "Transfer-Encoding", value: "chunked")
            }
        }
        headers.replaceOrAdd(name: "Connection", value: keepAlive ? "keep-alive" : "close")
        return HTTPResponseHead(version: .http1_1, status: status, headers: headers)
    }
}

final class UpstreamTLSHandshakeTimingHandler: ChannelInboundHandler, RemovableChannelHandler {
    typealias InboundIn = NIOAny
    private let host: String
    private let started: UInt64
    private let events: (@Sendable (ProxyRuntimeEvent) -> Void)?
    init(host: String, started: UInt64, events: (@Sendable (ProxyRuntimeEvent) -> Void)?) {
        self.host = host; self.started = started; self.events = events
    }
    func userInboundEventTriggered(context: ChannelHandlerContext, event: Any) {
        if case TLSUserEvent.handshakeCompleted = event {
            events?(ProxyRuntimeEvent(kind: .upstreamTiming, host: host,
                                     detail: "tlsHandshakeMs=\((DispatchTime.now().uptimeNanoseconds - started) / 1_000_000)"))
            context.pipeline.removeHandler(self, promise: nil)
        }
        context.fireUserInboundEventTriggered(event)
    }
}
