import Foundation
import Testing
@testable import VideoMKCore

// W2.3 / W3.2 / W3.3 on iPhone (docs/MAKE_ANOTHER.md section 7, docs/CLIP_SHORTS.md section 8): the draft laid on Create, the reuse offer and its start, the shorts offer, ticks and price.

@Suite struct MakeAnotherTests {
    @Test func theDraftFillsCreateWithTheChipsChangeOnTop() throws {
        let caps = try qaCaps()
        let raw: [String: Any] = ["prompt": "How bees make honey", "options": ["aspect": "16:9", "platform": "youtube", "resolution": "720p", "language": "en", "target_minutes": 2, "captions": false,
                                                                         "voice": "Matthew", "music_mood": "calm", "pace": "slower", "music": "off"],
                                  "library_items": [["id": "p1", "thumb_url": "https://x/p1.jpg"], ["id": "v1", "kind": "video", "duration": 12.5, "has_audio": true]], "gone": 1, "phone_photos": 2]
        let d = try #require(VideoDraft.parse(raw))
        #expect(d.library.map(\.id) == ["p1", "v1"] && d.library[1].isVideo && d.gone == 3)
        let same = d.apply(to: CreateForm(), caps: caps, change: (nil, nil, nil))
        #expect(same.minutes == 2 && !same.captions && same.sound.voice == "Matthew" && same.sound.pace == "slower" && same.v2.musicOff)
        // the Short: 9:16 and 30 s on top; the voice stays (same language)
        let short = d.apply(to: CreateForm(), caps: caps, change: ("9:16", 0.5, nil))
        #expect(short.aspect == "9:16" && short.minutes == 0.5 && short.sound.voice == "Matthew")
        // another language: the first video's voice cannot speak it
        let es = d.apply(to: CreateForm(), caps: caps, change: (nil, nil, "es"))
        #expect(es.language == "es" && es.sound.voice == nil && es.sound.mood == "calm")
        #expect(VideoDraft.parse(["options": [:]]) == nil)
    }

    @Test func theReuseOfferIsReadAndAPartThatIsNotOfferedIsSilent() throws {
        let body: [String: Any] = ["reuse": ["video_id": "v1", "seconds": 46, "resolution": "1080p",
                                             "shape": ["available": true, "credits": 4, "from": "16:9", "options": [["id": "9:16", "label": "Vertical"], ["id": "1:1", "label": "Square"]], "minutes": 1],
                                             "language": ["available": false, "reason": "characters"], "balance": 120, "unlimited": false]]
        let o = try #require(ReuseOffer.parse(body))
        #expect(o.shape?.credits == 4 && o.language == nil)
        #expect(o.shape?.initial("4:5") == "9:16" && o.shape?.initial("1:1") == "1:1")
        #expect(ReuseOffer.parse(["reuse": NSNull(), "reason": "off"]) == nil)
        #expect(ReuseOffer.parse(["reuse": ["video_id": "v1", "shape": ["available": false], "language": ["available": false]]]) == nil)
        #expect(ReuseOffer.shapeTarget("9:16").aspect == "16:9" && ReuseOffer.shapeTarget("16:9").aspect == "9:16")
        #expect(ReuseOffer.languageTarget(appLanguage: "en", offer: nil) == "es")
        let b = ReuseRules.body(from: "v1", kind: .language, to: "es", credits: 8, requestID: "r")
        #expect((b["reuse"] as? [String: Any])?["language"] as? String == "es" && b["credits"] as? Int == 8)
    }

    @Test func startAnswersAreOneOfFiveCalmOutcomes() {
        #expect(StartAnswer.reuse(status: 202, body: ["video_id": "n1", "credits": 4]) == .started(videoIDs: ["n1"], credits: 4, stopped: nil))
        #expect(StartAnswer.reuse(status: 409, body: ["code": "price_changed", "credits": 6]) == .priceChanged(6))
        #expect(StartAnswer.reuse(status: 402, body: ["needed": 8, "balance": 2]) == .needsCredits(needed: 8, balance: 2))
        #expect(StartAnswer.reuse(status: 409, body: ["code": "reuse_unavailable"]) == .gone)
        #expect(StartAnswer.reuse(status: 500, body: nil) == .error)
        #expect(StartAnswer.shorts(status: 202, body: ["videos": [["video_id": "s1", "clip": "c1"], ["video_id": "s2", "clip": "c3"]], "credits": 8, "stopped": "credits"]) == .started(videoIDs: ["s1", "s2"], credits: 8, stopped: "credits"))
    }

    @Test func theShortsOfferTicksTheStrongMomentsAndPricesExactlyAsTheServer() throws {
        func clip(_ id: String, _ hook: Double, _ credits: Int = 3) -> [String: Any] { ["id": id, "start_s": 10.0, "end_s": 50.0, "seconds": 40.0, "title": "T \(id)", "why": "w", "hook": hook, "credits": credits, "preview_t": 9.5] }
        guard case .ready(let clips, let sel, _, _)? = ShortsOffer.parse(["shorts": ["video_id": "v", "status": "ready", "clips": [clip("c1", 90), clip("c2", 75), clip("c3", 72), clip("bad", 99), ["id": "c9"]], "select_credits": 2]]) else { Issue.record("no offer"); return }
        #expect(clips.map(\.id) == ["c1", "c2", "c3"] && sel == 2)
        #expect(ShortsRules.defaultTicked(clips) == ["c1", "c2"])
        #expect(ShortsRules.total(clips, selectCredits: sel, ticked: ["c1", "c3"]) == 8)
        #expect(ShortsRules.total(clips, selectCredits: sel, ticked: []) == 0)
        #expect(ShortsRules.ordered(clips, ticked: ["c3", "c1"]) == ["c1", "c3"])
        #expect(ShortsRules.clock(49.4) == "0:49" && ShortsRules.clock(723) == "12:03")
        #expect(ShortsOffer.parse(["shorts": ["video_id": "v", "status": "available"]]) == .available)
        #expect(ShortsOffer.parse(["shorts": ["video_id": "v", "status": "none", "reason": "too_short"]]) == .none(reason: "too_short"))
        #expect(ShortsOffer.parse(["shorts": NSNull(), "reason": "off"]) == nil)
        let weak = [ShortClip(id: "c1", start: 0, end: 30, seconds: 30, title: "a", why: "", hook: 20, credits: 3, previewT: nil)]
        #expect(ShortsRules.defaultTicked(weak) == ["c1"])
        let b = ShortsRules.body(from: "v", clips: ["c1"], captions: true, titleCard: false, credits: 5, requestID: "r")
        #expect((b["shorts"] as? [String: Any])?["clips"] as? [String] == ["c1"] && b["credits"] as? Int == 5)
    }
}
