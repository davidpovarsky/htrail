import Foundation

/// Outcome of checking one captured screen frame.
public enum ScreenCheckOutcome: String, Codable, Equatable, Sendable {
    case clear
    case blocked
    /// The classifier could not finish. Counted separately: treating it as a
    /// finding would cover the screen for reasons unrelated to its content.
    case incomplete
}

public enum ScreenCheckAction: Equatable, Sendable { case none, cover, uncover }

/// Pure decision and measurement state for one screen-check run. All times are
/// monotonic seconds supplied by the caller, so the rules are testable without
/// a screen, a model or a device. No image content is ever stored.
public struct ScreenCheckSession: Equatable, Sendable {
    public struct Settings: Equatable, Sendable {
        /// Shortest time between the starts of two checks.
        public var minimumInterval: TimeInterval
        /// How long a cover stays. While covered, the capture sees the cover
        /// itself, so a clear frame cannot prove that the picture is gone.
        public var coverDuration: TimeInterval
        /// Recheck an unchanged screen after this long, in case the change
        /// detector missed a small picture.
        public var unchangedRecheckInterval: TimeInterval
        /// False when a finding is only reported. Checking must then go on: the
        /// screen still shows whatever comes next.
        public var coversScreen: Bool
        /// Shortest time between two reports when the screen is not covered.
        public var alertInterval: TimeInterval

        public init(minimumInterval: TimeInterval = 0.5, coverDuration: TimeInterval = 15,
                    unchangedRecheckInterval: TimeInterval = 10, coversScreen: Bool = true,
                    alertInterval: TimeInterval = 3) {
            self.minimumInterval = minimumInterval
            self.coverDuration = coverDuration
            self.unchangedRecheckInterval = unchangedRecheckInterval
            self.coversScreen = coversScreen
            self.alertInterval = alertInterval
        }
    }

    public let settings: Settings
    public let startedAt: TimeInterval
    public private(set) var checked = 0
    public private(set) var blocked = 0
    /// Findings that only the closer look at parts of the screen produced.
    public private(set) var blockedInDetail = 0
    public private(set) var incomplete = 0
    public private(set) var skippedUnchanged = 0
    public private(set) var covers = 0
    public private(set) var isChecking = false
    public private(set) var coveredUntil: TimeInterval?

    private var lastStart: TimeInterval?
    private var lastAlert: TimeInterval?
    private var lastFingerprint: ScreenFingerprint?
    private var delays: [TimeInterval] = []
    private static let maximumDelays = 2_000

    public init(settings: Settings = Settings(), startedAt: TimeInterval) {
        self.settings = settings
        self.startedAt = startedAt
    }

    /// Cheap gate that runs before a fingerprint is computed.
    public func isReady(at now: TimeInterval) -> Bool {
        guard !isChecking, coveredUntil == nil else { return false }
        guard let lastStart else { return true }
        return now - lastStart >= settings.minimumInterval
    }

    /// Returns true when the caller must check this frame and later report
    /// through `finish`.
    public mutating func begin(fingerprint: ScreenFingerprint, at now: TimeInterval) -> Bool {
        guard isReady(at: now) else { return false }
        if let lastFingerprint, let lastStart, !fingerprint.differs(from: lastFingerprint),
           now - lastStart < settings.unchangedRecheckInterval {
            skippedUnchanged += 1
            return false
        }
        isChecking = true
        lastStart = now
        lastFingerprint = fingerprint
        return true
    }

    /// `complete` is false when a newer frame cut the closer look short; the same
    /// screen must then be checked again even if it looks unchanged.
    /// `capturedAt` is when the frame reached the app, so the recorded delay is
    /// how long a picture stayed visible before the decision.
    public mutating func finish(_ outcome: ScreenCheckOutcome, inDetail: Bool = false, complete: Bool = true,
                                capturedAt: TimeInterval, at now: TimeInterval) -> ScreenCheckAction {
        isChecking = false
        checked += 1
        if delays.count == Self.maximumDelays { delays.removeFirst() }
        delays.append(max(0, now - capturedAt))
        switch outcome {
        case .clear:
            if !complete { lastFingerprint = nil }
            return .none
        case .incomplete:
            incomplete += 1
            // An unfinished check proves nothing, so look at the same screen again.
            lastFingerprint = nil
            return .none
        case .blocked:
            blocked += 1
            if inDetail { blockedInDetail += 1 }
            guard settings.coversScreen else {
                if let lastAlert, now - lastAlert < settings.alertInterval { return .none }
                lastAlert = now
                return .cover
            }
            covers += 1
            coveredUntil = now + settings.coverDuration
            lastFingerprint = nil
            return .cover
        }
    }

    /// Call periodically; lifts an expired cover so the screen is checked again.
    public mutating func tick(at now: TimeInterval) -> ScreenCheckAction {
        guard let coveredUntil, now >= coveredUntil else { return .none }
        self.coveredUntil = nil
        return .uncover
    }

    public var medianDelay: TimeInterval? { percentile(0.5) }
    public var slowDelay: TimeInterval? { percentile(0.95) }

    private func percentile(_ p: Double) -> TimeInterval? {
        guard !delays.isEmpty else { return nil }
        let sorted = delays.sorted()
        return sorted[Int((Double(sorted.count - 1) * p).rounded(.up))]
    }

    /// Battery percentage points used per hour. Nil until enough time has
    /// passed for the system's coarse battery steps to mean anything, and while
    /// the level rose because the device was charging.
    public static func batteryPerHour(start: Double, now: Double, elapsed: TimeInterval,
                                      minimumElapsed: TimeInterval = 600) -> Double? {
        guard start >= 0, now >= 0, now <= start, elapsed >= minimumElapsed else { return nil }
        return (start - now) * 100 / (elapsed / 3_600)
    }
}

/// Coarse brightness grid used only to notice that the screen changed.
public struct ScreenFingerprint: Equatable, Sendable {
    public let cells: [UInt8]
    public init(cells: [UInt8]) { self.cells = cells }

    /// One clearly changed cell is enough, so that a single new picture on an
    /// otherwise still page is checked. Small noise is ignored.
    public func differs(from other: Self, tolerance: Int = 6) -> Bool {
        guard cells.count == other.cells.count else { return true }
        return zip(cells, other.cells).contains { abs(Int($0) - Int($1)) > tolerance }
    }
}
