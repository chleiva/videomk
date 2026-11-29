import Foundation
import Testing
@testable import VideoMKCore

private func json(_ s: String) -> Data { Data(s.utf8) }
private func item(_ s: String) throws -> VideoItem { try JSONDecoder().decode(VideoItem.self, from: json(s)) }
private func inSpanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }

/// R196 first-run clients (docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md): the starter chips shown or hidden, what a starter sends (length, shape, look, language), the first video's own waiting
/// phrases, the reveal rule, the one-tap second video and the plain words of its refusals. All pure, no device.
@Suite struct FirstRunTests {
    private static func starters(_ lang: String) -> String {
        lang == "es" ? #"""
        [{"id":"rainbow","title":"Cómo se forma un arcoíris","prompt":"Cómo se forma un arcoíris: la luz del sol entra en una gota.","look":"whiteboard","tag":"Boceto","second_look":"real","second_tag":"Imágenes reales"},
         {"id":"sky","title":"Por qué el cielo es azul","prompt":"Por qué el cielo es azul: el aire dispersa la luz azul.","look":"whiteboard","tag":"Boceto","second_look":"real","second_tag":"Imágenes reales"}]
        """# : #"""
        [{"id":"rainbow","title":"How a rainbow forms","prompt":"How a rainbow forms: sunlight enters a raindrop.","look":"whiteboard","tag":"Sketch","second_look":"real","second_tag":"Real footage"},
         {"id":"sky","title":"Why the sky is blue","prompt":"Why the sky is blue: the air scatters blue light.","look":"whiteboard","tag":"Sketch","second_look":"real","second_tag":"Real footage"},
         {"id":"vaccines","title":"How vaccines work","prompt":"How vaccines work: a harmless piece of a germ shows the body what to look for.","look":"whiteboard","tag":"Sketch"},
         {"id":"sleep","title":"Why we sleep","prompt":"Why we sleep: the brain sorts memories.","look":"whiteboard","tag":"Sketch"},
         {"id":"moon","title":"How the moon changes shape","prompt":"How the moon changes shape: we see a different part of the lit half each night.","look":"whiteboard","tag":"Sketch"}]
        """#
    }

    private static func firstVideo(eligible: Bool = true, allowed: Bool = true, lang: String = "en", second: Bool = true, paused: Bool = false) -> String {
        #"""
        "first_video":{"enabled":true,"eligible":\#(eligible),"allowed_here":\#(allowed),"policy":{"length_minutes":0.5,"look":"whiteboard","aspect":{"phone":"9:16","web":"16:9"},"questions":false,"free_max_seconds":45},
          "starters":\#(starters(lang))\#(second ? #","second_video":{"param":"from_video","looks":["whiteboard","real"],"note":"Make it again."}"# : ""),"budget":{"paused":\#(paused)}}
        """#
    }

    private static func caps(_ first: String? = firstVideo(), picker: Bool = true, vertical: Bool = true) throws -> CreateCapabilities {
        let looks = picker ? #","looks":{"look":{"options":[{"id":"auto","label":"Auto"},{"id":"real","label":"Real"},{"id":"whiteboard","label":"Whiteboard"}]}}"# : ""
        let body = #"""
        {"aspects":[{"id":"16:9","ready":true},{"id":"9:16","ready":\#(vertical)}],"resolutions":[{"id":"1080p"}],
         "platforms":[{"id":"youtube","aspect":"16:9","resolution":"1080p"},{"id":"shorts","aspect":"9:16","resolution":"1080p"}],
         "languages":[{"id":"en","label":"English"},{"id":"es","label":"Español"}],
         "lengths":{"presets":[0.25,0.5,0.75,1,3],"min_minutes":0.25,"max_minutes":12}\#(looks)\#(first.map { "," + $0 } ?? "")}
        """#
        return try JSONDecoder().decode(CreateCapabilities.self, from: json(body))
    }

    private static func fields(_ form: CreateForm, prompt: String) -> [String: Any] {
        GenerateBody.fields(prompt: prompt, clientRequestID: "r1", options: form.options, media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [])
    }

    // MARK: what the server says

    @Test func capabilitiesCarryThePolicyAndFiveStarters() throws {
        let fv = try #require(try Self.caps().firstVideo)
        #expect(fv.eligible && fv.allowedHere && fv.active && fv.secondVideo)
        #expect(fv.lengthMinutes == 0.5 && fv.look == "whiteboard" && fv.phoneAspect == "9:16")
        #expect(fv.starters.map(\.id) == ["rainbow", "sky", "vaccines", "sleep", "moon"])
        #expect(fv.starters[0].title == "How a rainbow forms" && fv.starters[0].tag == "Sketch" && fv.starters[0].secondLook == "real")
    }

    @Test func aServerWithoutThePolicyHasNoFirstVideo() throws {
        #expect(try Self.caps(nil).firstVideo == nil)
        #expect(try Self.caps(#""first_video":{"enabled":false}"#).firstVideo == nil)
        #expect(FirstRun.active(try Self.caps(nil), hasVideos: false) == false)
    }

    @Test func aMalformedStarterIsLeftOutAndNeverFailsTheCapabilities() throws {
        let c = try Self.caps(#""first_video":{"enabled":true,"eligible":true,"allowed_here":true,"starters":[{"id":"a","prompt":"Fine"},{"id":"","prompt":"No id"},{"id":"b"},"x",{"id":"a","prompt":"Dup"}]}"#)
        #expect(c.firstVideo?.starters.map(\.id) == ["a"] && c.firstVideo?.starters.first?.title == "Fine")
    }

    // MARK: the chips are shown or hidden

    @Test func startersShowOnlyForAPersonWithNoVideoWhomTheServerLetsMakeAFirstOneHere() throws {
        #expect(FirstRun.active(try Self.caps(), hasVideos: false))
        #expect(!FirstRun.active(try Self.caps(), hasVideos: true))                                          // something is making or finished
        #expect(!FirstRun.active(try Self.caps(Self.firstVideo(eligible: false)), hasVideos: false))       // the server says they already have a video
        #expect(!FirstRun.active(try Self.caps(Self.firstVideo(allowed: false)), hasVideos: false))        // not allowed on this platform
    }

    @Test func theFieldBeingEmptyAndIdleIsWhenTheChipsAreThere() {
        #expect(FirstRun.showStarters(active: true, textEmpty: true, typing: false, attached: false, listening: false, locked: false))
        #expect(!FirstRun.showStarters(active: false, textEmpty: true, typing: false, attached: false, listening: false, locked: false))
        #expect(!FirstRun.showStarters(active: true, textEmpty: false, typing: false, attached: false, listening: false, locked: false))
        #expect(!FirstRun.showStarters(active: true, textEmpty: true, typing: true, attached: false, listening: false, locked: false))
        #expect(!FirstRun.showStarters(active: true, textEmpty: true, typing: false, attached: true, listening: false, locked: false))
        #expect(!FirstRun.showStarters(active: true, textEmpty: true, typing: false, attached: false, listening: true, locked: false))
        #expect(!FirstRun.showStarters(active: true, textEmpty: true, typing: false, attached: false, listening: false, locked: true))
    }

    @Test func fiveChipsOnATallScreenThreeOnAShortOneNoneWhereNotEvenARowFits() {
        #expect(FirstRun.starterCount(screenHeight: 850, available: 5, accessibilitySize: false) == 5)
        #expect(FirstRun.starterCount(screenHeight: 667, available: 5, accessibilitySize: false) == 3)
        #expect(FirstRun.starterCount(screenHeight: 850, available: 5, accessibilitySize: true) == 3)
        #expect(FirstRun.starterCount(screenHeight: 300, available: 5, accessibilitySize: false) == 0)
        #expect(FirstRun.starterCount(screenHeight: 850, available: 2, accessibilitySize: false) == 2)
    }

    @Test func theChipsFollowTheAppLanguage() throws {
        let fv = try #require(try Self.caps(Self.firstVideo(lang: "es")).firstVideo)
        #expect(fv.starters[0].title == "Cómo se forma un arcoíris" && fv.starters[0].tag == "Boceto")
        inSpanish { #expect(tr("first.starter_a11y", fv.starters[0].title, fv.starters[0].tag ?? "") == "Cómo se forma un arcoíris, Boceto") }
    }

    // MARK: what a starter sends

    @Test func aStarterMakesA30SecondVerticalSketchInTheAppLanguage() throws {
        let c = try Self.caps(); let st = try #require(c.firstVideo?.starters.first)
        var form = CreateDefaults().form(c); FirstRun.apply(to: &form, caps: c, appLanguage: "en")
        form.text = st.prompt
        let f = Self.fields(form, prompt: st.prompt)
        #expect(f["target_minutes"] as? Double == 0.5)
        #expect(f["aspect"] as? String == "9:16" && f["platform"] as? String == "shorts")
        #expect(f["look"] as? String == "whiteboard" && f["language"] as? String == "en")
        #expect(f["prompt"] as? String == st.prompt)
        for k in ["media", "library_media", "video_assets", "deck", "own_media_only", "cast", "extras", "style", "watermark"] { #expect(f[k] == nil, "no \(k) on a first video") }
    }

    @Test func inSpanishTheRequestSaysEs() throws {
        let c = try Self.caps(Self.firstVideo(lang: "es")); let st = try #require(c.firstVideo?.starters.first)
        var form = CreateDefaults().form(c); FirstRun.apply(to: &form, caps: c, appLanguage: "es")
        let f = Self.fields(form, prompt: st.prompt)
        #expect(f["language"] as? String == "es" && f["aspect"] as? String == "9:16" && f["target_minutes"] as? Double == 0.5)
    }

    @Test func theLengthIsTheNearestOneTheServerLists() throws {
        let c = try Self.caps()
        var form = CreateForm(); form.minutes = 3; FirstRun.apply(to: &form, caps: c, appLanguage: "en")
        #expect(form.minutes == 0.5)
        let long = try JSONDecoder().decode(CreateCapabilities.self, from: json(#"{"aspects":[{"id":"16:9","ready":true},{"id":"9:16","ready":true}],"resolutions":[{"id":"1080p"}],"lengths":{"presets":[1,2,3],"min_minutes":1,"max_minutes":12},"first_video":{"enabled":true,"eligible":true,"allowed_here":true,"starters":[{"id":"a","prompt":"Fine words here"}]}}"#))
        var f2 = CreateForm(); f2.minutes = 3; FirstRun.apply(to: &f2, caps: long, appLanguage: "en")
        #expect(f2.minutes == 1)
    }

    @Test func verticalOnlyWhereTheServerMakesIt() throws {
        let c = try Self.caps(vertical: false)
        var form = CreateDefaults().form(c); FirstRun.apply(to: &form, caps: c, appLanguage: "en")
        #expect(form.aspect == "16:9")
    }

    @Test func theSketchLookIsChosenOnlyWhereListedAndAllowed() throws {
        let c = try Self.caps(); var form = CreateDefaults().form(c); FirstRun.apply(to: &form, caps: c, appLanguage: "en")
        #expect(form.lookChoice.look == "whiteboard")
        let none = try Self.caps(picker: false); var f2 = CreateDefaults().form(none); FirstRun.apply(to: &f2, caps: none, appLanguage: "en")
        #expect(f2.lookChoice.isAuto)
        let locked = try JSONDecoder().decode(CreateCapabilities.self, from: json(#"{"aspects":[{"id":"16:9","ready":true},{"id":"9:16","ready":true}],"resolutions":[{"id":"1080p"}],"looks":{"look":{"options":[{"id":"auto","label":"Auto"},{"id":"whiteboard","label":"Whiteboard","allowed":false}]}},"first_video":{"enabled":true,"eligible":true,"allowed_here":true,"starters":[{"id":"a","prompt":"Fine words here"}]}}"#))
        var f3 = CreateDefaults().form(locked); FirstRun.apply(to: &f3, caps: locked, appLanguage: "en")
        #expect(f3.lookChoice.isAuto)
    }

    @Test func thePersonCanStillChangeEveryDefault() throws {
        let c = try Self.caps(); var form = CreateDefaults().form(c); FirstRun.apply(to: &form, caps: c, appLanguage: "en")
        form.setMinutes(0.75)
        #expect(Self.fields(form, prompt: "Why the sky is blue, in detail")["target_minutes"] as? Double == 0.75)
        #expect(form.userTouched)
        var fresh = CreateDefaults().form(c); FirstRun.apply(to: &fresh, caps: c, appLanguage: "en")
        #expect(!fresh.userTouched, "applying the defaults is not a touch: remembered choices still arrive")
    }

    // MARK: the first video's waiting phrases

    @Test func aFirstVideoSaysTwoPhrasesOfItsOwnAndKeepsTheRest() {
        #expect(FirstRun.phaseKey(.voiceAndVisuals) == "first.phase.sketching" && tr("first.phase.sketching") == "Sketching your video")
        #expect(FirstRun.phaseKey(.rendering) == "first.phase.almost" && tr("first.phase.almost") == "Almost there")
        #expect(FirstRun.phaseKey(.starting) == nil && FirstRun.phaseKey(.writing) == nil)
    }

    @Test func thePhrasesAreInSpanishToo() {
        inSpanish { #expect(tr("first.phase.sketching") == "Dibujando tu video" && tr("first.phase.almost") == "Casi listo") }
    }

    // MARK: the reveal

    private func done(_ extra: String = "") throws -> VideoItem { try item(#"{"video_id":"v1","status":"COMPLETE","duration_s":31\#(extra)}"#) }

    @Test func theRevealIsForAFinishedFirstVideoOnce() throws {
        #expect(FirstRun.shouldReveal(try done(), firstIDs: ["v1"], revealed: []))
        #expect(!FirstRun.shouldReveal(try done(), firstIDs: ["v1"], revealed: ["v1"]))
        #expect(!FirstRun.shouldReveal(try done(), firstIDs: [], revealed: []))
        #expect(!FirstRun.shouldReveal(try item(#"{"video_id":"v1","status":"RENDERING"}"#), firstIDs: ["v1"], revealed: []))
        #expect(FirstRun.shouldReveal(try item(#"{"video_id":"v9","status":"COMPLETE","first_video":true}"#), firstIDs: [], revealed: []))
    }

    @Test func soundIsOnOnlyWhereTheVolumeCanBeHeard() {
        #expect(FirstRun.revealVolume(outputVolume: 0.5) == 1 && FirstRun.revealVolume(outputVolume: 0.05) == 1 && FirstRun.revealVolume(outputVolume: 0) == 0)
    }

    // MARK: the second video

    @Test func theOneSuggestedNextVideoIsTheOtherLook() throws {
        let c = try Self.caps()
        #expect(FirstRun.secondChip(try done(), caps: c, firstIDs: ["v1"], secondStarted: []) == .real)      // a sketch first (the policy), so real footage next
        #expect(FirstRun.secondChip(try done(#","look":{"applied":"real"}"#), caps: c, firstIDs: ["v1"], secondStarted: []) == .sketch)
        #expect(FirstRun.secondChip(try done(#","look":{"applied":"whiteboard"}"#), caps: c, firstIDs: ["v1"], secondStarted: []) == .real)
        #expect(tr(FirstRun.Second.real.titleKey) == "See it as real footage" && tr(FirstRun.Second.sketch.titleKey) == "See it as a sketch")
        #expect(FirstRun.Second.real.style == "real" && FirstRun.Second.sketch.style == "whiteboard")
    }

    @Test func noSecondChipForAnotherVideoAnUnfinishedOneAStartedOneOrAServerThatCannot() throws {
        let c = try Self.caps()
        #expect(FirstRun.secondChip(try done(), caps: c, firstIDs: [], secondStarted: []) == nil)
        #expect(FirstRun.secondChip(try item(#"{"video_id":"v1","status":"RENDERING"}"#), caps: c, firstIDs: ["v1"], secondStarted: []) == nil)
        #expect(FirstRun.secondChip(try done(), caps: c, firstIDs: ["v1"], secondStarted: ["v1"]) == nil)
        #expect(FirstRun.secondChip(try done(), caps: try Self.caps(Self.firstVideo(second: false)), firstIDs: ["v1"], secondStarted: []) == nil)
        #expect(FirstRun.secondChip(try done(), caps: try Self.caps(nil), firstIDs: ["v1"], secondStarted: []) == nil)
    }

    @Test func theSecondVideoIsRequestedWithTheSourceVideoOnly() {
        let b = FirstRun.secondBody("v1")
        #expect(Set(b.keys) == ["from_video"] && b["from_video"] as? String == "v1")
    }

    // MARK: refusals in plain words

    private func fails(_ status: Int, _ body: String) -> APIError? { do { _ = try FollowUpRules.result(status: status, body: json(body)); return nil } catch { return error as? APIError } }

    @Test func theFirstVideoBudgetHasTheAppsOwnSentenceInBothLanguages() throws {
        let e = try #require(fails(429, #"{"code":"first_video_budget_spent","message":"RAW SERVER TEXT","plan":"free"}"#))
        #expect(e == .firstVideoBudget)
        #expect(FirstRun.friendly(e) == "So many people are making their first video today that we are at the limit. Please try again tomorrow, your free video is waiting.")
        #expect(!FirstRun.friendly(e).contains("RAW"))
        inSpanish { #expect(FirstRun.friendly(e).hasPrefix("Hoy hay tantas personas")) }
    }

    @Test func a403WithItsOwnPlainSentenceIsShownAsItIs() throws {
        let e = try #require(fails(403, #"{"code":"free_unavailable","message":"Free videos are not available right now."}"#))
        #expect(FirstRun.friendly(e) == "Free videos are not available right now.")
        #expect(FirstRun.friendly(try #require(fails(403, #"{"message":"Not allowed for this account."}"#))) == "Not allowed for this account.")
        #expect(FirstRun.friendly(try #require(fails(403, #"{"user_message":"Friendly one.","message":"raw"}"#))) == "Friendly one.")
    }

    @Test func aVideoThatIsGoneNotFinishedOrNoCreditEachSaySo() throws {
        #expect(FirstRun.friendly(try #require(fails(404, #"{"code":"not_found"}"#))) == "That video was not found.")
        #expect(FirstRun.friendly(try #require(fails(409, #"{"code":"not_finished"}"#))) == "That video is not finished yet.")
        #expect(try #require(fails(402, #"{"balance":0,"needed":1}"#)) == .insufficientCredits(balance: 0, needed: 1))
        #expect(fails(500, "") == .server && fails(401, "") == .unauthorized)
        inSpanish { #expect(FirstRun.friendly(.notFound) == "No encontramos ese video.") }
    }

    @Test func anAcceptedSecondVideoIsTheNewVideo() throws {
        let s = try FollowUpRules.result(status: 202, body: json(#"{"message":"workflow started","video_id":"v2"}"#))
        #expect(s.videoID == "v2" && !s.firstVideo)
        #expect(try FollowUpRules.result(status: 202, body: json(#"{"video_id":"v3","first_video":true}"#)).firstVideo)
        #expect(StartedVideo.decode(json(#"{"video_id":"v4","first_video":true}"#))?.firstVideo == true)
    }

    // MARK: the phone's memory

    @Test func theMemoryKeepsIDsOnlyAndNeverRepeats() {
        let s = MemoryFirstRunStore(); s.addFirst("v1"); s.addFirst("v1"); s.markRevealed("v1"); s.markSecondStarted("v1")
        #expect(s.firstIDs() == ["v1"] && s.revealed() == ["v1"] && s.secondStarted() == ["v1"])
    }

    @Test func theDefaultsStoreSurvivesAndCanBeCleared() throws {
        let suite = try #require(UserDefaults(suiteName: "vmk.test.firstrun.\(UUID().uuidString)"))
        let a = DefaultsFirstRunStore(defaults: suite); a.addFirst("v1"); a.markRevealed("v1")
        let b = DefaultsFirstRunStore(defaults: suite)     // a new process
        #expect(b.firstIDs() == ["v1"] && b.revealed() == ["v1"] && b.secondStarted().isEmpty)
        for i in 0..<30 { a.addFirst("x\(i)") }
        #expect(a.firstIDs().count == 20, "ids only, and only the newest")
        DefaultsFirstRunStore.clear(defaults: suite)
        #expect(b.firstIDs().isEmpty)
    }
}
