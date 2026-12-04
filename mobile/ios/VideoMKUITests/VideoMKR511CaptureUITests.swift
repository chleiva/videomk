import XCTest

/// Build 67 (R511 / R485): screenshots of the attach menu, the Look section of Video settings (no Experimental chips, one-line names, Characters, Background picture) and the
/// Characters sheet, signed in on the QA backend with a real test account. Skipped unless `TEST_RUNNER_VMK_TOKENS_FILE` names a JSON file `{"id": ..., "refresh": ...}` (mode 600,
/// never committed). Mode and language: `TEST_RUNNER_VMK_SHOTS_MODE=light|dark|large|darklarge`, `TEST_RUNNER_VMK_SHOTS_LANG=en|es`; pictures go to `TEST_RUNNER_VMK_SHOTS_DIR`.
/// No Create tap and no review: the only server calls are the free capability, balance and list reads (USD 0).
final class VideoMKR511CaptureUITests: XCTestCase {
    override func setUp() { continueAfterFailure = true }

    private var env: [String: String] { ProcessInfo.processInfo.environment }
    private var mode: String { env["VMK_SHOTS_MODE"] ?? "light" }
    private var lang: String { env["VMK_SHOTS_LANG"] ?? "en" }

    private func launch(_ extra: [String: String] = [:], arguments: [String] = []) throws -> XCUIApplication {
        guard let path = env["VMK_TOKENS_FILE"], let data = FileManager.default.contents(atPath: path),
              let t = try JSONSerialization.jsonObject(with: data) as? [String: String], let id = t["id"] else { throw XCTSkip("no QA tokens file") }
        let app = lang == "es" ? XCUIApplication.spanish() : XCUIApplication.english()
        if mode.hasPrefix("dark") { app.launchArguments += ["-AppleInterfaceStyle", "Dark"] }
        if mode.hasSuffix("large") { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"] }
        app.launchEnvironment["VMK_DEBUG_RESET"] = "1"
        app.launchEnvironment["VMK_DEBUG_ID_TOKEN"] = id
        app.launchEnvironment["VMK_DEBUG_REFRESH_TOKEN"] = t["refresh"] ?? ""
        for (k, v) in extra { app.launchEnvironment[k] = v }
        app.launchArguments += arguments
        app.launch()
        return app
    }

    private func el(_ app: XCUIApplication, _ id: String) -> XCUIElement { app.descendants(matching: .any).matching(identifier: id).firstMatch }

    private func shot(_ app: XCUIApplication, _ name: String) {
        guard let dir = env["VMK_SHOTS_DIR"] else { return }
        sleep(2)
        try? app.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: dir).appendingPathComponent("b67_\(name)_\(lang)_\(mode).png"))
    }

    private func scrollTo(_ app: XCUIApplication, _ id: String) {
        let target = el(app, id)
        for _ in 0..<12 where !(target.exists && target.isHittable) { app.swipeUp(velocity: .slow) }
    }

    func testCaptures() throws {
        // Create and its attach menu (Photos and videos, Documents with its kinds, My VideoMK media)
        var app = try launch()
        XCTAssertTrue(el(app, "photoButton").waitForExistence(timeout: 40), "Create is shown")
        sleep(4)      // capabilities: the Documents row needs them
        el(app, "photoButton").tap()
        if el(app, "photosMenuItem").waitForExistence(timeout: 8) { shot(app, "01_attach_menu") }
        app.terminate()

        // Video settings at the Look section, Cartoon chosen by a tap: tiles, Characters row, Background picture, Moving background
        app = try launch(["VMK_DEBUG_CREATE": "settings:look"])
        if el(app, "v2Tile-cartoon").waitForExistence(timeout: 40) {
            sleep(2)
            shot(app, "02_look_tiles")
            el(app, "v2Tile-cartoon").tap()
            sleep(2)
            shot(app, "03_look_cartoon")
            scrollTo(app, "v2Characters")
            shot(app, "04_characters_row")
            scrollTo(app, "backdropLine")
            shot(app, "05_background_picture")
            if el(app, "backdrop-office_bright").exists { el(app, "backdrop-office_bright").tap(); sleep(1); shot(app, "06_background_chosen") }
            if el(app, "v2Characters").exists && el(app, "v2Characters").isHittable {
                el(app, "v2Characters").tap()
                if el(app, "castDone").waitForExistence(timeout: 8) {
                    shot(app, "07_characters_sheet")
                    scrollTo(app, "backdropLine")
                    shot(app, "08_characters_sheet_background")
                }
            }
        } else { XCTFail("the Look tiles did not appear") }
        app.terminate()

        // The classic Create (the version row's switch, `vmk.create_settings_v2` NO): the Look sheet and the Characters sheet from the pills
        app = try launch(["VMK_DEBUG_FORGET_CREATE": "1"], arguments: ["-vmk.create_settings_v2", "NO"])
        if el(app, "lookPill").waitForExistence(timeout: 40) {
            sleep(3)
            el(app, "lookPill").tap()
            sleep(2)
            shot(app, "09_look_sheet")
        }
        app.terminate()
    }
}
