import Foundation
import Testing
@testable import VideoMKCore

// R407 / R408 (docs/PROMPT_PASTE_ATTACH_R407.md section 3, docs/REFERENCE_DOCUMENTS_R404.md). Mirrors frontend docs.test.ts and attachRoute.test.ts.

private func spanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }
private func capsJSON(_ extra: String) throws -> CreateCapabilities {
    try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{"aspects":[{"id":"16:9","label":"Landscape","ready":true}]\#(extra)}"#.utf8))
}
private let docs = DocumentCaps()
private let deckCaps = DeckCapabilities()
private func mime(_ name: String) -> String? {
    switch (name as NSString).pathExtension.lowercased() {
    case "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    case "pdf": "application/pdf"
    case "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    case "txt": "text/plain"
    case "jpg": "image/jpeg"
    default: nil
    }
}
private func plan(_ list: [String], attached: Int = 0, deck: Bool = false, doc: Bool = false, docCaps: DocumentCaps? = docs) -> AttachRoute.Plan<String> {
    AttachRoute.plan(list, caps: deckCaps, docs: docCaps, attached: attached, deckActive: deck, docActive: doc, name: { $0 }, mime: mime)
}

@MainActor private func wait(_ j: DeckJourney, until done: (DeckJourney.State) -> Bool) async {
    for _ in 0..<400 where !done(j.state) { try? await Task.sleep(for: .milliseconds(10)) }
}

@Suite struct PromptLimitTests {
    @Test func theLimitIsTheServersNumberWithTenThousandAsTheFallback() throws {
        #expect(Brief.maxLength == 10_000 && PromptLimits.paste == 5_000)
        let c = try capsJSON(#","prompt_max_chars":20000,"paste_to_file_chars":8000"#)
        #expect(c.promptMaxChars == 20_000 && c.pasteToFileChars == 8_000)
        let r = PromptLimits.resolve(max: c.promptMaxChars, paste: c.pasteToFileChars)
        PromptLimits.$override.withValue(r) {
            #expect(Brief.maxLength == 20_000 && PromptLimits.paste == 8_000)
            #expect(Brief.isValid(String(repeating: "word ", count: 3_000)), "a 15,000 character request is fine now")
            #expect(!Brief.isValid(String(repeating: "word ", count: 5_000)))
        }
        let old = try capsJSON("")
        #expect(old.promptMaxChars == nil && old.pasteToFileChars == nil && old.documents == nil)
        #expect(PromptLimits.resolve(max: old.promptMaxChars, paste: old.pasteToFileChars) == (10_000, 5_000))
    }

    @Test func theNumbersAreClampedAndThePasteThresholdStaysBelowTheLimit() {
        #expect(PromptLimits.resolve(max: 100, paste: 90_000) == (2_000, 1_999))
        #expect(PromptLimits.resolve(max: 900_000, paste: nil) == (50_000, 5_000))
    }

    @Test func theTooLongLineUsesTheServersLimit() {
        PromptLimits.$override.withValue((max: 3_000, paste: 1_000)) {
            let long = String(repeating: "a ", count: 2_000)
            let s = ComposerPlan.status(text: long, balance: nil, options: CreateOptions())
            #expect(s.kind == .tooLong && s.message.contains("3,000"))
        }
    }

    @Test func generateKeepsAPromptOfTheServersLength() {
        let text = String(repeating: "word ", count: 1_000)       // 4,999 characters: over the old 2,000
        let f = GenerateBody.fields(prompt: text, clientRequestID: "r", options: CreateOptions(), media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [])
        #expect((f["prompt"] as? String)?.count == 4_999)
    }
}

@Suite struct DocumentCapsTests {
    @Test func capabilitiesCarryDocumentsOnlyWhenTheServerListsThem() throws {
        let c = try capsJSON(#","documents":{"formats":["docx","txt","md","rtf","PDF","exe"],"max_mb":20,"max_pages":200,"max_chars":300000}"#)
        #expect(c.documents == DocumentCaps(formats: ["docx", "txt", "md", "rtf", "pdf"], maxMB: 20, maxPages: 200, maxChars: 300_000))
        #expect(try capsJSON("").documents == nil)
        #expect(try capsJSON(#","documents":{"formats":[]}"#).documents == nil, "no formats: no document attach")
        #expect(try capsJSON(#","documents":"on""#).documents == nil, "a malformed block is the same as none")
    }

    @Test func theLimitsRideAsDeckLimitsAndAPdfMayBeAsBigAsADeck() {
        let c = docs.asDeckCaps(deck: DeckCapabilities(maxMB: 50, maxSlides: 60, formats: ["pptx", "pdf"]))
        #expect(c.maxMB == 50 && c.maxSlides == 200 && c.formats == docs.formats)
        #expect(DeckFileCheck.check(fileName: "script.docx", bytes: 1000, caps: c) == .ok(format: "docx"))
        #expect(DeckFileCheck.check(fileName: "notes.md", bytes: 1000, caps: c) == .ok(format: "md"))
        #expect(DeckFileCheck.check(fileName: "book.odt", bytes: 1000, caps: c) == .problem(.unsupported))
    }
}

@Suite struct AttachRouteDocumentTests {
    @Test func aTextPdfWithPhotosIsNeverAPresentationDialog() {
        // the bug of the first screenshot: every PDF was a presentation. Now the server reads it first.
        if case .doc(let f, let media, _) = plan(["story.pdf", "a.jpg", "b.jpg"]) { #expect(f == "story.pdf" && media == ["a.jpg", "b.jpg"]) } else { Issue.record("a PDF with photos is a document, not a question") }
        if case .ask = plan(["story.pdf", "a.jpg"]) { Issue.record("no presentation dialog for a PDF") }
        if case .ask(let d, _) = plan(["talk.pptx", "a.jpg"]) { #expect(d == "talk.pptx") } else { Issue.record("a .pptx with photos still asks") }
    }

    @Test func withoutDocumentsAPdfIsStillAPresentation() {
        if case .deck(let d, _) = plan(["talk.pdf"], docCaps: nil) { #expect(d == "talk.pdf") } else { Issue.record("older server: a PDF is a deck") }
        #expect(AttachRoute.isDeck(name: "x.pdf", mime: nil, caps: deckCaps, docs: nil))
        #expect(!AttachRoute.isDeck(name: "x.pdf", mime: nil, caps: deckCaps, docs: docs))
        #expect(!AttachRoute.isDeck(name: nil, mime: "application/pdf", caps: deckCaps, docs: docs), "no extension: the MIME type decides the same way")
        #expect(AttachRoute.isDeck(name: "x.pptx", mime: nil, caps: deckCaps, docs: docs))
    }

    @Test func eachTextTypeIsADocumentAndTheSelectionsMediaGoInAsUsual() {
        for name in ["a.txt", "a.md", "a.rtf", "a.docx", "A.DOCX"] { if case .doc = plan([name]) {} else { Issue.record("\(name) is a document") } }
        if case .doc(_, let media, let replaced) = plan(["a.docx", "p.jpg"], doc: true) { #expect(media == ["p.jpg"] && replaced) } else { Issue.record("doc") }
        if case .doc(let f, _, _) = plan(["old.txt", "new.docx"]) { #expect(f == "new.docx", "the last one replaces the earlier") } else { Issue.record("doc") }
        #expect(DocRules.isDocFile(name: nil, mime: "text/plain", caps: docs))
        #expect(!DocRules.isDocFile(name: "a.txt", mime: nil, caps: nil), "off: a text file is not routed")
        if case .media = plan(["a.txt"], docCaps: nil) {} else { Issue.record("with documents off a .txt is treated as before") }
    }

    @Test func aTextWhileAPresentationIsInPlaceIsOneCalmLineAndTheMediaStillGoIn() {
        if case .docBlockedByDeck(let media) = plan(["a.txt", "p.jpg"], deck: true) { #expect(media == ["p.jpg"]) } else { Issue.record("blocked by deck") }
    }

    @Test func aTextIsNeverBlockedByPhotos() {
        if case .doc = plan(["a.txt"], attached: 5) {} else { Issue.record("photos never block a text") }
    }
}

@Suite struct PasteTests {
    private let long = String(repeating: "lorem ipsum ", count: 600)      // 7,200 characters

    @Test func aLongPasteBecomesAnAttachmentAndTheBoxKeepsWhatThePersonTyped() throws {
        let typed = "Make it funny. "
        let split = try #require(DocRules.pasteSplit(old: typed, new: typed + long, threshold: 5_000, docsOffered: true))
        #expect(split.rest == typed && split.pasted == long)
        let mid = try #require(DocRules.pasteSplit(old: "AB", new: "A" + long + "B", threshold: 5_000, docsOffered: true))
        #expect(mid.rest == "AB" && mid.pasted == long)
    }

    @Test func aShortPasteOrNoDocumentsLeavesTheTextAlone() {
        #expect(DocRules.pasteSplit(old: "", new: "short text", threshold: 5_000, docsOffered: true) == nil)
        #expect(DocRules.pasteSplit(old: "", new: long, threshold: 5_000, docsOffered: false) == nil)
        #expect(DocRules.pasteSplit(old: long, new: String(long.dropLast()), threshold: 5_000, docsOffered: true) == nil, "deleting is not a paste")
        #expect(DocRules.pasteSplit(old: "", new: String(repeating: "x", count: 4_999), threshold: 5_000, docsOffered: true) == nil, "at or under the threshold stays in the box")
        #expect(DocRules.shouldConvertPaste(String(repeating: "word ", count: 1_000), threshold: 5_000, docsOffered: true) == false, "4,999 once the whitespace is collapsed")
        #expect(DocRules.shouldConvertPaste(String(repeating: "word ", count: 1_001), threshold: 5_000, docsOffered: true), "5,004: over")
    }

    @Test func thePreviewIsCutAtAWordAndNeverLonger() {
        let p = DocRules.preview(long, 100)
        #expect(p.hasSuffix("…") && p.count <= 101 && !p.hasSuffix(" …"))
        #expect(DocRules.preview("  a   b \n c ", 100) == "a b c")
    }
}

@Suite struct DocumentRequestTests {
    @Test func theRequestCarriesTheTypedDocumentsFieldAndTheQuoteSendsTheWordsWithIt() {
        let ref = DocRef(id: "doc1", mode: .verbatim)
        #expect(ref.json["id"] as? String == "doc1" && ref.json["role"] as? String == "reference" && ref.json["mode"] as? String == "verbatim")
        let f = GenerateBody.fields(prompt: "", clientRequestID: "r", options: CreateOptions(), media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [], priceToken: "q1.t", documents: [ref])
        let docsField = f["documents"] as? [[String: Any]]
        #expect(docsField?.count == 1 && docsField?[0]["id"] as? String == "doc1" && docsField?[0]["mode"] as? String == "verbatim")
        #expect(f["prompt"] == nil, "no words with a document: the server writes the story from the text")
        #expect(f["price_token"] as? String == "q1.t")
        #expect(GenerateBody.fields(prompt: "x", clientRequestID: "r", options: CreateOptions(), media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [])["documents"] == nil)
        var q = QuoteInputs(minutes: 2, resolution: "1080p")
        #expect(q.json["documents"] == nil && q.json["prompt"] == nil)
        q.documents = [DocRef(id: "doc1", mode: .auto)]; q.prompt = "  read my script  "
        let j = q.json
        #expect((j["documents"] as? [[String: Any]])?.first?["mode"] as? String == "auto" && j["prompt"] as? String == "read my script", "the words steer the mode, so they ride with the document")
        q.prompt = String(repeating: "a", count: 12_000)
        #expect((q.json["prompt"] as? String)?.count == 10_000)
    }

    @Test func theQuoteAnswersTheRoleAndModeItResolved() throws {
        let body = #"{"credits":3,"documents":[{"id":"doc1","role":"reference","role_source":"request","mode":"verbatim","mode_source":"words","pages":12,"words":3000,"credits":1},{"id":"x"}]}"#
        let r = try #require(QuoteResult(data: Data(body.utf8)))
        #expect(r.documents == [QuoteDocument(id: "doc1", role: "reference", mode: "verbatim", pages: 12, words: 3000, credits: 1)], "at most one in this slice")
        #expect(try #require(QuoteResult(data: Data(#"{"credits":1}"#.utf8))).documents.isEmpty)
        #expect(try #require(QuoteResult(data: Data(#"{"credits":1,"documents":[{"id":"a","mode":"weird"}]}"#.utf8))).documents.first?.mode == nil)
    }

    @Test func aQueuedRequestKeepsItsDocumentAcrossARelaunch() throws {
        let job = QueuedCreate(brief: "", options: CreateOptions(), documents: [DocRef(id: "doc1", mode: .brief)])
        let back = try JSONDecoder().decode(QueuedCreate.self, from: JSONEncoder().encode(job))
        #expect(back.documents == [DocRef(id: "doc1", mode: .brief)])
        #expect(QueuedCreate(brief: "x", options: CreateOptions()).documents == nil)
    }
}

@Suite(.serialized) @MainActor struct DocumentJourneyTests {
    private func journey(_ outcome: String) -> (DeckJourney, FakeCreateAPI, FakeDeckUploader, DeckTempStore) {
        var s = FakeDeckScript.parse(outcome); s.processingPolls = 1
        let api = FakeCreateAPI(deck: s)
        let up = FakeDeckUploader(s, stepDelay: 0.001)
        let st = DeckTempStore(directory: FileManager.default.temporaryDirectory.appendingPathComponent("DocStore-\(UUID().uuidString)", isDirectory: true))
        var t = DeckTiming(); t.sleep = { _ in try await Task.sleep(for: .milliseconds(1)) }
        return (DeckJourney(api: api, uploader: up, store: st, timing: t), api, up, st)
    }
    private let dcaps = docs.asDeckCaps(deck: deckCaps)

    @Test func aPastedTextIsUploadedAsATxtAndEndsReadyAsADocumentWithNoSlides() async {
        let (j, _, up, store) = journey("doc")
        j.pickText("Hello story. ", caps: dcaps)
        #expect(j.fileName == DocRules.pastedName && j.isWorking)
        await wait(j) { $0.isReadyForTest }
        let r = j.ready
        #expect(r?.kind == .document && r?.slides == 0 && r?.doc?.words == 900 && r?.doc?.hasText == true)
        #expect(up.uploads == 1 && store.isEmpty && j.deckID == "fakedeck1")
    }

    @Test func aPdfThatReadsAsSlidesIsADeckKindWithItsOwnLength() async {
        let (j, _, _, _) = journey("pdf_deck")
        j.pickText("x", caps: dcaps)
        await wait(j) { $0.isReadyForTest }
        #expect(j.ready?.kind == .deck && j.ready?.slides == 12 && j.ready?.doc?.canDeck == true)
        let id = j.deckID ?? "", ready = j.ready
        j.adopt(id: id, name: "talk.pdf", ready: ready!)
        #expect(j.deckID == id && j.fileName == "talk.pdf" && j.ready == ready)
    }

    @Test func theTextPlusTheServersAnswerDecodeFromTheStatusRoute() throws {
        let doc = #"{"status":"ready","slides":0,"kind":"document","doc":{"role_suggested":"reference","pages":3,"words":900,"chars":5400,"has_text":true,"can_deck":false,"credits":2}}"#
        guard case .ready(let r)? = DeckStatus.decode(Data(doc.utf8)) else { Issue.record("a document answer decodes"); return }
        #expect(r.kind == .document && r.slides == 0 && r.suggestedMinutes == 0 && r.doc == DocInfo(roleSuggested: "reference", pages: 3, words: 900, chars: 5400, hasText: true, canDeck: false, credits: 2))
        let deck = #"{"status":"ready","slides":10,"suggested_minutes":3,"suggested_credits":3}"#
        guard case .ready(let d)? = DeckStatus.decode(Data(deck.utf8)) else { Issue.record("a presentation answer still decodes"); return }
        #expect(d.kind == .deck && d.doc == nil && d.slides == 10)
        #expect(DeckStatus.decode(Data(#"{"status":"ready","slides":0}"#.utf8)) == nil, "a presentation with no slides is still not ready")
    }

    @Test func everyDocumentCodeHasItsOwnCalmSentenceInBothLanguages() {
        let codes = ["doc_too_large", "doc_no_text", "doc_empty", "doc_encrypted", "doc_macro", "doc_unsafe", "doc_corrupt", "doc_unsupported"]
        var seen = Set<String>()
        for code in codes {
            let p = DeckProblem.from(code: code, message: "server text")
            let m = DocRules.problemMessage(p)
            #expect(!m.isEmpty && m != "server text" && !m.contains("deck.doc"), "\(code) found its catalog key")
            #expect(spanish { DocRules.problemMessage(p) } != m, "\(code) is in Spanish")
            seen.insert(m)
        }
        #expect(seen.count == codes.count)
        #expect(DocRules.problemMessage(.network) == DeckProblem.network.message)
    }

    @Test func theChipWordsExistInBothLanguages() {
        for key in ["deck.doc.reading", "deck.doc.script", "deck.doc.notes", "deck.doc.script_hint", "deck.doc.notes_hint", "deck.doc.preview", "deck.doc.edit", "deck.doc.remove", "deck.doc.one_script", "deck.doc.with_deck", "create.nothing_charged"] {
            let en = tr(key), es = spanish { tr(key) }
            #expect(en != key && es != key && en != es, "\(key)")
        }
        #expect(tr("deck.doc.pasted", "6,000") == "Pasted text, 6,000 characters")
        #expect(spanish { tr("deck.doc.pasted", "6.000") } == "Texto pegado, 6.000 caracteres")
        #expect(tr("deck.doc.facts", "900", "3") == "900 words, about 3 pages")
    }
}

private extension DeckJourney.State {
    var isReadyForTest: Bool { if case .ready = self { true } else if case .failed = self { true } else { false } }
}
