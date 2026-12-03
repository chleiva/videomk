import Foundation
import Testing
@testable import VideoMKCore

/// Templates on iPhone (Templates.swift, docs/TEMPLATES_R387.md), "Polish my voice" with "Trim pauses and fillers" (docs/VOICE_POLISH_R378.md) and "Soften skin" (docs/SOFTEN_R392.md).
/// The twin of Android's TemplatesTest: the catalog is the real one of the repository (one language, like `capabilities.templates`), a template's values are SOFT, what the person changed is HARD, and the
/// request carries `template {id, version, touched}` plus ONLY the touched settings. The quote, the request check and Create agree (same price token). Pure Swift: no screen, no network, no model.
private let catalogURL: URL = {
    var u = URL(fileURLWithPath: #filePath)
    for _ in 0..<7 { u.deleteLastPathComponent() }
    return u.appendingPathComponent("backend/lambdas/common/data/templates_catalog.json")
}()

private func catalog() -> [[String: Any]] {
    let data = (try? Data(contentsOf: catalogURL)) ?? Data()
    return ((try? JSONSerialization.jsonObject(with: data)) as? [String: Any])?["templates"] as? [[String: Any]] ?? []
}

/// `capabilities.templates` as the server sends it for one language.
private func templatesJSON(lang: String = "en", enabled: Bool = true, only: [String]? = nil, previewURL: String? = nil) -> [String: Any] {
    let items: [[String: Any]] = catalog().filter { only == nil || only!.contains($0["id"] as! String) }.map { t in
        func loc(_ k: String) -> String { (t[k] as! [String: String])[lang] ?? "" }
        let slots = (t["slots"] as! [[String: Any]]).map { s -> [String: Any] in
            var o = s; o["label"] = (s["label"] as! [String: String])[lang]; return o
        }
        var preview: [String: Any] = ["placeholder": true]
        if let previewURL { preview = ["image": previewURL, "loop": NSNull(), "placeholder": false] }
        return ["id": t["id"]!, "version": t["version"]!, "order": t["order"]!, "name": loc("name"), "promise": loc("promise"), "gated": t["gated"]!, "experimental": (t["experimental"] as? Bool) ?? false,
                "slots": slots, "settings": t["settings"]!, "changeable": t["changeable"]!, "scaffold": loc("scaffold"), "keywords": (t["keywords"] as! [String: [String]])[lang]!, "keywords_all": t["keywords"]!, "preview": preview]
    }
    return ["enabled": enabled, "available": true, "items": items]
}

private func capsBody(_ extra: [String: Any] = [:], templates: [String: Any]? = nil) -> Data {
    var o: [String: Any] = ["aspects": [["id": "16:9", "ready": true], ["id": "9:16", "ready": true]], "resolutions": [["id": "1080p"]]]
    if let templates { o["templates"] = templates }
    for (k, v) in extra { o[k] = v }
    return try! JSONSerialization.data(withJSONObject: o)
}

private func polishSoftenMusic() -> [String: Any] { ["voice_polish": ["available": true, "title": "Polish my voice", "tighten": ["available": true]], "soften": ["available": true], "music": ["options": [["id": "auto"], ["id": "off"]]]] }
private func fullCaps(lang: String = "en") -> CreateCapabilities { try! JSONDecoder().decode(CreateCapabilities.self, from: capsBody(polishSoftenMusic(), templates: templatesJSON(lang: lang))) }

private func items() -> [TplItem] { fullCaps().templates?.items ?? [] }
private func get(_ id: String) -> TplItem { items().first { $0.id == id }! }
private func governed(_ id: String) -> [String] { get(id).governs.flatMap { TemplateRules.fieldsOf[$0] ?? [] } }

/// The Create form with a template chosen (what `CreateModel.chooseTemplate` does).
private func formFor(_ id: String) -> CreateForm { TemplateRules.apply(get(id), to: CreateForm(), caps: fullCaps()) }

/// What `CreateModel.effectiveOptions` hands to the three bodies: the form's options with the send-ready v2.
private func options(_ f: CreateForm, video: Bool = true) -> CreateOptions {
    let caps = fullCaps()
    var o = f.options
    let r = V2Rules.sendReady(f.v2, f.lookChoice, caps: caps.v2, ownAttached: video, video: video)
    o.v2 = r.isDefault ? nil : r
    return o
}
private func generate(_ o: CreateOptions, media: [String] = ["m1"], deck: String? = nil) -> [String: Any] {
    GenerateBody.fields(prompt: "p", clientRequestID: "r1", options: o, media: media, mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: deck, sendMinutes: false, dictationIDs: [], videoAssets: [])
}
private func quote(_ o: CreateOptions) -> [String: Any] {
    QuoteRules.inputs(options: o, libraryIDs: [], libraryChoices: [:], readyClipIDs: [], phonePhotos: 1, pendingVideoSeconds: [], usedSeconds: 5).json
}
private func review(_ o: CreateOptions, credits: Bool = false) -> [String: Any] {
    var r = BriefRequest(prompt: "a prompt of several words", options: o, mediaCount: 1)
    if credits { r.creditsFor = QuoteRules.inputs(options: o, libraryIDs: [], libraryChoices: [:], readyClipIDs: [], phonePhotos: 1, pendingVideoSeconds: [], usedSeconds: 5) }
    return (try? JSONSerialization.jsonObject(with: r.requestBody())) as? [String: Any] ?? [:]
}
private func same(_ a: Any?, _ b: Any?) -> Bool { NSDictionary(dictionary: ["x": a ?? NSNull()]).isEqual(to: ["x": b ?? NSNull()]) }
private func touchedNames(_ b: [String: Any]) -> [String] { ((b["template"] as? [String: Any])?["touched"] as? [String]) ?? [] }

@Suite struct TemplatesTests {
    // MARK: visibility: the gallery exists only where the server lists templates

    @Test func theCatalogsTemplatesComeInOrderWithSlotsSettingsAndTheExperimentalFlag() {
        #expect(items().prefix(6).map(\.id) == ["lightboard", "family_trip", "slides", "explainer", "quick_tips", "promo"])
        #expect(get("lightboard").experimental && !get("slides").experimental)
        #expect(get("lightboard").slots[0].kind == "video_own" && get("lightboard").slots[0].required)
        #expect(get("lightboard").changeable == ["sketch_style", "cutout", "music"], "R411: music is the last Change this row of every template")
        #expect(get("explainer").keywords.contains { $0.hasPrefix("pizarra") })       // both languages of the keywords are read
    }

    @Test func knobOffNoItemsNoBlockOrGarbageMeansNotOffered() throws {
        func parse(_ j: Any) -> TemplatesCaps? { TemplateParse.fromJSON(try? JSONDecoder().decode(AnyJSON.self, from: JSONSerialization.data(withJSONObject: j, options: .fragmentsAllowed))) }
        #expect(TemplateParse.fromJSON(nil) == nil)
        #expect(parse(templatesJSON(enabled: false)) == nil)
        #expect(parse(templatesJSON(only: [])) == nil)
        #expect(parse(["enabled": true, "items": [["id": "x"], 3, NSNull()]]) == nil)
        #expect(try JSONDecoder().decode(CreateCapabilities.self, from: capsBody()).templates == nil)
        #expect(try JSONDecoder().decode(CreateCapabilities.self, from: capsBody(templates: templatesJSON(enabled: false))).templates == nil)
    }

    @Test func capabilitiesCarryTemplatesPolishAndSoftenAndAnOlderServerHasNone() throws {
        let c = try JSONDecoder().decode(CreateCapabilities.self, from: capsBody(["voice_polish": ["available": true, "title": "Polish my voice", "tighten": ["available": false]], "soften": ["available": true]], templates: templatesJSON()))
        #expect(c.templates != nil && c.v2.polish?.available == true && c.v2.polish?.tightenAvailable == false && c.v2.soften?.available == true && c.v2.polish?.title == "Polish my voice")
        let old = try JSONDecoder().decode(CreateCapabilities.self, from: capsBody())
        #expect(old.templates == nil && old.v2.polish == nil && old.v2.soften == nil)
    }

    @Test func aPreviewThatIsNotHttpsIsNeverKept() {
        let bad = TemplateParse.fromJSON(try? JSONDecoder().decode(AnyJSON.self, from: JSONSerialization.data(withJSONObject: templatesJSON(only: ["slides"], previewURL: "javascript:alert(1)"))))
        #expect(bad?.items[0].preview.image == nil && bad?.items[0].preview.placeholder == true)
        let ok = TemplateParse.fromJSON(try? JSONDecoder().decode(AnyJSON.self, from: JSONSerialization.data(withJSONObject: templatesJSON(only: ["slides"], previewURL: "https://x.example/a.png"))))
        #expect(ok?.items[0].preview.image == "https://x.example/a.png" && ok?.items[0].preview.placeholder == false)
    }

    // MARK: the request: template = soft defaults plus hard user taps

    @Test func noTemplateGivesTheVerySameBodyAndNothingIsAdded() {
        let o = CreateOptions()
        #expect(NSDictionary(dictionary: generate(o)).isEqual(to: generate(CreateOptions(template: nil))))
        #expect(generate(o)["template"] == nil && quote(o)["template"] == nil && review(o)["template"] == nil)
        let b: [String: Any] = ["a": 1]
        #expect(NSDictionary(dictionary: TemplateRules.shape(b, nil, fields: TemplateFields())).isEqual(to: b))
    }

    @Test func aChosenTemplateWithNothingTouchedSendsOnlyTheTemplateObjectNeverASetting() {
        let b = generate(options(formFor("lightboard")))
        for k in governed("lightboard") { #expect(b[k] == nil, "\(k) must not be sent untouched") }
        let t = b["template"] as? [String: Any]
        #expect(t?["id"] as? String == "lightboard" && t?["version"] as? Int == 2 && (t?["touched"] as? [String]) == [])
    }

    @Test func aTouchedSettingIsSentAsThePersonChoseAndNamedInTouched() {
        var f = formFor("lightboard")
        let before = f
        f.v2.cutout = "key"
        let names = TemplateRules.changed(before, f)
        #expect(names == ["cutout"])
        f.template = f.template!.touch(names)
        let b = generate(options(f))
        #expect(b["cutout"] as? String == "key" && touchedNames(b) == ["cutout"])
        for k in governed("lightboard") where k != "cutout" { #expect(b[k] == nil, "\(k) must not be sent") }
    }

    @Test func touchingASettingBackToThePlainDefaultSendsNothingForIt() {
        var f = formFor("explainer"); let o0 = f
        f.captions = false; let o1 = f
        f.captions = true
        let t = f.template!.touch(TemplateRules.changed(o0, o1) + TemplateRules.changed(o1, f))
        f.template = t
        let b = generate(options(f), media: [])
        #expect(b["captions"] == nil && touchedNames(b) == ["captions"])
    }

    @Test func touchedNamesTheTemplateDoesNotGovernAreDroppedAndASentSettingItDoesNotGovernIsKept() {
        let c = TemplateChoice.of(get("slides")).touch(["cutout", "length", "music"])
        #expect(c.touched == ["length", "music"])
        var f = formFor("slides"); f.v2.polish = true      // slides does not govern voice_polish: a polish the person chose is an ordinary field and stays
        #expect(generate(options(f))["voice_polish"] as? String == "on")
    }

    @Test func theLengthIsTheTemplatesUntilThePersonPicksOne() {
        var f = formFor("family_trip")
        #expect(generate(options(f))["target_minutes"] == nil)
        let before = f
        f.setMinutes(2)
        let names = TemplateRules.changed(before, f)
        #expect(names == ["length"])
        f.template = f.template!.touch(names)
        #expect(generate(options(f))["target_minutes"] as? Double == 2)
        #expect(TemplateRules.length("auto_by_media") == .media && TemplateRules.length("recording") == .recording && TemplateRules.length("deck_suggested") == .deck)
        #expect(TemplateRules.length("30 s") == .about("30 s") && TemplateRules.length("1 min") == .about("1 min") && TemplateRules.length("soon") == .auto)
    }

    @Test func applyingATemplateLaysItsValuesIntoTheCreateForm() {
        let f = formFor("lightboard")
        #expect(f.lookChoice.look == "whiteboard" && f.v2.ingredients == ["sketch"] && f.v2.sketchStyle == "neon")
        #expect(f.v2.split && f.v2.cutout == "person" && f.v2.polish && !f.v2.tighten)
        #expect(f.aspect == "16:9" && f.captions && f.v2.musicOff && f.template?.id == "lightboard" && f.template?.touched == [])
        let q = formFor("quick_tips")
        #expect(q.aspect == "9:16" && q.platform == "other" && q.lookChoice.look == "auto")
        // a template that does not set a look leaves the person's own
        var slides = get("slides"); slides.settings["look"] = nil
        var mine = CreateForm(); mine.lookChoice = LookChoice(look: "cartoon")
        #expect(TemplateRules.apply(slides, to: mine, caps: fullCaps()).lookChoice.look == "cartoon")
    }

    @Test func changedFindsOnlyWhatThePersonChangedAndNeverCountsTheTemplatesOwnApplication() {
        let f = formFor("explainer")
        #expect(TemplateRules.changed(f, f).isEmpty)
        var a = f; a.aspect = "9:16"; #expect(TemplateRules.changed(f, a) == ["aspect"])
        a = f; a.v2.musicOff = true; #expect(TemplateRules.changed(f, a) == ["music"])
        a = f; a.v2.sketchStyle = "night"; #expect(TemplateRules.changed(f, a) == ["sketch_style"])
        a = f; a.setAuto(); #expect(TemplateRules.changed(f, a) == ["length"])
        // a format pick that moves the recommended length is the person's format, not a length choice
        let chips = PlatformChips.make(fullCaps())
        if let chip = chips.first(where: { $0.supported && $0.id != f.platform }) { a = f; a.select(chip); #expect(!TemplateRules.changed(f, a).contains("length")) }
    }

    @Test func theQuoteTheRequestCheckAndCreateAgreeOnTheTemplateAndOnTheTouchedFields() {
        for id in ["lightboard", "family_trip", "slides", "explainer", "quick_tips", "promo"] {
            for touched in [[], ["music"], ["captions", "aspect"]] as [[String]] {
                var f = formFor(id)
                if touched.contains("music") { f.v2.musicOff = true }
                if touched.contains("captions") { f.captions = false }
                if touched.contains("aspect") { f.aspect = get(id).text("aspect") == "9:16" ? "16:9" : "9:16" }
                f.template = f.template!.touch(touched)
                let o = options(f)
                let create = generate(o), q = quote(o), r = review(o)
                let ropts = r["options"] as? [String: Any] ?? [:]
                #expect(same(create["template"], q["template"]) && same(create["template"], r["template"]), "\(id) \(touched): template object")
                #expect(ropts["template"] == nil, "template is not inside the options")
                let hard = Set(f.template!.touched.flatMap { TemplateRules.fieldsOf[$0] ?? [] })
                for k in governed(id) {
                    #expect(same(create[k], q[k]), "\(id) \(touched): \(k) on the quote")
                    #expect(same(create[k], ropts[k]), "\(id) \(touched): \(k) in the options of the check")
                    if !hard.contains(k) { #expect(create[k] == nil && q[k] == nil && ropts[k] == nil, "\(id) \(touched): \(k) must not travel untouched") }
                }
            }
        }
    }

    @Test func aTouchedLengthAndAutoTravelTheSameOnAllThreeBodies() {
        var f = formFor("explainer"); f.setAuto(); f.template = f.template!.touch(["length"])
        var o = options(f); o.autoLength = true
        #expect(generate(o, media: [])["target_minutes"] as? String == "auto")
        var qi = QuoteRules.inputs(options: o, libraryIDs: [], libraryChoices: [:], readyClipIDs: [], phonePhotos: 0, pendingVideoSeconds: [], usedSeconds: 5); qi.auto = true
        #expect(qi.json["target_minutes"] as? String == "auto")
        let r = review(o)
        #expect((r["options"] as? [String: Any])?["target_minutes"] as? String == "auto")
    }

    @Test func theReviewOptionsAndCreditsForCarryTheSameTemplateAndTheCheckHasTheTemplateAtTheTop() {
        let o = options(formFor("explainer"), video: false)
        let r = review(o, credits: true)
        #expect(same(r["template"], (r["credits_for"] as? [String: Any])?["template"]))
        #expect((r["options"] as? [String: Any])?["template"] == nil && (r["template"] as? [String: Any])?["id"] as? String == "explainer")
    }

    // MARK: the queue keeps the template, so a later send is the same request

    @Test func aQueuedRequestKeepsItsTemplateAndThePolishTrimAndSoftenChoices() throws {
        var f = formFor("lightboard"); f.v2.tighten = true; f.v2.soften = true; f.template = f.template!.touch(["cutout", "music"])
        let o = options(f)
        let back = try JSONDecoder().decode(CreateOptions.self, from: JSONEncoder().encode(o))
        #expect(back.template == o.template && back.v2 == o.v2)
        #expect(NSDictionary(dictionary: generate(o)).isEqual(to: generate(back)))
        // a request saved before these existed has no such keys: they read as off
        let old = try JSONDecoder().decode(V2Choice.self, from: Data(#"{"cutout":"key","split":true,"musicOff":false}"#.utf8))
        #expect(old == V2Choice(cutout: "key", split: true) && !old.polish && !old.tighten && !old.soften)
        let oldOptions = try JSONDecoder().decode(CreateOptions.self, from: JSONEncoder().encode(CreateOptions()))
        #expect(oldOptions.template == nil)
    }

    // MARK: Polish my voice, Trim pauses and fillers, Soften skin

    private func sent(_ v2: V2Choice, video: Bool = true, sound: Bool = true, caps: V2Caps? = nil) -> V2Choice {
        V2Rules.sendReady(v2, LookChoice(), caps: caps ?? fullCaps().v2, ownAttached: video, video: video, soundKept: sound)
    }

    @Test func polishTrimAndSoftenAreOffByDefaultAndSendNothing() {
        let b = generate(CreateOptions())
        for k in ["voice_polish", "voice_polish_tighten", "soften"] { #expect(b[k] == nil) }
        #expect(V2Choice().isDefault)
    }

    @Test func polishIsSentAsOnTopLevelOnlyWithARecordingWhoseSoundIsKeptAndWhereTheServerListsIt() {
        let on = V2Choice(polish: true)
        #expect(sent(on).polish)
        #expect(!sent(on, video: false).polish)
        #expect(!sent(on, sound: false).polish)
        #expect(!sent(on, caps: V2Caps.none).polish)
        #expect(!sent(on, caps: V2Caps(polish: PolishCaps(available: false))).polish)
        let b = generate(CreateOptions(v2: sent(on)))
        #expect(b["voice_polish"] as? String == "on" && b["edit"] == nil && b["voice_polish_tighten"] == nil)
    }

    @Test func trimPausesAndFillersIsOnlyEverSentWithPolishOnAndWhenTheServerListsIt() {
        #expect(sent(V2Choice(polish: true, tighten: true)).tighten)
        #expect(!sent(V2Choice(tighten: true)).tighten)
        let noTighten = V2Caps(polish: PolishCaps(available: true, tightenAvailable: false))
        #expect(!sent(V2Choice(polish: true, tighten: true), caps: noTighten).tighten)
        let b = generate(CreateOptions(v2: sent(V2Choice(polish: true, tighten: true))))
        #expect(b["voice_polish_tighten"] as? String == "on" && b["voice_polish"] as? String == "on")
        // the V2Choice itself never emits the sub-switch without polish
        #expect(V2Choice(tighten: true).fields()["voice_polish_tighten"] == nil)
        let caps = fullCaps().v2
        #expect(V2Rules.tightenShown(caps, video: true, soundKept: true, polishOn: true) && !V2Rules.tightenShown(caps, video: true, soundKept: true, polishOn: false) && !V2Rules.tightenShown(caps, video: true, soundKept: false, polishOn: true))
    }

    @Test func softenIsSentAsOnOnlyWithARecordingAndWhereTheServerListsIt() {
        #expect(sent(V2Choice(soften: true)).soften)
        #expect(!sent(V2Choice(soften: true), video: false).soften)
        #expect(!sent(V2Choice(soften: true), caps: V2Caps.none).soften)
        #expect(generate(CreateOptions(v2: sent(V2Choice(soften: true))))["soften"] as? String == "on")
        let caps = fullCaps().v2
        #expect(V2Rules.softenShown(caps, video: true) && !V2Rules.softenShown(caps, video: false))
    }

    @Test func theQuoteAndTheReviewOptionsCarryPolishTrimAndSoftenSoThePriceTokenBindsToTheChoice() {
        let v2 = sent(V2Choice(polish: true, tighten: true, soften: true))
        let o = CreateOptions(v2: v2)
        let q = quote(o)
        for k in ["voice_polish", "voice_polish_tighten", "soften"] { #expect(q[k] as? String == "on") }
        let r = review(o)["options"] as? [String: Any] ?? [:]
        #expect(r["cutout"] == nil)
        let rv = review(o)
        #expect(rv["options"] != nil)
        let c = review(o, credits: true)["credits_for"] as? [String: Any] ?? [:]
        for k in ["voice_polish", "voice_polish_tighten", "soften"] { #expect(c[k] as? String == "on") }
    }

    @Test func thePolishAndSoftenChoicesAreCountedInTheChangedCount() {
        let base = V2Rules.changedCount(captions: true, coldOpen: false, resolution: "1080p", language: "auto", ready: V2Choice())
        #expect(V2Rules.changedCount(captions: true, coldOpen: false, resolution: "1080p", language: "auto", ready: V2Choice(polish: true, soften: true)) - base == 2)
    }

    @Test func aPolishChosenInATemplateIsTheTemplatesVoiceAndItsOffIsThePersonsChoice() {
        let f = formFor("lightboard")
        var g = f; g.v2.polish = false
        #expect(TemplateRules.changed(f, g) == ["voice_polish"])
    }

    // MARK: the scaffold, what is missing, slots

    @Test func theScaffoldFillsAnEmptyPromptNeverOverwritesWhatWasTypedAndIsRemovedOnlyWhileUntouched() {
        let sc = "Explain [topic] clearly with simple drawings."      // R411: the shipped catalog has no brackets any more; the insert rules are the same for a scaffold that has some
        #expect(get("explainer").scaffold.isEmpty == false && !get("explainer").scaffold.contains("["), "R411: plain, bracket-free scaffolds")
        #expect(TemplateRules.scaffoldInsert(text: "", scaffold: sc, previous: nil) == .init(text: sc, inserted: sc))
        #expect(TemplateRules.scaffoldInsert(text: "My own words", scaffold: sc, previous: nil) == .init(text: "My own words", inserted: nil))
        #expect(TemplateRules.scaffoldInsert(text: sc, scaffold: "other", previous: sc) == .init(text: "other", inserted: "other"))
        #expect(TemplateRules.scaffoldRemove(text: sc, inserted: sc) == "" && TemplateRules.scaffoldRemove(text: "edited", inserted: sc) == "edited")
        #expect(TemplateRules.scaffoldInsert(text: "x", scaffold: "", previous: nil) == .init(text: "x", inserted: nil))
    }

    @Test func aBracketFreeScaffoldNeverBlocksCreate() {
        let item = get("explainer")
        #expect(TemplateRules.placeholders(of: item.scaffold).isEmpty)
        let blocked = TemplateRules.block(item, .init(photos: 0, videos: 0, total: 0, deck: false, text: item.scaffold))
        if case .placeholder? = blocked { Issue.record("no brackets, no placeholder block") }
    }

    @Test func anUnreplacedPlaceholderOfTheScaffoldBlocksCreateABracketThePersonTypedNeverDoes() {
        var item = get("explainer")
        item.scaffold = "I explain [topic] to [audience]."      // R411: a bracket-free catalog never blocks; a scaffold that still has brackets does, until they are replaced
        let ph = TemplateRules.placeholders(of: item.scaffold)
        #expect(!ph.isEmpty)
        #expect(TemplateRules.block(item, .init(photos: 0, videos: 0, total: 0, deck: false, text: item.scaffold)) == .placeholder(ph[0]))
        #expect(TemplateRules.block(item, .init(photos: 0, videos: 0, total: 0, deck: false, text: "Explain bees to children in one minute [sic]")) == nil)
        #expect(TemplateRules.unreplaced(text: item.scaffold, scaffold: item.scaffold) == ph[0])
    }

    @Test func aMissingRequiredRecordingPhotosDeckOrTextBlocksAndTheDashedTileSaysWhich() {
        let none = TemplateRules.AttachCounts(photos: 0, videos: 0, total: 0, deck: false, text: "an idea about something")
        if case .slot? = TemplateRules.block(get("lightboard"), none) {} else { Issue.record("recording must block") }
        #expect(TemplateRules.emptySlots(get("lightboard"), none).map(\.id) == ["video"])
        #expect(TemplateRules.emptySlots(get("family_trip"), none).map(\.id) == ["media"])
        #expect(TemplateRules.emptySlots(get("slides"), none).map(\.id) == ["deck"])
        #expect(TemplateRules.emptySlots(get("explainer"), none).isEmpty)
        let three = TemplateRules.AttachCounts(photos: 3, videos: 0, total: 3, deck: false, text: "x")
        #expect(TemplateRules.block(get("family_trip"), three) == .slot(get("family_trip").slots[0], have: 3, need: 8))
        #expect(TemplateRules.block(get("lightboard"), .init(photos: 0, videos: 1, total: 1, deck: false, text: "")) == nil)
        #expect(TemplateRules.block(get("slides"), .init(photos: 0, videos: 0, total: 0, deck: true, text: "")) == nil)
        if case .slot? = TemplateRules.block(get("explainer"), .init(photos: 0, videos: 0, total: 0, deck: false, text: "  ")) {} else { Issue.record("a required text with no words must block") }
    }

    @Test func theRowsOfTheDetailAndTheirValues() {
        let rows = TemplateRules.rows(get("lightboard"))
        #expect(rows.map(\.field) == ["look", "layout", "cutout", "voice_polish", "aspect", "length", "music", "captions"])
        #expect(rows[0].style == "neon" && rows[0].value == "sketchboard")
        #expect(rows.first { $0.field == "length" }?.length == .recording)
    }

    // MARK: the server's answers

    @Test func notesTheSuggestionAndTheRefusalsAreReadFromTheServersOwnWords() throws {
        let a = TemplateRules.answer(["id": "lightboard", "notes": [["key": "template_hard_kept", "text": "  You set 30 s, so I kept 30 s.  ", "fields": ["length"]]], "adaptation": NSNull()])
        #expect(a?.line == "You set 30 s, so I kept 30 s." && a?.notes.first?.fields == ["length"])
        #expect(TemplateRules.answer(["notes": []]) == nil)
        #expect(TemplateRules.suggestion(["template": "slides", "rule": "A1", "line": "Looks like a presentation."]) == .init(template: "slides", rule: "A1", line: "Looks like a presentation."))
        #expect(TemplateRules.suggestion(["template": "slides", "line": " "]) == nil)
        let q = QuoteResult(data: Data(#"{"credits":3,"template":{"id":"slides","notes":[{"key":"k","text":"Hello"}]},"template_suggestion":{"template":"family_trip","rule":"A3","line":"Memories?"}}"#.utf8))
        #expect(q?.template?.line == "Hello" && q?.templateSuggestion?.template == "family_trip")
        for c in TemplateRules.errors { #expect(TemplateRules.isError(c)) }
        #expect(!TemplateRules.isError("price_changed"))
        #expect(TemplateRules.clearsTemplate("template_unknown") && TemplateRules.clearsTemplate("template_version_old") && TemplateRules.clearsTemplate("template_untouched_value"))
        #expect(!TemplateRules.clearsTemplate("template_slot_missing"))
        #expect(APIError.template(code: "template_unknown", message: "Not available").message == "Not available")
    }

    // MARK: the suggestion rules: the vectors of backend/tests/test_template_suggest_r393.py (same as the server, the web and Android)

    private typealias V = TemplateRules.Video
    private struct Vec { var facts: TemplateRules.Facts; var prompt = ""; var opts = TemplateRules.SuggestOpts(); var tpl: String?; var rule: String? }
    private static let tips = "top 5 tips and tricks to sleep better every night"
    private static let vectors: [Vec] = [
        Vec(facts: .init(decks: 1), tpl: "slides", rule: "A1"),
        Vec(facts: .init(photos: 2, decks: 1)),
        Vec(facts: .init(decks: 2)),
        Vec(facts: .init(videos: [V(45, true)]), tpl: "lightboard", rule: "A2"),
        Vec(facts: .init(videos: [V(14, true)])),
        Vec(facts: .init(videos: [V(601, true)])),
        Vec(facts: .init(videos: [V(45, nil)])),
        Vec(facts: .init(videos: [V(45, false)])),
        Vec(facts: .init(photos: 9), tpl: "family_trip", rule: "A3"),
        Vec(facts: .init(photos: 5, videos: [V(10, false), V(8, false), V(7, false)]), tpl: "family_trip", rule: "A3"),
        Vec(facts: .init(photos: 6, videos: [V(20, true), V(20, true), V(20, true)])),
        Vec(facts: .init(photos: 4, videos: Array(repeating: V(10, false), count: 4))),
        Vec(facts: .init(photos: 501)),
        Vec(facts: .init(photos: 3)),
        Vec(facts: .init()),
        Vec(facts: .init(), prompt: "make tips"),
        Vec(facts: .init(), prompt: tips, tpl: "quick_tips", rule: "T1"),
        Vec(facts: .init(), prompt: "consejos y trucos: cosas para ahorrar dinero cada mes", tpl: "quick_tips", rule: "T1"),
        Vec(facts: .init(), prompt: "Our family trip to Italy, memories of the holiday", tpl: "family_trip", rule: "T1"),
        Vec(facts: .init(), prompt: "viaje en familia: recuerdos de las vacaciones", tpl: "family_trip", rule: "T1"),
        Vec(facts: .init(), prompt: "I want a talking head on black with neon drawings", tpl: "lightboard", rule: "T1"),
        Vec(facts: .init(), prompt: "explícame cómo funciona la fotosíntesis en una pizarra", tpl: "explainer", rule: "T1"),
        Vec(facts: .init(), prompt: "turn my powerpoint presentation slides into a video", tpl: "slides", rule: "T1"),
        Vec(facts: .init(), prompt: "a new day, a good start, we add more"),
        Vec(facts: .init(), prompt: "hello there this is something completely unrelated"),
        Vec(facts: .init(), prompt: "family trip holiday with tips tricks habits"),
        Vec(facts: .init(photos: 3), prompt: tips, tpl: "quick_tips", rule: "T1"),
        Vec(facts: .init(photos: 3), prompt: "turn my powerpoint presentation slides into a video"),
        Vec(facts: .init(decks: 1), prompt: "top 5 tips and tricks to sleep better", tpl: "slides", rule: "A1"),
        Vec(facts: .init(), prompt: tips, opts: .init(chosen: "slides")),
        Vec(facts: .init(), prompt: tips, opts: .init(touched: true)),
        Vec(facts: .init(), prompt: tips, opts: .init(uploading: true)),
        Vec(facts: .init(), prompt: tips, opts: .init(dismissed: ["quick_tips"])),
        Vec(facts: .init(), prompt: tips, opts: .init(available: ["slides"])),
        Vec(facts: .init(decks: 1), opts: .init(available: ["family_trip"])),
    ]

    @Test func theSuggestionVectorsOfTheServersPureFunctionGiveTheSameAnswers() {
        #expect(Self.vectors.count >= 35)
        let list = items()
        for x in Self.vectors {
            let got = TemplateRules.suggest(x.facts, prompt: x.prompt, items: list, opts: x.opts)
            #expect(got?.template == x.tpl && got?.rule == x.rule, "\(x.facts) / \(x.prompt) / \(x.opts) -> \(String(describing: got))")
        }
    }

    @Test func suggestionsAreDeterministicAndNormaliseStripsAccentsAndPunctuation() {
        let list = items()
        #expect(TemplateRules.suggest(.init(photos: 9), prompt: "x", items: list) == TemplateRules.suggest(.init(photos: 9), prompt: "x", items: list))
        #expect(TemplateRules.normalise("¡Cómo funciona, la FOTOsíntesis!") == "como funciona la fotosintesis")
        #expect(TemplateRules.lexicalScores("a new day, we add more", list).first { $0.id == "quick_tips" }?.score == 0)
    }

    @Test func withTheKnobOffThereAreNoTemplatesAndTheFieldsAreTheSame() throws {
        let c = try JSONDecoder().decode(CreateCapabilities.self, from: capsBody(templates: templatesJSON(enabled: false)))
        #expect(c.templates == nil)
        #expect(Set(generate(CreateOptions()).keys) == Set(generate(CreateOptions(template: nil)).keys))
    }
}
