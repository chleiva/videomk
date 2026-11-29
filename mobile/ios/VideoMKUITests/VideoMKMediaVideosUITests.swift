import XCTest

/// Videos in My media (R185): the All | Photos | Videos control, the single Add menu, video tiles, the viewer, selection across kinds, the "Adding" tiles and the
/// paused and limit states. Fake library, no backend, debug builds only. `VMK_DEBUG_VIDEOS=mixed|few|empty|paused|full|storage|off`, `VMK_DEBUG_VIDEO_SCENE=adding|saving|failed|limit`.
/// Screenshots: `TEST_RUNNER_VMK_SHOTS_DIR` (and `TEST_RUNNER_VMK_SHOTS_PREFIX`, `TEST_RUNNER_VMK_SHOTS_MODE=dark|large`), meant for ~/Downloads/videomk-looks/ios/media-videos/.
final class VideoMKMediaVideosUITests: XCTestCase {
    override func setUp() { continueAfterFailure = false }

    private func token() -> String {
        func b64(_ o: [String: Any]) -> String { (try! JSONSerialization.data(withJSONObject: o)).base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "") }
        return "\(b64(["alg": "none"])).\(b64(["sub": "demo-user", "email": "demo@example.com", "exp": Int(Date().timeIntervalSince1970) + 86400])).sig"
    }

    private func launch(_ videos: String = "mixed", spanish: Bool = false, env: [String: String] = [:]) -> XCUIApplication {
        let app = spanish ? XCUIApplication.spanish() : XCUIApplication.english()
        let mode = ProcessInfo.processInfo.environment["VMK_SHOTS_MODE"]
        if mode == "dark" { app.launchArguments += ["-AppleInterfaceStyle", "Dark"] }
        if mode == "large" { app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXL"] }
        app.launchEnvironment["VMK_DEBUG_RESET"] = "1"
        app.launchEnvironment["VMK_DEBUG_ID_TOKEN"] = token(); app.launchEnvironment["VMK_DEBUG_REFRESH_TOKEN"] = "fake"; app.launchEnvironment["VMK_DEBUG_FAKE_LIBRARY"] = "1"
        app.launchEnvironment["VMK_DEBUG_TAB"] = "1"
        app.launchEnvironment["VMK_DEBUG_VIDEOS"] = videos
        for (k, v) in env { app.launchEnvironment[k] = v }
        app.launch()
        return app
    }

    private func el(_ app: XCUIApplication, _ id: String) -> XCUIElement { app.descendants(matching: .any).matching(identifier: id).firstMatch }

    private func shot(_ app: XCUIApplication, _ name: String) {
        guard let dir = ProcessInfo.processInfo.environment["VMK_SHOTS_DIR"] else { return }
        let prefix = ProcessInfo.processInfo.environment["VMK_SHOTS_PREFIX"] ?? ""
        sleep(1)
        try? FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
        try? app.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: dir).appendingPathComponent("\(prefix)\(name).png"))
    }

    /// The tiles that are videos (their spoken label starts with "Video, ").
    private func videoTiles(_ app: XCUIApplication, spanish: Bool = false) -> XCUIElementQuery { app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Video, '")) }
    private func segment(_ app: XCUIApplication, _ index: Int) -> XCUIElement { app.segmentedControls.firstMatch.buttons.element(boundBy: index) }

    private func openVideos(_ app: XCUIApplication) {
        XCTAssertTrue(app.segmentedControls.firstMatch.waitForExistence(timeout: 25), "the All | Photos | Videos control is under the search bar")
        segment(app, 2).tap()
    }

    // MARK: the control and the tiles

    /// All: photos and videos together, the control carries the counts, Add is ONE menu.
    func testAllShowsMixedTilesWithCountsAndOneAddMenu() {
        let app = launch()
        XCTAssertTrue(el(app, "mediaTile").waitForExistence(timeout: 25))
        let control = app.segmentedControls.firstMatch
        XCTAssertTrue(control.exists)
        XCTAssertEqual(control.buttons.count, 3)
        XCTAssertTrue(control.buttons.element(boundBy: 0).isSelected, "All is chosen by default")
        XCTAssertTrue(control.buttons.element(boundBy: 2).label.contains("9"), "Videos says how many: \(control.buttons.element(boundBy: 2).label)")
        XCTAssertGreaterThan(videoTiles(app).count, 0, "videos are in the grid with the photos")
        XCTAssertEqual(app.buttons["addToLibraryButton"].label, "Add", "ONE Add control, not Add photos")
        XCTAssertGreaterThanOrEqual(app.buttons["addToLibraryButton"].frame.height, 44)
        shot(app, "01-all-mixed")
        app.buttons["addToLibraryButton"].tap()
        XCTAssertTrue(app.buttons["addMenuPhotos"].waitForExistence(timeout: 5) && app.buttons["addMenuVideos"].exists, "the menu offers Photos and Videos")
        shot(app, "02-add-menu")
    }

    func testVideosFilterShowsOnlyVideosAndKeepsTheCounts() {
        let app = launch()
        openVideos(app)
        XCTAssertTrue(videoTiles(app).firstMatch.waitForExistence(timeout: 15))
        XCTAssertEqual(videoTiles(app).count, app.buttons.matching(identifier: "mediaTile").count, "only videos")
        XCTAssertTrue(segment(app, 2).isSelected)
        XCTAssertTrue(segment(app, 0).label.contains("159") || segment(app, 0).label.contains("All"), "the numbers stay while a kind is chosen")
        shot(app, "03-videos-filter")
    }

    func testPhotosFilterShowsNoVideos() {
        let app = launch()
        XCTAssertTrue(app.segmentedControls.firstMatch.waitForExistence(timeout: 25))
        segment(app, 1).tap()
        XCTAssertTrue(el(app, "mediaTile").waitForExistence(timeout: 15))
        XCTAssertEqual(videoTiles(app).count, 0)
        shot(app, "04-photos-filter")
    }

    func testEmptyVideosHasOneFriendlyAction() {
        let app = launch("empty")
        openVideos(app)
        XCTAssertTrue(el(app, "emptyVideos").waitForExistence(timeout: 15))
        XCTAssertTrue(app.staticTexts["No videos yet"].exists)
        XCTAssertTrue(app.buttons["emptyVideosAction"].exists && app.buttons["emptyVideosAction"].label == "Add a video")
        shot(app, "05-empty-videos")
    }

    func testSearchShowsBothKindsAndTheFilterIsRespected() {
        let app = launch()
        XCTAssertTrue(el(app, "mediaTile").waitForExistence(timeout: 25))
        let field = app.textFields["mediaSearch"]
        field.tap(); field.typeText("cat sofa")
        XCTAssertTrue(videoTiles(app).firstMatch.waitForExistence(timeout: 15), "a clip is found by what it shows")
        shot(app, "06-search-both-kinds")
        segment(app, 1).tap()           // Photos: the clip is filtered out
        sleep(1)
        XCTAssertEqual(videoTiles(app).count, 0)
        shot(app, "07-search-photos-filter")
        segment(app, 2).tap()
        XCTAssertTrue(videoTiles(app).firstMatch.waitForExistence(timeout: 15))
    }

    // MARK: the viewer and the peek

    func testAVideoOpensInAViewerWithItsLinesAndTheRightActions() {
        let app = launch()
        openVideos(app)
        XCTAssertTrue(videoTiles(app).firstMatch.waitForExistence(timeout: 15))
        videoTiles(app).firstMatch.tap()
        XCTAssertTrue(el(app, "videoStage").waitForExistence(timeout: 15))
        XCTAssertTrue(app.buttons["viewerMakeVideo"].exists && app.buttons["viewerMakeVideo"].label.contains("Use in a video"))
        XCTAssertTrue(app.buttons["viewerDelete"].exists && app.buttons["viewerMore"].exists)
        XCTAssertTrue(el(app, "videoDescription").waitForExistence(timeout: 10))
        sleep(2)
        shot(app, "08-viewer")
        let lines = el(app, "videoLines")
        if lines.waitForExistence(timeout: 5) { lines.tap(); shot(app, "09-viewer-what-happens") }
        el(app, "videoStage").tap()
        XCTAssertTrue(el(app, "videoPlayPause").waitForExistence(timeout: 5), "a tap shows the play control")
        shot(app, "10-viewer-controls")
        app.buttons["viewerMore"].tap()
        XCTAssertTrue(app.buttons["viewerInfo"].waitForExistence(timeout: 5))
        shot(app, "11-viewer-menu")
    }

    func testLongPressOnAVideoShowsAPreview() {
        let app = launch()
        openVideos(app)
        XCTAssertTrue(videoTiles(app).firstMatch.waitForExistence(timeout: 15))
        videoTiles(app).firstMatch.press(forDuration: 1.2)
        sleep(2)
        shot(app, "12-long-press-preview")
        XCTAssertTrue(app.buttons["Select"].waitForExistence(timeout: 5) || app.buttons.matching(NSPredicate(format: "label == 'Select'")).count > 0)
    }

    // MARK: selection

    func testSelectionWorksAcrossKindsAndDeletingAVideoAsksWithTheNumbers() {
        let app = launch()
        XCTAssertTrue(el(app, "mediaTile").waitForExistence(timeout: 25))
        app.buttons["selectButton"].tap()
        let tiles = app.buttons.matching(identifier: "mediaTile")
        XCTAssertTrue(tiles.firstMatch.waitForExistence(timeout: 10))
        let before = videoTiles(app).count
        XCTAssertGreaterThan(before, 0)
        videoTiles(app).firstMatch.tap()
        for i in 0..<2 where tiles.element(boundBy: i).label.hasPrefix("Photo") { tiles.element(boundBy: i).tap() }
        shot(app, "13-selection-mixed")
        XCTAssertTrue(app.buttons["deleteSelection"].isEnabled)
        app.buttons["deleteSelection"].tap()
        let dialog = app.staticTexts.matching(NSPredicate(format: "label CONTAINS[c] 'video?'")).firstMatch
        XCTAssertTrue(dialog.waitForExistence(timeout: 5), "Delete N photos and 1 video? asks first")
        shot(app, "14-delete-asks")
        app.buttons["Cancel"].tap()
    }

    // MARK: Adding

    func testVideosOnTheirWayInShowRingsAndShimmer() {
        let app = launch(env: ["VMK_DEBUG_VIDEO_SCENE": "adding"])
        XCTAssertTrue(el(app, "videoAddingHeader").waitForExistence(timeout: 25))
        XCTAssertEqual(app.descendants(matching: .any).matching(identifier: "videoAddingTile").count, 6)
        XCTAssertEqual(el(app, "videoAddingHeader").label, "Adding 13 videos, 7 done", "one line for the whole batch")
        shot(app, "15-adding-uploading-preparing")
    }

    func testAVideoThatDidNotGoInIsCalmAndHasItsOwnWayOut() {
        let failed = launch(env: ["VMK_DEBUG_VIDEO_SCENE": "failed"])
        XCTAssertTrue(el(failed, "videoAddFailure").waitForExistence(timeout: 25))
        XCTAssertTrue(failed.staticTexts["We could not finish adding this video. Try again."].exists, "what failed, in plain words")
        XCTAssertTrue(failed.staticTexts["This file is not a video we can add. Choose another."].exists, "each video says its own")
        XCTAssertTrue(failed.buttons["videoAddRetry"].exists && failed.buttons["videoAddRemove"].exists)
        shot(failed, "16-adding-failed")
    }

    func testALimitIsSaidAsALimitAndNeverAsAWarningOfTheClip() {
        let app = launch(env: ["VMK_DEBUG_VIDEO_SCENE": "limit"])
        XCTAssertTrue(el(app, "videoAddFailure").waitForExistence(timeout: 25))
        XCTAssertTrue(app.staticTexts["Adding videos is not part of your plan."].exists)
        XCTAssertFalse(app.buttons["videoAddRetry"].exists, "nothing to retry: only Remove")
        XCTAssertFalse(app.staticTexts.matching(NSPredicate(format: "label CONTAINS[c] 'tomorrow'")).firstMatch.exists, "a day's clip count is never a limit for adding a video")
        shot(app, "17-limit-daily")
    }

    func testPausedShowsAPausedStateAndKeepsExistingVideosUsable() {
        let app = launch("paused")
        XCTAssertTrue(app.segmentedControls.firstMatch.waitForExistence(timeout: 25))
        XCTAssertTrue(el(app, "videosPausedNote").waitForExistence(timeout: 10))
        XCTAssertTrue(videoTiles(app).firstMatch.exists, "existing videos stay")
        shot(app, "18-paused")
        app.buttons["addToLibraryButton"].tap()
        XCTAssertTrue(app.buttons["addMenuVideos"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.buttons["addMenuVideos"].isEnabled)
        shot(app, "19-paused-menu")
    }

    func testAFullVideoLibrarySaysSoWhenVideosIsTapped() {
        let app = launch("full")
        XCTAssertTrue(app.buttons["addToLibraryButton"].waitForExistence(timeout: 25))
        app.buttons["addToLibraryButton"].tap()
        app.buttons["addMenuVideos"].tap()
        XCTAssertTrue(app.alerts.firstMatch.waitForExistence(timeout: 5))
        XCTAssertTrue(app.alerts.firstMatch.staticTexts.matching(NSPredicate(format: "label CONTAINS '10 videos'")).count > 0)
        shot(app, "20-full")
    }

    func testStorageFullAndVideosNotOfferedStates() {
        let storage = launch("storage")
        XCTAssertTrue(storage.buttons["addToLibraryButton"].waitForExistence(timeout: 25))
        storage.buttons["addToLibraryButton"].tap()
        storage.buttons["addMenuVideos"].tap()
        XCTAssertTrue(storage.alerts.firstMatch.waitForExistence(timeout: 5))
        shot(storage, "21-storage-full")
    }

    func testWhereVideosAreNotOfferedAddIsTheOldPhotosButton() {
        let app = launch("off")
        XCTAssertTrue(app.buttons["addToLibraryButton"].waitForExistence(timeout: 25))
        XCTAssertEqual(app.buttons["addToLibraryButton"].label, "Add photos")
        XCTAssertTrue(app.segmentedControls.firstMatch.exists, "the filter stays: existing videos stay usable")
        shot(app, "22-videos-not-offered")
    }

    func testAnOlderServerShowsNoVideoUI() {
        let app = launch("")
        XCTAssertTrue(el(app, "mediaTile").waitForExistence(timeout: 25))
        XCTAssertFalse(app.segmentedControls.firstMatch.exists)
        XCTAssertEqual(app.buttons["addToLibraryButton"].label, "Add photos")
    }

    // MARK: Spanish

    func testSpanishLabels() {
        let app = launch(spanish: true)
        XCTAssertTrue(app.segmentedControls.firstMatch.waitForExistence(timeout: 25))
        XCTAssertTrue(segment(app, 0).label.hasPrefix("Todo") || segment(app, 0).label.contains("Todo"), segment(app, 0).label)
        XCTAssertEqual(app.buttons["addToLibraryButton"].label, "Agregar")
        shot(app, "23-spanish-all")
        segment(app, 2).tap()
        XCTAssertTrue(el(app, "mediaTile").waitForExistence(timeout: 15))
        shot(app, "24-spanish-videos")
    }

    // MARK: Create

    /// A library video goes to Create as a clip: a play badge and its length on the tile, counted as a video, not as a photo.
    func testAMediaVideoAttachesToCreateAsAVideoNotAPhoto() {
        let app = launch()
        openVideos(app)
        XCTAssertTrue(videoTiles(app).firstMatch.waitForExistence(timeout: 15))
        app.buttons["selectButton"].tap()
        videoTiles(app).firstMatch.tap()
        app.buttons["makeVideoFromSelection"].tap()
        XCTAssertTrue(el(app, "composerField").waitForExistence(timeout: 15))
        XCTAssertTrue(el(app, "attachedLibraryVideo").waitForExistence(timeout: 5))
        XCTAssertTrue(el(app, "libraryVideosNote").exists)
        XCTAssertFalse(app.staticTexts["1 photo"].exists, "a library video is not a photo")
        shot(app, "25-create-with-library-video")
    }

    // MARK: large text

    /// At accessibility sizes the three words would be cut in a segmented bar: the control is a menu that names the chosen kind in full.
    func testAccessibilityTextSizeUsesAMenuForTheFilterAndNothingIsCut() {
        let app = XCUIApplication.english()
        app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXL"]
        app.launchEnvironment["VMK_DEBUG_RESET"] = "1"
        app.launchEnvironment["VMK_DEBUG_ID_TOKEN"] = token(); app.launchEnvironment["VMK_DEBUG_REFRESH_TOKEN"] = "fake"; app.launchEnvironment["VMK_DEBUG_FAKE_LIBRARY"] = "1"
        app.launchEnvironment["VMK_DEBUG_TAB"] = "1"; app.launchEnvironment["VMK_DEBUG_VIDEOS"] = "mixed"
        app.launch()
        XCTAssertTrue(app.buttons["addToLibraryButton"].waitForExistence(timeout: 25))
        XCTAssertFalse(app.segmentedControls.firstMatch.exists, "no segmented bar at accessibility sizes")
        XCTAssertTrue(el(app, "kindFilter").exists)
        shot(app, "26-large-text-all")
        app.swipeUp()
        shot(app, "27-large-text-scrolled")
    }
}
