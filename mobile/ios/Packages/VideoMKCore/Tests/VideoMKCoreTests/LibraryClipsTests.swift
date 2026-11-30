import Foundation
import Testing
@testable import VideoMKCore

// A video of My media used in a new video (R186, docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6; R252: nothing is asked): ready at once with {start 0, sound}, the sound is the one Options switch,
// the prepare call, the `library_media` entries as {id, start, sound}, the 409 answers of Create.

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
    @Test @MainActor func aNewVideoIsReadyAtOnceWithNoQuestionAndPhotosAreNeverPartOfIt() {
        let m = LibraryClipsModel()
        m.sync([LibraryPhoto(id: "p1"), video("v1"), video("v2"), video("v1")])
        #expect(m.entries.map(\.id) == ["v1", "v2"] && m.choices() == ["v1": LibraryChoice(start: 0, sound: true), "v2": LibraryChoice(start: 0, sound: true)], "from the start, with the sound the switch says (on by default)")
        m.sync([video("v1"), video("v3")])
        #expect(m.entries.map(\.id) == ["v1", "v3"], "v2 left the draft")
    }

    @Test @MainActor func theOneSwitchDecidesTheSoundOfEveryVideoAndAVideoWithNoSoundNeverUsesAny() {
        let m = LibraryClipsModel()
        m.sync([video("v1"), video("v2", audio: false)])
        #expect(m.choices()["v1"]?.sound == true && m.choices()["v2"]?.sound == false)
        m.setSound(false)
        #expect(m.choices().values.allSatisfy { !$0.sound && $0.start == 0 })
        m.sync([video("v1"), video("v2", audio: false), video("v3")])
        #expect(m.choices()["v3"]?.sound == false, "a video that comes later follows the switch")
        m.setSound(true)
        #expect(m.choices()["v1"]?.sound == true && m.choices()["v3"]?.sound == true && m.choices()["v2"]?.sound == false)
    }

    @Test @MainActor func everyVideoIsPartOfTheRequestWithItsChoiceAndRemovingOrClearingLeavesNothing() {
        let m = LibraryClipsModel()
        m.sync([video("v1"), video("v2")])
        let entries = LibraryMediaRequests.entries(["v1", "v2"], choices: m.choices())
        #expect((entries[0] as? [String: Any])?["id"] as? String == "v1" && (entries[1] as? [String: Any])?["start"] as? Double == 0)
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
        #expect(!old.preparing && old.skippedMedia == 0 && old.leftOutText == nil && old.leftOutLine == nil, "an older server says nothing of this")
    }

    @Test func theLeftOutLineIsTheServersAndShowsOnlyWhenSomethingWasLeftOut() throws {
        func item(_ json: String) throws -> VideoItem { try JSONDecoder().decode(VideoItem.self, from: Data(json.utf8)) }
        let some = try item(#"{"video_id":"a","status":"COMPLETE","left_out":{"count":14},"left_out_line":"We used 61 of your 75 photos and 4:10 of your 1 h 32 min of video.","partial_line":"We couldn't use 1 of your videos. The rest are in your video."}"#)
        #expect(some.leftOutText == "We used 61 of your 75 photos and 4:10 of your 1 h 32 min of video." && some.leftOutCount == 14 && some.partialLine?.hasPrefix("We couldn't use 1") == true)
        let none = try item(#"{"video_id":"b","status":"COMPLETE","left_out":{"count":0},"left_out_line":"Everything was used."}"#)
        #expect(none.leftOutText == nil, "nothing is shown when everything was used")
        let blank = try item(#"{"video_id":"c","status":"COMPLETE","left_out":{"count":2},"left_out_line":"   "}"#)
        #expect(blank.leftOutText == nil)
    }

    @Test func theWordsOfThePhasesAndOfTheNoteAreInBothLanguages() {
        #expect(tr("making.line.preparing") == "Getting your videos ready")
        spanish { #expect(tr("making.line.preparing") == "Preparando tus videos") }
        #expect(tr("videos.uploading_photos", 2, 5) == "Sending your files, 2 of 5")
        spanish { #expect(tr("videos.uploading_photos", 2, 5) == "Enviando tus archivos, 2 de 5") }
    }

    @Test func aStalledVideoOfThePhoneNeverHoldsCreateAndAFailedOneStillAsksToBeRemoved() {
        let ready = ClipEntry(id: "a", phase: .ready)
        let stalled = ClipEntry(id: "b", phase: .failed(ClipFailure(.stalled)))
        let rejected = ClipEntry(id: "c", phase: .failed(ClipFailure(.rejected)))
        #expect(VideoClipRules.createGate([ready, stalled]) == .go)
        #expect(VideoClipRules.createGate([ready, stalled, rejected]) == .remove)
        #expect(VideoClipRules.createGate([ClipEntry(id: "d", phase: .analysing(slow: true))]) == .wait)
        #expect(VideoClipRules.createGate([ClipEntry(id: "e", phase: .held(wifi: true))]) == .wait, "a video held for Wi-Fi is still on its way")
    }
}
