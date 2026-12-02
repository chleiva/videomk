import Foundation
import Testing
@testable import VideoMKCore

/// R362 / R363: the Video settings sheet's rules (core of `VideoSettingsSheet`): the flag, what the server lists, tiles and ingredients, what is send-ready, the request fields (typed, top level),
/// the summary words and the layout rules. Mirrors Android's CreateSettingsV2Test.
private let capsJSON = #"""
{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}],
 "looks":{"look":{"options":[{"id":"auto","label":"Auto"},{"id":"real","label":"Real"},{"id":"whiteboard","label":"Whiteboard"},{"id":"cartoon","label":"Cartoon"}]},
  "ingredients":{"title":"What goes in your video","note":"Pick one or more.","defaults":{"real":["stock_video","stock_photo","own_media"],"whiteboard":["sketch"]},
    "options":[{"id":"stock_video","label":"Stock videos"},{"id":"stock_photo","label":"Stock photos"},{"id":"own_media","label":"Your photos and videos","locked_with_media":true,"needs_media":true},{"id":"sketch","label":"Sketchboard","available":true}],
    "mix":{"available":true,"experimental":true,"min_seconds":60,"note":"Mix is experimental."}},
  "sketch_style":{"default":"paper","title":"Sketch style","options":[{"id":"paper","label":"Paper"},{"id":"night","label":"Night"},{"id":"neon","label":"Neon"}]}},
 "music":{"param":"music","default":"auto","title":"Music","options":[{"id":"auto","label":"Auto","note":"A track from the library."},{"id":"off","label":"Off","note":"No music."}]},
 "voice":{"chosen_for_you":true,"options":[],"title":"Voice","note":"Chosen to fit the video"},
 "cutout":{"param":"cutout","options":[{"id":"key","label":"Key"},{"id":"person","label":"Person","experimental":true},{"id":"off","label":"Off"}]},
 "layout":{"param":"layout","options":[{"id":"auto","label":"Auto"},{"id":"split","label":"Video beside the sketchboard"}]},
 "experimental":{"looks":["cartoon"],"cutouts":["person"],"cutout_note":"Person is experimental."}}
"""#

private func caps() throws -> V2Caps { try JSONDecoder().decode(CreateCapabilities.self, from: Data(capsJSON.utf8)).v2 }
private let real = LookChoice(look: "real"), sketch = LookChoice(look: "whiteboard"), auto = LookChoice(), cartoon = LookChoice(look: "cartoon")

@Suite struct CreateV2Tests {
    // MARK: the flag

    @Test func theFlagIsOffInReleaseOnInDebugAndTheOverrideWins() {
        #expect(CreateV2Flag.enabled(debugBuild: false, override: nil) == false)
        #expect(CreateV2Flag.enabled(debugBuild: true, override: nil) == true)
        #expect(CreateV2Flag.enabled(debugBuild: false, override: true) == true)
        #expect(CreateV2Flag.enabled(debugBuild: true, override: false) == false)
    }

    @Test func sevenTapsFlipTheFlagAndSixDoNot() {
        var count = 0, on = false, flips = 0
        for _ in 0..<6 { let t = CreateV2Flag.tap(count: count, current: on); count = t.count; #expect(t.flipTo == nil) }
        let t = CreateV2Flag.tap(count: count, current: on)
        #expect(t.flipTo == true && t.count == 0)
        on = true; flips += 1; count = t.count
        for _ in 0..<6 { count = CreateV2Flag.tap(count: count, current: on).count }
        #expect(CreateV2Flag.tap(count: count, current: on).flipTo == false && flips == 1)
    }

    @Test func theFlagIsKeptOnThePhone() {
        let d = UserDefaults(suiteName: "v2flag-\(UUID().uuidString)")!
        #expect(CreateV2Flag.override(d) == nil && CreateV2Flag.isOn(debugBuild: true, d) && !CreateV2Flag.isOn(debugBuild: false, d))
        CreateV2Flag.set(true, d); #expect(CreateV2Flag.isOn(debugBuild: false, d))
        CreateV2Flag.set(false, d); #expect(!CreateV2Flag.isOn(debugBuild: true, d))
        #expect(!CreateV2Flag.coachSeen(d)); CreateV2Flag.markCoachSeen(d); #expect(CreateV2Flag.coachSeen(d))
    }

    // MARK: what the server lists

    @Test func capabilitiesAreReadLeniently() throws {
        let c = try caps()
        #expect(c.ingredients?.options.map(\.id) == ["stock_video", "stock_photo", "own_media", "sketch"] && c.ingredients?.defaults["whiteboard"] == ["sketch"] && c.ingredients?.mixMinSeconds == 60)
        #expect(c.sketchStyle?.options.map(\.id) == ["paper", "night", "neon"] && c.sketchStyle?.defaultStyle == "paper")
        #expect(c.music?.options.map(\.id) == ["auto", "off"] && c.voice?.chosenForYou == true)
        #expect(c.experimentalCutouts == ["person"] && c.cutoutNote == "Person is experimental." && c.cutout?.option("person")?.label == "Person" && c.layout?.option("split") != nil)
        #expect(V2Caps.none.ingredients == nil && V2Caps.none.music == nil)
    }

    @Test func anOlderServerHasNoV2RowsAndMalformedPartsAreAbsent() throws {
        let old = try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}]}"#.utf8))
        #expect(old.v2 == V2Caps.none)
        let bad = try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{"aspects":[],"resolutions":[],"music":{"options":[{"id":"auto"}]},"voice":{"chosen_for_you":false},"looks":{"ingredients":{"options":[]}}}"#.utf8))
        #expect(bad.v2.music == nil && bad.v2.voice == nil && bad.v2.ingredients == nil)       // music needs an off option; voice only when chosen for you; no options, no chips
    }

    @Test func personIsTheOnlyExperimentalCutoutWithoutAList() throws {
        let c = try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{"aspects":[],"resolutions":[]}"#.utf8))
        #expect(c.v2.experimentalCutouts == ["person"])
        let flagged = try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{"aspects":[],"resolutions":[],"cutout":{"options":[{"id":"key","experimental":true},{"id":"person"}]}}"#.utf8))
        #expect(flagged.v2.experimentalCutouts == ["key"])
    }

    // MARK: tiles and ingredients

    @Test func theTileFollowsTheLookAndTheIngredients() throws {
        let c = try caps()
        func tile(_ l: LookChoice, _ ing: [String]? = nil, own: Bool = false) -> V2Rules.Tile { V2Rules.tileOf(l, V2Choice(ingredients: ing), caps: c, ownAttached: own) }
        #expect(tile(auto) == .auto && tile(cartoon) == .cartoon && tile(real) == .real && tile(sketch) == .sketch)
        #expect(tile(real, ["stock_video", "sketch"]) == .mix && tile(sketch, ["sketch", "stock_photo"]) == .mix)
        #expect(tile(real, own: true) == .real)      // own media attached is not a mix
    }

    @Test func mixIsTheRealLookWithTheSketchboardAmongItsIngredients() throws {
        let c = try caps()
        #expect(V2Rules.lookID(.mix) == "real" && V2Rules.lookID(.sketch) == "whiteboard" && V2Rules.lookID(.auto) == "auto")
        let v = V2Rules.afterTile(.mix, V2Choice(), caps: c)
        #expect(v.ingredients == ["stock_video", "stock_photo", "own_media", "sketch"])
        #expect(V2Rules.tileOf(real, v, caps: c, ownAttached: true) == .mix)
    }

    @Test func autoHandsEverythingBackToTheAgent() throws {
        let c = try caps()
        let v = V2Rules.afterTile(.auto, V2Choice(ingredients: ["sketch"], sketchStyle: "neon", cutout: "person", split: true, musicOff: true), caps: c)
        #expect(v == V2Choice(musicOff: true))      // music is a sound choice, not part of the look
    }

    @Test func ingredientsFollowTheRules() throws {
        let c = try caps()
        // real, nothing attached: turning off stock photo keeps two
        guard case .changed(let l1, let v1) = V2Rules.toggle("stock_photo", real, V2Choice(), caps: c, ownAttached: false) else { Issue.record("changed"); return }
        #expect(l1.look == "real" && v1.ingredients == ["stock_video"])
        // sketch alone is the whiteboard look
        guard case .changed(let l2, let v2) = V2Rules.toggle("stock_video", LookChoice(look: "real"), V2Choice(ingredients: ["stock_video", "sketch"]), caps: c, ownAttached: false) else { Issue.record("changed"); return }
        #expect(l2.look == "whiteboard" && v2.ingredients == ["sketch"])
        // the last one stays
        #expect(V2Rules.toggle("sketch", sketch, V2Choice(), caps: c, ownAttached: false) == .blocked(.last))
        // my media: needs media, then locked
        #expect(V2Rules.toggle("own_media", real, V2Choice(), caps: c, ownAttached: false) == .blocked(.needMedia))
        #expect(V2Rules.toggle("own_media", real, V2Choice(), caps: c, ownAttached: true) == .blocked(.locked))
        // Auto and Cartoon have no ingredients
        #expect(V2Rules.toggle("sketch", auto, V2Choice(), caps: c, ownAttached: false) == .blocked(.notHere) && V2Rules.toggle("sketch", cartoon, V2Choice(), caps: c, ownAttached: false) == .blocked(.notHere))
    }

    @Test func aSketchboardTheServerLacksIsDimmed() throws {
        var c = try caps()
        var ing = try #require(c.ingredients)
        ing.options = ing.options.map { var o = $0; if o.id == "sketch" { o.available = false }; return o }
        c.ingredients = ing
        #expect(V2Rules.toggle("sketch", real, V2Choice(), caps: c, ownAttached: false) == .blocked(.unavailable))
    }

    @Test func ingredientsAreHiddenUnderAutoAndCartoon() throws {
        let c = try caps()
        #expect(V2Rules.effective(auto, V2Choice(), caps: c, ownAttached: true).isEmpty && V2Rules.effective(cartoon, V2Choice(), caps: c, ownAttached: false).isEmpty)
        #expect(V2Rules.effective(real, V2Choice(), caps: c, ownAttached: false) == ["stock_video", "stock_photo"])      // my media is on only with media attached
        #expect(V2Rules.effective(real, V2Choice(ingredients: ["stock_video"]), caps: c, ownAttached: true) == ["stock_video", "own_media"])
    }

    @Test func theStyleRowAndTheCutoutFollowTheSketchboardAndTheRecording() throws {
        let c = try caps()
        #expect(V2Rules.showsStyle(sketch, V2Choice(), caps: c, ownAttached: false) && !V2Rules.showsStyle(real, V2Choice(), caps: c, ownAttached: false))
        #expect(V2Rules.showsStyle(real, V2Choice(ingredients: ["stock_video", "sketch"]), caps: c, ownAttached: false))
        #expect(V2Rules.showsCutout(sketch, V2Choice(), caps: c, ownAttached: true, video: true))
        #expect(!V2Rules.showsCutout(sketch, V2Choice(), caps: c, ownAttached: true, video: false))      // no video, no cut-out
        #expect(!V2Rules.showsCutout(real, V2Choice(), caps: c, ownAttached: true, video: true))      // no sketchboard, no cut-out
    }

    // MARK: send-ready and the request fields

    @Test func aRequestThatChoosesNothingSendsNothing() throws {
        let c = try caps()
        for l in [auto, real, sketch, cartoon] {
            let r = V2Rules.sendReady(V2Choice(), l, caps: c, ownAttached: true, video: true)
            #expect(r.isDefault && r.fields().isEmpty)
        }
        var o = CreateOptions(); o.v2 = nil
        #expect(GenerateBody.fields(prompt: "p", clientRequestID: "r", options: o, media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: []).keys.allSatisfy { !["ingredients", "sketch_style", "music", "cutout", "layout", "edit"].contains($0) })
    }

    @Test func aValueEqualToTheLooksDefaultsIsNotSent() throws {
        let c = try caps()
        let same = V2Rules.sendReady(V2Choice(ingredients: ["stock_video", "stock_photo"]), real, caps: c, ownAttached: false, video: false)
        #expect(same.ingredients == nil)
        let mix = V2Rules.sendReady(V2Choice(ingredients: ["stock_video", "sketch"]), real, caps: c, ownAttached: false, video: false)
        #expect(mix.ingredients == ["stock_video", "sketch"] && mix.fields()["ingredients"] as? [String] == ["stock_video", "sketch"])
    }

    @Test func aHiddenChoiceIsKeptButNeverSent() throws {
        let c = try caps()
        let v = V2Choice(ingredients: ["stock_video", "sketch"], sketchStyle: "neon", cutout: "person", split: true, musicOff: true)
        // Auto and Cartoon: nothing of the ingredient set or the style
        for l in [auto, cartoon] {
            let r = V2Rules.sendReady(v, l, caps: c, ownAttached: false, video: true)
            #expect(r.ingredients == nil && r.sketchStyle == nil && r.cutout == "off" && !r.split && r.musicOff)
        }
        // real without the sketchboard: no style, no cut-out
        let noSketch = V2Rules.sendReady(V2Choice(ingredients: ["stock_video"], sketchStyle: "night", cutout: "key", split: true), real, caps: c, ownAttached: false, video: true)
        #expect(noSketch.sketchStyle == nil && noSketch.cutout == "off" && !noSketch.split)
        // no video: no cut-out even with the sketchboard
        let noVideo = V2Rules.sendReady(V2Choice(cutout: "person", split: true), sketch, caps: c, ownAttached: false, video: false)
        #expect(noVideo.cutout == "off" && !noVideo.split)
        // music off only when the server lists music
        #expect(!V2Rules.sendReady(V2Choice(musicOff: true), real, caps: V2Caps.none, ownAttached: false, video: false).musicOff)
    }

    @Test func theTypedFieldsAreTopLevelAndOnlyWhatWasChosen() throws {
        let c = try caps()
        let r = V2Rules.sendReady(V2Choice(sketchStyle: "neon", cutout: "person", split: true, musicOff: true), sketch, caps: c, ownAttached: true, video: true)
        let f = r.fields()
        #expect(f["sketch_style"] as? String == "neon" && f["music"] as? String == "off" && f["cutout"] as? String == "person" && f["layout"] as? String == "split")
        #expect(f["edit"] == nil && f["ingredients"] == nil)      // never an `edit` object
        #expect(V2Choice(cutout: "key").fields()["cutout"] as? String == "key" && V2Choice(cutout: "off").fields()["cutout"] == nil)
        #expect(V2Choice(musicOff: false).fields()["music"] == nil)      // `auto` is never sent
        #expect(V2Choice(cutout: "person", split: true).fields(editFields: false).isEmpty)      // EDIT_FIELDS_ON off: the controls stay, nothing goes out
        #expect(EDIT_FIELDS_ON)
    }

    @Test func generateReviewAndQuoteCarryTheSameFields() throws {
        var o = CreateOptions(); o.lookChoice = sketch
        o.v2 = V2Choice(sketchStyle: "night", cutout: "key", split: true, musicOff: true)
        let g = GenerateBody.fields(prompt: "p", clientRequestID: "r", options: o, media: [], mediaMeta: [:], libraryMedia: [], libraryChoices: [:], brief: nil, deck: nil, sendMinutes: true, dictationIDs: [], videoAssets: [])
        #expect(g["sketch_style"] as? String == "night" && g["music"] as? String == "off" && g["cutout"] as? String == "key" && g["layout"] as? String == "split" && g["look"] as? String == "whiteboard")
        let b = try JSONSerialization.jsonObject(with: JSONEncoder().encode(BriefRequest(prompt: "A video about bees", options: o, mediaCount: 0))) as? [String: Any]
        let bo = try #require(b?["options"] as? [String: Any])
        #expect(bo["sketch_style"] as? String == "night" && bo["music"] as? String == "off" && bo["cutout"] as? String == "key" && bo["layout"] as? String == "split" && bo["ingredients"] == nil)
        let q = QuoteRules.inputs(options: o, libraryIDs: [], libraryChoices: [:], readyClipIDs: [], phonePhotos: 0, pendingVideoSeconds: [], usedSeconds: 5)
        #expect(q.json["cutout"] as? String == "key" && q.json["layout"] as? String == "split" && q.cutout == "key")
        // nothing chosen: absent everywhere (an older server sees the request it always saw)
        let plain = try JSONSerialization.jsonObject(with: JSONEncoder().encode(BriefRequest(prompt: "A video about bees", options: CreateOptions(), mediaCount: 0))) as? [String: Any]
        let po = try #require(plain?["options"] as? [String: Any])
        #expect(po["cutout"] == nil && po["layout"] == nil && po["music"] == nil && po["ingredients"] == nil && po["sketch_style"] == nil)
        #expect(QuoteRules.inputs(options: CreateOptions(), libraryIDs: [], libraryChoices: [:], readyClipIDs: [], phonePhotos: 0, pendingVideoSeconds: [], usedSeconds: 5).json["cutout"] == nil)
    }

    @Test func aQueuedRequestFromBeforeStillDecodesAndTheChoiceSurvivesTheQueue() throws {
        let old = #"{"minutes":1,"captions":true,"platform":"youtube","aspect":"16:9","resolution":"1080p","language":"auto","creditsMultiplier":1,"lookChoice":{"look":"auto","cast":[],"extras":[]}}"#
        #expect(try JSONDecoder().decode(CreateOptions.self, from: Data(old.utf8)).v2 == nil)
        var o = CreateOptions(); o.v2 = V2Choice(ingredients: ["sketch"], sketchStyle: "neon", musicOff: true)
        #expect(try JSONDecoder().decode(CreateOptions.self, from: JSONEncoder().encode(o)).v2 == o.v2)
    }

    @Test func theFormKeepsTheChoicesAndResetsThemToTheSuggested() throws {
        var f = CreateForm()
        f.setV2(V2Choice(ingredients: ["sketch"], cutout: "key", musicOff: true)); f.captions = false; f.coldOpen = true; f.language = "es"; f.lookChoice = sketch
        #expect(f.options.v2?.musicOff == true && f.userTouched)
        f.resetSettings(CreateCapabilities.fallback)
        #expect(f.v2.isDefault && f.options.v2 == nil && f.captions && !f.coldOpen && f.language == "auto" && f.lookChoice.isAuto)
        var g = CreateForm(); var o = CreateOptions(); o.v2 = V2Choice(musicOff: true)
        g.restore(options: o, caps: CreateCapabilities.fallback)
        #expect(g.v2.musicOff)      // "Edit and send again" brings the choice back
    }

    // MARK: the chip

    @Test func theChipSaysFormatLengthLookAndHowManyChanged() {
        #expect(V2Rules.summary(format: "Shorts", length: "about 30 s", look: nil, changed: nil) == "Shorts · about 30 s")
        #expect(V2Rules.summary(format: "YouTube", length: "2 min", look: "Sketch neon", changed: nil) == "YouTube · 2 min · Sketch neon")
        #expect(V2Rules.summary(format: "Shorts", length: "about 30 s", look: "Mix paper", changed: "2 changed") == "Shorts · about 30 s · Mix paper · 2 changed")
        #expect(V2Rules.spoken("Shorts · about 30 s · Mix paper") == "Shorts, about 30 s, Mix paper")
    }

    @Test func theLookPartKeepsDefaultsQuiet() {
        #expect(V2Rules.lookPart(.auto, tileLabel: "Auto", style: "Neon") == nil)
        #expect(V2Rules.lookPart(.sketch, tileLabel: "Sketch", style: "Neon") == "Sketch neon" && V2Rules.lookPart(.mix, tileLabel: "Mix", style: "Paper") == "Mix paper")
        #expect(V2Rules.lookPart(.sketch, tileLabel: "Sketch", style: nil) == "Sketch" && V2Rules.lookPart(.real, tileLabel: "Real", style: "Neon") == "Real" && V2Rules.lookPart(.cartoon, tileLabel: "Cartoon", style: nil) == "Cartoon")
    }

    @Test func changedCountsExtrasSoundAndRecordingRowsOnly() {
        #expect(V2Rules.changedCount(captions: true, coldOpen: false, resolution: "1080p", language: "auto", ready: V2Choice()) == 0)
        #expect(V2Rules.changedCount(captions: false, coldOpen: true, resolution: "2160p", language: "es", ready: V2Choice(cutout: "key", split: true, musicOff: true)) == 7)
        #expect(V2Rules.changedCount(captions: true, coldOpen: false, resolution: "720p", language: "auto", ready: V2Choice(sketchStyle: "neon"), defaultResolution: "720p") == 0)      // the look and the style are said on the chip itself
    }

    // MARK: layout

    @Test func theTrayCollapsesWithTheKeyboardAndTheDuplicatesNoteIsDropped() {
        #expect(V2Layout.tray(keyboardOpen: false) == .init(thumb: 56, showDuplicates: true, showCounterRow: true))
        #expect(V2Layout.tray(keyboardOpen: true) == .init(thumb: 36, showDuplicates: false, showCounterRow: true))
    }

    @Test func suggestionsAreOneRowOnlyWhileThePromptIsEmptyAndOrderIsTrayChipsChip() {
        #expect(V2Layout.showSuggestions(promptEmpty: true, typing: false, listening: false, locked: false))
        #expect(!V2Layout.showSuggestions(promptEmpty: false, typing: false, listening: false, locked: false) && !V2Layout.showSuggestions(promptEmpty: true, typing: true, listening: false, locked: false))
        #expect(!V2Layout.showSuggestions(promptEmpty: true, typing: false, listening: true, locked: false) && !V2Layout.showSuggestions(promptEmpty: true, typing: false, listening: false, locked: true))
        let order = V2Layout.dockOrder
        #expect(order.firstIndex(of: "tray")! < order.firstIndex(of: "suggestions")! && order.firstIndex(of: "suggestions")! < order.firstIndex(of: "summaryChip")! && order.firstIndex(of: "summaryChip")! < order.firstIndex(of: "tools")!)
        #expect(V2Layout.chipMaxLines == 2 && V2Layout.duplicatesSeconds == 4)
    }

    @Test func wordsAboutCostSayMoreCreditsAndNeverANumber() {
        for key in ["v2.quality_4k", "v2.cutout_more"] {
            let text = tr(key)
            #expect(text.range(of: #"\d+ ?credit"#, options: [.regularExpression, .caseInsensitive]) == nil && text.lowercased().contains("more credits"), Comment(rawValue: text))
        }
    }
}
