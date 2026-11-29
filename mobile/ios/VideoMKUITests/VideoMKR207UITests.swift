import XCTest

/// R207: the Create screen when the capabilities did not load, and when they did. The Options sheet must show its content (on iOS 26 it opened empty: a header inset around an
/// EmptyView took the height of the screen), the format menu must not say "coming soon" for what the server offers, the Look pill must open the looks, never the colour themes.
/// Screenshots of each state go to the folder in R207_SHOTS (or /tmp/vmk-r207-shots when it exists): our own checking, not test evidence.
/// `VMK_DEBUG_CAPS=fail` is a failed capabilities request; `VMK_DEBUG_LOOKS=1` lists the looks (a saved answer: R207_LOOKS, else the looks fixture).
final class VideoMKR207UITests: XCTestCase {
    override func setUp() { continueAfterFailure = false }

    private func token() -> String {
        func b64(_ o: [String: Any]) -> String { (try! JSONSerialization.data(withJSONObject: o)).base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "") }
        return "\(b64(["alg": "none"])).\(b64(["sub": "demo-user", "email": "demo@example.com", "exp": Int(Date().timeIntervalSince1970) + 86400])).sig"
    }
    private func fixture() -> String { ProcessInfo.processInfo.environment["R207_LOOKS"] ?? URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("Fixtures/looks_en.json").path }

    private func launch(_ env: [String: String]) -> XCUIApplication {
        let app = XCUIApplication.english()
        app.launchEnvironment["VMK_DEBUG_RESET"] = "1"
        app.launchEnvironment["VMK_DEBUG_ID_TOKEN"] = token(); app.launchEnvironment["VMK_DEBUG_REFRESH_TOKEN"] = "fake"; app.launchEnvironment["VMK_DEBUG_FAKE_LIBRARY"] = "1"
        app.launchEnvironment["VMK_DEBUG_BALANCE"] = "11"; app.launchEnvironment["VMK_DEBUG_CREATE"] = "empty"; app.launchEnvironment["VMK_DEBUG_FORGET_CREATE"] = "1"
        app.launchEnvironment["VMK_DEBUG_FAKE_VIDEOS"] = "bar"
        for (k, v) in env { app.launchEnvironment[k] = v }
        app.launch()
        return app
    }
    private func el(_ app: XCUIApplication, _ id: String) -> XCUIElement { app.descendants(matching: .any).matching(identifier: id).firstMatch }
    private func shot(_ app: XCUIApplication, _ name: String) {
        guard let dir = ProcessInfo.processInfo.environment["R207_SHOTS"] ?? (FileManager.default.fileExists(atPath: "/tmp/vmk-r207-shots") ? "/tmp/vmk-r207-shots" : nil) else { return }
        try? app.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: "\(dir)/\(name).png"))
    }
    private func closeSheet(_ app: XCUIApplication) {
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.07)).press(forDuration: 0.1, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.98))); sleep(1)
    }

    /// Create, Options, the format menu and the Look pill, in one state. Returns the app for the assertions of the caller.
    @discardableResult private func tour(_ prefix: String, _ env: [String: String]) -> XCUIApplication {
        let app = launch(env)
        XCTAssertTrue(el(app, "forPill").waitForExistence(timeout: 20))
        sleep(2)
        shot(app, "\(prefix)-1-create")
        el(app, "moreOptions").tap(); sleep(2); shot(app, "\(prefix)-2-options")
        // R207: the sheet shows its content ON the screen (it was laid out below the bottom edge: exists, but not hittable)
        XCTAssertTrue(el(app, "subtitlesToggle").isHittable, "the Options sheet is empty: its content is below the screen")
        XCTAssertLessThan(el(app, "optionsDone").frame.minY, app.frame.height * 0.8, "the Options header is on the screen")
        closeSheet(app)
        el(app, "forPill").tap(); sleep(1); shot(app, "\(prefix)-3-format-menu")
        app.tap(); sleep(1)
        el(app, "lookPill").tap(); sleep(1); shot(app, "\(prefix)-4-look")
        return app
    }

    func testOptionsSheetIsNotEmptyWhenOptionsDidNotLoad() { tour(ProcessInfo.processInfo.environment["R207_PREFIX"] ?? "caps-failed", ["VMK_DEBUG_CAPS": "fail"]) }

    func testOptionsSheetAndLookWithTheServersLooks() {
        let app = tour(ProcessInfo.processInfo.environment["R207_PREFIX"].map { $0 + "-ok" } ?? "caps-ok", ["VMK_DEBUG_LOOKS": "1", "VMK_DEBUG_LOOKS_FILE": fixture()])
        // the Look pill opened the looks (Auto, Real, Whiteboard, Cartoon), not the colour themes
        XCTAssertTrue(app.staticTexts["Whiteboard"].exists || app.staticTexts["Cartoon"].exists, "the look sheet lists the real looks")
        XCTAssertFalse(app.staticTexts["Midnight"].exists, "the colour themes are not looks")
    }

    /// The real system picker on the simulator (media added with `xcrun simctl addmedia`): three videos picked, the check mark tapped: tiles appear, or one sentence says why not.
    /// Skipped unless R207_PICKER=1 (it needs the three clips in the simulator's library).
    func testThreeVideosFromThePhoneEndInTilesOrOneSentence() throws {
        try XCTSkipUnless(ProcessInfo.processInfo.environment["R207_PICKER"] == "1", "needs three videos in the simulator's photo library")
        let app = launch(["VMK_DEBUG_LOOKS": "1", "VMK_DEBUG_LOOKS_FILE": fixture(), "VMK_DEBUG_CLIPCAPS": ProcessInfo.processInfo.environment["R207_CLIPCAPS"] ?? "on"])
        XCTAssertTrue(el(app, "photoButton").waitForExistence(timeout: 20)); sleep(2)
        el(app, "photoButton").tap(); sleep(1)
        el(app, "photosMenuItem").tap(); sleep(3)
        shot(app, "picker-1-open")
        if ProcessInfo.processInfo.environment["R207_DUMP"] != nil { print("R207DUMP\n" + app.debugDescription) }
        // the newest items come first: the three clips added with `simctl addmedia` are the top row of the grid
        for x in [0.167, 0.5, 0.836] { app.coordinate(withNormalizedOffset: CGVector(dx: x, dy: 0.408)).tap(); usleep(400_000) }
        shot(app, "picker-2-selected")
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.903, dy: 0.126)).tap()      // the check mark
        sleep(3)
        shot(app, "picker-3-after")
        print("R207PICK clipTiles=\(app.descendants(matching: .any).matching(identifier: "clipTile").count) notice=\(el(app, "photosNotice").exists ? el(app, "photosNotice").label : "none")")
    }
}
