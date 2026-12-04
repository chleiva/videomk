import Foundation
import Testing
@testable import VideoMKCore

/// R197 look-aware Options and R194 "Only use my media" on iPhone: iOS has no Colors or Background sections (the design), so what is tested is the request rule per look,
/// the toggle's visibility and body, the `honours` decoding, and "Edit and send again" bringing the attachments back.
private func decode(_ honours: Bool) throws -> LookCapabilities {
    func opt(_ id: String, _ h: String) -> String { #"{"id":"\#(id)","label":"\#(id)","available":true,"allowed":true"# + (honours ? #","honours":\#(h)"# : "") + "}" }
    let json = #"{"aspects":[{"id":"16:9","ready":true}],"looks":{"look":{"options":["# + [opt("auto", #"["colors","background"]"#), opt("real", #"["colors","background"]"#), opt("whiteboard", "[]"), opt("cartoon", #"["colors"]"#)].joined(separator: ",") + "]}}}"
    return try #require(try JSONDecoder().decode(CreateCapabilities.self, from: Data(json.utf8)).looks)
}

private func fields(_ o: CreateOptions, media: [String] = [], library: [String] = [], clips: [String] = []) -> [String: Any] {
    GenerateBody.fields(prompt: "How rain is made", clientRequestID: "r1", options: o, media: media, mediaMeta: [:], libraryMedia: library, libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: clips)
}

@Suite struct LookAwareOptionsTests {
    @Test func honoursIsReadPerLookAndAbsentMeansTheOlderBehaviour() throws {
        let l = try decode(true)
        #expect(l.option("auto")?.honours == ["colors", "background"] && l.option("whiteboard")?.honours == [] && l.option("cartoon")?.honours == ["colors"])
        #expect(try decode(false).option("real")?.honours == nil)
    }

    @Test func aStaleColourIsNeverSentWithALookThatIgnoresIt() throws {
        let caps = try decode(true)
        for (look, sent) in [("auto", true), ("real", true), ("whiteboard", false), ("cartoon", true)] {
            var o = CreateOptions(look: .sunrise); o.lookChoice = LookChoice(look: look)
            let r = OptionsRules.forRequest(o, caps: caps, ownMediaAttached: false, ownMediaOnly: true)
            #expect((fields(r)["theme"] as? String) == (sent ? "sunrise" : nil), Comment(rawValue: look))
        }
    }

    @Test func anOlderServerOrOneWithoutHonoursKeepsTheColour() throws {
        var o = CreateOptions(look: .paper); o.lookChoice = LookChoice(look: "whiteboard")
        #expect(OptionsRules.forRequest(o, caps: try decode(false), ownMediaAttached: false, ownMediaOnly: true).look == .paper)
        #expect(OptionsRules.forRequest(CreateOptions(look: .paper), caps: nil, ownMediaAttached: false, ownMediaOnly: true).look == .paper)
    }

    @Test func theToggleIsShownOnlyWhenSomethingOfTheirOwnIsAttached() {
        #expect(OptionsRules.ownMediaShown(photos: true) && !OptionsRules.ownMediaShown(photos: false))
    }

    @Test func ownMediaOnlyIsSentExplicitlyTrueOrFalseAndOmittedWhenNothingIsAttached() throws {
        let caps = try decode(true)
        let yes = OptionsRules.forRequest(CreateOptions(), caps: caps, ownMediaAttached: true, ownMediaOnly: true)
        let no = OptionsRules.forRequest(CreateOptions(), caps: caps, ownMediaAttached: true, ownMediaOnly: false)
        let none = OptionsRules.forRequest(CreateOptions(), caps: caps, ownMediaAttached: false, ownMediaOnly: true)
        #expect(fields(yes, library: ["L1"])["own_media_only"] as? Bool == true)
        #expect(fields(no, media: ["m1"])["own_media_only"] as? Bool == false)
        #expect(fields(no, clips: ["c1"])["own_media_only"] as? Bool == false)
        #expect(fields(none)["own_media_only"] == nil && none.ownMediaOnly == nil)
        #expect(fields(yes)["own_media_only"] == nil, "the toggle was shown but nothing is in the request: nothing is sent")
    }

    @Test func theLastExplicitChoiceIsTheNextDefaultAndOnIsTheFirst() throws {
        let d = try #require(UserDefaults(suiteName: "own-media-test-\(UUID().uuidString)"))
        #expect(OwnMediaPreference.isOn(d))
        OwnMediaPreference.set(false, d); #expect(!OwnMediaPreference.isOn(d))
        OwnMediaPreference.set(true, d); #expect(OwnMediaPreference.isOn(d))
    }

    @Test func theToggleGoesWithEveryLookTheServerDecidesWhereItApplies() throws {
        let caps = try decode(true)
        for look in ["auto", "real", "whiteboard", "cartoon"] {
            var o = CreateOptions(); o.lookChoice = LookChoice(look: look)
            #expect(fields(OptionsRules.forRequest(o, caps: caps, ownMediaAttached: true, ownMediaOnly: true), media: ["m1"])["own_media_only"] as? Bool == true, Comment(rawValue: look))
        }
    }
}

// MARK: Edit and send again

private func item(_ id: String) -> LibraryPhoto { LibraryPhoto(id: id, w: 1, h: 1, bytes: 1) }
private func clip(_ sid: String) -> ClipEntry { ClipEntry(phase: .ready, serverID: sid) }
private func info(_ id: String, _ status: String = "ready") -> ClipInfo { ClipInfo(id: id, status: status) }

@Suite struct AttachRestoreTests {
    @Test func libraryItemsThatAreGoneAreLeftOutFoundOnesAreRefreshedUnknownOnesStay() async {
        let fresh: LibraryPhoto = { var f = item("a"); f.w = 99; return f }()
        let r = await AttachRestore.library([item("a"), item("b"), item("c"), item("a")]) { id in id == "a" ? .found(fresh) : id == "b" ? .gone : .unknown }
        #expect(r.items.map(\.id) == ["a", "c"] && r.items[0].w == 99 && r.gone == 1)
    }

    @Test func clipsStillReadyComeBackGoneOrExpiredOnesAreLeftOutAndTheRoomIsKept() async {
        let r = await AttachRestore.clips([clip("s1"), clip("s2"), clip("s3"), clip("s4")], room: 3) { id in id == "s1" ? .found(info("s1")) : id == "s2" ? .gone : .found(info(id, "failed")) }
        #expect(r.entries.map(\.serverID) == ["s1"] && r.gone == 3 && r.entries[0].isReady)
        let u = await AttachRestore.clips([clip("s1"), clip("s2")], room: 1) { _ in .unknown }
        #expect(u.entries.map(\.serverID) == ["s1"] && u.gone == 1 && u.entries.allSatisfy(\.isReady))
    }

    @Test func aNotFoundAnswerIsGoneAnyOtherFailureIsUnknown() async {
        func kind(_ block: @Sendable () async throws -> Int?) async -> String { switch await AttachRestore.ask(block) { case .found: "found"; case .gone: "gone"; case .unknown: "unknown" } }
        #expect(await kind { throw LibraryAPIError.notFound } == "gone")
        #expect(await kind { throw ClipRefusal(http: 404, code: nil) } == "gone")
        #expect(await kind { throw APIError.network } == "unknown")
        #expect(await kind { throw ClipRefusal(http: 503, code: nil) } == "unknown")
        #expect(await kind { 5 } == "found")
        #expect(await kind { nil } == "gone")
    }

    @Test func aSnapshotWithNothingInItIsEmpty() {
        #expect(RestoreSnapshot().isEmpty && !RestoreSnapshot(library: [item("a")]).isEmpty && !RestoreSnapshot(photos: [RestoredPhoto(data: Data([1]))]).isEmpty)
    }
}

// MARK: one name for the library per language

@Suite struct LibraryNamingTests {
    @Test func theLibraryHasOneNamePerLanguage() throws {
        let url = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("Sources/VideoMKCore/Strings/Localizable.xcstrings")
        let root = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
        let strings = try #require(root["strings"] as? [String: [String: Any]])
        func values(_ any: Any, _ lang: String, _ out: inout [String]) {
            if let d = any as? [String: Any] { if let v = d["value"] as? String { out.append(v) }; for (_, x) in d { values(x, lang, &out) } }
            else if let a = any as? [Any] { for x in a { values(x, lang, &out) } }
        }
        var en: [String] = [], es: [String] = []
        for (_, entry) in strings { if let loc = entry["localizations"] as? [String: Any] { if let e = loc["en"] { values(e, "en", &en) }; if let s = loc["es"] { values(s, "es", &es) } } }
        for bad in ["My media", "Opens My media", "and Media", "in Media "] { #expect(!en.contains { $0.contains(bad) }, Comment(rawValue: "EN says \(bad)")) }
        // R511 (owner, 4 Dec 2026): the attach row and the library sheet are "My VideoMK media" / "Mi biblioteca de VideoMK"; a bare "Mi biblioteca" stays banned
        for bad in ["Mi biblioteca", "Mis medios", "en Biblioteca", "y Biblioteca"] { #expect(!es.contains { $0.replacingOccurrences(of: "Mi biblioteca de VideoMK", with: "").contains(bad) }, Comment(rawValue: "ES says \(bad)")) }
        #expect(en.contains("My VideoMK media") && es.contains("Mi biblioteca de VideoMK"))
        func v(_ key: String, _ lang: String) -> String? { ((strings[key]?["localizations"] as? [String: Any])?[lang] as? [String: Any]).flatMap { $0["stringUnit"] as? [String: Any] }?["value"] as? String }
        #expect(v("tab.media", "en") == "Media" && v("tab.media", "es") == "Biblioteca", "the tab keeps the short word of its design (AuditRulingTests)")
    }
}
