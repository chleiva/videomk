import XCTest
@testable import VideoMKCore

/// R283 Auto length on the iPhone (docs/AUTO_LENGTH_2026-11-30.md): when Auto is offered and chosen, the quote request and answer, the label, the fallback for a server without the flag, a preset
/// chosen by hand, what Create sends, a queued request keeping it, and the words in English and Spanish. Deterministic, no network, USD 0.
final class AutoLengthTests: XCTestCase {
    private func caps(auto: Bool?, quote: Bool = true) -> CreateCapabilities {
        let lengths = auto.map { #""lengths":{"min_minutes":0.25,"max_minutes":12,"presets":[0.5,1,2],"auto":\#($0)}"# } ?? #""lengths":{"min_minutes":0.25,"max_minutes":12,"presets":[0.5,1,2]}"#
        let json = #"{"aspects":[{"id":"16:9","label":"L","ready":true}],"resolutions":[{"id":"1080p","label":"1080p"}],"platforms":[],"quote":\#(quote),\#(lengths)}"#
        return try! JSONDecoder().decode(CreateCapabilities.self, from: Data(json.utf8))
    }
    private func result(_ auto: String?, credits: Int = 3) -> QuoteResult {
        let o = #"{"credits":\#(credits),"minutes":2.0\#(auto.map { #","auto":\#($0)"# } ?? "")}"#
        return QuoteResult(data: Data(o.utf8))!
    }
    private let media = #"{"minutes":2.0,"seconds":120,"reason":"media","capped_by":null,"asked_seconds":null}"#

    // MARK: when it is offered

    func testOfferedOnlyWhereTheServerSaysSoAndThereIsAQuote() {
        XCTAssertTrue(AutoLength.offered(caps(auto: true)))
        XCTAssertFalse(AutoLength.offered(caps(auto: false)))                  // the knob is off
        XCTAssertFalse(AutoLength.offered(caps(auto: nil)))                    // an older server has no field: hidden
        XCTAssertFalse(AutoLength.offered(caps(auto: true, quote: false)))     // no quote, no number
        XCTAssertFalse(AutoLength.offered(.fallback))
    }

    func testAutoIsTheDefaultWithSomethingAttachedAndThePresetStaysWithNothing() {
        XCTAssertTrue(AutoLength.selected(offered: true, pick: nil, attached: 3))
        XCTAssertFalse(AutoLength.selected(offered: true, pick: nil, attached: 0))
    }

    func testAChoiceMadeByHandAlwaysWinsAndAPresetStillWorks() {
        XCTAssertFalse(AutoLength.selected(offered: true, pick: false, attached: 5))
        XCTAssertTrue(AutoLength.selected(offered: true, pick: true, attached: 0))
        XCTAssertFalse(AutoLength.selected(offered: false, pick: true, attached: 5))
        XCTAssertFalse(AutoLength.selected(offered: false, pick: nil, attached: 5))
        var form = CreateForm()
        XCTAssertNil(form.autoPick)
        form.setAuto(); XCTAssertEqual(form.autoPick, true)
        form.setMinutes(2); XCTAssertEqual(form.autoPick, false); XCTAssertEqual(form.minutes, 2)      // a preset picked: Auto is off
        form.resetTouches(); XCTAssertNil(form.autoPick)                                                // a new screen: the default again
    }

    // MARK: the request and the answer

    func testTheQuoteAsksForAutoWithTheRequestTextAndAPresetSendsItsNumber() {
        let base = QuoteInputs(minutes: 3, resolution: "1080p")
        let auto = QuoteInputs(minutes: 3, resolution: "1080p", auto: true, prompt: "  a 2 minute video of Paris ").json
        XCTAssertEqual(auto["target_minutes"] as? String, "auto"); XCTAssertEqual(auto["prompt"] as? String, "a 2 minute video of Paris")
        XCTAssertNil(QuoteInputs(minutes: 3, resolution: "1080p", auto: true, prompt: "   ").json["prompt"])
        let preset = QuoteInputs(minutes: 3, resolution: "1080p", auto: false, prompt: "ignored").json
        XCTAssertEqual(preset["target_minutes"] as? Double, 3); XCTAssertNil(preset["prompt"]); XCTAssertNil(base.json["prompt"])
        XCTAssertNotEqual(QuoteInputs(minutes: 3, resolution: "1080p", auto: true, prompt: "a"), QuoteInputs(minutes: 3, resolution: "1080p", auto: true, prompt: "b"))
    }

    /// A quote of 1 credit, a balance of 0 and a length of 1.0 are numbers, not booleans (`NSNumber(1) is Bool` is true on Apple platforms: before R283 such a quote was dropped as unusable).
    func testTheNumbersZeroAndOneAreNotTakenForBooleans() {
        let q = QuoteResult(data: Data(#"{"credits":1,"balance":0,"minutes":1.0,"enough":true,"auto":{"minutes":1.0,"seconds":60,"reason":"media"}}"#.utf8))
        XCTAssertEqual(q?.credits, 1); XCTAssertEqual(q?.balance, 0); XCTAssertEqual(q?.minutes, 1); XCTAssertEqual(q?.enough, true); XCTAssertEqual(q?.auto?.minutes, 1)
        XCTAssertNil(Quote.int(true)); XCTAssertNil(Quote.num(false))                      // a real boolean is still not a number
        XCTAssertNil(QuoteResult(data: Data(#"{"credits":true}"#.utf8)))
    }

    func testTheAnswerCarriesTheNumberAndWhyAndAQuoteOfAPresetHasNone() {
        XCTAssertEqual(result(media).auto, AutoQuote(minutes: 2, seconds: 120, reason: "media"))
        XCTAssertEqual(result(#"{"minutes":1.5,"seconds":90,"reason":"asked","capped_by":null,"asked_seconds":90}"#).auto?.reason, "asked")
        XCTAssertEqual(result(#"{"minutes":1.0,"seconds":60,"reason":"media","capped_by":"balance"}"#).auto?.cappedBy, "balance")
        XCTAssertNil(result(nil).auto)
        XCTAssertNil(result(#"{"minutes":0}"#).auto)
    }

    func testTheLabelFollowsTheQuoteAndTheLastGoodNumberStaysWhileANewOneIsOnItsWay() {
        XCTAssertEqual(AutoLength.pill(nil), "Auto")
        XCTAssertEqual(AutoLength.pill(result(nil)), "Auto")
        XCTAssertEqual(AutoLength.pill(result(media)), "Auto · about 2 min")
        XCTAssertEqual(AutoLength.pill(result(#"{"minutes":3.0,"seconds":180}"#)), "Auto · about 3 min")
        XCTAssertEqual(AutoLength.pill(result(#"{"minutes":1.25,"seconds":75}"#)), "Auto · about 1:15 min")
        XCTAssertEqual(AutoLength.menuDetail(result(media)), "about 2 min"); XCTAssertNil(AutoLength.menuDetail(nil))
        XCTAssertEqual([0.5, 0.75, 1, 1.25, 1.5, 2.25, 12].map(AutoLength.length), ["30 s", "45 s", "1 min", "1:15 min", "1:30 min", "2:15 min", "12 min"])
    }

    func testTheScreenWorksWithAutosNumberOrTheChosenLength() {
        XCTAssertEqual(AutoLength.minutes(on: true, result: result(media), fallback: 5), 2)
        XCTAssertEqual(AutoLength.minutes(on: false, result: result(media), fallback: 5), 5)
        XCTAssertEqual(AutoLength.minutes(on: true, result: nil, fallback: 5), 5)
        XCTAssertEqual(AutoLength.minutes(on: true, result: result(nil), fallback: 5), 5)
    }

    func testTheLineUnderThePillsSaysWhatAutoDoesOrTheOneThingThatHeldItBack() {
        XCTAssertEqual(AutoLength.note(nil, planMaxMinutes: nil), "VideoMK picks the length that fits your photos and videos.")
        XCTAssertEqual(AutoLength.note(result(media), planMaxMinutes: nil), "VideoMK picks the length that fits your photos and videos.")
        XCTAssertEqual(AutoLength.note(result(#"{"minutes":1.5,"seconds":90,"reason":"asked","asked_seconds":90}"#), planMaxMinutes: nil), "Your request says 1:30 min, so that is the length.")
        XCTAssertEqual(AutoLength.note(result(#"{"minutes":1.0,"seconds":60,"reason":"media","capped_by":"balance"}"#), planMaxMinutes: nil), "Shortened to what your credits cover.")
        XCTAssertEqual(AutoLength.note(result(#"{"minutes":5.0,"seconds":300,"reason":"media","capped_by":"plan"}"#), planMaxMinutes: 5), "Your plan's longest video is 5 min.")
    }

    // MARK: Create

    func testCreateSaysAutoAPresetSendsItsNumberAndAPresentationNeverSaysAuto() {
        let o = CreateOptions(minutes: 3)
        func fields(_ o: CreateOptions, deck: String? = nil, send: Bool = true) -> [String: Any] {
            GenerateBody.fields(prompt: "p", clientRequestID: "r1", options: o, media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: deck, sendMinutes: send, dictationIDs: [], videoAssets: [])
        }
        XCTAssertEqual(fields(AutoLength.forRequest(o, on: true, minutes: 2))["target_minutes"] as? String, "auto")
        XCTAssertEqual(fields(AutoLength.forRequest(o, on: false, minutes: 2))["target_minutes"] as? Double, 3)
        XCTAssertEqual(fields(o)["target_minutes"] as? Double, 3)
        XCTAssertEqual(fields(AutoLength.forRequest(o, on: true, minutes: 2), deck: "d1")["target_minutes"] as? Double, 2)      // a deck never says auto
        XCTAssertNil(fields(AutoLength.forRequest(o, on: true, minutes: 2), deck: "d1", send: false)["target_minutes"])
        XCTAssertEqual(AutoLength.forRequest(o, on: true, minutes: 2).minutes, 2)                                          // the number shown stays in `minutes` (the request check and the queue read it)
        XCTAssertEqual(AutoLength.forRequest(o, on: false, minutes: 2), o)
    }

    func testAQueuedRequestKeepsAutoAcrossARestartAndOneQueuedBeforeStillDecodes() throws {
        let auto = AutoLength.forRequest(CreateOptions(minutes: 2), on: true, minutes: 2)
        let back = try JSONDecoder().decode(CreateOptions.self, from: JSONEncoder().encode(auto))
        XCTAssertEqual(back.autoLength, true); XCTAssertEqual(back.minutes, 2)
        let plain = try JSONEncoder().encode(CreateOptions(minutes: 2))
        var dict = try JSONSerialization.jsonObject(with: plain) as! [String: Any]
        dict.removeValue(forKey: "autoLength")                                                                              // what an older build wrote
        let old = try JSONDecoder().decode(CreateOptions.self, from: JSONSerialization.data(withJSONObject: dict))
        XCTAssertNil(old.autoLength); XCTAssertEqual(old.minutes, 2)
    }

    // MARK: the words

    func testTheWordsExistInEnglishAndSpanishPlainWithNoDashesAsPunctuation() {
        let all: [String] = ["len.auto", "len.auto_about", "len.auto_menu", "len.auto_note", "len.auto_asked", "len.auto_plan", "len.auto_balance"].map { key in
            XCTAssertNotEqual(tr(key, "2 min"), key, key); return tr(key, "2 min")
        }
        for s in all { XCTAssertFalse(s.contains("–") || s.contains("—") || s.contains(" - "), s) }
        let catalog = try! JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("../../Sources/VideoMKCore/Strings/Localizable.xcstrings"))) as! [String: Any]
        let strings = catalog["strings"] as! [String: Any]
        func es(_ key: String) -> String { ((((strings[key] as! [String: Any])["localizations"] as! [String: Any])["es"] as! [String: Any])["stringUnit"] as! [String: Any])["value"] as! String }
        XCTAssertEqual(es("len.auto_about"), "Auto · unos %@")
        XCTAssertEqual(es("len.auto_note"), "VideoMK elige la duración que se ajusta a tus fotos y videos.")
    }
}
