import Foundation
import Testing
@testable import VideoMKCore

// R476 / R477 and slice 8 on iPhone (docs/VOICE_MUSIC_PICKER.md section 9, docs/NARRATION_PACE.md section 8): the capabilities parser, the request body, row visibility per language,
// No narration and Pace, and that every sample the server lists is a bundled file (the app bundles frontend/public/previews as it is).

@Suite struct SoundChoiceTests {
    private func caps(_ lang: String = "en") throws -> SoundCaps { try #require(try qaCaps(lang).sound) }
    private let previews: URL = {
        var u = URL(fileURLWithPath: #filePath)
        for _ in 0..<7 { u.deleteLastPathComponent() }
        return u.appendingPathComponent("frontend/public/previews")
    }()

    @Test func theQACapabilitiesListVoicesMoodsTracksPaceAndNoNarration() throws {
        let c = try caps()
        #expect(c.voices["en"]?.map(\.id) == ["Ruth", "Matthew", "Amy"])
        #expect(c.voices["fi"] == nil)                                   // one voice: the row stays "Chosen for you"
        #expect(SoundRules.voices(c, language: "fi").isEmpty)
        #expect(c.moods.map(\.id) == ["calm", "warm", "upbeat", "inspiring", "dramatic", "modern"])
        #expect(c.moodAuto == "Any")
        #expect(c.noNarration?.label == "No narration")
        #expect(c.pace?.options.map(\.id) == ["slower", "normal", "faster"])
        #expect(try caps("es").moodAuto != "Any")                        // the server's labels follow X-Locale
        // an older server: nothing
        #expect(SoundCaps.parse(voice: ["chosen_for_you": true, "options": []], music: ["options": [["id": "auto"], ["id": "off"]]]) == nil)
    }

    @Test func everyListedSampleIsABundledFile() throws {
        let c = try caps()
        let paths = c.voices.values.flatMap { $0.compactMap(\.preview) } + c.tracks.compactMap(\.preview)
        #expect(paths.count >= 40)
        for p in paths { #expect(FileManager.default.fileExists(atPath: previews.appendingPathComponent(p).path), "\(p) is not in frontend/public/previews") }
        // a path that is not a plain relative file is never resolved
        #expect(SoundCaps.previewPath("../secret.mp3") == nil)
        #expect(SoundCaps.previewPath("https://x/y.mp3") == nil)
        #expect(SoundCaps.previewPath("voice/en/Ruth.mp3") == "voice/en/Ruth.mp3")
    }

    @Test func theRequestCarriesOnlyWhatIsChosenAndOffered() throws {
        let c = try caps()
        func req(_ s: SoundChoice, lang: String = "en", off: Bool = false) -> [String: String] { SoundRules.request(s, caps: c, language: lang, musicOff: off) }
        #expect(req(SoundChoice()).isEmpty)
        #expect(req(SoundChoice(voice: "Matthew")) == ["voice": "Matthew"])
        #expect(req(SoundChoice(voice: "Matthew"), lang: "es").isEmpty)                          // a voice of another language is not sent
        #expect(req(SoundChoice(mood: "calm")) == ["music_mood": "calm"])
        let track = try #require(c.tracks.first { $0.mood == "warm" })
        #expect(req(SoundChoice(mood: "warm", track: track.id)) == ["music_mood": "warm", "music_track": track.id])
        #expect(req(SoundChoice(mood: "calm", track: track.id)) == ["music_mood": "calm"])         // a track of another mood is dropped
        #expect(req(SoundChoice(mood: "warm", track: track.id), off: true).isEmpty)                 // Music Off wins
        #expect(req(SoundChoice(pace: "faster")) == ["pace": "faster"])
        #expect(req(SoundChoice(pace: "normal")).isEmpty)
        #expect(req(SoundChoice(voice: "none", pace: "faster")) == ["voice": "none"])              // no narration: nothing to pace
        #expect(req(SoundChoice(voice: "none"), lang: "fi").isEmpty)                               // no list for the language: no No narration either
        // without the server's capability nothing is sent at all
        #expect(SoundRules.request(SoundChoice(voice: "Matthew", mood: "calm"), caps: nil, language: "en", musicOff: false).isEmpty)
    }

    @Test func choosingAMoodForgetsATrackOfAnotherMoodAndTheChipCountsThem() throws {
        let c = try caps()
        let warm = try #require(c.tracks.first { $0.mood == "warm" })
        let s = SoundChoice(mood: "warm", track: warm.id)
        #expect(SoundRules.chooseMood(s, mood: "calm", caps: c).track == nil)
        #expect(SoundRules.chooseMood(s, mood: "warm", caps: c).track == warm.id)
        #expect(SoundRules.chooseMood(s, mood: "auto", caps: c) == SoundChoice())
        #expect(SoundRules.changed(SoundChoice(voice: "Amy", mood: "calm", pace: "slower"), caps: c, language: "en", musicOff: false) == 3)
        #expect(SoundRules.moodValue(SoundRules.live(s, caps: c, language: "en"), caps: c, any: "Any") == "Warm · \(warm.title)")
        #expect(SoundRules.voiceLanguage(formLanguage: "auto", appLanguage: "es") == "es")
        #expect(SoundRules.voiceLanguage(formLanguage: "fr", appLanguage: "es") == "fr")
    }

    @Test func theGenerateBodyAndTheReviewCarryTheSameFields() throws {
        let c = try caps()
        let e = try #require(CreateExtras.make(sound: SoundChoice(voice: "Amy", mood: "upbeat", pace: "slower"), soundCaps: c, language: "en", musicOff: false, brandOn: true, brandCaps: nil, script: .auto, webAddress: nil))
        var o = CreateOptions(); o.extras = e
        let body = GenerateBody.fields(prompt: "Bees", clientRequestID: "r", options: o, media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [])
        #expect(body["voice"] as? String == "Amy" && body["music_mood"] as? String == "upbeat" && body["pace"] as? String == "slower" && body["music_track"] == nil)
        let review = try JSONSerialization.jsonObject(with: try BriefRequest(prompt: "Bees", options: o, mediaCount: 0).requestBody()) as? [String: Any]
        let opts = try #require(review?["options"] as? [String: Any])
        #expect(opts["voice"] as? String == "Amy" && opts["music_mood"] as? String == "upbeat" && opts["pace"] as? String == "slower")
        // nothing chosen: the review's options carry none of the keys (byte for byte today's request)
        let plain = try JSONSerialization.jsonObject(with: try BriefRequest(prompt: "Bees", options: CreateOptions(), mediaCount: 0).requestBody()) as? [String: Any]
        let p = try #require(plain?["options"] as? [String: Any])
        for k in ["voice", "music_mood", "music_track", "pace", "script_mode"] { #expect(p[k] == nil) }
    }

    @Test func aRestoredDraftKeepsThePickersAndAQueuedRequestStillDecodes() throws {
        var f = CreateForm(); f.sound = SoundChoice(voice: "Amy", mood: "calm"); f.brandOn = false
        let o = f.options
        let data = try JSONEncoder().encode(o)
        let back = try JSONDecoder().decode(CreateOptions.self, from: data)
        #expect(back.soundChoice == SoundChoice(voice: "Amy", mood: "calm") && back.brandOff == true)
        var g = CreateForm(); g.restore(options: back, caps: try qaCaps())
        #expect(g.sound.voice == "Amy" && !g.brandOn)
        // a request saved by an older build (no new keys) decodes with nothing chosen
        var old = try #require(try JSONSerialization.jsonObject(with: JSONEncoder().encode(CreateOptions())) as? [String: Any])
        old["extras"] = nil; old["soundChoice"] = nil; old["brandOff"] = nil
        let decoded = try JSONDecoder().decode(CreateOptions.self, from: JSONSerialization.data(withJSONObject: old))
        #expect(decoded.extras == nil && decoded.soundChoice == nil)
    }
}
