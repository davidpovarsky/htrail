#if canImport(ScreenCaptureKit) && !PURELINE_REMOTE_BUILD
import CoreImage
import CoreMedia
import Foundation
import HTTrailCore
import ImageFilterCore
import ImageIO
import ScreenCaptureKit
import UIKit
import UniformTypeIdentifiers
import UserNotifications

/// Prototype: checks what is on the screen instead of the traffic, so it also
/// sees apps that reject the filter's certificate. Frames are classified in
/// memory on this device and dropped; nothing is recorded, saved or sent.
@available(iOS 27.0, *)
@MainActor
final class ScreenCheckController: NSObject, ObservableObject {
    enum Phase: Equatable { case idle, preparing, choosing, running, failed(Failure) }

    /// A plain explanation for the person, and the system's own text for diagnosis.
    struct Failure: Equatable { let message: String; let detail: String }

    static let shared = ScreenCheckController()

    @Published private(set) var phase: Phase = .idle
    @Published private(set) var session: ScreenCheckSession?
    @Published private(set) var elapsed: TimeInterval = 0
    @Published private(set) var batteryPerHour: Double?
    @Published private(set) var lastReasons: [String] = []
    /// What triggered the last finding, so a wrong one can be explained.
    @Published private(set) var lastFinding: String?
    @Published private(set) var usesBuiltInPolicy = false

    private let cover: any ScreenCheckCover = ScreenCheckCoverFactory.make()
    // A separate analyzer: the VPN extension has its own process and policy copy.
    private let analyzer = DirectImageSafetyAnalyzer()
    private let sampler = ScreenFrameSampler()
    private var stream: SCStream?
    private var ticker: Task<Void, Never>?
    private var batteryStart: Double = -1
    private var nextPart = 0

    var coversScreen: Bool { cover.coversScreen }

    func start() async {
        switch phase { case .idle, .failed: break; default: return }
        phase = .preparing
        let policy = PurelineScreenCheckPolicy.resolve(from: .shared)
        usesBuiltInPolicy = policy.usesBuiltIn
        let hash = (try? policy.configuration.contentHash()) ?? "screen-check"
        await analyzer.apply(configuration: policy.configuration, revisionHash: hash)
        do { try await cover.authorize() } catch {
            phase = Self.failure("The permission needed to start the screen check was not given.", error)
            return
        }
        // Load the models before asking for the screen, so the first measured
        // checks are not dominated by model loading.
        do { try await analyzer.prepareIfNeeded() } catch {
            phase = Self.failure("The image detection could not be loaded. Close Pureline, open it and try again.", error)
            return
        }
        guard phase == .preparing else { return }
        let picker = SCContentSharingPicker.shared
        picker.add(self)
        picker.isActive = true
        phase = .choosing
        picker.present(using: .display)
    }

    func stop() { finish(.idle) }

    private static func failure(_ message: String, _ error: any Error) -> Phase {
        .failed(Failure(message: PurelineL10n.text(message), detail: String(describing: error)))
    }

    private func finish(_ next: Phase) {
        ticker?.cancel(); ticker = nil
        let picker = SCContentSharingPicker.shared
        picker.remove(self)
        picker.isActive = false
        sampler.onFrame = nil
        if let stream { Task { try? await stream.stopCapture() } }
        stream = nil
        cover.hide()
        UIDevice.current.isBatteryMonitoringEnabled = false
        phase = next
    }

    private func begin(with filter: SCContentFilter) async {
        guard phase == .choosing else { return }
        let configuration = SCStreamConfiguration()
        let scale = CGFloat(filter.pointPixelScale)
        let size = CGSize(width: filter.contentRect.width * scale, height: filter.contentRect.height * scale)
        // The classifier decodes at most 2048 pixels on the long side.
        let ratio = min(1, 2_048 / max(size.width, size.height, 1))
        if size.width > 0, size.height > 0 {
            configuration.width = Int(size.width * ratio)
            configuration.height = Int(size.height * ratio)
        }
        // iOS offers neither a frame interval nor a pixel format setting, so the
        // sampler drops extra frames itself and accepts every format iOS may send.
        configuration.capturesAudio = false

        let created = SCStream(filter: filter, configuration: configuration, delegate: self)
        UIDevice.current.isBatteryMonitoringEnabled = true
        batteryStart = Double(UIDevice.current.batteryLevel)
        // The sampler already keeps the pace. A second limit here could discard
        // the last frame before the screen goes still, and none would follow.
        session = ScreenCheckSession(settings: .init(minimumInterval: 0, coversScreen: cover.coversScreen),
                                     startedAt: Self.now)
        elapsed = 0; batteryPerHour = nil; lastReasons = []; lastFinding = nil
        sampler.setReady(true)
        sampler.onFrame = { [weak self] frame in
            Task { @MainActor in await self?.handle(frame) }
        }
        do {
            try created.addStreamOutput(sampler, type: .screen, sampleHandlerQueue: sampler.queue)
            stream = created
            try await created.startCapture()
            guard stream === created else { return }
            phase = .running
            startTicker()
        } catch {
            finish(Self.failure("The screen could not be captured. Try again.", error))
        }
    }

    private func handle(_ frame: ScreenFrameSampler.Frame) async {
        defer { sampler.setReady(true) }
        // Pureline's own screens are not what this checks.
        guard phase == .running, UIApplication.shared.applicationState != .active,
              session?.begin(fingerprint: frame.fingerprint, at: Self.now) == true else { return }
        let started = session?.startedAt
        var (outcome, reasons) = await check(frame.image)
        var inDetail = false, complete = true
        // The models shrink a whole screen a lot, so people in small pictures can
        // disappear. Look at its parts more closely too. When a newer frame waits,
        // look at one part only, a different one each time, so that a moving
        // screen is neither held up nor left without a closer look.
        if outcome != .blocked {
            let parts = ScreenFrameSampler.parts(of: frame.image)
            for index in parts.indices {
                guard phase == .running, session?.startedAt == started else { return }
                if index > 0, sampler.hasNewerFrame { complete = false; break }
                let part = parts[nextPart % parts.count]
                nextPart += 1
                let closer = await check(part)
                if closer.outcome == .blocked { outcome = .blocked; inDetail = true; reasons = []; break }
                if closer.outcome == .incomplete { outcome = .incomplete; reasons = closer.reasons }
            }
        }
        // The run may have been stopped or restarted while the models worked.
        guard phase == .running, session?.startedAt == started else { return }
        lastReasons = reasons
        if session?.finish(outcome, inDetail: inDetail, complete: complete,
                           capturedAt: frame.capturedAt, at: Self.now) == .cover { cover.show() }
    }

    private func check(_ image: CGImage) async -> (outcome: ScreenCheckOutcome, reasons: [String]) {
        guard let data = await sampler.encode(image) else { return (.incomplete, ["frame-encoding"]) }
        do {
            let decision = try await analyzer.classify(imageData: data, mimeType: "image/jpeg")
            if decision.risk == "nudity" || decision.risk == "person-policy" {
                lastFinding = "\(decision.triggeredClass ?? decision.risk) \(decision.confidence.formatted(.percent.precision(.fractionLength(0)))), \(decision.personCount)"
                return (.blocked, [])
            }
            return decision.allowed ? (.clear, []) : (.incomplete, decision.coverage.reasons)
        } catch { return (.incomplete, [String(describing: error)]) }
    }

    private func startTicker() {
        ticker = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(1))
                guard !Task.isCancelled, let self, self.session != nil else { return }
                if self.session?.tick(at: Self.now) == .uncover { self.cover.hide() }
                self.elapsed = Self.now - (self.session?.startedAt ?? Self.now)
                self.batteryPerHour = ScreenCheckSession.batteryPerHour(
                    start: self.batteryStart, now: Double(UIDevice.current.batteryLevel), elapsed: self.elapsed)
            }
        }
    }

    private static var now: TimeInterval { ProcessInfo.processInfo.systemUptime }
}

@available(iOS 27.0, *)
extension ScreenCheckController: SCContentSharingPickerObserver, SCStreamDelegate {
    nonisolated func contentSharingPicker(_ picker: SCContentSharingPicker, didCancelFor stream: SCStream?) {
        Task { @MainActor in if self.phase == .choosing { self.finish(.idle) } }
    }

    nonisolated func contentSharingPicker(_ picker: SCContentSharingPicker, didUpdateWith filter: SCContentFilter, for stream: SCStream?) {
        Task { @MainActor in await self.begin(with: filter) }
    }

    nonisolated func contentSharingPickerStartDidFailWithError(_ error: any Error) {
        Task { @MainActor in
            self.finish(Self.failure("The screen sharing window could not be opened. Try again.", error))
        }
    }

    /// Also called when the system ends the capture, for example on lock.
    nonisolated func stream(_ stream: SCStream, didStopWithError error: any Error) {
        let stopped = ObjectIdentifier(stream)
        Task { @MainActor in
            guard let current = self.stream, ObjectIdentifier(current) == stopped else { return }
            self.finish(Self.failure("The screen check stopped, for example because the screen was locked. You can start it again.", error))
        }
    }
}

/// Receives frames on its own queue and hands over one at a time. While a check
/// runs it keeps only the newest frame and checks it next. That frame matters:
/// a still screen produces no more frames, so dropping it would leave whatever
/// the person stopped on unchecked.
@available(iOS 27.0, *)
final class ScreenFrameSampler: NSObject, SCStreamOutput, @unchecked Sendable {
    struct Frame: @unchecked Sendable {
        let image: CGImage
        let fingerprint: ScreenFingerprint
        let capturedAt: TimeInterval
    }

    let queue = DispatchQueue(label: "com.davidpovarsky.pureline.screen-check", qos: .userInitiated)
    private let lock = NSLock()
    private var ready = false
    private var waiting: Waiting?
    private var retryScheduled = false
    private var lastSample: TimeInterval = 0
    private var handler: (@Sendable (Frame) -> Void)?
    // Rendering on the CPU: iOS refuses GPU work from a background app.
    private let context = CIContext(options: [.useSoftwareRenderer: true, .cacheIntermediates: false])
    private static let minimumSampleInterval: TimeInterval = 0.4
    // Cells of about 40 pixels, so a changed thumbnail counts as a change.
    private static let gridSide = 48, samplesPerSide = 4

    private struct Waiting { let buffer: CVPixelBuffer; let capturedAt: TimeInterval }

    var onFrame: (@Sendable (Frame) -> Void)? {
        get { lock.withLock { handler } }
        set { lock.withLock { handler = newValue; if newValue == nil { waiting = nil } } }
    }

    var hasNewerFrame: Bool { lock.withLock { waiting != nil } }

    func setReady(_ value: Bool) {
        lock.withLock { ready = value }
        if value { queue.async { self.deliverWaiting() } }
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, let buffer = sampleBuffer.imageBuffer else { return }
        let now = ProcessInfo.processInfo.systemUptime
        lock.withLock { if handler != nil { waiting = Waiting(buffer: buffer, capturedAt: now) } }
        deliverWaiting()
    }

    /// Runs on `queue` only.
    private func deliverWaiting() {
        let now = ProcessInfo.processInfo.systemUptime
        var retryAfter: TimeInterval?
        let next: (Waiting, @Sendable (Frame) -> Void)? = lock.withLock {
            guard ready, let handler, let waiting else { return nil }
            let remaining = Self.minimumSampleInterval - (now - lastSample)
            if remaining > 0 {
                if !retryScheduled { retryScheduled = true; retryAfter = remaining }
                return nil
            }
            ready = false; lastSample = now; self.waiting = nil
            return (waiting, handler)
        }
        if let retryAfter {
            queue.asyncAfter(deadline: .now() + retryAfter) {
                self.lock.withLock { self.retryScheduled = false }
                self.deliverWaiting()
            }
        }
        guard let (frame, deliver) = next else { return }
        guard let fingerprint = Self.fingerprint(frame.buffer) else { setReady(true); return }
        let input = CIImage(cvPixelBuffer: frame.buffer)
        guard let image = context.createCGImage(input, from: input.extent) else { setReady(true); return }
        deliver(Frame(image: image, fingerprint: fingerprint, capturedAt: frame.capturedAt))
    }

    /// Four overlapping quarters, so a picture on a dividing line is whole in one.
    static func parts(of image: CGImage) -> [CGImage] {
        let width = CGFloat(image.width), height = CGFloat(image.height)
        let size = CGSize(width: (width * 0.6).rounded(), height: (height * 0.6).rounded())
        return [CGPoint(x: 0, y: 0), CGPoint(x: width - size.width, y: 0),
                CGPoint(x: 0, y: height - size.height), CGPoint(x: width - size.width, y: height - size.height)]
            .compactMap { image.cropping(to: CGRect(origin: $0, size: size)) }
    }

    func encode(_ image: CGImage) async -> Data? {
        await withCheckedContinuation { continuation in
            queue.async {
                let data = NSMutableData()
                guard let destination = CGImageDestinationCreateWithData(data, UTType.jpeg.identifier as CFString, 1, nil) else {
                    continuation.resume(returning: nil); return
                }
                CGImageDestinationAddImage(destination, image,
                    [kCGImageDestinationLossyCompressionQuality: 0.9] as CFDictionary)
                continuation.resume(returning: CGImageDestinationFinalize(destination) ? data as Data : nil)
            }
        }
    }

    /// Average brightness of each grid cell, sampled sparsely. Green stands in
    /// for brightness in BGRA; YCbCr frames carry it in their first plane.
    private static func fingerprint(_ buffer: CVPixelBuffer) -> ScreenFingerprint? {
        let pixelBytes: Int, sampleOffset: Int
        switch CVPixelBufferGetPixelFormatType(buffer) {
        case kCVPixelFormatType_32BGRA: (pixelBytes, sampleOffset) = (4, 1)
        case kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange,
             kCVPixelFormatType_420YpCbCr8BiPlanarFullRange: (pixelBytes, sampleOffset) = (1, 0)
        // 10 bits in a little-endian 16-bit word: the second byte is the high one.
        case kCVPixelFormatType_420YpCbCr10BiPlanarVideoRange: (pixelBytes, sampleOffset) = (2, 1)
        default: return nil
        }
        guard CVPixelBufferLockBaseAddress(buffer, .readOnly) == kCVReturnSuccess else { return nil }
        defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }
        let planar = CVPixelBufferIsPlanar(buffer)
        guard let base = planar ? CVPixelBufferGetBaseAddressOfPlane(buffer, 0)
                                : CVPixelBufferGetBaseAddress(buffer) else { return nil }
        let width = CVPixelBufferGetWidth(buffer), height = CVPixelBufferGetHeight(buffer)
        let stride = planar ? CVPixelBufferGetBytesPerRowOfPlane(buffer, 0) : CVPixelBufferGetBytesPerRow(buffer)
        guard width >= gridSide * samplesPerSide, height >= gridSide * samplesPerSide else { return nil }
        let bytes = base.assumingMemoryBound(to: UInt8.self)
        var cells: [UInt8] = []
        cells.reserveCapacity(gridSide * gridSide)
        for row in 0..<gridSide {
            for column in 0..<gridSide {
                var total = 0
                for y in 0..<samplesPerSide {
                    for x in 0..<samplesPerSide {
                        let py = (row * samplesPerSide + y) * height / (gridSide * samplesPerSide)
                        let px = (column * samplesPerSide + x) * width / (gridSide * samplesPerSide)
                        total += Int(bytes[py * stride + px * pixelBytes + sampleOffset])
                    }
                }
                cells.append(UInt8(total / (samplesPerSide * samplesPerSide)))
            }
        }
        return ScreenFingerprint(cells: cells)
    }
}
#endif
