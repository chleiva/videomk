import Foundation
import Testing
@testable import VideoMKCore

// R341 (docs/DYNAMIC_MOTION_BUILD_R341.md section 4, iPhone) and R411 (docs/TEMPLATES_R387.md): the Motion row, the typed `motion_style` field, the Music/Background line of a template.

private func spanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }
private func caps(_ extra: String) throws -> CreateCapabilities {
    try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{"aspects":[{"id":"16:9","label":"Landscape","ready":true}]\#(extra)}"#.utf8))
}
private let motionOn = #","motion_style":{"param":"motion_style","available":true,"default":"calm","options":[{"id":"calm","label":"Calm","note":"Smooth, slow moves."},{"id":"dynamic","label":"Dynamic","note":"Cuts on the beat."}],"reduced_motion_param":"reduced_motion"}"#
private func sendReady(_ v: V2Choice, _ c: CreateCapabilities, reduced: Bool = false) -> V2Choice {
    V2Rules.sendReady(v, LookChoice(), caps: c.v2, ownAttached: false, video: false, reducedMotion: reduced)
}

@Suite struct MotionStyleTests {
    @Test func theRowExistsOnlyWhereTheServerSaysAvailable() throws {
        #expect(try caps(motionOn).v2.motion != nil && V2Rules.motionShown(try caps(motionOn).v2))
        for off in ["", #","motion_style":{"available":false}"#, #","motion_style":{"available":"true"}"#, #","motion_style":null"#, #","motion_style":"on""#, #","motion_style":{}"#] {
            let c = try caps(off)
            #expect(c.v2.motion == nil && !V2Rules.motionShown(c.v2), "hidden entirely: \(off)")
        }
    }

    @Test func theServersLabelsAndNotesAreKeptTheAppsOwnWordsFillTheGaps() throws {
        let m = try #require(try caps(motionOn).v2.motion)
        #expect(m == MotionCaps(calmLabel: "Calm", dynamicLabel: "Dynamic", calmNote: "Smooth, slow moves.", dynamicNote: "Cuts on the beat."))
        let bare = try #require(try caps(#","motion_style":{"available":true}"#).v2.motion)
        #expect(bare == MotionCaps() && bare.calmLabel == nil, "the app's own words (v2.motion_*) are used")
        for k in ["v2.motion_title", "v2.motion_calm", "v2.motion_dynamic", "v2.motion_reduced"] { #expect(tr(k) != k && spanish { tr(k) } != tr(k), "\(k)") }
        #expect(tr("v2.motion_title") == "Motion" && spanish { tr("v2.motion_title") } == "Movimiento")
    }

    @Test func onlyDynamicIsEverSentAndCalmSendsNothing() throws {
        let c = try caps(motionOn)
        var v = V2Choice()
        #expect(sendReady(v, c).isDefault && sendReady(v, c).fields().isEmpty, "Calm (the default) is the request of today, byte for byte")
        v.motionDynamic = true
        let r = sendReady(v, c)
        #expect(r.motionDynamic && !r.motionReduced && r.fields()["motion_style"] as? String == "dynamic" && r.fields()["reduced_motion"] == nil)
        #expect(sendReady(v, try caps("")).isDefault, "a server without the row: a stale choice is dropped, nothing is sent")
        #expect(sendReady(v, try caps(#","motion_style":{"available":false}"#)).fields().isEmpty)
    }

    @Test func withReduceMotionOnDynamicIsSentAsReducedMotionSoTheVideoIsCalm() throws {
        let c = try caps(motionOn)
        var v = V2Choice(); v.motionDynamic = true
        let r = sendReady(v, c, reduced: true)
        #expect(!r.motionDynamic && r.motionReduced)
        let f = r.fields()
        #expect(f["motion_style"] == nil && f["reduced_motion"] as? Bool == true)
        #expect(sendReady(V2Choice(), c, reduced: true).fields().isEmpty, "Calm with Reduce Motion on sends nothing")
    }

    @Test func theChoiceCountsAsChangedAndSurvivesTheQueue() throws {
        let c = try caps(motionOn)
        var v = V2Choice(); v.motionDynamic = true
        let n = V2Rules.changedCount(captions: true, coldOpen: false, resolution: "1080p", language: "auto", ready: sendReady(v, c))
        #expect(n == 1)
        #expect(V2Rules.changedCount(captions: true, coldOpen: false, resolution: "1080p", language: "auto", ready: sendReady(V2Choice(), c)) == 0)
        let back = try JSONDecoder().decode(V2Choice.self, from: JSONEncoder().encode(v))
        #expect(back.motionDynamic && back == v)
        let old = try JSONDecoder().decode(V2Choice.self, from: Data(#"{"cutout":"off","split":false,"musicOff":true}"#.utf8))
        #expect(!old.motionDynamic && !old.motionReduced && old.musicOff, "a request saved before this existed reads as Calm")
    }

    @Test func theQuoteAndCreateCarryTheTypedFieldSoThePriceTokenBinds() throws {
        let c = try caps(motionOn)
        var options = CreateOptions()
        var v = V2Choice(); v.motionDynamic = true
        options.v2 = sendReady(v, c)
        let q = QuoteRules.inputs(options: options, libraryIDs: [], libraryChoices: [:], readyClipIDs: [], phonePhotos: 0, pendingVideoSeconds: [], usedSeconds: 5)
        #expect(q.motionDynamic && q.json["motion_style"] as? String == "dynamic" && q.json["reduced_motion"] == nil)
        let body = GenerateBody.fields(prompt: "A day out with the family", clientRequestID: "r", options: options, media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [])
        #expect(body["motion_style"] as? String == "dynamic")
        options.v2 = sendReady(v, c, reduced: true)
        let qr = QuoteRules.inputs(options: options, libraryIDs: [], libraryChoices: [:], readyClipIDs: [], phonePhotos: 0, pendingVideoSeconds: [], usedSeconds: 5)
        #expect(qr.motionReduced && qr.json["reduced_motion"] as? Bool == true && qr.json["motion_style"] == nil)
        var calm = CreateOptions(); calm.v2 = nil
        let qc = QuoteRules.inputs(options: calm, libraryIDs: [], libraryChoices: [:], readyClipIDs: [], phonePhotos: 0, pendingVideoSeconds: [], usedSeconds: 5)
        #expect(qc.json["motion_style"] == nil && qc.json["reduced_motion"] == nil)
        #expect(GenerateBody.fields(prompt: "A day out with the family", clientRequestID: "r", options: calm, media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [])["motion_style"] == nil)
    }
}

extension CoreTests {
    @Test func a400CapMotionUnavailableSendsTheSameRequestAgainAsCalm() async throws {
        nonisolated(unsafe) var bodies: [[String: Any]] = []
        StubProtocol.handler = { req in
            let b = (try? JSONSerialization.jsonObject(with: req.bodyData ?? Data()) as? [String: Any]) ?? [:]
            bodies.append(b)
            if b["motion_style"] != nil || b["reduced_motion"] != nil { return (400, Data(#"{"code":"cap.motion.unavailable","message":"x"}"#.utf8)) }
            return (202, Data(#"{"video_id":"abc"}"#.utf8))
        }
        let api = APIClient(config: config, auth: FixedAuth(), session: stubSession())
        var options = CreateOptions(); options.v2 = V2Choice(motionDynamic: true)
        let started = try await api.startVideo(prompt: "A day out with the family", clientRequestID: "r1", options: options, priceToken: "q1.t")
        #expect(started.videoID == "abc" && bodies.count == 2)
        #expect(bodies[0]["motion_style"] as? String == "dynamic" && bodies[1]["motion_style"] == nil && bodies[1]["reduced_motion"] == nil)
        #expect(bodies[1]["price_token"] as? String == "q1.t" && bodies[1]["client_request_id"] as? String == "r1", "nothing else changed")

        bodies = []
        var ask = QuoteInputs(minutes: 1, resolution: "1080p"); ask.motionDynamic = true
        StubProtocol.handler = { req in
            let b = (try? JSONSerialization.jsonObject(with: req.bodyData ?? Data()) as? [String: Any]) ?? [:]
            bodies.append(b)
            if b["motion_style"] != nil { return (400, Data(#"{"code":"cap.motion.unavailable"}"#.utf8)) }
            return (200, Data(#"{"credits":2,"price_token":"q1.t2"}"#.utf8))
        }
        let q = try await api.quote(ask)
        #expect(q.credits == 2 && bodies.count == 2 && bodies[1]["motion_style"] == nil, "the quote is asked again as Calm")
    }
}

@Suite struct TemplateSoundLineTests {
    private func item(_ settings: String) throws -> TplItem {
        let json = #"{"enabled":true,"available":true,"items":[{"id":"t","version":1,"order":1,"name":"T","promise":"p","gated":false,"slots":[],"settings":\#(settings),"changeable":[],"scaffold":"","keywords":["x"],"preview":{"placeholder":true}}]}"#
        return try #require(try caps(#","templates":\#(json)"#).templates?.items.first)
    }

    @Test func theLineNamesMusicAndBackgroundFromTheTemplatesTypedSettings() throws {
        let table: [(String, Bool, String)] = [
            (#"{"look":"whiteboard","sketch_style":"neon","music":"off"}"#, true, "neon"),            // lightboard
            (#"{"look":"real","music":"auto"}"#, false, "own"),                                       // family trip
            (#"{"look":"auto","music":"auto"}"#, false, "auto"),                                      // slides, quick tips
            (#"{"look":"whiteboard","sketch_style":"paper","music":"auto"}"#, false, "paper"),        // explainer
            (#"{"look":"whiteboard","sketch_style":"night"}"#, false, "night"),
            (#"{"ingredients":["sketch","own_media"]}"#, false, "paper"),                              // a sketch ingredient names a board
            (#"{"sketch_style":"neon"}"#, false, "neon"),
            (#"{}"#, false, "auto"),
        ]
        for (settings, off, bg) in table { #expect(TemplateRules.soundLine(try item(settings)) == TemplateRules.SoundLine(musicOff: off, background: bg), "\(settings)") }
    }

    @Test func theLineIsSpokenInBothLanguagesAndNeverSaysVideoWithAnAccent() throws {
        let lightboard = try item(#"{"look":"whiteboard","sketch_style":"neon","music":"off"}"#)
        #expect(TemplateRules.soundText(lightboard) == "Music: Off · Background: Black with neon drawings")
        #expect(spanish { TemplateRules.soundText(lightboard) } == "Música: No · Fondo: Negro con dibujos de neón")
        let family = try item(#"{"look":"real","music":"auto"}"#)
        #expect(TemplateRules.soundText(family) == "Music: Chosen for your video · Background: Your own pictures")
        #expect(spanish { TemplateRules.soundText(family) } == "Música: Elegida para tu video · Fondo: Tus propias imágenes")
        for bg in ["neon", "night", "paper", "own", "auto"] { #expect(!TemplateRules.soundText(try item(bg == "own" ? #"{"look":"real"}"# : bg == "auto" ? #"{}"# : #"{"sketch_style":"\#(bg)"}"#)).contains("tpl.")) }
    }

    @Test func theMusicChipIsOneOfTheChangeThisRowsAndOpensTheSoundSection() {
        #expect(TemplateRules.sectionOf("music") == "sound")
        #expect(TemplateRules.fieldsOf["music"] == ["music"])
    }

    @Test func theSampleFixturesCarryThePlainScaffoldsAndTheMusicRow() throws {
        var u = URL(fileURLWithPath: #filePath)
        for _ in 0..<5 { u.deleteLastPathComponent() }      // .../mobile/ios/Packages/VideoMKCore/Tests/VideoMKCoreTests/MotionTests.swift -> mobile/ios
        u = u.appendingPathComponent("VideoMKUITests/Fixtures")
        for lang in ["en", "es"] {
            let data = try Data(contentsOf: u.appendingPathComponent("templates_\(lang).json"))
            let o = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
            #expect(o["catalog_version"] as? Int == 4)
            for it in try #require(o["items"] as? [[String: Any]]) {
                let sc = it["scaffold"] as? String ?? ""
                #expect(!sc.isEmpty && !sc.contains("[") && sc.count < 160, "plain, bracket-free scaffold: \(sc)")
                #expect((it["changeable"] as? [String])?.contains("music") == true, "the Music chip")
                #expect(TemplateRules.placeholders(of: sc).isEmpty)
            }
        }
    }
}
