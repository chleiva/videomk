import XCTest

/// Templates, "Polish my voice" (with "Trim pauses and fillers") and "Soften skin" on the redesigned Create (docs/TEMPLATES_R387.md, docs/VOICE_POLISH_R378.md, docs/SOFTEN_R392.md). Fake in-app server, no network, no model:
/// `VMK_DEBUG_TEMPLATES_FILE` is a saved `capabilities.templates` answer made from the real catalog (Fixtures/templates_*.json). `testCaptures` writes screenshots into `TEST_RUNNER_VMK_SHOTS_DIR`
/// (`TEST_RUNNER_VMK_SHOTS_MODE=dark|large|es`).
final class VideoMKTemplatesUITests: XCTestCase {
    override func setUp() { continueAfterFailure = false }

    private var mode: String { ProcessInfo.processInfo.environment["VMK_SHOTS_MODE"] ?? "" }

    private func token() -> String {
        func b64(_ o: [String: Any]) -> String { (try! JSONSerialization.data(withJSONObject: o)).base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "") }
        return "\(b64(["alg": "none"])).\(b64(["sub": "demo-user", "email": "demo@example.com", "exp": Int(Date().timeIntervalSince1970) + 86400])).sig"
    }

    private func fixture(_ name: String, _ lang: String) -> String { URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("Fixtures/\(name)_\(lang).json").path }

    private func launch(templates: Bool = true, video: Bool = false, _ env: [String: String] = [:]) -> XCUIApplication {
        let es = mode == "es"
        let app = es ? XCUIApplication.spanish() : XCUIApplication.english()
        if mode == "dark" { app.launchArguments += ["-AppleInterfaceStyle", "Dark"] }
        if mode == "large" { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
        app.launchEnvironment["VMK_DEBUG_RESET"] = "1"
        app.launchEnvironment["VMK_CREATE_V2"] = "1"
        app.launchEnvironment["VMK_DEBUG_ID_TOKEN"] = token(); app.launchEnvironment["VMK_DEBUG_REFRESH_TOKEN"] = "fake"; app.launchEnvironment["VMK_DEBUG_FAKE_LIBRARY"] = "1"
        app.launchEnvironment["VMK_DEBUG_BALANCE"] = "11"
        app.launchEnvironment["VMK_DEBUG_CREATE"] = "empty"
        app.launchEnvironment["VMK_DEBUG_FORGET_CREATE"] = "1"
        app.launchEnvironment["VMK_DEBUG_FAKE_VIDEOS"] = "bar"
        app.launchEnvironment["VMK_DEBUG_LOOKS"] = "1"; app.launchEnvironment["VMK_DEBUG_LOOKS_FILE"] = fixture("looks", es ? "es" : "en")
        if templates { app.launchEnvironment["VMK_DEBUG_TEMPLATES_FILE"] = fixture("templates", es ? "es" : "en") }
        if video { app.launchEnvironment["VMK_DEBUG_CLIPS"] = "ready" }
        for (k, v) in env { app.launchEnvironment[k] = v.isEmpty ? nil : v }
        app.launch()
        return app
    }

    private func el(_ app: XCUIApplication, _ id: String) -> XCUIElement { app.descendants(matching: .any).matching(identifier: id).firstMatch }

    @discardableResult private func ready(_ app: XCUIApplication) -> XCUIElement {
        let e = el(app, "sendButton")
        XCTAssertTrue(e.waitForExistence(timeout: 25), "Create is on screen")
        return e
    }

    private func shot(_ app: XCUIApplication, _ name: String, wait: UInt32 = 1) {
        guard let dir = ProcessInfo.processInfo.environment["VMK_SHOTS_DIR"] else { return }
        sleep(wait)
        try? app.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: dir).appendingPathComponent("\(name).png"))
    }

    private func chooseFromGallery(_ app: XCUIApplication, _ id: String) {
        let start = el(app, "tplStart")
        XCTAssertTrue(start.waitForExistence(timeout: 10), "the quiet link is there")
        start.tap()
        XCTAssertTrue(el(app, "tplSheet").waitForExistence(timeout: 5) || el(app, "tplCard-\(id)").waitForExistence(timeout: 5))
        let card = el(app, "tplCard-\(id)")
        XCTAssertTrue(card.waitForExistence(timeout: 5), "the card of \(id)")
        card.tap()
        let use = el(app, "tplUse")
        XCTAssertTrue(use.waitForExistence(timeout: 5))
        use.tap()
    }

    // MARK: nothing without templates

    func testNothingIsDrawnWhenTheServerListsNoTemplates() {
        let app = launch(templates: false)
        ready(app)
        sleep(1)
        XCTAssertFalse(el(app, "tplStart").exists, "no link")
        XCTAssertFalse(el(app, "tplStrip").exists)
        XCTAssertFalse(el(app, "tplSuggest").exists)
    }

    // MARK: the gallery, the strip, Remove

    func testGalleryUseStripChangeThisAndRemove() {
        let app = launch()
        ready(app)
        chooseFromGallery(app, "explainer")
        let strip = el(app, "tplStrip")
        XCTAssertTrue(strip.waitForExistence(timeout: 5), "Started from … strip")
        XCTAssertTrue(app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Started from' OR label BEGINSWITH 'Empezaste'")).firstMatch.exists)
        XCTAssertFalse(el(app, "tplStart").exists, "the link steps aside while a template is chosen")
        // the scaffold filled the empty prompt, and its first [blank] blocks Create with one inline line
        XCTAssertTrue(el(app, "tplBlock").waitForExistence(timeout: 5), "an unreplaced [blank] says so")
        let chg = el(app, "tplChange")
        XCTAssertTrue(chg.exists)
        // Change this opens the one settings sheet
        let first = app.descendants(matching: .any).matching(NSPredicate(format: "identifier BEGINSWITH 'tplChg-'")).firstMatch
        if first.exists { first.tap(); XCTAssertTrue(el(app, "videoSettingsSheet").waitForExistence(timeout: 5)); XCTAssertTrue(el(app, "tplTop").waitForExistence(timeout: 5), "Started from … on top of the sheet"); app.buttons["Done"].firstMatch.tap() }
        el(app, "tplRemove").tap()
        XCTAssertFalse(el(app, "tplStrip").waitForExistence(timeout: 2))
        XCTAssertTrue(el(app, "tplStart").waitForExistence(timeout: 5), "the link is back")
    }

    func testATemplateThatNeedsARecordingShowsTheDashedTileAndCreateStaysQuiet() {
        let app = launch()
        ready(app)
        chooseFromGallery(app, "lightboard")
        XCTAssertTrue(el(app, "tplBlock").waitForExistence(timeout: 5), "what is missing, with no charge")
        XCTAssertTrue(el(app, "tplBlock").label.contains("A video of you talking") || el(app, "tplBlock").label.contains("Un vídeo tuyo"), "it says which: \(el(app, "tplBlock").label)")
        el(app, "sendButton").tap()
        XCTAssertTrue(el(app, "tplStrip").exists, "Create did not start anything")
        XCTAssertFalse(el(app, "checkingCancel").isHittable)
    }

    // MARK: Polish my voice, Trim pauses and fillers, Soften skin

    func testPolishTrimAndSoftenAreOffExperimentalAndOnlyWithARecording() {
        // no recording: the rows are not there
        let none = launch(templates: true)
        ready(none)
        el(none, "summaryChip").tap()
        XCTAssertTrue(el(none, "videoSettingsSheet").waitForExistence(timeout: 5))
        XCTAssertFalse(el(none, "v2Polish").exists); XCTAssertFalse(el(none, "v2Soften").exists)
        none.terminate()

        let app = launch(templates: true, video: true)
        ready(app)
        el(app, "summaryChip").tap()
        let polish = el(app, "v2Polish")
        XCTAssertTrue(polish.waitForExistence(timeout: 8), "Polish my voice with a recording")
        XCTAssertTrue(el(app, "v2Soften").exists, "Soften skin with a recording")
        XCTAssertTrue(polish.label.contains("Polish my voice") && polish.label.contains("Experimental"), "label: \(polish.label)")
        XCTAssertFalse(el(app, "v2Tighten").exists, "the sub-switch shows only while Polish is on")
        XCTAssertEqual(polish.value as? String, "0", "off by default")
        polish.tap()
        XCTAssertTrue(el(app, "v2Tighten").waitForExistence(timeout: 3), "Trim pauses and fillers appears under Polish")
        el(app, "v2Tighten").tap()
        polish.tap()
        XCTAssertFalse(el(app, "v2Tighten").waitForExistence(timeout: 2), "Polish off takes the sub-switch away")
        XCTAssertEqual(el(app, "v2Soften").value as? String, "0")
    }

    // MARK: captures

    func testCaptures() {
        guard ProcessInfo.processInfo.environment["VMK_SHOTS_DIR"] != nil else { return }
        let app = launch(video: true)
        ready(app)
        shot(app, "01-create-with-link")
        el(app, "tplStart").tap(); _ = el(app, "tplCard-explainer").waitForExistence(timeout: 5)
        shot(app, "02-gallery")
        el(app, "tplCard-lightboard").tap(); _ = el(app, "tplUse").waitForExistence(timeout: 5)
        shot(app, "03-detail")
        el(app, "tplUse").tap(); _ = el(app, "tplStrip").waitForExistence(timeout: 5)
        shot(app, "04-strip")
        el(app, "summaryChip").tap(); _ = el(app, "videoSettingsSheet").waitForExistence(timeout: 5)
        shot(app, "05-settings-top")
        let polish = el(app, "v2Polish")
        if polish.waitForExistence(timeout: 5) { app.swipeUp(); shot(app, "06-settings-polish-soften") }
    }
}
