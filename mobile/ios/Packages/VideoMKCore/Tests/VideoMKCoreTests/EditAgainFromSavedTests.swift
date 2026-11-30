import XCTest
@testable import VideoMKCore

/// R287 on the iPhone (the twin of Android's EditAgainFromSavedTest / AttachRestoreTest): "Edit and send again" on a request the server never took brings back the WHOLE saved request (words, options with the Auto length,
/// My media items with their choices, clips, photos), after the app was closed too; the saved request is deleted only after the new one is saved; the checks run a few at a time under a limit that grows with the count and an item
/// that cannot be checked is kept. Deterministic, no network, USD 0.
final class EditAgainFromSavedTests: XCTestCase {
    /// A request saved by the build that is on TestFlight (the R283 writer: `QueuedCreate` as the queue's store encodes it, dates in seconds since 1970). Words, Auto length, three library items (one video with its start and sound),
    /// two clips, one phone photo, one dictation clip, a message of a failed try.
    static let testFlightFile = #"""
    {"attempts":0,"brief":"A walk around the old harbour","choices":{"vid1":{"sound":true,"start":3.5}},"clips":["clip-a","clip-b"],"createdAt":1796000000,"deckSendsMinutes":true,"dictation":["0123456789abcdef0123456789abcdef"],"editable":true,"files":[{"ref":"photo-1.jpg","taken":"2026-11-01T10:00:00"}],"firstVideo":false,"id":"A1B2C3D4-0000-4000-8000-0000000000AA","library":["lib1","lib2","vid1"],"message":"No connection","networkFailures":0,"options":{"aspect":"16:9","autoLength":true,"captions":true,"creditsMultiplier":1,"language":"es","lookChoice":{"cast":[],"extras":[],"look":"auto"},"minutes":2,"platform":"youtube","resolution":"1080p"},"owner":"owner-1","priceToken":"q1.tok","shownTitle":"A walk around the old harbour","status":"failed"}
    """#

    private func savedJob() throws -> QueuedCreate {
        let d = JSONDecoder(); d.dateDecodingStrategy = .secondsSince1970
        return try d.decode(QueuedCreate.self, from: Data(Self.testFlightFile.utf8))
    }

    func testTheRequestSavedByTheTestFlightBuildStillReads() throws {
        let j = try savedJob()
        XCTAssertEqual(j.brief, "A walk around the old harbour")
        XCTAssertEqual(j.options.autoLength, true)
        XCTAssertEqual(j.library, ["lib1", "lib2", "vid1"])
        XCTAssertEqual(j.choices["vid1"], LibraryChoice(start: 3.5, sound: true))
        XCTAssertEqual(j.clips, ["clip-a", "clip-b"]); XCTAssertEqual(j.files.count, 1); XCTAssertEqual(j.dictation.count, 1)
        XCTAssertEqual(j.status, .failed)
    }

    func testAnOlderFileWithoutTheAutoFieldStillReads() throws {
        let old = Self.testFlightFile.replacingOccurrences(of: #""autoLength":true,"#, with: "")
        let d = JSONDecoder(); d.dateDecodingStrategy = .secondsSince1970
        let j = try d.decode(QueuedCreate.self, from: Data(old.utf8))
        XCTAssertNil(j.options.autoLength)
    }

    func testTheSnapshotFromTheSavedRequestHoldsEverythingWithAnEmptyMemory() throws {
        let j = try savedJob()
        let photos = [RestoredPhoto(data: Data([1, 2, 3]))]
        let s = SavedRequest.snapshot(job: j, photos: photos, memory: nil)      // the app was closed: nothing is remembered
        XCTAssertEqual(s.library.map(\.id), ["lib1", "lib2", "vid1"])
        XCTAssertEqual(s.library.map(\.isVideo), [false, false, true])      // a library item with a start/sound choice is a video
        XCTAssertEqual(s.libraryChoices, ["vid1": LibraryChoice(start: 3.5, sound: true)])
        XCTAssertEqual(s.clips.compactMap(\.serverID), ["clip-a", "clip-b"]); XCTAssertTrue(s.clips.allSatisfy { $0.phase == .ready })
        XCTAssertEqual(s.photos, photos)
        XCTAssertEqual(s.options?.autoLength, true); XCTAssertEqual(s.options?.language, "es"); XCTAssertEqual(s.options?.minutes, 2)
        XCTAssertEqual(s.dictationIDs, j.dictation)
        XCTAssertEqual(s.pendingID, j.id)
        XCTAssertFalse(s.isEmpty)
    }

    func testWhatThisSessionStillKnowsKeepsItsDetailsAndAddsNothingTwice() throws {
        let j = try savedJob()
        var known = LibraryPhoto(id: "lib2"); known.w = 640
        let extra = LibraryPhoto(id: "only-in-memory")
        var memClip = ClipEntry(id: "local", phase: .ready, serverID: "clip-b"); memClip.duration = 12
        let memory = RestoreSnapshot(library: [known, extra], libraryChoices: ["lib2": LibraryChoice(start: 1, sound: false)], clips: [memClip])
        let s = SavedRequest.snapshot(job: j, photos: [], memory: memory)
        XCTAssertEqual(s.library.map(\.id), ["lib1", "lib2", "vid1", "only-in-memory"])
        XCTAssertEqual(s.library.first { $0.id == "lib2" }?.w, 640)
        XCTAssertEqual(s.clips.map(\.serverID), ["clip-a", "clip-b"])
        XCTAssertEqual(s.clips.first { $0.serverID == "clip-b" }?.duration, 12)
        XCTAssertEqual(s.libraryChoices["vid1"], LibraryChoice(start: 3.5, sound: true))      // the saved choice wins and the session's one is kept for its own item
        XCTAssertNotNil(s.libraryChoices["lib2"])
    }

    func testACardThatWasNeverSavedUsesTheSessionAndTheOptionsOfTheCard() {
        var o = CreateOptions(minutes: 3); o.autoLength = false
        let s = SavedRequest.fromMemory(id: "p1", memory: RestoreSnapshot(library: [LibraryPhoto(id: "a")]), options: o, photos: [RestoredPhoto(data: Data([9]))])
        XCTAssertEqual(s.library.map(\.id), ["a"]); XCTAssertEqual(s.options?.minutes, 3); XCTAssertEqual(s.pendingID, "p1"); XCTAssertEqual(s.photos.count, 1)
        XCTAssertEqual(SavedRequest.fromMemory(id: "p2", memory: nil, options: o, photos: []).pendingID, "p2")
    }

    func testTheOptionsComeBackIntoTheForm_AutoStaysAuto() throws {
        let caps = CreateCapabilities.fallback
        var form = CreateForm()
        form.restore(options: try savedJob().options, caps: caps)
        XCTAssertEqual(form.autoPick, true)
        XCTAssertEqual(form.minutes, 2)
        XCTAssertEqual(form.platform, "youtube")
        var fixed = CreateOptions(minutes: 4); fixed.autoLength = nil
        form.restore(options: fixed, caps: caps)
        XCTAssertEqual(form.autoPick, false); XCTAssertEqual(form.minutes, 4)
    }

    // MARK: the limits and the checks

    func testTheTimeLimitGrowsWithTheCountAndHasAFloor() {
        XCTAssertEqual(RestoreLimits.overallSeconds(count: 0), 60)
        XCTAssertEqual(RestoreLimits.overallSeconds(count: 12), 60)
        XCTAssertEqual(RestoreLimits.overallSeconds(count: 500), 155)
        XCTAssertGreaterThan(RestoreLimits.overallSeconds(count: 400), RestoreLimits.overallSeconds(count: 200))
        XCTAssertEqual(RestoreLimits.overallSeconds(count: -3), 60)
    }

    func testLibraryChecksKeepTheOrderAndWhatCannotBeChecked() async {
        let items = (1...20).map { LibraryPhoto(id: "p\($0)") }
        let r = await AttachRestore.library(items) { id in
            switch id { case "p3", "p9": return .gone; case "p5": return .unknown; default: var f = LibraryPhoto(id: id); f.w = 1; return .found(f) }
        }
        XCTAssertEqual(r.gone, 2); XCTAssertEqual(r.unchecked, 0)
        XCTAssertEqual(r.items.map(\.id), items.map(\.id).filter { !["p3", "p9"].contains($0) })      // the request's order, the gone ones out, the unknown one kept
        XCTAssertEqual(r.items.first { $0.id == "p5" }?.w, 0)      // kept as it was
        XCTAssertEqual(r.items.first { $0.id == "p6" }?.w, 1)      // replaced by the server's copy
    }

    func testAnAskThatHangsIsKeptAndTheOthersAreStillAnswered() async {
        let items = (1...6).map { LibraryPhoto(id: "p\($0)") }
        let started = Date()
        let r = await AttachRestore.library(items, perAskSeconds: 0.2) { id in
            if id == "p2" { try? await Task.sleep(for: .seconds(30)); return .gone }      // never answers in time
            return .found(LibraryPhoto(id: id, w: 5))
        }
        XCTAssertLessThan(Date().timeIntervalSince(started), 5)
        XCTAssertEqual(r.items.count, 6); XCTAssertEqual(r.gone, 0)      // the hung one is kept, not dropped
        XCTAssertEqual(r.items.first { $0.id == "p2" }?.w, 0)
    }

    func testTheOverallLimitKeepsTheItemsItNeverReached() async {
        let items = (1...30).map { LibraryPhoto(id: "p\($0)") }
        let r = await AttachRestore.library(items, overallSeconds: 0.3, perAskSeconds: 5, parallel: 2) { id in
            try? await Task.sleep(for: .seconds(0.2)); return .gone      // every answer takes a while: only a few are in before the limit
        }
        XCTAssertEqual(r.items.count + r.gone, 30)      // nothing is lost without being counted
        XCTAssertGreaterThan(r.unchecked, 0)
        XCTAssertEqual(r.items.count, r.unchecked)      // the ones kept are the ones not checked
    }

    func testTheChecksRunAFewAtATime() async {
        final class Gauge: @unchecked Sendable { let l = NSLock(); var now = 0, peak = 0
            func enter() { l.withLock { now += 1; peak = max(peak, now) } }; func leave() { l.withLock { now -= 1 } } }
        let g = Gauge()
        let items = (1...40).map { LibraryPhoto(id: "p\($0)") }
        _ = await AttachRestore.library(items) { id in g.enter(); try? await Task.sleep(for: .milliseconds(20)); g.leave(); return .found(LibraryPhoto(id: id)) }
        XCTAssertLessThanOrEqual(g.peak, RestoreLimits.parallel)
        XCTAssertGreaterThan(g.peak, 1)
    }

    func testClipsThatAreGoneAreLeftOutAndOneThatHangsIsKept() async {
        let clips = ["s1", "s2", "s3"].map { ClipEntry(id: $0, phase: .ready, serverID: $0) }
        let r = await AttachRestore.clips(clips, room: 10, perAskSeconds: 0.2) { sid in
            if sid == "s2" { try? await Task.sleep(for: .seconds(30)); return .gone }
            if sid == "s3" { return .gone }
            return .found(ClipInfo(id: sid, status: "ready"))
        }
        XCTAssertEqual(r.entries.compactMap(\.serverID), ["s1", "s2"]); XCTAssertEqual(r.gone, 1)
    }
}
