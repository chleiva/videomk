import Foundation
import Testing
@testable import VideoMKCore

// A video of My media used in a new video (R186, docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6): which 5 seconds (default 0) and the sound (default off) asked once, "use for all",
// the prepare call and its poll, the `library_media` entries as {id, start, sound}, the 409 answers of Create.

private func spanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }

private final class ScriptedPrepare: ClipServing, @unchecked Sendable {
    private let lock = NSLock()
    private(set) var prepared: [(id: String, start: Double, sound: Bool)] = []
    private(set) var looks: [String] = []
    var first: ClipInfo = ClipInfo(id: "clip-1", status: "analysing")
    var statuses: [ClipInfo] = [ClipInfo(id: "clip-1", status: "analysing"), ClipInfo(id: "clip-1", status: "ready", duration: 5, hasAudio: true, audioUsed: false)]
    var refusal: Error?
    func createSlot(size: Int, contentType: String, useAudio: Bool, sha256: String?) async throws -> ClipSlotAnswer { throw APIError.server }
    func analyse(id: String) async throws -> ClipInfo { throw APIError.server }
    func status(id: String) async throws -> ClipInfo { lock.withLock { looks.append(id); return statuses[min(looks.count - 1, statuses.count - 1)] } }
    func delete(id: String) async throws {}
    func fromLibrary(libraryID: String, start: Double, sound: Bool) async throws -> ClipInfo {
        lock.withLock { prepared.append((libraryID, start, sound)) }
        if let refusal { throw refusal }
        return first
    }
}

private func video(_ id: String, duration: Double = 42, audio: Bool = true) -> LibraryPhoto {
    LibraryPhoto(id: id, w: 1920, h: 1080, bytes: 100, kind: "video", duration: duration, hasAudio: audio, original: true, usedSeconds: 5)
}

@MainActor private func model(_ api: ScriptedPrepare) -> LibraryClipsModel {
    var timing = ClipTiming(); timing.sleep = { _ in await Task.yield() }
    let m = LibraryClipsModel(timing: timing); m.attach(api: api); return m
}
@MainActor private func settle(_ m: LibraryClipsModel) async { for _ in 0..<400 where m.gate == .wait { try? await Task.sleep(for: .milliseconds(3)) } }

@Suite struct LibraryChoiceTests {
    @Test func theEntriesAreAnIdForAPhotoAndIdStartSoundForAChosenVideo() throws {
        let a = LibraryMediaRequests.entries(["p1", "v1", "v2"], choices: ["v1": LibraryChoice(start: 1.54, sound: true)])
        #expect(a.count == 3 && a[0] as? String == "p1" && a[2] as? String == "v2")
        let v = try #require(a[1] as? [String: Any])
        #expect(v["id"] as? String == "v1" && v["start"] as? Double == 1.5 && v["sound"] as? Bool == true, "one decimal kept")
        let json = try JSONEncoder().encode(LibraryMediaRequests.encodable(["p1", "v1"], choices: ["v1": LibraryChoice()]))
        let back = try #require(JSONSerialization.jsonObject(with: json) as? [Any])
        #expect(back[0] as? String == "p1" && (back[1] as? [String: Any])?["start"] as? Double == 0 && (back[1] as? [String: Any])?["sound"] as? Bool == false, "the defaults are sent: start 0, sound off")
        let body = LibraryMediaRequests.prepareBody(libraryID: "v1", start: -3, sound: false)
        #expect(body["library_id"] as? String == "v1" && body["start"] as? Double == 0 && body["sound"] as? Bool == false)
    }

    @Test func theFiveSecondsAlwaysFitInsideTheVideo() {
        #expect(LibraryCut.maxStart(duration: 42) == 37 && LibraryCut.maxStart(duration: 12.4) == 7 && LibraryCut.maxStart(duration: 5) == 0 && LibraryCut.maxStart(duration: 3) == 0 && LibraryCut.maxStart(duration: nil) == 0)
        #expect(LibraryCut.canChoose(duration: 42) && !LibraryCut.canChoose(duration: 5.2) && !LibraryCut.canChoose(duration: 3))
        #expect(LibraryCut.clamp(50, duration: 42) == 37 && LibraryCut.clamp(-1, duration: 42) == 0)
        #expect(LibraryCut.range(start: 12, duration: 42) == "0:12 - 0:17" && LibraryCut.range(start: 0, duration: 3) == "0:00 - 0:03")
    }

    @Test func aBriefRequestWritesTheChoicesToo() throws {
        let b = try JSONSerialization.jsonObject(with: JSONEncoder().encode(BriefRequest(prompt: "A day out with the family", options: CreateOptions(), mediaCount: 1, libraryMedia: ["p1", "v1"], libraryChoices: ["v1": LibraryChoice(start: 2, sound: true)]))) as? [String: Any]
        let entries = try #require(b?["library_media"] as? [Any])
        #expect(entries[0] as? String == "p1" && (entries[1] as? [String: Any])?["id"] as? String == "v1" && (entries[1] as? [String: Any])?["sound"] as? Bool == true)
    }

}

// These two use the shared URLProtocol stub, so they join the serialized CoreTests suite.
extension CoreTests {
    @Test func createSendsTheChosenEntriesAndAnswers409() async throws {
        nonisolated(unsafe) var body: [String: Any] = [:]
        StubProtocol.handler = { req in body = (try? JSONSerialization.jsonObject(with: req.bodyData ?? Data()) as? [String: Any]) ?? [:]; return (202, Data(#"{"video_id":"abc"}"#.utf8)) }
        let api = APIClient(config: config, auth: FixedAuth(), session: stubSession())
        _ = try await api.startVideo(prompt: "A day out with the family", clientRequestID: "r", libraryMedia: ["p1", "v1"], libraryChoices: ["v1": LibraryChoice(start: 12.04, sound: false)])
        let entries = try #require(body["library_media"] as? [Any])
        #expect(entries[0] as? String == "p1")
        let e = try #require(entries[1] as? [String: Any])
        #expect(e["id"] as? String == "v1" && e["start"] as? Double == 12 && e["sound"] as? Bool == false)
        StubProtocol.handler = { _ in (409, Data(#"{"code":"video_preparing","message":"Preparing."}"#.utf8)) }
        await #expect(throws: APIError.libraryClip(code: "video_preparing", message: "Preparing.")) { _ = try await api.startVideo(prompt: "A day out with the family", clientRequestID: "r2", libraryMedia: ["v1"]) }
        StubProtocol.handler = { _ in (409, Data(#"{"code":"video_not_prepared"}"#.utf8)) }
        do { _ = try await api.startVideo(prompt: "A day out with the family", clientRequestID: "r3", libraryMedia: ["v1"]); Issue.record("expected a throw") }
        catch let e as APIError { if case .libraryClip(let code, let m) = e { #expect(code == "video_not_prepared" && !m.isEmpty) } else { Issue.record("wrong error \(e)") } }
        StubProtocol.handler = { _ in (409, Data(#"{"status":"processing"}"#.utf8)) }
        await #expect(throws: APIError.notReady(VideoStatus(serverStatus: "processing"))) { _ = try await api.startVideo(prompt: "A day out with the family", clientRequestID: "r4") }
    }

    @Test func thePrepareCallIsPostedToFromLibrary() async throws {
        nonisolated(unsafe) var path = "", body: [String: Any] = [:]
        StubProtocol.handler = { req in path = req.url?.path ?? ""; body = (try? JSONSerialization.jsonObject(with: req.bodyData ?? Data()) as? [String: Any]) ?? [:]; return (202, Data(#"{"clip":{"id":"c9","status":"analysing"}}"#.utf8)) }
        let client = ClipAPI(client: APIClient(config: config, auth: FixedAuth(), session: stubSession()), base: URL(string: "https://clips.test/prod")!)
        let clip = try await client.fromLibrary(libraryID: "v1", start: 3.25, sound: true)
        #expect(path.hasSuffix("/video-uploads/from-library") && body["library_id"] as? String == "v1" && body["start"] as? Double == 3.3 && body["sound"] as? Bool == true)
        #expect(clip.id == "c9" && !clip.ready)
    }
}

@Suite struct LibraryClipsModelTests {
    @Test @MainActor func aNewVideoAsksOnceAndPhotosNeverDo() {
        let m = model(ScriptedPrepare())
        m.sync([LibraryPhoto(id: "p1"), video("v1"), video("v2"), video("v1")])
        #expect(m.entries.map(\.id) == ["v1", "v2"] && m.asking.map(\.id) == ["v1", "v2"] && m.gate == .wait)
        m.sync([video("v1"), video("v3")])
        #expect(m.entries.map(\.id) == ["v1", "v3"] && m.asking.map(\.id) == ["v1", "v3"], "v2 left the draft")
    }

    @Test @MainActor func theAnswerPreparesThatCutAndTheClipIsPolledUntilReady() async {
        let api = ScriptedPrepare(), m = model(api)
        m.sync([video("v1")])
        m.choose("v1", LibraryChoice(start: 12, sound: true))
        #expect(m.asking.isEmpty, "answered once")
        await settle(m)
        #expect(m.gate == .go && m.entries[0].isReady && m.entries[0].clipID == "clip-1")
        #expect(api.prepared.count == 1 && api.prepared[0].id == "v1" && api.prepared[0].start == 12 && api.prepared[0].sound)
        #expect(api.looks == ["clip-1", "clip-1"], "the existing clip status, polled like a phone-picked clip")
        #expect(m.choices() == ["v1": LibraryChoice(start: 12, sound: true)])
    }

    @Test @MainActor func aCutPreparedBeforeAnswersAtOnceAndNothingIsPolled() async {
        let api = ScriptedPrepare(); api.first = ClipInfo(id: "clip-9", status: "ready", duration: 5)
        let m = model(api)
        m.sync([video("v1")]); m.choose("v1", LibraryChoice())
        await settle(m)
        #expect(m.entries[0].isReady && m.entries[0].clipID == "clip-9" && api.looks.isEmpty)
    }

    @Test @MainActor func theDefaultsAreTheFirstFiveSecondsWithNoSound() async {
        let api = ScriptedPrepare(), m = model(api)
        m.sync([video("v1"), video("v2")])
        m.dismiss()                                    // the sheet was closed without an answer
        await settle(m)
        #expect(api.prepared.map(\.start) == [0, 0] && api.prepared.map(\.sound) == [false, false])
        #expect(m.choices().values.allSatisfy { $0 == LibraryChoice() })
    }

    @Test @MainActor func aVideoWithNoSoundNeverAsksForIt() async {
        let api = ScriptedPrepare(), m = model(api)
        m.sync([video("v1", audio: false)])
        m.choose("v1", LibraryChoice(start: 0, sound: true))
        await settle(m)
        #expect(api.prepared[0].sound == false)
    }

    @Test @MainActor func useForAllKeepsEachStartInsideItsOwnLength() async {
        let api = ScriptedPrepare(), m = model(api)
        m.sync([video("v1", duration: 40), video("v2", duration: 8), video("v3", duration: 3)])
        m.chooseAll(LibraryChoice(start: 20, sound: true))
        await settle(m)
        let byID = Dictionary(uniqueKeysWithValues: api.prepared.map { ($0.id, $0) })
        #expect(byID["v1"]?.start == 20 && byID["v2"]?.start == 3 && byID["v3"]?.start == 0)
        #expect(api.prepared.allSatisfy { $0.sound }, "one sound answer for the whole batch")
    }

    @Test @MainActor func changingTheCutPreparesTheNewOneAndTheSameAnswerChangesNothing() async {
        let api = ScriptedPrepare(), m = model(api)
        m.sync([video("v1")]); m.choose("v1", LibraryChoice(start: 4, sound: false)); await settle(m)
        m.reopen("v1")
        #expect(m.asking.map(\.id) == ["v1"], "tapping the video reopens the question")
        m.choose("v1", LibraryChoice(start: 4, sound: false))
        #expect(m.asking.isEmpty && api.prepared.count == 1, "the same answer: nothing is prepared again")
        m.reopen("v1"); m.choose("v1", LibraryChoice(start: 10, sound: false)); await settle(m)
        #expect(api.prepared.map(\.start) == [4, 10] && m.entries[0].isReady)
    }

    @Test @MainActor func closingTheSheetOnAReopenedVideoLeavesItAsItWas() async {
        let api = ScriptedPrepare(), m = model(api)
        m.sync([video("v1")]); m.choose("v1", LibraryChoice(start: 4)); await settle(m)
        m.reopen("v1"); m.dismiss()
        #expect(m.asking.isEmpty && m.entries[0].choice?.start == 4 && api.prepared.count == 1)
    }

    @Test @MainActor func aRefusalOrARejectionIsAFailureCreateAsksToRemoveAndNeverAQuietDrop() async {
        let api = ScriptedPrepare(); api.refusal = ClipRefusal(http: 429, code: "video_upload_quota", text: "You have used today's clips.")
        let m = model(api)
        m.sync([video("v1")]); m.choose("v1", LibraryChoice()); await settle(m)
        guard case .failed(let f) = m.entries[0].phase else { Issue.record("expected a failure"); return }
        #expect(f.problem == .dailyLimit && LibraryClipWords.failure(f) == "You have used today's clips.", "a limit is the server's words, never ours")
        #expect(m.gate == .remove && m.choices().isEmpty)
        let api2 = ScriptedPrepare(); api2.first = ClipInfo(id: "c", status: "rejected", code: "rejected")
        let m2 = model(api2)
        m2.sync([video("v1")]); m2.choose("v1", LibraryChoice()); await settle(m2)
        guard case .failed(let f2) = m2.entries[0].phase else { Issue.record("expected a failure"); return }
        #expect(f2.problem == .rejected && m2.gate == .remove)
        api2.first = ClipInfo(id: "clip-1", status: "ready", duration: 5)
        m2.retry("v1"); await settle(m2)
        #expect(m2.gate == .go)
        m2.remove("v1")
        #expect(m2.isEmpty && m2.gate == .go)
    }

    @Test @MainActor func create409PreparesAgainAndWaitsForTheCut() async {
        let api = ScriptedPrepare(), m = model(api)
        m.sync([video("v1"), video("v2")]); m.chooseAll(LibraryChoice()); await settle(m)
        #expect(m.gate == .go && api.prepared.count == 2)
        m.reprepareAll()
        #expect(m.gate == .wait)
        let ok = await m.settled(timeout: 5)
        #expect(ok && api.prepared.count == 4, "each video is prepared again with the same choices (the server answers a cached cut at once)")
    }

    @Test @MainActor func clearGoesWithTheVideoThatWasSent() {
        let m = model(ScriptedPrepare())
        m.sync([video("v1")]); m.choose("v1", LibraryChoice())
        m.clear()
        #expect(m.isEmpty && m.gate == .go)
    }

    @Test func theWordsAreTheOnesAndroidUsesInBothLanguages() {
        let e = LibraryClip(video: video("v1", duration: 20), choice: LibraryChoice(start: 3, sound: true), phase: .ready)
        #expect(LibraryClipWords.tile(e).contains("0:03 - 0:08") || Localization.shared.language == .es)
        #expect(LibraryClipWords.sound(LibraryChoice(sound: true)) == "Sound on" && LibraryClipWords.sound(LibraryChoice()) == "Sound off" || Localization.shared.language == .es)
        spanish {
            #expect(tr("mvid.pick.use_all", 4) == "Usar el mismo sonido en los 4 videos" && tr("mvid.pick.use_all", 1) == "Usar para este video")
            #expect(LibraryClipWords.sound(LibraryChoice(sound: true)) == "Con sonido" && tr("mvid.prep.n", 3) == "Preparando 3 videos")
            #expect(tr("mvid.pick.sound") == "Usar el sonido de este video" && tr("mvid.create.preparing_wait").hasPrefix("Tus videos se están preparando"))
        }
    }
}
