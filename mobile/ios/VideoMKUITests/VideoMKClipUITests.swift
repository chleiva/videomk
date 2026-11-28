import XCTest

/// Video clips on the Create screen against the in-app fake server (debug builds only, no network, no account, no picker): `VMK_DEBUG_CLIPS` puts clips in each state on the strip.
/// Screenshots: `TEST_RUNNER_VMK_SHOTS_DIR` (+ `_PREFIX`, `_MODE=dark|large`).
final class VideoMKClipUITests: XCTestCase {
    override func setUp() { continueAfterFailure = false }

    private func token() -> String {
        func b64(_ o: [String: Any]) -> String { (try! JSONSerialization.data(withJSONObject: o)).base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "") }
        return "\(b64(["alg": "none"])).\(b64(["sub": "demo-user", "email": "demo@example.com", "exp": Int(Date().timeIntervalSince1970) + 86400])).sig"
    }

    private func launch(spanish: Bool = false, _ env: [String: String]) -> XCUIApplication {
        let app = spanish ? XCUIApplication.spanish() : XCUIApplication.english()
        let mode = ProcessInfo.processInfo.environment["VMK_SHOTS_MODE"] ?? ""
        if mode == "dark" { app.launchArguments += ["-AppleInterfaceStyle", "Dark"] }
        if mode == "large" { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXL"] }
        app.launchEnvironment["VMK_DEBUG_RESET"] = "1"
        app.launchEnvironment["VMK_DEBUG_ID_TOKEN"] = token(); app.launchEnvironment["VMK_DEBUG_REFRESH_TOKEN"] = "fake"; app.launchEnvironment["VMK_DEBUG_FAKE_LIBRARY"] = "1"
        app.launchEnvironment["VMK_DEBUG_BALANCE"] = "12"; app.launchEnvironment["VMK_DEBUG_CREATE"] = "empty"
        for (k, v) in env { app.launchEnvironment[k] = v }
        app.launch()
        return app
    }

    private func el(_ app: XCUIApplication, _ id: String) -> XCUIElement { app.descendants(matching: .any).matching(identifier: id).firstMatch }
    private func need(_ app: XCUIApplication, _ id: String, _ t: TimeInterval = 30, file: StaticString = #filePath, line: UInt = #line) { XCTAssertTrue(el(app, id).waitForExistence(timeout: t), "\(id) not found", file: file, line: line) }
    private func shot(_ app: XCUIApplication, _ name: String) {
        guard let dir = ProcessInfo.processInfo.environment["VMK_SHOTS_DIR"] else { return }
        let prefix = ProcessInfo.processInfo.environment["VMK_SHOTS_PREFIX"] ?? ""
        sleep(1)
        try? app.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: dir).appendingPathComponent("\(prefix)\(name).png"))
    }

    func testMenuOffersAddAVideo() {
        let app = launch(["VMK_DEBUG_CLIPCAPS": "on"])
        need(app, "photoButton"); el(app, "photoButton").tap()
        XCTAssertTrue(app.buttons["Add a video"].waitForExistence(timeout: 5)); shot(app, "01-menu")
    }

    func testSoundQuestionLongFile() {
        let app = launch(["VMK_DEBUG_CLIPS": "ask"])
        need(app, "clipSoundSheet"); need(app, "clipNotice"); need(app, "clipNoticeLonger"); need(app, "clipUsage"); need(app, "clipKeepSound"); need(app, "clipNoSound"); shot(app, "02-sheet-long")
    }

    func testSoundQuestionForABatchIsAskedOnce() {
        let app = launch(["VMK_DEBUG_CLIPS": "ask,ask_p,ask_short"])
        need(app, "clipSoundSheet"); need(app, "clipNotice"); need(app, "clipUsage"); need(app, "clipKeepSound"); XCTAssertFalse(el(app, "clipNoticeLonger").exists)
        XCTAssertTrue(app.staticTexts["Use these clips' sound?"].exists); shot(app, "03b-sheet-batch")
    }

    func testNoPermanentCaptionUnderTheStrip() {
        let app = launch(["VMK_DEBUG_CLIPS": "ready,ready_p"])
        need(app, "clipChip"); XCTAssertFalse(el(app, "clipCaption").exists); XCTAssertFalse(el(app, "clipUsage").exists)
    }

    func testSoundQuestionShortFile() {
        let app = launch(["VMK_DEBUG_CLIPS": "ask_short"])
        need(app, "clipNotice"); XCTAssertFalse(el(app, "clipNoticeLonger").exists); shot(app, "03-sheet-short")
    }

    func testEveryStateOnTheStrip() {
        let states: [(String, String, [String])] = [
            ("04-preparing", "prep", ["clipStatusLine"]), ("05-uploading", "up", ["clipStatusLine"]), ("06-preparing", "check", ["clipStatusLine"]), ("07-slow", "slow", ["clipSlowHint"]),
            ("08-ready-two", "ready,ready_p", ["clipChip", "clipSoundOn", "clipSoundOff"]), ("09-ready-and-preparing", "ready,check", ["clipStatusLine"]),
            ("08b-batch-mixed", "ready,up_p,queued,check_p,rej", ["clipStatusLine", "clipFailure"]), ("08c-batch-slow", "ready,slow_p,slow", ["clipSlowHint"]),
            ("10-sound-dropped", "dropped", ["clipStatusLine"]), ("11-rejected", "rej", ["clipFailure"]), ("12-prep-failed", "prepfail", ["clipRetry"]), ("13-offline", "offline", ["clipRetry"]),
            ("14-too-large", "large", ["clipFailure"]), ("15-stalled", "stalled", ["clipKeepWaiting", "clipStalled"]), ("16-daily", "daily", ["clipFailure"]),
        ]
        for (name, spec, needs) in states {
            let app = launch(["VMK_DEBUG_CLIPS": spec])
            sleep(2); for n in needs { need(app, n) }
            shot(app, name)
            app.terminate()
        }
    }

    func testLimitsInTheMenu() {
        for mode in ["paused", "daily", "plan"] {
            let app = launch(["VMK_DEBUG_CLIPCAPS": mode])
            need(app, "photoButton"); el(app, "photoButton").tap()
            let row = app.buttons["Add a video"]
            XCTAssertTrue(row.waitForExistence(timeout: 5)); XCTAssertFalse(row.isEnabled, "\(mode): the row is off")
            shot(app, "20-menu-\(mode)"); app.terminate()
        }
        let off = launch(["VMK_DEBUG_CLIPCAPS": "off"])
        need(off, "photoButton"); el(off, "photoButton").tap(); sleep(1)
        XCTAssertFalse(off.buttons["Add a video"].exists, "absent where the server does not offer the feature")
    }
}
