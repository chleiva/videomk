import Foundation
import Testing
@testable import VideoMKCore

// R475 on iPhone (docs/WEB_ADDRESS_INPUT.md section 10): the sole-link rule, the answer parser, the code-to-sentence table and the request fields (mirrors frontend/src/lib/webLink.test.tsx).

@Suite struct WebLinkTests {
    @Test func onlyALinkPastedOnItsOwnIsALink() {
        #expect(WebLink.soleURL("https://example.org/blog/how-bees-make-honey") != nil)
        #expect(WebLink.soleURL("  http://news.example.co.uk/a?b=1#c \n") == "http://news.example.co.uk/a?b=1#c")
        for no in ["make a video about https://example.org/x", "example.org/x", "ftp://example.org/x", "https://user:pw@example.org/x", "https://example.org:8443/x",
                   "https://localhost/x", "https://intranet/x", "https://10.0.0.5/x", "https://169.254.169.254/latest", "https://0x7f.1/x", "https://[::1]/x",
                   "https://printer.local/x", "https://wiki.corp/x", "javascript:alert(1)", ""] {
            #expect(WebLink.soleURL(no) == nil, "\(no)")
        }
        #expect(WebLink.soleURL("https://example.org/" + String(repeating: "a", count: 2000)) == nil)
    }

    @Test func aPasteIsTakenOutOfTheBoxAndTypingNeverIs() throws {
        let p = try #require(WebLink.pastedLink(old: "A one-minute video for our newsletter ", new: "A one-minute video for our newsletter https://example.org/post"))
        #expect(p.url == "https://example.org/post" && p.rest == "A one-minute video for our newsletter ")
        #expect(WebLink.pastedLink(old: "", new: "https://example.org/post")?.rest == "")
        #expect(WebLink.pastedLink(old: "https://example.org/pos", new: "https://example.org/post") == nil)      // one character typed
        #expect(WebLink.pastedLink(old: "", new: "Read https://example.org/post please") == nil)                // a sentence with a link stays text
        #expect(WebLink.host("https://www.Example.org/a") == "example.org")
    }

    @Test func theReadAnswerBecomesTheChipsFacts() throws {
        let ok: [String: Any] = ["deck": ["id": "0123456789abcdef", "status": "ready", "format": "web", "kind": "document", "slides": 0,
                                          "doc": ["role_suggested": "reference", "pages": 3, "words": 1240, "chars": 7000, "has_text": true, "can_deck": false, "credits": 0],
                                          "source": ["url": "https://example.org/post", "title": "How bees\n make <b>honey</b>", "site": "", "published": "2026-11-02", "lang": "en"]]]
        let r = try #require(WebLink.parseAnswer(ok))
        #expect(r.id == "0123456789abcdef" && r.words == 1240 && r.pages == 3 && r.credits == 0)
        #expect(r.source.title == "How bees make b honey /b")      // plain text: markup characters are blanked, never drawn
        #expect(r.source.site == "example.org")                    // the host when the site has no name
        #expect(WebLink.parseAnswer(["deck": ["id": "short", "status": "ready"]]) == nil)
        #expect(WebLink.parseAnswer(["deck": ["id": "0123456789abcdef", "status": "processing", "doc": [:], "source": ["url": "https://e.org"]]]) == nil)
    }

    @Test func everyServerCodeHasItsOwnSentenceAndOnlySomeOfferTryAgain() {
        let codes = ["web_bad_address", "web_not_public", "web_robots", "web_blocked", "web_sign_in", "web_not_found", "web_site_error", "web_timeout", "web_too_large", "web_unsupported",
                     "web_is_file", "web_thin", "web_needs_js", "web_too_many", "web_unavailable", "deck_missing", "auth", "network"]
        #expect(Set(codes.map(WebLink.problemKey)).count == codes.count - 0)
        for c in codes { #expect(tr(WebLink.problemKey(c)) != WebLink.problemKey(c), "\(c) has no words") }
        #expect(WebLink.canRetry("web_timeout") && WebLink.canRetry("deck_missing") && WebLink.canRetry("network") && WebLink.canRetry("something_new"))
        #expect(!WebLink.canRetry("web_robots") && !WebLink.canRetry("web_thin"))
        #expect(WebLink.code(status: 429, body: nil) == "web_too_many")
        #expect(WebLink.code(status: 422, body: ["code": "web_robots"]) == "web_robots")
    }

    @Test func theQuoteAndCreateCarryThePageAsTheOneDocument() throws {
        let r = LinkReady(id: "0123456789abcdef", source: LinkSource(url: "https://example.org/post", title: "T", site: "example.org", published: "", lang: "en"), pages: 1, words: 500, credits: 0)
        #expect(WebLink.docRef(r).json["mode"] as? String == "auto")
        let e = try #require(CreateExtras.make(sound: SoundChoice(), soundCaps: nil, language: "en", musicOff: false, brandOn: true, brandCaps: nil, script: .auto, webAddress: r.source.url))
        var o = CreateOptions(); o.extras = e
        let body = GenerateBody.fields(prompt: "", clientRequestID: "r", options: o, media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [], documents: [WebLink.docRef(r)])
        #expect(body["web_address"] as? String == "https://example.org/post")
        #expect((body["documents"] as? [[String: Any]])?.first?["id"] as? String == r.id)
        var q = QuoteInputs(minutes: 1, resolution: "1080p"); q.webAddress = r.source.url; q.documents = [WebLink.docRef(r)]
        #expect(q.json["web_address"] as? String == r.source.url)
        #expect(try qaCaps().webAddress)
    }
}
