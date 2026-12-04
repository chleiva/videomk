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
        // appearance and text size: set on the simulator by the caller (`xcrun simctl ui <device> appearance|content_size`)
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
        if el(app, "newVideo").waitForExistence(timeout: 30), !el(app, "photoButton").exists { el(app, "newVideo").tap() }
        guard el(app, "photoButton").waitForExistence(timeout: 20) else { shot(app, "00_no_create"); return XCTFail("Create is shown") }
        sleep(4)      // capabilities: the Documents row needs them
        el(app, "photoButton").tap()
        if !el(app, "photosMenuItem").waitForExistence(timeout: 8) { el(app, "photoButton").tap(); _ = el(app, "photosMenuItem").waitForExistence(timeout: 8) }
        shot(app, "01_attach_menu")
        app.terminate()

        // Video settings at the Look section, Cartoon chosen by a tap: tiles, Characters row, Background picture, Moving background
        app = try launch(["VMK_DEBUG_CREATE": "settings:look"])
        if el(app, "v2Tile-cartoon").waitForExistence(timeout: 40) {
            sleep(2)
            shot(app, "02_look_tiles")
            el(app, "v2Tile-cartoon").tap()
            sleep(2)
            shot(app, "03_look_cartoon")
            // step through the sheet in small drags: tiles, Characters, Background picture, Moving background
            for i in 1...5 {
                app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.85)).press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.6)))
                shot(app, "04_step\(i)")
                if i == 2, el(app, "backdrop-office_bright").isHittable { el(app, "backdrop-office_bright").tap(); shot(app, "05_background_chosen") }
            }
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.4)).press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.9)))
            for _ in 0..<6 where !el(app, "v2Characters").isHittable { app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.65))) }
            if el(app, "v2Characters").isHittable {
                el(app, "v2Characters").tap()
                if el(app, "castDone").waitForExistence(timeout: 8) {
                    shot(app, "07_characters_sheet")
                    app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.85)).press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.45)))
                    shot(app, "08_characters_sheet_lower")
                }
            } else { shot(app, "07_no_characters_row") }
        } else { shot(app, "00_no_look"); XCTFail("the Look tiles did not appear") }
        app.terminate()

        // The classic Create (the version row's switch, `vmk.create_settings_v2` NO): the Look sheet and the Characters sheet from the pills
        app = try launch(["VMK_DEBUG_FORGET_CREATE": "1"], arguments: ["-vmk.create_settings_v2", "NO"])
        if el(app, "newVideo").waitForExistence(timeout: 30), !el(app, "lookPill").exists { el(app, "newVideo").tap() }
        if el(app, "lookPill").waitForExistence(timeout: 20) {
            sleep(3)
            el(app, "lookPill").tap()
            _ = el(app, "lookDone").waitForExistence(timeout: 5)
            sleep(2)
            shot(app, "09_look_sheet")
        } else { shot(app, "09_no_look_pill") }
        app.terminate()
    }
}
