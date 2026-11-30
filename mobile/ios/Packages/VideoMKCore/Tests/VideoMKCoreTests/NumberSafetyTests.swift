import XCTest
@testable import VideoMKCore

/// R289: a number from the server (or a length of a clip) must never be able to end the app. Swift's `Int(Double)` traps for NaN, infinity and anything beyond Int's range, and
/// `Double("inf")` / `Double("nan")` are valid strings. Everything below used to be one such call.
final class NumberSafetyTests: XCTestCase {
    func testFloorIntIsNilForWhatIsNotANumber() {
        XCTAssertNil(Quote.floorInt(.nan)); XCTAssertNil(Quote.floorInt(.infinity)); XCTAssertNil(Quote.floorInt(-.infinity))
        XCTAssertNil(Quote.floorInt(1e30)); XCTAssertNil(Quote.floorInt(-1e30))
        XCTAssertEqual(Quote.floorInt(2.9), 2); XCTAssertEqual(Quote.floorInt(0), 0)
    }

    func testQuoteReadersTakeStringsAndHugeNumbersWithoutTrapping() {
        XCTAssertNil(Quote.int("inf")); XCTAssertNil(Quote.int("nan")); XCTAssertNil(Quote.int("1e300")); XCTAssertNil(Quote.num("inf"))
        XCTAssertNil(Quote.int(NSNumber(value: 1e30))); XCTAssertEqual(Quote.int("12.7"), 12); XCTAssertEqual(Quote.int(NSNumber(value: 5)), 5)
        XCTAssertNil(Quote.int(true as NSNumber)); XCTAssertEqual(Quote.int(NSNumber(value: 1)), 1)
    }

    func testAQuoteWithStrangeNumbersIsStillRead() {
        let q = QuoteResult(data: Data(#"{"credits":"7","balance":"inf","eta_seconds":{"low":"nan","high":30},"auto":{"minutes":1e300,"seconds":"inf"}}"#.utf8))
        XCTAssertEqual(q?.credits, 7)
        XCTAssertNil(q?.balance)
        XCTAssertEqual(q?.etaHighSeconds, 30)
        XCTAssertNotNil(q?.auto)      // minutes is a huge but finite number: kept, and nothing below traps
        XCTAssertFalse(AutoLength.length(1e300).isEmpty)
        XCTAssertEqual(AutoLength.length(.nan), "0 s")
    }

    func testLengthWordsNeverTrap() {
        for m in [Double.nan, .infinity, -.infinity, 1e300, -5, 0] {
            _ = LengthLabel.chip(m); _ = LengthLabel.clock(m); _ = LengthLabel.spoken(m); _ = AutoLength.length(m)
            var o = CreateOptions(); o.minutes = m
            XCTAssertGreaterThanOrEqual(o.credits, 1)
        }
        XCTAssertEqual(AutoLength.length(2.25), "2:15 min"); XCTAssertEqual(AutoLength.length(0.75), "45 s"); XCTAssertEqual(AutoLength.length(2), "2 min")
    }

    func testTheRequestBodiesAreNeverInvalidJSON() {
        let q = QuoteInputs(minutes: 2, resolution: "1080p", clipIDs: ["a"], declaredPhotos: 1, declaredVideos: [.nan, 12, .infinity], auto: true, prompt: "a trip")
        XCTAssertTrue(JSONSerialization.isValidJSONObject(q.json))      // a NaN or infinite length is sent as 0, never as an invalid number
        XCTAssertTrue(JSONSerialization.isValidJSONObject(QuoteInputs(minutes: .nan, resolution: "1080p").json))
        let ok = QuoteInputs(minutes: 2, resolution: "1080p", declaredVideos: [12.34], auto: true)
        XCTAssertTrue(JSONSerialization.isValidJSONObject(ok.json))
    }
}
