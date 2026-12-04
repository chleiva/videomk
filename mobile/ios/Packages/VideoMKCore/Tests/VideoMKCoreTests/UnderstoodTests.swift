import Foundation
import Testing
@testable import VideoMKCore

// Slices 5 and 7 on iPhone (docs/UNDERSTOOD_LINES.md, docs/SCRIPT_MODE.md): the review's `understood` lines and the video's `delivery` record, read exactly like the web's
// `lib/understood.ts`. The answers are the REAL server answers (`Fixtures/understood_fixture.json`, a copy of `frontend/src/lib/understood.fixture.json`, made by
// backend/scripts/understood_fixture.py). Pure: no screen, no network.

private let fixtureDir = URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("Fixtures")
private func fixture() throws -> [String: Any] { try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: fixtureDir.appendingPathComponent("understood_fixture.json"))) as? [String: Any]) }
private func understood(_ name: String, _ lang: String = "en") throws -> [UnderstoodLine] {
    let u = try #require(try fixture()["understood"] as? [String: Any])
    let entry = try #require(u[name] as? [String: Any])
    let body = (entry[lang] as? [String: Any]) ?? entry
    return Understood.parse(body["understood"])
}
func qaCaps(_ lang: String = "en") throws -> CreateCapabilities {
    try JSONDecoder().decode(CreateCapabilities.self, from: Data(contentsOf: fixtureDir.appendingPathComponent("capabilities_qa_2026_12_04_\(lang).json")))
}

@Suite struct UnderstoodLinesTests {
    @Test func theRealAnswersParseIntoAtMostFourKnownLines() throws {
        let none = try understood("none"); #expect(none.isEmpty)
        let one = try understood("one"); #expect(one.map(\.code) == ["music.off"])
        let four = try understood("four")
        #expect(four.count == 4)
        #expect(four.allSatisfy { !$0.line.isEmpty })
        let setting = try understood("setting")
        #expect(setting.first?.kind == .setting && setting.first?.fromForm == true)
        let offer = try understood("offer")
        let o = try #require(offer.first { $0.kind == .offer })
        #expect(o.action == "Use" && o.apply == .init(platform: "tiktok", aspect: "9:16"))
    }

    @Test func theScriptQuestionNeedsExactlyItsTwoAnswersAndMakesTheCardWait() throws {
        let ask = try understood("script_ask")
        let q = try #require(ask.first { $0.kind == .ask })
        #expect(q.answers.map(\.id) == [.asWritten, .about])
        #expect(Understood.waitsForAnswer(ask))
        // the card's order: the filled answer last (As written), drawn first on a phone
        #expect(Understood.cardAnswers(ask).map(\.id) == [.about, .asWritten])
        // the caption "We understood" is not drawn when the question is the only line
        if ask.count == 1 { #expect(!Understood.showsCaption(ask)) }
        // As written answered: an applied line, no question, the countdown runs
        let done = try understood("script_as_written")
        #expect(!Understood.waitsForAnswer(done))
        #expect(done.contains { $0.code == "script.as_written" && $0.kind == .applied })
        // too long: the one way on is "Make a video about it"
        let long = try understood("script_too_long")
        let l = try #require(long.first { $0.code == "script.too_long" })
        #expect(l.answers.map(\.id) == [.about])
        #expect(Understood.waitsForAnswer(long))
        // Spanish: the server's own words, never rebuilt here
        let es = try understood("script_ask", "es"); #expect(es.first { $0.kind == .ask }?.line.isEmpty == false)
    }

    @Test func anythingMalformedIsNoLine() {
        #expect(Understood.parse(nil).isEmpty)
        #expect(Understood.parse("x").isEmpty)
        let raw: [Any] = [
            ["code": "a", "kind": "unknown", "line": "?"],                                   // unknown kind
            ["code": "b", "kind": "applied", "line": ""],                                    // no words
            ["code": "c", "kind": "applied", "line": "One"], ["code": "c", "kind": "applied", "line": "Again"],      // one per code
            ["code": "o1", "kind": "offer", "line": "TikTok?", "action": "Use"],             // an offer without its change
            ["code": "o2", "kind": "offer", "line": "TikTok?", "action": "Use", "apply": ["platform": "tiktok"]],
            ["code": "o3", "kind": "offer", "line": "Shorts?", "action": "Use", "apply": ["aspect": "9:16"]],      // a second offer
            ["code": "q", "kind": "ask", "line": "As written?", "answers": [["id": "as_written", "label": "As written"]]],      // a question with one answer
            ["code": "d", "kind": "noted", "line": "Two"], ["code": "e", "kind": "applied", "line": "Three"], ["code": "f", "kind": "applied", "line": "Five"],
        ]
        let lines = Understood.parse(raw)
        #expect(lines.map(\.code) == ["c", "o2", "d", "e"])
    }

    @Test func theOfferChangesOnlyThePlatformAndShapeAndIsDroppedWhenItChangesNothing() throws {
        let caps = try qaCaps()
        var f = CreateForm(); f.normalize(caps); f.setMinutes(2); f.setResolution("1080p")
        let next = try #require(Understood.applyOffer(f, caps: caps, change: .init(platform: "tiktok", aspect: "9:16")))
        #expect(next.platform == "tiktok" && next.aspect == "9:16" && next.minutes == 2 && next.resolution == "1080p")
        // the form already says it: the offer is not shown
        #expect(Understood.applyOffer(next, caps: caps, change: .init(platform: "tiktok", aspect: "9:16")) == nil)
        let offerLines = try understood("offer"); #expect(Understood.usable(offerLines, form: next, caps: caps).allSatisfy { $0.kind != .offer })
        // a platform this stage does not have, or "other": nothing
        #expect(Understood.applyOffer(f, caps: caps, change: .init(platform: "myspace")) == nil)
        #expect(Understood.applyOffer(f, caps: caps, change: .init(platform: "other")) == nil)
        // the shape alone
        #expect(Understood.applyOffer(f, caps: caps, change: .init(aspect: "1:1"))?.aspect == "1:1")
    }

    @Test func theCountdownGetsOneSecondPerLineAndTheScreenReaderMinimumStays() {
        #expect(Understood.confirmSeconds(lines: 0) == 5)
        #expect(Understood.confirmSeconds(lines: 4) == 9)
        #expect(Understood.confirmSeconds(lines: 9) == 9)
        #expect(ConfirmCountdown.seconds(assistive: true, base: Understood.confirmSeconds(lines: 2)) == 10)
    }

    @Test func theReviewAnswerCarriesTheLinesWithItsCredits() throws {
        let body: [String: Any] = ["status": "ok", "brief": [:], "credits": ["credits": 3, "price_token": "t"], "understood": [["code": "music.off", "kind": "applied", "line": "No music"]]]
        guard case .ok(_, let credits?) = BriefResponse.decode(try JSONSerialization.data(withJSONObject: body)) else { Issue.record("no ok"); return }
        #expect(credits.understood.map(\.code) == ["music.off"])
        // an older server: no key, no lines, the same card as before
        let old: [String: Any] = ["status": "ok", "credits": ["credits": 3]]
        guard case .ok(_, let c2?) = BriefResponse.decode(try JSONSerialization.data(withJSONObject: old)) else { Issue.record("no ok"); return }
        #expect(c2.understood.isEmpty)
    }
}

@Suite struct DeliveryRecordTests {
    private func delivery(_ state: String, _ lang: String) throws -> DeliveryView? {
        let d = try #require(try fixture()["delivery"] as? [String: Any])
        return DeliveryView.parse((d[state] as? [String: Any])?[lang])
    }

    @Test func anAdaptedVideoShowsWhatChangedFirstAndOpens() throws {
        let v = try #require(try delivery("adapted", "en"))
        #expect(v.state == .adapted)
        #expect(v.rows.first?.changed == true)
        #expect(v.rows.map(\.status) == v.rows.map(\.status).sorted { r($0) < r($1) })
        // applied rows show the title only; the others keep their reason
        #expect(v.rows.filter { $0.status == .applied }.allSatisfy { $0.line == nil })
        #expect(v.rows.filter(\.changed).allSatisfy { $0.line != nil })
        let es = try delivery("adapted", "es"); #expect(es?.rows.contains { $0.title == "Estilo pizarra" } == true)
    }

    @Test func madeAsAskedIsOneCalmLine() throws {
        let v = try #require(try delivery("as_asked", "en"))
        #expect(v.state == .asAsked)
        #expect(!v.rows.contains { $0.changed })
    }

    @Test func noRecordIsNoSectionAndDuplicatesShowOnce() {
        #expect(DeliveryView.parse(["url": "x"]) == nil)
        #expect(DeliveryView.parse(["delivery": []]) == nil)
        #expect(DeliveryView.parse(["delivery": [["status": "applied", "line": "no title"]]]) == nil)
        let twice: [String: Any] = ["delivery": [["status": "applied", "title": "No music"], ["status": "applied", "title": "No music"], ["status": "weird", "title": "?"]]]
        #expect(DeliveryView.parse(twice)?.rows.count == 1)
        let many = (0..<12).map { ["status": "applied", "title": "Row \($0)"] }
        #expect(DeliveryView.parse(["delivery": many])?.rows.count == DeliveryView.maxRows)
    }

    private func r(_ s: DeliveryRow.Status) -> Int { s == .adapted || s == .notAvailable ? 0 : s == .applied ? 1 : 2 }
}
