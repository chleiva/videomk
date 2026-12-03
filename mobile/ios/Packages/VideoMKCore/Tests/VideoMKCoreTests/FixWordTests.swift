import Foundation
import Testing
@testable import VideoMKCore

// R406 "A word or name is wrong" (docs/FIX_A_WORD_R406.md section 9). Mirrors frontend fixWord.test.ts.

private func spanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }
private func json(_ s: String) -> Data { Data(s.utf8) }
private let recordingBody = #"{"rev":3,"fix_word":{"wrong":"Matías","right":"Mattia","kind":"recording","total":12,"places":{"captions":9,"board":2,"titles":1},"free":true,"free_left":2,"free_per_video":3,"warnings":["dub_not_changed"]},"edit_quote":{"credits":0,"token":null}}"#

@Suite struct FixWordRulesTests {
    @Test func theTypedWordsAcceptNamesInAnyLanguageAndRefuseMarkupEscapesAndLength() {
        for ok in ["Mattia", "Matías", "Jean-Luc", "O'Brien", "St. John", "Zoë 2", "Ana María", "O’Neil", "Łukasz", "Müller"] { #expect(FixWordRules.validate(ok) == nil, "\(ok)") }
        #expect(FixWordRules.validate("") == "fix.err_empty" && FixWordRules.validate("   ") == "fix.err_empty")
        for bad in ["<b>x</b>", "Mat%{x}", "a:b", "a\\b", "a/b", "a;b", "\"x\"", "123", "a_b", "http", "a..b", "a&b", "www.x", "a$b"] { #expect(FixWordRules.validate(bad) == "fix.err_chars", "\(bad)") }
        #expect(FixWordRules.validate(String(repeating: "a", count: 41)) == "fix.err_long")
        #expect(FixWordRules.validate(String(repeating: "a", count: 40)) == nil)
        #expect(FixWordRules.validate("Mati\u{0301}as") == nil, "a decomposed accent is the same word")
    }

    @Test func needsTwoDifferentWordsAndAccentsAndCapitalsDoNotMatterWhenFinding() {
        #expect(FixWordRules.canPreview(wrong: "Matías", right: "Mattia"))
        #expect(!FixWordRules.canPreview(wrong: "Matías", right: "Matías"))
        #expect(!FixWordRules.canPreview(wrong: "", right: "Mattia"))
        #expect(!FixWordRules.canPreview(wrong: "Matías", right: "<b>"))
        #expect(FixWordRules.sameWord("Matías", "MATIAS") && !FixWordRules.sameWord("Matías", "Mattia"))
    }

    @Test func thePreviewReadsTheServersCountsPriceAndNotes() throws {
        let p = try #require(FixPreview(data: json(recordingBody)))
        #expect(p.rev == 3 && p.total == 12 && p.free && p.freeLeft == 2 && p.freePerVideo == 3 && p.credits == 0 && p.token == nil && p.audioKept && p.warnings == ["dub_not_changed"])
        #expect(p.places.counts == ["captions": 9, "board": 2, "titles": 1])
        #expect(FixPreview(data: json("{}")) == nil, "an older server: no fix_word block")
        let paid = try #require(FixPreview(data: json(#"{"rev":5,"fix_word":{"wrong":"a","right":"b","total":4,"free":false,"kind":"beats","revoice":{"lines":2}},"edit_quote":{"credits":1,"token":"q1.x"}}"#)))
        #expect(!paid.free && paid.credits == 1 && paid.token == "q1.x" && !paid.audioKept && paid.revoiceLines == 2)
    }

    @Test func itSaysHowManyPlacesChangeInBothLanguages() throws {
        let p = try #require(FixPreview(data: json(recordingBody)))
        #expect(FixWordRules.placesLine(total: p.total, places: p.places) == "12 places will change: 9 in captions, 2 in board text, 1 in titles")
        #expect(FixWordRules.placesLine(total: 1, places: FixPlaces(["captions": 1])) == "1 place will change: 1 in captions")
        #expect(spanish { FixWordRules.placesLine(total: p.total, places: p.places) } == "12 sitios van a cambiar: 9 en subtítulos, 2 en el texto de la pizarra, 1 en títulos")
        #expect(spanish { FixWordRules.placesLine(total: 1, places: FixPlaces()) } == "1 sitio va a cambiar")
    }

    @Test func thePriceLinesArePluralInBothLanguages() {
        #expect(tr("fix.free_left", 2) == "Free. 2 more free fixes on this video after this one." && tr("fix.free_left", 1) == "Free. 1 more free fix on this video after this one.")
        #expect(tr("fix.price", 1).contains("1 credit.") && tr("fix.confirm_paid", 3) == "Fix it for 3 credits")
        #expect(spanish { tr("fix.confirm_paid", 1) } == "Arreglarlo por 1 crédito")
        #expect(tr("fix.voice_lines", 2) == "2 spoken lines are re-voiced.")
        #expect(tr("fix.spellings_delete", "Matías") == "Delete Matías")
    }

    @Test func theRequestBodiesAreTheDocumentedOnes() throws {
        let preview = FixWordRules.previewBody(wrong: "Matías", right: "Mattia")
        #expect(preview["quote"] as? Bool == true && preview["mode"] as? String == "final" && preview["base_rev"] == nil, "a preview omits base_rev and asks for the quote")
        let ops = try #require(preview["ops"] as? [[String: Any]])
        #expect(ops.count == 1 && ops[0]["op"] as? String == "fix_word" && ops[0]["wrong"] as? String == "Matías" && ops[0]["right"] as? String == "Mattia" && ops[0]["remember"] == nil)

        let free = try #require(FixPreview(data: json(recordingBody)))
        let c = FixWordRules.confirmBody(free, remember: false)
        #expect(c["base_rev"] as? Int == 3 && c["quote"] == nil && c["price_token"] == nil && (c["ops"] as? [[String: Any]])?[0]["remember"] == nil, "remember is never sent when off")
        let paid = FixPreview(rev: 7, wrong: "a", right: "b", total: 1, free: false, credits: 1, token: "q1.tok")
        let c2 = FixWordRules.confirmBody(paid, remember: true)
        #expect(c2["base_rev"] as? Int == 7 && c2["price_token"] as? String == "q1.tok" && (c2["ops"] as? [[String: Any]])?[0]["remember"] as? Bool == true && c2["mode"] as? String == "final")

        let u = FixWordRules.undoBody(rev: 9)
        #expect(u["base_rev"] as? Int == 9 && (u["ops"] as? [[String: Any]])?.first?["op"] as? String == "fix_word_undo" && (u["ops"] as? [Any])?.count == 1)
    }

    @Test func everyRefusalHasItsOwnCalmSentenceInBothLanguages() {
        let table: [(Int, String, String)] = [(404, "fix_word_not_found", "fix.err_not_found"), (422, "fix_word_too_long", "fix.err_too_long"), (400, "fix_word_blocked", "fix.err_blocked"), (400, "fix_word_same", "fix.err_same"),
                                              (400, "fix_word_bad_text", "fix.err_chars"), (400, "fix_word_too_long_text", "fix.err_long"), (402, "insufficient_credits", "fix.err_credits"), (409, "edit_quote_required", "fix.err_stale"),
                                              (409, "price_changed", "fix.err_stale"), (409, "busy", "fix.err_busy"), (402, "x", "fix.err_credits"), (500, "boom", "fix.err_generic"), (0, "network", "fix.err_generic")]
        for (status, code, key) in table {
            let k = FixWordRules.errorKey(FixWordError(status: status, code: code))
            #expect(k == key, "\(status) \(code)")
            #expect(tr(k) != k && spanish { tr(k) } != tr(k), "\(k) in both languages")
        }
        #expect(FixWordRules.errorKey(CancellationError()) == "fix.err_generic")
    }

    @Test func theMenuEntryIsOfferedOnlyWhereTheServerSaysSo() throws {
        func item(_ extra: String) throws -> VideoItem { try JSONDecoder().decode(VideoItem.self, from: json(#"{"video_id":"a","status":"COMPLETE"\#(extra)}"#)) }
        #expect(try item(#","can_fix_word":true"#).canFixWord)
        #expect(try item("").canFixWord == false)
        #expect(try item(#","can_fix_word":"yes""#).canFixWord == false)
    }

    @Test func theSavedSpellingsAreReadFromTheSummaryAndAnythingElseIsDropped() {
        let o = (try? JSONSerialization.jsonObject(with: json(#"{"spellings":[{"wrong":"Matías","right":"Mattia"},{"wrong":1},null]}"#))) as? [String: Any]
        #expect(SpellingsParse.list(o) == [SavedSpelling(wrong: "Matías", right: "Mattia")])
        #expect(SpellingsParse.list([:]).isEmpty)
    }
}

@Suite(.serialized) @MainActor struct FixWordModelTests {
    private func model(_ api: FakeFixWordAPI) -> FixWordModel { FixWordModel(videoID: "v1", api: api) }

    @Test func theSheetWalksEditPreviewDoneAndNothingIsRememberedUnlessTheSwitchIsOn() async {
        let api = FakeFixWordAPI()
        let m = model(api)
        #expect(m.remember == false && m.step == .edit && !m.canPreview)
        m.wrong = "Matías"; m.right = "Mattia"
        #expect(m.canPreview)
        await m.look()
        #expect(m.step == .preview && m.preview?.total == 12 && m.rev == 4)
        await m.go()
        #expect(m.step == .done && m.saved == false && m.rev == 5)
        let confirmed = await api.confirmed
        #expect(confirmed.count == 1 && confirmed[0].remember == false && confirmed[0].rev == 4)
        let calls = await api.calls
        #expect(calls == ["preview", "confirm"], "the preview wrote nothing: only two calls")
        await m.undo()
        #expect(m.step == .undone)
        let after = await api.calls
        #expect(after.last == "undo")
    }

    @Test func rememberIsSentOnlyWhenOnAndTheSavedSpellingsCanBeListedAndDeleted() async {
        let api = FakeFixWordAPI(saved: [SavedSpelling(wrong: "Nicolás", right: "Nicola"), SavedSpelling(wrong: "a", right: "b")])
        let m = model(api)
        await m.loadSpellings()
        #expect(m.mine.count == 2)
        await m.removeSpelling("a")
        #expect(m.mine == [SavedSpelling(wrong: "Nicolás", right: "Nicola")])
        m.wrong = "Matías"; m.right = "Mattia"; m.remember = true
        await m.look(); await m.go()
        let sent = await api.confirmed
        #expect(m.saved && sent[0].remember)
        await m.clearSpellings()
        #expect(m.mine.isEmpty)
    }

    @Test func aPaidFixSendsThePreviewsTokenAndAFailureShowsOnePlainLineAndKeepsTheWords() async {
        let paid = FixPreview(rev: 8, wrong: "a", right: "b", total: 2, free: false, credits: 1, token: "q1.t")
        let api = FakeFixWordAPI(previewAnswer: paid)
        let m = model(api)
        m.wrong = "a"; m.right = "b"
        await m.look(); await m.go()
        let sentPaid = await api.confirmed
        #expect(sentPaid[0].token == "q1.t")

        await api.setFail(FixWordError(status: 404, code: "fix_word_not_found"))
        let m2 = model(api)
        m2.wrong = "Matías"; m2.right = "Mattia"
        await m2.look()
        #expect(m2.step == .edit && m2.errorKey == "fix.err_not_found" && m2.wrong == "Matías" && m2.right == "Mattia")
        await api.setFail(nil)
        await m2.look()
        #expect(m2.step == .preview && m2.errorKey == nil)
        m2.backToEdit()
        #expect(m2.step == .edit)
    }

    @Test func theSameWordsOrABadWordNeverCallTheServer() async {
        let api = FakeFixWordAPI()
        let m = model(api)
        m.wrong = "Mattia"; m.right = "Mattia"
        #expect(m.sameError == "fix.err_same" && !m.canPreview)
        await m.look()
        m.wrong = "<b>"; m.right = "x"
        await m.look()
        let none = await api.calls
        #expect(none.isEmpty)
        #expect(m.fieldError("<b>") == "fix.err_chars" && m.fieldError("") == nil)
    }
}
