import Foundation
import Testing
@testable import VideoMKCore

// A video of My media used in a new video (R186, docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6): which 5 seconds (default 0) and the sound (default off) asked once, "use for all",
// the prepare call and its poll, the `library_media` entries as {id, start, sound}, the 409 answers of Create.

private func spanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }

private func video(_ id: String, duration: Double = 42, audio: Bool = true) -> LibraryPhoto {
    LibraryPhoto(id: id, w: 1920, h: 1080, bytes: 100, kind: "video", duration: duration, hasAudio: audio, original: true, usedSeconds: 5)
}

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

    @Test func aRequestWithLibraryMediaSaysPrepareAfterCreateAndOneWithoutSaysNothingNew() async throws {
        nonisolated(unsafe) var body: [String: Any] = [:]
        StubProtocol.handler = { req in body = (try? JSONSerialization.jsonObject(with: req.bodyData ?? Data()) as? [String: Any]) ?? [:]; return (202, Data(#"{"video_id":"abc"}"#.utf8)) }
        let api = APIClient(config: config, auth: FixedAuth(), session: stubSession())
        _ = try await api.startVideo(prompt: "A day out with the family", clientRequestID: "r", libraryMedia: ["v1"])
        #expect(body["prepare_after_create"] as? Bool == true, "the server prepares the video AFTER it accepted the request")
        _ = try await api.startVideo(prompt: "A day out with the family", clientRequestID: "r2")
        #expect(body["prepare_after_create"] == nil)
    }

    @Test func theTooManyVideosCodeIsItsOwnErrorWithOurPlainSentenceAndTheOldTextStillReadsAsAnEdit() async throws {
        let api = APIClient(config: config, auth: FixedAuth(), session: stubSession())
        StubProtocol.handler = { _ in (400, Data(#"{"code":"too_many_video_clips","message":"'video_assets' must be a list of at most 6 different clip ids","user_message":"x","max":6}"#.utf8)) }
        await #expect(throws: APIError.tooManyVideos(max: 6)) { _ = try await api.startVideo(prompt: "A day out with the family", clientRequestID: "r") }
        #expect(APIError.tooManyVideos(max: 6).message == "A video can use up to 6 photos and videos together. Remove some and send it again.")
        StubProtocol.handler = { _ in (400, Data(#"{"message":"'video_assets' must be a list of at most 6 different clip ids"}"#.utf8)) }
        do { _ = try await api.startVideo(prompt: "A day out with the family", clientRequestID: "r2"); Issue.record("expected a throw") }
        catch let e as APIError { #expect(RejectText.plain(e.message).editable) }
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
        let m = LibraryClipsModel()
        m.sync([LibraryPhoto(id: "p1"), video("v1"), video("v2"), video("v1")])
        #expect(m.entries.map(\.id) == ["v1", "v2"] && m.asking.map(\.id) == ["v1", "v2"])
        m.sync([video("v1"), video("v3")])
        #expect(m.entries.map(\.id) == ["v1", "v3"] && m.asking.map(\.id) == ["v1", "v3"], "v2 left the draft")
    }

    @Test @MainActor func theAnswerIsOnlyRecordedWithItsStartAndSoundAndNothingIsPreparedOnThePhone() {
        let m = LibraryClipsModel()
        m.sync([video("v1")])
        m.choose("v1", LibraryChoice(start: 12, sound: true))
        #expect(m.asking.isEmpty && m.entries[0].isReady && m.entries[0].choice == LibraryChoice(start: 12, sound: true))
        #expect(m.choices() == ["v1": LibraryChoice(start: 12, sound: true)])
        m.reopen("v1")
        #expect(m.asking.map(\.id) == ["v1"], "tapping the video reopens the question")
        m.choose("v1", LibraryChoice(start: 10, sound: false))
        #expect(m.asking.isEmpty && m.choices()["v1"]?.start == 10)
    }

    @Test @MainActor func theDefaultsAreTheFirstFiveSecondsWithNoSound() {
        let m = LibraryClipsModel()
        m.sync([video("v1"), video("v2")])
        m.dismiss()                                    // the sheet was closed without an answer
        #expect(m.choices() == ["v1": LibraryChoice(), "v2": LibraryChoice()] && m.entries.allSatisfy(\.isReady))
    }

    @Test @MainActor func aVideoWithNoSoundNeverAsksForIt() {
        let m = LibraryClipsModel()
        m.sync([video("v1", audio: false)])
        m.choose("v1", LibraryChoice(start: 0, sound: true))
        #expect(m.choices()["v1"]?.sound == false)
    }

    @Test @MainActor func useForAllKeepsEachStartInsideItsOwnLength() {
        let m = LibraryClipsModel()
        m.sync([video("v1", duration: 40), video("v2", duration: 8), video("v3", duration: 3)])
        m.chooseAll(LibraryChoice(start: 20, sound: true))
        let c = m.choices()
        #expect(c["v1"]?.start == 20 && c["v2"]?.start == 3 && c["v3"]?.start == 0)
        #expect(c["v1"]?.sound == true && c["v2"]?.sound == true, "one sound answer for the whole batch (a video without sound keeps none)")
    }

    @Test @MainActor func closingTheSheetOnAReopenedVideoLeavesItAsItWas() {
        let m = LibraryClipsModel()
        m.sync([video("v1")]); m.choose("v1", LibraryChoice(start: 4))
        m.reopen("v1"); m.dismiss()
        #expect(m.asking.isEmpty && m.entries[0].choice?.start == 4)
    }

    @Test @MainActor func aVideoNobodyAnsweredIsStillPartOfTheRequestAsItsPlainIdAndRemovingOrClearingLeavesNothing() {
        let m = LibraryClipsModel()
        m.sync([video("v1"), video("v2")]); m.choose("v2", LibraryChoice(start: 1))
        #expect(m.choices() == ["v2": LibraryChoice(start: 1)])
        #expect(LibraryMediaRequests.entries(["v1", "v2"], choices: m.choices())[0] as? String == "v1")
        m.remove("v2"); #expect(m.entries.map(\.id) == ["v1"])
        m.clear(); #expect(m.isEmpty && m.choices().isEmpty)
    }

    @Test func theServerListSaysWhatItIsDoingAndWhatItLeftOut() throws {
        func item(_ json: String) throws -> VideoItem { try JSONDecoder().decode(VideoItem.self, from: Data(json.utf8)) }
        let making = try item(#"{"video_id":"a","status":"STARTED_PROCESSING","phase":"preparing"}"#)
        #expect(making.preparing && making.skippedMedia == 0)
        let done = try item(#"{"video_id":"b","status":"COMPLETE","skipped_media":[{"id":"L1","reason":"unusable"},{"id":"L2","reason":"gone"}]}"#)
        #expect(!done.preparing && done.skippedMedia == 2)
        let old = try item(#"{"video_id":"c","status":"COMPLETE"}"#)
        #expect(!old.preparing && old.skippedMedia == 0, "an older server says nothing of this")
    }

    @Test func theWordsOfThePhasesAndOfTheNoteAreInBothLanguages() {
        #expect(tr("making.line.preparing") == "Getting your videos ready" && tr("videos.made_without", 1) == "Made without 1 clip that could not be used" && tr("videos.made_without", 2) == "Made without 2 clips that could not be used")
        spanish {
            #expect(tr("making.line.preparing") == "Preparando tus videos" && tr("videos.made_without", 1) == "Hecho sin 1 clip que no se pudo usar" && tr("videos.made_without", 3) == "Hecho sin 3 clips que no se pudieron usar")
            #expect(tr("videos.uploading_photos", 2, 5) == "Enviando tus archivos, 2 de 5" && LibraryClipWords.sound(LibraryChoice(sound: true)) == "Con sonido")
        }
        #expect(tr("videos.uploading_photos", 2, 5) == "Sending your files, 2 of 5")
    }

    @Test func aStalledClipOfThePhoneNeverHoldsCreateAndAFailedOneStillAsksToBeRemoved() {
        let ready = ClipEntry(id: "a", phase: .ready)
        let stalled = ClipEntry(id: "b", phase: .failed(ClipFailure(.stalled)))
        let rejected = ClipEntry(id: "c", phase: .failed(ClipFailure(.rejected)))
        #expect(VideoClipRules.createGate([ready, stalled]) == .go)
        #expect(VideoClipRules.createGate([ready, stalled, rejected]) == .remove)
        #expect(VideoClipRules.createGate([ClipEntry(id: "d", phase: .analysing(slow: true))]) == .wait)
    }

    @Test func theWordsAreTheOnesAndroidUsesInBothLanguages() {
        let e = LibraryClip(video: video("v1", duration: 20), choice: LibraryChoice(start: 3, sound: true), phase: .ready)
        #expect(LibraryClipWords.tile(e).contains("0:03 - 0:08") || Localization.shared.language == .es)
        #expect(LibraryClipWords.sound(LibraryChoice(sound: true)) == "Sound on" && LibraryClipWords.sound(LibraryChoice()) == "Sound off" || Localization.shared.language == .es)
        spanish {
            #expect(tr("mvid.pick.use_all", 4) == "Usar el mismo sonido en los 4 videos" && tr("mvid.pick.use_all", 1) == "Usar para este video")
            #expect(tr("mvid.pick.sound") == "Usar el sonido de este video")
        }
    }
}
