import XCTest

/// R327: with the keyboard up, the sentence being typed must stay readable: the viewport between the close button and the dock holds at least two lines of it,
/// the field starts below the close button, and the end of a long text (the caret line) is above the dock. Fake backend, debug builds only, USD 0.
/// Environment (pass as `TEST_RUNNER_...`): `VMK_SHOTS_DIR` + `VMK_SHOT_PREFIX` save screenshots; `VMK_SHOT_TYPE` (e.g. UICTContentSizeCategoryAccessibilityXL); `VMK_SHOTS_MODE=dark`.
final class VideoMKPromptVisibleUITests: XCTestCase {
    override func setUp() { continueAfterFailure = true }

    private let longText = "How bees make honey, explained simply for curious children. Start with a sunny meadow full of flowers, then follow one worker bee from the hive to the blossoms and back. Show how nectar becomes honey inside the wax cells, how the wings fan it dry, and why the hive hums all summer. End with a calm shot of a jar on a breakfast table and a short thank you to the bees."

    private func token() -> String {
        func b64(_ o: [String: Any]) -> String { (try! JSONSerialization.data(withJSONObject: o)).base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "") }
        return "\(b64(["alg": "none"])).\(b64(["sub": "demo-user", "email": "demo@example.com", "exp": Int(Date().timeIntervalSince1970) + 86400])).sig"
    }

    private func launch(spanish: Bool = false, video: Bool) -> XCUIApplication {
        let env = ProcessInfo.processInfo.environment
        let app = spanish ? XCUIApplication.spanish() : XCUIApplication.english()
        if env["VMK_SHOTS_MODE"] == "dark" { app.launchArguments += ["-AppleInterfaceStyle", "Dark"] }
        if let t = env["VMK_SHOT_TYPE"], !t.isEmpty { app.launchArguments += ["-UIPreferredContentSizeCategoryName", t] }
        let e: [String: String] = ["VMK_DEBUG_RESET": "1", "VMK_DEBUG_ID_TOKEN": token(), "VMK_DEBUG_REFRESH_TOKEN": "fake", "VMK_DEBUG_FAKE_LIBRARY": "1", "VMK_DEBUG_BALANCE": "40",
                                   "VMK_DEBUG_CREATE": "empty", "VMK_DEBUG_NOTEXT": "1", "VMK_DEBUG_FORGET_CREATE": "1", "VMK_DEBUG_CLIPCAPS": "on", "VMK_DEBUG_QUOTE": "eta"]
        for (k, v) in e { app.launchEnvironment[k] = v }
        if video { app.launchEnvironment["VMK_DEBUG_CLIPS"] = "ready" }
        app.launch()
        return app
    }

    private func el(_ app: XCUIApplication, _ id: String) -> XCUIElement { app.descendants(matching: .any).matching(identifier: id).firstMatch }

    private func shot(_ app: XCUIApplication, _ name: String) {
        guard let dir = ProcessInfo.processInfo.environment["VMK_SHOTS_DIR"] else { return }
        let prefix = ProcessInfo.processInfo.environment["VMK_SHOT_PREFIX"] ?? "shot"
        try? app.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: dir).appendingPathComponent("\(prefix)_\(name).png"))
    }

    private func check(spanish: Bool = false, video: Bool, text: String, name: String) {
        let app = launch(spanish: spanish, video: video)
        let field = el(app, "composerField")
        XCTAssertTrue(field.waitForExistence(timeout: 30))
        if video { XCTAssertTrue(el(app, "createDock").waitForExistence(timeout: 20)) }
        sleep(1)
        field.tap()
        let kb = app.keyboards.firstMatch
        XCTAssertTrue(kb.waitForExistence(timeout: 10), "the soft keyboard is up (Simulator: I/O > Keyboard > uncheck Connect Hardware Keyboard)")
        field.typeText(text)
        sleep(2)
        shot(app, name)
        let close = el(app, "createCancel"), dock = el(app, "createDock")
        XCTAssertTrue(close.exists && dock.exists)
        let viewport = dock.frame.minY - close.frame.maxY
        XCTAssertGreaterThanOrEqual(viewport, 110, "\(name): the page between the close button and the dock keeps room for two lines of the sentence (was \(Int(viewport)) pt)")
        XCTAssertLessThanOrEqual(dock.frame.maxY, kb.frame.minY + 60, "\(name): the dock sits right above the keyboard")
        let f = field.frame
        let tallLong = text.count > 120
        if !tallLong { XCTAssertGreaterThanOrEqual(f.minY, close.frame.maxY - 1, "\(name): the field starts below the close button"); XCTAssertLessThanOrEqual(f.maxY, dock.frame.minY + 1, "\(name): the field ends above the dock") }
        else { XCTAssertGreaterThanOrEqual(f.height, 100, "\(name): a long text shows its lines") ; XCTAssertLessThanOrEqual(min(f.maxY, kb.frame.minY), dock.frame.minY + 1) }
        app.terminate()
    }

    func testShortPromptNoMedia() { check(video: false, text: "A video about how bees make honey", name: "a-short") }
    func testShortPromptWithVideo() { check(video: true, text: "A video about how bees make honey", name: "b-video") }
    func testLongPromptWithVideo() { check(video: true, text: longText, name: "c-long-video") }
    func testSpanishLongPromptWithVideo() { check(spanish: true, video: true, text: "Un video sobre como las abejas hacen la miel, explicado con calma para ninos curiosos. Empieza en un prado soleado y sigue a una abeja obrera.", name: "d-es-video") }
}
