import Foundation
import Testing
@testable import VideoMKCore

// R207 (29 Nov 2026): the owner's TestFlight build showed an empty Options sheet, the colour themes under the Look pill and Shorts / Instagram as "coming soon".
// What is pinned here: the capabilities of a QA-shaped stage decode into what the Create screen offers (looks, colours, backgrounds, formats), the bare fallback never claims
// "coming soon", the last answer is kept on the phone, and the videos of a pick always end in tiles or in one sentence.

private func fixture() throws -> Data { try Data(contentsOf: URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("Fixtures/capabilities_qa_like.json")) }
private func qaCaps() throws -> CreateCapabilities { try JSONDecoder().decode(CreateCapabilities.self, from: fixture()) }

@Suite struct CreateCapabilitiesQAShapeTests {
    @Test func theQAShapedAnswerOffersEveryFormatAndTheRealLooks() throws {
        let caps = try qaCaps()
        #expect(caps.fromServer)
        #expect(caps.readyAspects.map(\.id) == ["16:9", "9:16", "1:1", "4:5"])
        #expect(caps.aspects.filter(\.beta).map(\.id) == ["9:16", "1:1", "4:5"])
        // the format menu: every chip is selectable; the beta ones carry the flag (a small "Beta"), none is "coming soon"
        let chips = PlatformChips.make(caps)
        #expect(chips.allSatisfy { $0.supported })
        #expect(chips.first { $0.label == "Shorts · Reels · TikTok" }?.beta == true)
        #expect(chips.first { $0.id == "youtube" }?.beta == false)
        // the Look pill opens these, never the colour themes
        let looks = try #require(caps.looks)
        #expect(looks.options.map(\.id) == ["auto", "real", "whiteboard", "cartoon"])
        #expect(!looks.options.map(\.id).contains("midnight"))
        #expect(looks.wishes.map(\.id) == ["gas-brand-dark", "gas-ember-dark", "gas-aurora-dark", "gas-brand-light", "animated", "none"])
    }

    @Test func aBetaShapeIsAReadyShapeEvenWhenTheAnswerOmitsReady() throws {
        let caps = try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{"aspects":[{"id":"16:9","label":"Landscape","ready":true},{"id":"9:16","label":"Vertical","beta":true},{"id":"1:1","label":"Square"}],"resolutions":[{"id":"1080p"}]}"#.utf8))
        #expect(caps.aspect("9:16")?.ready == true && caps.aspect("9:16")?.beta == true)
        #expect(caps.aspect("1:1")?.ready == false)       // neither ready nor beta: not offered
        #expect(caps.isSupported(aspect: "9:16", resolution: "1080p"))
    }

    @Test func theFallbackIsNotTheServersWordAndDoesNotKeepTheChipsFromWorking() {
        let fallback = CreateCapabilities.fallback
        #expect(!fallback.fromServer)                      // Create says "loading" or "not available right now" for these, never "coming soon"
        let chips = PlatformChips.make(fallback)
        #expect(chips.filter(\.supported).map(\.id) == ["youtube", "linkedin", "x", "other"])
        #expect(chips.filter { !$0.supported }.count == 2)
        #expect(fallback.looks == nil)
    }
}

@Suite struct OptionsSectionsTests {
    private func choice(_ look: String) -> LookChoice { var c = LookChoice(); c.look = look; return c }

    @Test func theOptionsSheetShowsWhatEachLookCanHonour() throws {
        let looks = try #require(try qaCaps().looks)
        let auto = OptionsRules.sections(choice("auto"), caps: looks, attached: .nothing)
        #expect(auto.colors && auto.background && auto.footnote == nil)
        let real = OptionsRules.sections(choice("real"), caps: looks, attached: .nothing)
        #expect(real.colors && real.background)
        let board = OptionsRules.sections(choice("whiteboard"), caps: looks, attached: .nothing)
        #expect(!board.colors && !board.background && board.footnote == .whiteboard)
        let cartoon = OptionsRules.sections(choice("cartoon"), caps: looks, attached: .nothing)
        #expect(cartoon.colors && !cartoon.background && cartoon.footnote == .cartoon)
        // the person's own pictures or slides keep a still background
        #expect(OptionsRules.sections(choice("real"), caps: looks, attached: .init(photos: true)).background == false)
        #expect(OptionsRules.sections(choice("real"), caps: looks, attached: .init(photos: true)).colors)
        // no picker (an older server, or nothing loaded): no Colors and no Background to show
        #expect(OptionsRules.sections(choice("auto"), caps: nil, attached: .nothing) == .init(colors: false, background: false))
    }

    @Test func backgroundChipsFollowTheColorsAndAMismatchGoesBackToAuto() throws {
        let wishes = try #require(try qaCaps().looks).wishes
        #expect(OptionsRules.fit(wishes, colors: nil).count == 6)
        #expect(OptionsRules.fit(wishes, colors: .paper).map(\.id) == ["gas-brand-light", "animated", "none"])
        #expect(OptionsRules.fit(wishes, colors: .midnight).map(\.id) == ["gas-brand-dark", "gas-aurora-dark", "animated", "none"])
        #expect(OptionsRules.fit(wishes, colors: .sunrise).map(\.id) == ["gas-ember-dark", "animated", "none"])
        let purple = "with a purple 3D background"
        let toSunrise = OptionsRules.pickColors(.sunrise, wish: purple, wishes: wishes)
        #expect(toSunrise.wish == nil && toSunrise.reset)
        let toMidnight = OptionsRules.pickColors(.midnight, wish: purple, wishes: wishes)
        #expect(toMidnight.wish == purple && !toMidnight.reset)
        #expect(OptionsRules.pickColors(.paper, wish: nil, wishes: wishes).reset == false)
    }

    @Test func aHiddenChoiceIsKeptOnScreenButNeverSent() throws {
        let looks = try #require(try qaCaps().looks)
        var o = CreateOptions(look: .sunrise, lookChoice: choice("whiteboard"), backgroundWish: "with a warm 3D background")
        var r = OptionsRules.forRequest(o, caps: looks, attached: .nothing, ownMediaAttached: false, ownMediaOnly: true)
        #expect(r.look == nil && r.backgroundWish == nil)
        o.lookChoice = choice("real")
        r = OptionsRules.forRequest(o, caps: looks, attached: .nothing, ownMediaAttached: false, ownMediaOnly: true)
        #expect(r.look == .sunrise && r.backgroundWish == "with a warm 3D background")
        r = OptionsRules.forRequest(o, caps: looks, attached: .init(photos: true), ownMediaAttached: true, ownMediaOnly: true)
        #expect(r.look == .sunrise && r.backgroundWish == nil && r.ownMediaOnly == true)
        o.lookChoice = choice("cartoon")
        r = OptionsRules.forRequest(o, caps: looks, attached: .nothing, ownMediaAttached: false, ownMediaOnly: true)
        #expect(r.look == .sunrise && r.backgroundWish == nil)
    }

    @Test func theBackgroundPhraseGoesAtTheEndOfTheDescription() {
        var o = CreateOptions(); o.backgroundWish = "with a purple 3D background"
        let f = GenerateBody.fields(prompt: "A video about bees", clientRequestID: "c1", options: o, media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [])
        #expect(f["prompt"] as? String == "A video about bees with a purple 3D background")
        let own = GenerateBody.fields(prompt: "A video about bees", clientRequestID: "c1", options: o, media: ["m1"], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [])
        #expect(own["prompt"] as? String == "A video about bees")      // photos keep a still background
        #expect(CreateOptions().backgroundWish == nil)
    }
}

@Suite struct CapsCacheTests {
    private func cache() -> CapsCache { CapsCache(directory: FileManager.default.temporaryDirectory.appendingPathComponent("caps-\(UUID().uuidString)")) }

    @Test func theLastGoodAnswerComesBackForTheSameAccountAndLanguageOnly() throws {
        let c = cache(), body = try fixture()
        #expect(c.load(userID: "u1", locale: "en") == nil)
        #expect(c.save(body, userID: "u1", locale: "en"))
        let back = try #require(c.load(userID: "u1", locale: "en"))
        #expect(back.readyAspects.count == 4 && back.looks != nil && back.fromServer)       // everything the picker needs, including the looks
        #expect(c.load(userID: "u2", locale: "en") == nil && c.load(userID: "u1", locale: "es") == nil)
        c.clear()
        #expect(c.load(userID: "u1", locale: "en") == nil)
    }

    @Test func aBrokenAnswerNeverReplacesAGoodOne() throws {
        let c = cache()
        #expect(c.save(try fixture(), userID: "u1", locale: "en"))
        #expect(!c.save(Data("<html>502</html>".utf8), userID: "u1", locale: "en"))
        #expect(!c.save(Data(#"{"aspects":[]}"#.utf8), userID: "u1", locale: "en"))
        #expect(c.load(userID: "u1", locale: "en")?.readyAspects.count == 4)
    }
}

// MARK: videos of one pick

private struct FakeMovie: PickedMovieSource {
    var file: URL?
    var delay = 0
    var problem: ClipProblem?
    func loadMovie() async throws -> URL {
        if delay > 0 { try await Task.sleep(for: .milliseconds(delay)) }
        if let problem { throw PickedMovieError(problem) }
        guard let file else { throw CocoaError(.fileReadUnknown) }       // iCloud did not deliver it, an unreadable HDR or Cinematic file...
        return file
    }
}

private final class StillMedia: ClipMediaTools, @unchecked Sendable {
    func probe(_ file: URL) async -> ClipProbe? { ClipProbe(duration: 2, hasAudio: false, width: 1080, height: 1920, thumbnail: Data([1])) }
    func trim(_ src: URL, to dst: URL, seconds: Double, keepAudio: Bool) async -> Bool { false }
    func thumbnail(_ file: URL) async -> Data? { Data([9]) }
}

private final class LongMedia: ClipMediaTools, @unchecked Sendable {
    func probe(_ file: URL) async -> ClipProbe? { ClipProbe(duration: 1800, hasAudio: false, width: 3840, height: 2160, thumbnail: Data([1])) }
    func trim(_ src: URL, to dst: URL, seconds: Double, keepAudio: Bool) async -> Bool { try? Data(count: 2000).write(to: dst); return true }
    func thumbnail(_ file: URL) async -> Data? { Data([9]) }
}

private func movie(_ ext: String = "mov") throws -> URL {
    let dir = FileManager.default.temporaryDirectory.appendingPathComponent("pick-\(UUID().uuidString)", isDirectory: true)
    try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    let url = dir.appendingPathComponent("\(UUID().uuidString).\(ext)"); try (Data(UUID().uuidString.utf8) + Data(count: 4096)).write(to: url); return url      // R357: each file is its own recording
}

@MainActor private func clips(caps: VideoUploadCapabilities? = VideoUploadCapabilities(clipsPerVideo: 6)) -> ClipsModel {
    let m = ClipsModel(media: StillMedia(), directory: FileManager.default.temporaryDirectory.appendingPathComponent("clips-\(UUID().uuidString)"))
    m.setCaps(caps); return m
}

@MainActor @Suite struct VideoPickTests {
    @Test func threeVideosGetThreeTilesAtOnceAndEachFileGoesIn() async throws {
        let m = clips()
        var said: [String] = []
        let files = [FakeMovie(file: try movie(), delay: 30), FakeMovie(file: try movie("mp4"), delay: 30), FakeMovie(file: try movie(), delay: 30)]
        let task = Task { @MainActor in await VideoPick.attach(files, to: m) { said.append($0) } }
        try await Task.sleep(for: .milliseconds(5))
        #expect(m.entries.count == 3 && m.entries.allSatisfy { $0.phase == .inspecting })       // the tiles (with their spinner) are there before any file is
        await task.value
        #expect(said.isEmpty)
        for _ in 0..<200 where m.entries.contains(where: { $0.phase == .inspecting }) { try await Task.sleep(for: .milliseconds(5)) }
        #expect(m.entries.count == 3 && !m.entries.contains { $0.phase == .inspecting })        // each was read (here: no sound, so on its way to the server: no api, so it says why)
    }

    @Test func aFileThatCannotBeReadSaysSoInOneSentenceAndKeepsTheOthers() async throws {
        let m = clips()
        var said: [String] = []
        await VideoPick.attach([FakeMovie(file: try movie()), FakeMovie(file: nil), FakeMovie(file: nil)], to: m) { said.append($0) }
        #expect(said == [tr("attach.video_unreadable", 2)])
        let failed = m.entries.filter { if case .failed = $0.phase { true } else { false } }
        #expect(m.entries.count == 3 && failed.count >= 2)
        #expect(said.first?.contains("2") == true)
    }

    @Test func aPlanThatCannotTakeVideoIsAnsweredNotIgnored() async throws {
        var said: [String] = []
        // not offered at all (the capabilities did not load, or the server has no video clips): no tiles, one sentence
        let none = clips(caps: nil)
        await VideoPick.attach([FakeMovie(file: try movie())], to: none) { said.append($0) }
        #expect(none.entries.isEmpty && said == [tr("vclip.reason.off")])
        // R252: the plan's clips per video is no cap: three picked, three tiles, nothing said
        said = []
        let two = clips(caps: VideoUploadCapabilities(clipsPerVideo: 2))
        await VideoPick.attach([FakeMovie(file: try movie()), FakeMovie(file: try movie()), FakeMovie(file: try movie())], to: two) { said.append($0) }
        #expect(two.entries.count == 3 && said.isEmpty)
        // today's clips are used up
        said = []
        let day = clips(caps: VideoUploadCapabilities(clipsPerDay: 3, clipsLeftToday: 0))
        await VideoPick.attach([FakeMovie(file: try movie())], to: day) { said.append($0) }
        #expect(day.entries.isEmpty && said.count == 1 && said == [tr("vclip.reason.daily")])
    }

    /// R289: a real QA account with 2 of its 3 clips left picked 12 videos and was told "Full: 30 of 30"; the day's number is the reason, and the words say so.
    @Test func whenTodaysClipsRunOutBeforeTheTotalTheWordsAreAboutToday() async throws {
        var said: [String] = []
        let m = clips(caps: VideoUploadCapabilities(clipsPerDay: 3, clipsLeftToday: 2))
        await VideoPick.attach((0..<12).map { _ in FakeMovie(file: nil) }, to: m) { said.append($0) }
        #expect(m.entries.count == 2)
        #expect(said.first == tr("vclip.reason.daily"))
        // no daily number (unlimited): the one total is the reason, as before
        said = []
        let free = clips(caps: VideoUploadCapabilities(clipsPerDay: 0, clipsLeftToday: 1000))
        PhotoLimits.reset()
        await VideoPick.attach([FakeMovie(file: nil)], to: free) { said.append($0) }
        #expect(free.entries.count == 1 && !said.contains(tr("vclip.reason.daily")))
    }

    @Test func aLongVideoIsCutNotRefusedAndACutThatFailsSaysSo() async throws {
        // 30 minutes: the phone's probe says so; the clip is not refused for its length, it goes to the cut (the first 5 seconds)
        let media = LongMedia()
        let m = ClipsModel(media: media, directory: FileManager.default.temporaryDirectory.appendingPathComponent("clips-\(UUID().uuidString)"))
        m.setCaps(VideoUploadCapabilities(clipsPerVideo: 6))
        var said: [String] = []
        await VideoPick.attach([FakeMovie(file: try movie())], to: m) { said.append($0) }
        for _ in 0..<200 where m.entries.first?.phase == .inspecting { try await Task.sleep(for: .milliseconds(5)) }
        #expect(said.isEmpty)
        if case .failed(let f)? = m.entries.first?.phase { #expect(f.problem != .tooLarge, "a long video is never refused for its length") }
        // the cut from a huge original could not be made: that tile fails and ONE plain sentence says what to do
        said = []
        let m2 = clips()
        await VideoPick.attach([FakeMovie(problem: .cutFailed)], to: m2) { said.append($0) }
        #expect(said == [ClipFailure(.cutFailed).body()] && said.first?.contains("seconds") == false)
        if case .failed(let f)? = m2.entries.first?.phase { #expect(f.problem == .cutFailed) } else { Issue.record("the tile should say it failed") }
    }

    @Test func theTotalIsSaidWhenLibraryVideosFillTheRoom() async throws {
        let m = clips(caps: VideoUploadCapabilities(clipsPerVideo: 6))
        m.photosAttached = VideoCap.max
        var said: [String] = []
        await VideoPick.attach([FakeMovie(file: try movie())], to: m) { said.append($0) }
        #expect(m.entries.isEmpty && said == [VideoCap.fullMessage(attached: VideoCap.max)])   // the plan's total of photos and videos is full
    }

    @Test func theSentenceExistsInEnglishAndSpanish() {
        for key in ["attach.video_unreadable", "create.caps_failed", "create.caps_loading", "create.caps_unavailable", "create.colors", "create.background", "create.note_whiteboard", "create.note_cartoon"] {
            #expect(LocalizationCatalog.shared.entries[key]?["en"] != nil && LocalizationCatalog.shared.entries[key]?["es"] != nil, "missing en or es: \(key)")
        }
    }
}
