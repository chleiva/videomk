import XCTest

/// R252: Create is ONE flow for photos and videos (docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md), on the in-app fake server (debug builds only, no network, no account, USD 0).
/// `VMK_DEBUG_CREATE=mixed` is the owner's case: 75 photos and 22 videos; `VMK_DEBUG_QUOTE`, `VMK_DEBUG_UPLOAD`, `VMK_DEBUG_NET` script the quote and the uploads.
/// Screenshots: `TEST_RUNNER_VMK_SHOTS_DIR` (+ `TEST_RUNNER_VMK_SHOTS_MODE=dark|large|light`), written as `r252_<name>_<mode>.png` by `testCaptures`.
final class VideoMKCreateOneFlowUITests: XCTestCase {
    override func setUp() { continueAfterFailure = false }

    private var mode: String { ProcessInfo.processInfo.environment["VMK_SHOTS_MODE"] ?? "dark" }

    private func token() -> String {
        func b64(_ o: [String: Any]) -> String { (try! JSONSerialization.data(withJSONObject: o)).base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "") }
        return "\(b64(["alg": "none"])).\(b64(["sub": "demo-user", "email": "demo@example.com", "exp": Int(Date().timeIntervalSince1970) + 86400])).sig"
    }

    private func fixture(_ lang: String) -> String { URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("Fixtures/looks_\(lang).json").path }

    private func launch(spanish: Bool = false, _ env: [String: String] = [:]) -> XCUIApplication {
        let app = spanish ? XCUIApplication.spanish() : XCUIApplication.english()
        if mode == "dark" { app.launchArguments += ["-AppleInterfaceStyle", "Dark"] }
        if mode == "large" { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
        app.launchEnvironment["VMK_DEBUG_RESET"] = "1"
        app.launchEnvironment["VMK_DEBUG_ID_TOKEN"] = token(); app.launchEnvironment["VMK_DEBUG_REFRESH_TOKEN"] = "fake"; app.launchEnvironment["VMK_DEBUG_FAKE_LIBRARY"] = "1"
        app.launchEnvironment["VMK_DEBUG_BALANCE"] = "40"
        app.launchEnvironment["VMK_DEBUG_CREATE"] = "mixed"
        app.launchEnvironment["VMK_DEBUG_FORGET_CREATE"] = "1"
        app.launchEnvironment["VMK_DEBUG_CLIPCAPS"] = "on"
        app.launchEnvironment["VMK_DEBUG_VIDEOS"] = "mixed"
        app.launchEnvironment["VMK_DEBUG_QUOTE"] = "ok"
        app.launchEnvironment["VMK_DEBUG_LOOKS"] = "1"; app.launchEnvironment["VMK_DEBUG_LOOKS_FILE"] = fixture(spanish ? "es" : "en")
        app.launchEnvironment["VMK_DEBUG_LOOKS_MEDIA"] = "1"
        app.launchEnvironment["VMK_DEBUG_UPLOAD"] = "part:46"
        for (k, v) in env { app.launchEnvironment[k] = v.isEmpty ? nil : v }
        app.launch()
        return app
    }

    private func el(_ app: XCUIApplication, _ id: String) -> XCUIElement { app.descendants(matching: .any).matching(identifier: id).firstMatch }

    private func shot(_ app: XCUIApplication, _ name: String) {
        guard let dir = ProcessInfo.processInfo.environment["VMK_SHOTS_DIR"] else { return }
        sleep(2)
        try? app.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: dir).appendingPathComponent("r252_\(name)_\(mode).png"))
    }

    /// A tap outside closes a menu (the system's own dismiss region has no stable identifier).
    private func dismissMenu(_ app: XCUIApplication) { app.coordinate(withNormalizedOffset: CGVector(dx: 0.92, dy: 0.12)).tap(); sleep(1) }

    private func waitCreate(_ app: XCUIApplication) { XCTAssertTrue(el(app, "attachCounter").waitForExistence(timeout: 30), "75 photos and 22 videos are attached") }

    // MARK: the rules, on the owner's case

    func testMixedFlowIsOneScreenWithEveryStyleAndCreateActiveWithNoWords() {
        let app = launch(["VMK_DEBUG_NOTEXT": "1"])
        waitCreate(app)
        XCTAssertTrue(el(app, "attachCounter").label.contains("75 photos") && el(app, "attachCounter").label.contains("22 videos"), "ONE counter for both kinds: \(el(app, "attachCounter").label)")
        XCTAssertTrue(el(app, "forPill").exists && el(app, "lengthPill").exists && el(app, "lookPill").exists && el(app, "moreOptions").exists, "the same screen with media: format, length, look, Options")
        XCTAssertTrue(app.buttons["sendButton"].isHittable && el(app, "sendButton").isEnabled, "Create is active with media and no description")
        XCTAssertEqual(app.descendants(matching: .any).matching(identifier: "createExample").count, 3, "three example prompts while media is attached and the field is empty")
        XCTAssertFalse(app.staticTexts.containing(NSPredicate(format: "label CONTAINS[c] 'summar'")).firstMatch.exists, "never the word summary")
        el(app, "lookPill").tap()
        XCTAssertTrue(el(app, "lookTile-cartoon").waitForExistence(timeout: 5))
        XCTAssertTrue(el(app, "lookTile-cartoon").isEnabled && el(app, "lookTile-whiteboard").isEnabled, "every style stays selectable with media attached")
        el(app, "lookTile-cartoon").tap()
        XCTAssertEqual(el(app, "lookPill").value as? String, "Cartoon", "a chosen look is kept with media")
    }

    func testTheAttachMenuHasTwoRowsAndTheGridSelectsRemovesAndUndoes() {
        let app = launch()
        waitCreate(app)
        app.buttons["photoButton"].tap()
        XCTAssertTrue(el(app, "photosMenuItem").waitForExistence(timeout: 5) && el(app, "mediaMenuItem").exists, "exactly three rows: phone, Files, VideoMK")
        XCTAssertLessThan(el(app, "photosMenuItem").frame.minY, el(app, "mediaMenuItem").frame.minY, "From your phone first")
        dismissMenu(app)
        el(app, "attachCounter").tap()
        XCTAssertTrue(el(app, "attachGrid").waitForExistence(timeout: 5))
        XCTAssertTrue(el(app, "gridSub").label.contains("97"), "97 of the cap: \(el(app, "gridSub").label)")
        el(app, "gridSelect").tap()
        let tiles = app.descendants(matching: .any).matching(identifier: "gridTile")
        for i in 0..<4 { tiles.element(boundBy: i).tap() }
        XCTAssertTrue(el(app, "gridRemove").waitForExistence(timeout: 3) && el(app, "gridRemove").label.contains("4"), "Remove 4")
        el(app, "gridRemove").tap()
        XCTAssertTrue(app.buttons["Undo"].firstMatch.waitForExistence(timeout: 3), "Removed 4, Undo, no confirmation")
        XCTAssertTrue(el(app, "gridSub").label.contains("93"), "93 left: \(el(app, "gridSub").label)")
        app.buttons["Undo"].firstMatch.tap()
        XCTAssertTrue(el(app, "gridSub").label.contains("97"), "Undo brings them back")
    }

    func testOptionsHasTheSoundSwitchOnlyWithVideos() {
        let app = launch()
        waitCreate(app)
        el(app, "moreOptions").tap()
        XCTAssertTrue(el(app, "soundOfVideosToggle").waitForExistence(timeout: 5), "Use the sound of my videos")
        XCTAssertEqual(el(app, "soundOfVideosToggle").value as? String, "1", "on by default")
        let none = launch(["VMK_DEBUG_CREATE": "photos"])
        XCTAssertTrue(el(none, "moreOptions").waitForExistence(timeout: 30))
        el(none, "moreOptions").tap()
        XCTAssertTrue(el(none, "subtitlesToggle").waitForExistence(timeout: 5))
        XCTAssertFalse(el(none, "soundOfVideosToggle").exists, "no videos, no switch")
    }

    func testThePriceTheTimeAndTheFitComeFromTheQuote() {
        let app = launch(["VMK_DEBUG_QUOTE": "fit"])
        waitCreate(app)
        XCTAssertTrue(el(app, "fitLine").waitForExistence(timeout: 10), "one calm line: That's a lot for 1 min")
        XCTAssertTrue(el(app, "fitUse").exists, "with one tap to the length that fits")
        XCTAssertTrue(el(app, "etaLine").waitForExistence(timeout: 5) && el(app, "etaLine").label.contains("You can leave the app"), "the time line")
        el(app, "fitUse").tap()
        XCTAssertTrue(el(app, "fitLine").waitForNonExistence(timeout: 10) || !el(app, "fitUse").exists || el(app, "lengthPill").value as? String != "1 min", "the length moved")
    }

    func testOnMobileDataABigUploadWaitsForWifiWithOneTapAndNoDialog() {
        let app = launch(["VMK_DEBUG_NET": "wifi", "VMK_DEBUG_UPLOAD": "slow"])
        waitCreate(app)
        XCTAssertTrue(el(app, "attachStatus").waitForExistence(timeout: 10) && el(app, "attachStatus").label == "Waiting for Wi-Fi", "Waiting for Wi-Fi: \(el(app, "attachStatus").label)")
        XCTAssertTrue(el(app, "useMobileData").exists, "one tap: Use mobile data")
        XCTAssertEqual(app.alerts.count + app.sheets.count, 0, "no modal")
    }

    func testFailedUploadsAreCountedAndOneTapTriesAgain() {
        let app = launch(["VMK_DEBUG_UPLOAD": "fail:3"])
        waitCreate(app)
        let status = el(app, "attachStatus")
        XCTAssertTrue(status.waitForExistence(timeout: 20))
        let deadline = Date().addingTimeInterval(20)
        while !status.label.contains("didn't upload") && Date() < deadline { sleep(1) }
        XCTAssertTrue(status.label.contains("3 didn't upload"), "3 didn't upload: \(status.label)")
        XCTAssertTrue(el(app, "attachRetry").exists, "Try again")
    }

    // MARK: screenshots

    /// Every screen of the report, in the mode of `VMK_SHOTS_MODE`. Without `VMK_SHOTS_DIR` it only walks them.
    func testCaptures() {
        var app = launch()
        waitCreate(app)
        sleep(3)
        shot(app, "01_create_mixed")
        app.buttons["photoButton"].tap()
        if el(app, "photosMenuItem").waitForExistence(timeout: 5) { shot(app, "03_attach_menu") }
        dismissMenu(app)
        el(app, "attachCounter").tap()
        if el(app, "attachGrid").waitForExistence(timeout: 5) {
            shot(app, "05_grid")
            el(app, "gridSelect").tap()
            let tiles = app.descendants(matching: .any).matching(identifier: "gridTile")
            for i in [1, 5, 6, 10] where tiles.element(boundBy: i).exists { tiles.element(boundBy: i).tap() }
            shot(app, "06_grid_selected")
            if el(app, "gridRemove").exists { el(app, "gridRemove").tap(); shot(app, "07_grid_removed_undo") }
        }
        app.terminate()

        app = launch(["VMK_DEBUG_NOTEXT": "1"])
        waitCreate(app)
        shot(app, "02_create_empty_prompt_examples")
        el(app, "moreOptions").tap()
        if el(app, "soundOfVideosToggle").waitForExistence(timeout: 5) { shot(app, "09_options_sound") }
        app.terminate()

        app = launch(["VMK_DEBUG_QUOTE": "fit"])
        waitCreate(app)
        _ = el(app, "fitLine").waitForExistence(timeout: 10)
        shot(app, "10_fit_line")
        app.terminate()

        app = launch(["VMK_DEBUG_NET": "wifi", "VMK_DEBUG_UPLOAD": "slow"])
        waitCreate(app)
        _ = el(app, "useMobileData").waitForExistence(timeout: 10)
        shot(app, "11_waiting_for_wifi")
        app.terminate()

        app = launch(["VMK_DEBUG_UPLOAD": "fail:3"])
        waitCreate(app)
        let status = el(app, "attachStatus"); let deadline = Date().addingTimeInterval(20)
        while !status.label.contains("didn't upload") && Date() < deadline { sleep(1) }
        shot(app, "12_failed_uploads")
        el(app, "attachCounter").tap()
        if el(app, "attachGrid").waitForExistence(timeout: 5) { shot(app, "13_grid_failed") }
        app.terminate()

        app = launch(["VMK_DEBUG_CREATE": "mixed", "VMK_DEBUG_QUOTE": "plan"])
        waitCreate(app)
        _ = el(app, "limitLine").waitForExistence(timeout: 10)
        shot(app, "14_plan_limit")
        app.terminate()

        app = launch()
        waitCreate(app)
        app.buttons["photoButton"].tap()
        if el(app, "mediaMenuItem").waitForExistence(timeout: 5) {
            el(app, "mediaMenuItem").tap()
            if el(app, "pickerTitle").waitForExistence(timeout: 10) { sleep(2); shot(app, "04_library_picker") }
        }
    }
}
