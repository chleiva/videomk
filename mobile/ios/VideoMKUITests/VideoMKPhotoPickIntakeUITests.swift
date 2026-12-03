import XCTest

/// R434: the photo picker's intake on the REAL app code (debug builds, in-app fake server, no network, USD 0). The system picker cannot be driven from a test, so `VMK_DEBUG_PICK_FAKE=N` hands N generated
/// 12-megapixel JPEGs (every 7th unreadable) to the same intake the picker uses. Before the fix the first prepared photo trapped the app (a main-actor queue called from a background thread, TestFlight crash
/// of build 57: EXC_BREAKPOINT in dispatch_assert_queue_fail).
final class VideoMKPhotoPickIntakeUITests: XCTestCase {
    override func setUp() { continueAfterFailure = false }

    private func token() -> String {
        func b64(_ o: [String: Any]) -> String { (try! JSONSerialization.data(withJSONObject: o)).base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "") }
        return "\(b64(["alg": "none"])).\(b64(["sub": "demo-user", "email": "demo@example.com", "exp": Int(Date().timeIntervalSince1970) + 86400])).sig"
    }

    private func launch(pick: Int) -> XCUIApplication {
        let app = XCUIApplication.english()
        app.launchEnvironment["VMK_DEBUG_RESET"] = "1"
        app.launchEnvironment["VMK_DEBUG_ID_TOKEN"] = token(); app.launchEnvironment["VMK_DEBUG_REFRESH_TOKEN"] = "fake"; app.launchEnvironment["VMK_DEBUG_FAKE_LIBRARY"] = "1"
        app.launchEnvironment["VMK_DEBUG_BALANCE"] = "40"
        app.launchEnvironment["VMK_DEBUG_CREATE"] = "empty"
        app.launchEnvironment["VMK_DEBUG_FORGET_CREATE"] = "1"
        app.launchEnvironment["VMK_DEBUG_PICK_FAKE"] = String(pick)
        app.launch()
        return app
    }

    private func el(_ app: XCUIApplication, _ id: String) -> XCUIElement { app.descendants(matching: .any).matching(identifier: id).firstMatch }

    private func expectPhotos(_ n: Int, in app: XCUIApplication, timeout: TimeInterval) {
        let counter = el(app, "attachCounter")
        XCTAssertTrue(counter.waitForExistence(timeout: timeout), "the photos arrive in the tray")
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline, !(counter.label.contains("\(n) photo")) { sleep(1) }
        XCTAssertTrue(counter.label.contains("\(n) photo"), "\(n) photos attached: \(counter.label)")
        XCTAssertEqual(app.state, .runningForeground, "the app is still running")
    }

    func testAPickOfThirtyLargePhotosAttachesWithoutCrashing() {
        let app = launch(pick: 30)   // 30 items, 4 unreadable (6, 13, 20, 27)
        expectPhotos(26, in: app, timeout: 90)
    }

    func testAPickOfOnePhotoAttachesWithoutCrashing() {
        let app = launch(pick: 1)
        expectPhotos(1, in: app, timeout: 30)
    }
}
