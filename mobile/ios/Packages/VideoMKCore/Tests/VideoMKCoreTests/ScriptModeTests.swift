import Foundation
import Testing
@testable import VideoMKCore

// Slice 7 on iPhone (docs/SCRIPT_MODE.md section 8): the answer to "Use your text as written?" travels as `script_mode` in the review's options AND credits_for, the quote and Create;
// a changed text forgets it; an app that never answers sends nothing (today's video).

@Suite struct ScriptModeTests {
    @Test func theAnswerTravelsEverywhereTheReviewQuoteAndCreateRead() throws {
        var f = CreateForm(); f.text = "Our bakery opened in 1998."; f.scriptAnswer = .asWritten
        var o = f.options
        o.extras = CreateExtras.make(sound: SoundChoice(), soundCaps: nil, language: "en", musicOff: false, brandOn: true, brandCaps: nil, script: f.scriptAnswer, webAddress: nil)
        var req = BriefRequest(prompt: f.text, options: o, mediaCount: 0)
        req.creditsFor = QuoteRules.inputs(options: o, libraryIDs: [], libraryChoices: [:], readyClipIDs: [], phonePhotos: 0, pendingVideoSeconds: [], usedSeconds: 5)
        let body = try #require(try JSONSerialization.jsonObject(with: req.requestBody()) as? [String: Any])
        #expect((body["options"] as? [String: Any])?["script_mode"] as? String == "as_written")
        #expect((body["credits_for"] as? [String: Any])?["script_mode"] as? String == "as_written")
        let gen = GenerateBody.fields(prompt: f.text, clientRequestID: "r", options: o, media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [])
        #expect(gen["script_mode"] as? String == "as_written")
    }

    @Test func aChangedTextForgetsTheAnswerAndAutoSendsNothing() {
        var f = CreateForm(); f.text = "A"; f.scriptAnswer = .about
        f.text = "A"; #expect(f.scriptAnswer == .about)        // the same text: kept
        f.text = "B"; #expect(f.scriptAnswer == .auto)
        #expect(CreateExtras.make(sound: SoundChoice(), soundCaps: nil, language: "en", musicOff: false, brandOn: true, brandCaps: nil, script: .auto, webAddress: nil) == nil)
        #expect(QuoteInputs(minutes: 1, resolution: "1080p").json["script_mode"] == nil)
    }
}
