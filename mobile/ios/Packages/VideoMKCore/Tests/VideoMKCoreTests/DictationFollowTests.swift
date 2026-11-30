import XCTest
@testable import VideoMKCore

/// R290: the rule that makes the description field follow live dictation without ever fighting the person. Deterministic, USD 0.
final class DictationFollowTests: XCTestCase {
    func testFollowsFromTheStartAndWhenTheTextGrows() {
        var f = DictationFollow()
        XCTAssertTrue(f.following)
        f.dictationStarted()
        XCTAssertTrue(f.shouldScroll(textChanged: true, active: true))
        f.endMoved(distance: 300, byUser: false)                 // the text grew: the end is far below, nobody touched the page
        XCTAssertTrue(f.following)
        XCTAssertTrue(f.shouldScroll(textChanged: true, active: true))
    }

    func testNothingScrollsWithoutNewTextOrOutsideDictation() {
        let f = DictationFollow()
        XCTAssertFalse(f.shouldScroll(textChanged: false, active: true))
        XCTAssertFalse(f.shouldScroll(textChanged: true, active: false))      // typing by hand, or nothing running: the page is not moved
    }

    func testAHandScrollAwayStopsFollowing() {
        var f = DictationFollow()
        f.endMoved(distance: 180, byUser: true)
        XCTAssertFalse(f.following)
        XCTAssertFalse(f.shouldScroll(textChanged: true, active: true))
        f.endMoved(distance: 400, byUser: false)                  // more words arrive below: still not following
        XCTAssertFalse(f.following)
    }

    func testAScrollWithinTheToleranceIsStillTheEnd() {
        var f = DictationFollow()
        f.endMoved(distance: DictationFollow.tolerance, byUser: true)
        XCTAssertTrue(f.following)
        f.endMoved(distance: DictationFollow.tolerance + 1, byUser: true)
        XCTAssertFalse(f.following)
    }

    func testComingBackToTheEndFollowsAgain() {
        var f = DictationFollow()
        f.endMoved(distance: 250, byUser: true)
        XCTAssertFalse(f.following)
        f.endMoved(distance: 10, byUser: true)                    // the person scrolled down to the end
        XCTAssertTrue(f.following)
        XCTAssertTrue(f.shouldScroll(textChanged: true, active: true))
        var g = DictationFollow(); g.endMoved(distance: 250, byUser: true)
        g.endMoved(distance: -80, byUser: false)                  // the end came into view by itself (a shorter text): also back
        XCTAssertTrue(g.following)
    }

    func testRestartingDictationFollowsAgain() {
        var f = DictationFollow()
        f.endMoved(distance: 500, byUser: true)
        XCTAssertFalse(f.following)
        f.dictationStarted()
        XCTAssertTrue(f.following)
    }

    func testTheBetterTextReplacingThePreviewKeepsTheEndInViewOnlyWhileFollowing() {
        var f = DictationFollow()
        XCTAssertTrue(f.shouldScroll(textChanged: true, active: true))      // active includes the moment the better text lands
        f.endMoved(distance: 200, byUser: true)
        XCTAssertFalse(f.shouldScroll(textChanged: true, active: true))
    }

    func testTheFieldIsNotCutAtTwelveLinesWhileDictating() {
        XCTAssertEqual(DictationFollow.lineLimit(active: false), 12)
        XCTAssertGreaterThan(DictationFollow.lineLimit(active: true), 100)
    }
}
