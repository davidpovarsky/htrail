import XCTest
@testable import HTTrailCore

final class ScreenCheckSessionTests: XCTestCase {
    private func print(_ value: UInt8) -> ScreenFingerprint { .init(cells: [10, 10, value, 10]) }

    func testChecksOneFrameAtATimeAndKeepsTheInterval() {
        var session = ScreenCheckSession(settings: .init(minimumInterval: 1), startedAt: 0)
        XCTAssertTrue(session.begin(fingerprint: print(1), at: 0))
        XCTAssertFalse(session.begin(fingerprint: print(90), at: 5), "A check is still running")
        XCTAssertEqual(session.finish(.clear, capturedAt: 0, at: 0.4), .none)
        XCTAssertFalse(session.begin(fingerprint: print(90), at: 0.9))
        XCTAssertTrue(session.begin(fingerprint: print(90), at: 1))
    }

    func testUnchangedScreenIsSkippedThenRechecked() {
        var session = ScreenCheckSession(settings: .init(minimumInterval: 1, unchangedRecheckInterval: 10), startedAt: 0)
        XCTAssertTrue(session.begin(fingerprint: print(1), at: 0))
        _ = session.finish(.clear, capturedAt: 0, at: 0.2)
        XCTAssertFalse(session.begin(fingerprint: print(3), at: 2), "Noise is not a change")
        XCTAssertEqual(session.skippedUnchanged, 1)
        XCTAssertTrue(session.begin(fingerprint: print(3), at: 10))
    }

    func testBlockedScreenIsCoveredThenLiftedAndCheckedAgain() {
        var session = ScreenCheckSession(settings: .init(minimumInterval: 1, coverDuration: 15), startedAt: 0)
        XCTAssertTrue(session.begin(fingerprint: print(1), at: 0))
        XCTAssertEqual(session.finish(.blocked, capturedAt: 0, at: 1), .cover)
        XCTAssertFalse(session.begin(fingerprint: print(90), at: 8), "The capture sees only the cover")
        XCTAssertEqual(session.tick(at: 15), .none)
        XCTAssertEqual(session.tick(at: 16), .uncover)
        XCTAssertEqual(session.tick(at: 17), .none)
        XCTAssertTrue(session.begin(fingerprint: print(1), at: 17), "The same picture must be checked again")
        XCTAssertEqual(session.covers, 1)
    }

    func testReportingWithoutACoverKeepsCheckingWhatComesNext() {
        var session = ScreenCheckSession(settings: .init(minimumInterval: 0, coversScreen: false, alertInterval: 3), startedAt: 0)
        XCTAssertTrue(session.begin(fingerprint: print(1), at: 0))
        XCTAssertEqual(session.finish(.blocked, capturedAt: 0, at: 0.5), .cover)
        XCTAssertTrue(session.begin(fingerprint: print(90), at: 1), "Nothing hides the next picture")
        XCTAssertEqual(session.finish(.blocked, inDetail: true, capturedAt: 1, at: 1.5), .none, "Too soon to report again")
        XCTAssertTrue(session.begin(fingerprint: print(1), at: 4))
        XCTAssertEqual(session.finish(.blocked, capturedAt: 4, at: 4.5), .cover)
        XCTAssertEqual(session.blocked, 3)
        XCTAssertEqual(session.blockedInDetail, 1)
    }

    func testAShortenedCloserLookIsRepeatedOnAnUnchangedScreen() {
        var session = ScreenCheckSession(settings: .init(minimumInterval: 0), startedAt: 0)
        XCTAssertTrue(session.begin(fingerprint: print(1), at: 0))
        XCTAssertEqual(session.finish(.clear, complete: false, capturedAt: 0, at: 1), .none)
        XCTAssertTrue(session.begin(fingerprint: print(1), at: 1), "Parts of this screen were not looked at")
        XCTAssertEqual(session.finish(.clear, capturedAt: 1, at: 2), .none)
        XCTAssertFalse(session.begin(fingerprint: print(1), at: 2))
    }

    func testIncompleteCheckNeitherCoversNorCountsAsSeen() {
        var session = ScreenCheckSession(settings: .init(minimumInterval: 1), startedAt: 0)
        XCTAssertTrue(session.begin(fingerprint: print(1), at: 0))
        XCTAssertEqual(session.finish(.incomplete, capturedAt: 0, at: 0.5), .none)
        XCTAssertEqual(session.incomplete, 1)
        XCTAssertTrue(session.begin(fingerprint: print(1), at: 1))
    }

    func testDelaysAreMeasuredFromCapture() {
        var session = ScreenCheckSession(settings: .init(minimumInterval: 0), startedAt: 0)
        XCTAssertNil(session.medianDelay)
        for (index, delay) in [0.2, 0.4, 3.0].enumerated() {
            let start = Double(index) * 10
            XCTAssertTrue(session.begin(fingerprint: print(UInt8(index * 50)), at: start))
            _ = session.finish(.clear, capturedAt: start, at: start + delay)
        }
        XCTAssertEqual(session.medianDelay ?? 0, 0.4, accuracy: 0.001)
        XCTAssertEqual(session.slowDelay ?? 0, 3.0, accuracy: 0.001)
    }

    func testBatteryRateNeedsTimeAndIgnoresCharging() {
        XCTAssertNil(ScreenCheckSession.batteryPerHour(start: 0.8, now: 0.79, elapsed: 60))
        XCTAssertNil(ScreenCheckSession.batteryPerHour(start: 0.8, now: 0.85, elapsed: 3_600))
        XCTAssertNil(ScreenCheckSession.batteryPerHour(start: -1, now: -1, elapsed: 3_600))
        XCTAssertEqual(ScreenCheckSession.batteryPerHour(start: 0.8, now: 0.75, elapsed: 1_800) ?? 0, 10, accuracy: 0.001)
    }
}
