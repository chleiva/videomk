import Foundation

// R362 / R363 "Alt A: one chip, one sheet" (docs/CREATE_UX_R362.md; contracts docs/MIX_LOOK_R359.md, docs/LIGHTBOARD_R360.md, docs/MUSIC_FLAG_R363.md, docs/EDIT_FIELDS_R364.md).
// The iPhone twin of Android's core/CreateSettingsV2.kt: every state rule, the summary text and the request fields are plain Swift, so they run in `swift test`. The screen is
// `VideoMK/VideoSettingsSheet.swift`.
//
// Rules that matter:
//  - nothing is sent until the person changes a default (a request that chooses nothing is byte for byte today's request);
//  - a hidden choice is kept but never sent (`V2Rules.sendReady`);
//  - `ingredients`, `sketch_style` and `music` are typed fields of the server contract; the person cut-out and the split layout are the TOP-LEVEL typed fields `cutout`
//    (off|key|person) and `layout` (auto|split) of docs/EDIT_FIELDS_R364.md, never an `edit` object (the server drops that), sent only with a recording attached and the sketchboard on.

/// R364 contract is in main: the cut-out and the split layout are sent as the top-level `cutout` and `layout`. false: the controls stay and the mapping is built, but nothing is put on the wire.
public let EDIT_FIELDS_ON = true

/// The flag behind the whole redesign: OFF in release builds, ON in debug builds, switchable from a hidden developer setting (seven taps on the version row of Settings).
public enum CreateV2Flag {
    public static let key = "vmk.create_settings_v2"
    public static let taps = 7

    /// `override` is the person's explicit switch (nil: never touched).
    public static func enabled(debugBuild: Bool, override: Bool?) -> Bool { override ?? debugBuild }

    /// What the hidden setting does on a tap: counts to `taps`, then flips the effective value. `count` is the new count (0 after a flip); `flipTo` the new override, when it changed.
    public struct Tap: Sendable, Equatable { public let count: Int; public let flipTo: Bool? }
    public static func tap(count: Int, current: Bool) -> Tap { count + 1 >= taps ? Tap(count: 0, flipTo: !current) : Tap(count: count + 1, flipTo: nil) }

    public static func override(_ defaults: UserDefaults = .standard) -> Bool? { defaults.object(forKey: key) as? Bool }
    public static func set(_ on: Bool, _ defaults: UserDefaults = .standard) { defaults.set(on, forKey: key) }
    public static func isOn(debugBuild: Bool, _ defaults: UserDefaults = .standard) -> Bool { enabled(debugBuild: debugBuild, override: override(defaults)) }

    public static let coachKey = "vmk.v2_coach_seen"
    public static func coachSeen(_ defaults: UserDefaults = .standard) -> Bool { defaults.bool(forKey: coachKey) }
    public static func markCoachSeen(_ defaults: UserDefaults = .standard) { defaults.set(true, forKey: coachKey) }
}

// MARK: what the server lists

/// The ingredient chips the server lists (`capabilities.looks.ingredients`).
public struct IngredientOption: Sendable, Equatable {
    public var id: String, label: String
    public var note: String?
    public var available: Bool, needsMedia: Bool, lockedWithMedia: Bool
    public init(id: String, label: String, note: String? = nil, available: Bool = true, needsMedia: Bool = false, lockedWithMedia: Bool = false) {
        self.id = id; self.label = label; self.note = note; self.available = available; self.needsMedia = needsMedia; self.lockedWithMedia = lockedWithMedia
    }
}

public struct IngredientCaps: Sendable, Equatable {
    public var title: String?, note: String?
    public var defaults: [String: [String]]
    public var options: [IngredientOption]
    public var mixAvailable: Bool, mixExperimental: Bool
    public var mixMinSeconds: Double
    public var mixNote: String?
    public init(title: String? = nil, note: String? = nil, defaults: [String: [String]] = [:], options: [IngredientOption] = [], mixAvailable: Bool = true, mixExperimental: Bool = true, mixMinSeconds: Double = 60, mixNote: String? = nil) {
        self.title = title; self.note = note; self.defaults = defaults; self.options = options; self.mixAvailable = mixAvailable; self.mixExperimental = mixExperimental; self.mixMinSeconds = mixMinSeconds; self.mixNote = mixNote
    }
    public func option(_ id: String) -> IngredientOption? { options.first { $0.id == id } }
}

public struct SketchStyleOption: Sendable, Equatable { public var id: String, label: String; public var note: String?
    public init(id: String, label: String, note: String? = nil) { self.id = id; self.label = label; self.note = note } }
public struct SketchStyleCaps: Sendable, Equatable {
    public var title: String?
    public var defaultStyle: String
    public var options: [SketchStyleOption]
    public init(title: String? = nil, defaultStyle: String = "paper", options: [SketchStyleOption] = []) { self.title = title; self.defaultStyle = defaultStyle; self.options = options }
}

public struct ChoiceOption: Sendable, Equatable { public var id: String, label: String; public var note: String?
    public init(id: String, label: String, note: String? = nil) { self.id = id; self.label = label; self.note = note } }
/// `capabilities.music`: a two-way choice; `music` is sent only when the person picks `off`.
public struct MusicCaps: Sendable, Equatable {
    public var title: String?
    public var defaultID: String
    public var options: [ChoiceOption]
    public init(title: String? = nil, defaultID: String = "auto", options: [ChoiceOption] = []) { self.title = title; self.defaultID = defaultID; self.options = options }
}
/// `capabilities.voice`: `chosenForYou` with no options is a read-only line.
public struct VoiceCaps: Sendable, Equatable {
    public var chosenForYou: Bool
    public var title: String?, note: String?
    public init(chosenForYou: Bool = true, title: String? = nil, note: String? = nil) { self.chosenForYou = chosenForYou; self.title = title; self.note = note }
}

/// `capabilities.cutout` and `capabilities.layout` (docs/EDIT_FIELDS_R364.md): the words of the recording rows. Both optional.
public struct EditFieldCaps: Sendable, Equatable {
    public var title: String?, note: String?
    public var options: [ChoiceOption]
    public var experimental: Set<String>
    public init(title: String? = nil, note: String? = nil, options: [ChoiceOption] = [], experimental: Set<String> = []) { self.title = title; self.note = note; self.options = options; self.experimental = experimental }
    public func option(_ id: String) -> ChoiceOption? { options.first { $0.id == id } }
}

/// R378 / R388: `capabilities.voice_polish` ("Polish my voice", Experimental, free) and its sub-toggle `tighten` ("Trim pauses and fillers"). `available` follows the server's knob; the switch is shown only with the
/// person's own recording whose sound is kept.
public struct PolishCaps: Sendable, Equatable {
    public var available: Bool
    public var title: String?, note: String?
    public var tightenAvailable: Bool
    public var tightenTitle: String?, tightenNote: String?
    public init(available: Bool = false, title: String? = nil, note: String? = nil, tightenAvailable: Bool = false, tightenTitle: String? = nil, tightenNote: String? = nil) {
        self.available = available; self.title = title; self.note = note; self.tightenAvailable = tightenAvailable; self.tightenTitle = tightenTitle; self.tightenNote = tightenNote
    }
}
/// R392: `capabilities.soften` ("Soften skin", Experimental, free). Shown only with the person's own recording.
public struct SoftenCaps: Sendable, Equatable {
    public var available: Bool
    public var title: String?, note: String?
    public init(available: Bool = false, title: String? = nil, note: String? = nil) { self.available = available; self.title = title; self.note = note }
}

/// R341: `capabilities.motion_style` ({param, available, default, options: [{id, label, note}], reduced_motion_param}): the row `Motion: Calm / Dynamic` is drawn only when `available` is true.
/// The server's labels and notes are used when it sends them (the app's own words otherwise). `dynamic` is the only value ever sent.
public struct MotionCaps: Sendable, Equatable {
    public var calmLabel: String?, dynamicLabel: String?
    public var calmNote: String?, dynamicNote: String?
    public init(calmLabel: String? = nil, dynamicLabel: String? = nil, calmNote: String? = nil, dynamicNote: String? = nil) { self.calmLabel = calmLabel; self.dynamicLabel = dynamicLabel; self.calmNote = calmNote; self.dynamicNote = dynamicNote }
}

/// What the Video settings sheet reads from the server; every part is optional and a missing part simply hides its row (an older server shows the sheet it can).
public struct V2Caps: Sendable, Equatable {
    public var ingredients: IngredientCaps?
    public var sketchStyle: SketchStyleCaps?
    public var music: MusicCaps?
    public var voice: VoiceCaps?
    public var cutout: EditFieldCaps?
    public var layout: EditFieldCaps?
    /// The cut-out modes that carry the Experimental tag (`experimental.cutouts`, else the `experimental` flags of `cutout.options`, else Person only).
    public var experimentalCutouts: Set<String>
    public var cutoutNote: String?
    /// R378 / R388 / R392: "Polish my voice" (with "Trim pauses and fillers") and "Soften skin"; nil from an older server (the rows are not drawn).
    public var polish: PolishCaps?
    public var soften: SoftenCaps?
    /// R341: the Dynamic motion style; nil when the server does not offer it (`available` not true): the row is not drawn and nothing is sent.
    public var motion: MotionCaps?

    public static let none = V2Caps()

    public init(ingredients: IngredientCaps? = nil, sketchStyle: SketchStyleCaps? = nil, music: MusicCaps? = nil, voice: VoiceCaps? = nil, cutout: EditFieldCaps? = nil, layout: EditFieldCaps? = nil, experimentalCutouts: Set<String> = ["person"], cutoutNote: String? = nil, polish: PolishCaps? = nil, soften: SoftenCaps? = nil, motion: MotionCaps? = nil) {
        self.polish = polish; self.soften = soften; self.motion = motion
        self.ingredients = ingredients; self.sketchStyle = sketchStyle; self.music = music; self.voice = voice; self.cutout = cutout; self.layout = layout; self.experimentalCutouts = experimentalCutouts; self.cutoutNote = cutoutNote
    }

    /// From the whole capabilities object: `looks.ingredients`, `looks.sketch_style`, top-level `music`, `voice`, `cutout`, `layout`, `experimental.cutouts`. Lenient: anything unreadable is absent.
    public init(root: [String: AnyJSON]) {
        func obj(_ j: AnyJSON?) -> [String: AnyJSON]? { if case .object(let o)? = j { return o }; return nil }
        func arr(_ j: AnyJSON?) -> [AnyJSON]? { if case .array(let a)? = j { return a }; return nil }
        func options(_ j: AnyJSON?) -> [ChoiceOption] { (arr(j) ?? []).compactMap { e in obj(e).flatMap { x in x["id"]?.word.map { ChoiceOption(id: $0, label: x["label"]?.line ?? $0, note: x["note"]?.line) } } } }
        let looks = obj(root["looks"])
        var ing: IngredientCaps?
        if let i = obj(looks?["ingredients"]) {
            let opts: [IngredientOption] = (arr(i["options"]) ?? []).compactMap { e in
                guard let x = obj(e), let id = x["id"]?.word else { return nil }
                return IngredientOption(id: id, label: x["label"]?.line ?? id, note: x["note"]?.line, available: x["available"]?.flag ?? true, needsMedia: x["needs_media"]?.flag ?? false, lockedWithMedia: x["locked_with_media"]?.flag ?? false)
            }
            if !opts.isEmpty {
                var defaults: [String: [String]] = [:]
                for (k, v) in obj(i["defaults"]) ?? [:] { defaults[k] = v.words ?? [] }
                let mix = obj(i["mix"])
                ing = IngredientCaps(title: i["title"]?.line, note: i["note"]?.line, defaults: defaults, options: opts, mixAvailable: mix?["available"]?.flag ?? true, mixExperimental: mix?["experimental"]?.flag ?? true,
                                     mixMinSeconds: mix?["min_seconds"]?.seconds ?? 60, mixNote: mix?["note"]?.line)
            }
        }
        var style: SketchStyleCaps?
        if let s = obj(looks?["sketch_style"]) {
            let opts: [SketchStyleOption] = (arr(s["options"]) ?? []).compactMap { e in obj(e).flatMap { x in x["id"]?.word.map { SketchStyleOption(id: $0, label: x["label"]?.line ?? $0, note: x["note"]?.line) } } }
            if !opts.isEmpty { style = SketchStyleCaps(title: s["title"]?.line, defaultStyle: s["default"]?.word ?? "paper", options: opts) }
        }
        var music: MusicCaps?
        if let m = obj(root["music"]) {
            let opts = options(m["options"])
            if opts.contains(where: { $0.id == "off" }) { music = MusicCaps(title: m["title"]?.line, defaultID: m["default"]?.word ?? "auto", options: opts) }
        }
        var voice: VoiceCaps?
        if let v = obj(root["voice"]), v["chosen_for_you"]?.flag == true { voice = VoiceCaps(chosenForYou: true, title: v["title"]?.line, note: v["note"]?.line) }
        func editField(_ key: String) -> EditFieldCaps? {
            guard let c = obj(root[key]) else { return nil }
            let raw = arr(c["options"]) ?? []
            let flagged = Set(raw.compactMap { e in obj(e).flatMap { x in x["experimental"]?.flag == true ? x["id"]?.word : nil } })
            return EditFieldCaps(title: c["title"]?.line, note: c["note"]?.line, options: options(c["options"]), experimental: flagged)
        }
        let cut = editField("cutout"), lay = editField("layout")
        var exp: Set<String>
        if let e = obj(root["experimental"]), case .array(let list)? = e["cutouts"] { exp = Set(list.compactMap(\.word)) }
        else if let c = cut, !c.experimental.isEmpty { exp = c.experimental }
        else { exp = ["person"] }
        var polish: PolishCaps?
        if let p = obj(root["voice_polish"]) {
            let t = obj(p["tighten"])
            polish = PolishCaps(available: p["available"]?.flag ?? false, title: p["title"]?.line, note: p["note"]?.line, tightenAvailable: t?["available"]?.flag ?? false, tightenTitle: t?["title"]?.line, tightenNote: t?["note"]?.line)
        }
        let soften = obj(root["soften"]).map { SoftenCaps(available: $0["available"]?.flag ?? false, title: $0["title"]?.line, note: $0["note"]?.line) }
        var motion: MotionCaps?
        if let m = obj(root["motion_style"]), case .bool(true)? = m["available"] {      // strictly the boolean true, like the web
            var labels: [String: String] = [:], notes: [String: String] = [:]
            for e in arr(m["options"]) ?? [] { if let o = obj(e), let id = o["id"]?.word { if let l = o["label"]?.line { labels[id] = l }; if let n = o["note"]?.line { notes[id] = n } } }
            motion = MotionCaps(calmLabel: labels["calm"], dynamicLabel: labels["dynamic"], calmNote: notes["calm"], dynamicNote: notes["dynamic"])
        }
        self.init(ingredients: ing, sketchStyle: style, music: music, voice: voice, cutout: cut, layout: lay, experimentalCutouts: exp, cutoutNote: obj(root["experimental"])?["cutout_note"]?.line ?? cut?.note, polish: polish, soften: soften, motion: motion)
    }
}

// MARK: what the person chose

/// What the person chose in the sheet beyond the look tile (which lives in `LookChoice`). nil / false / "off" = untouched = nothing is sent.
/// `ingredients`: the picked set (nil: the look's defaults). `cutout`: off | key | person. `split`: the video beside the board.
/// R378 / R388 / R392: `polish` "Polish my voice", `tighten` "Trim pauses and fillers" (only meaningful with polish), `soften` "Soften skin": all default OFF; `"on"` is sent only when chosen.
public struct V2Choice: Sendable, Equatable, Codable {
    public var ingredients: [String]?
    public var sketchStyle: String?
    public var cutout: String
    public var split: Bool
    public var musicOff: Bool
    public var polish: Bool
    public var tighten: Bool
    public var soften: Bool
    /// R341: Motion Dynamic (default Calm: nothing is sent). `motionReduced` is set only in a send-ready choice: the person chose Dynamic but the phone asks for reduced motion, so `reduced_motion: true` is sent instead (the server makes a calm video).
    public var motionDynamic: Bool
    public var motionReduced: Bool
    public init(ingredients: [String]? = nil, sketchStyle: String? = nil, cutout: String = "off", split: Bool = false, musicOff: Bool = false, polish: Bool = false, tighten: Bool = false, soften: Bool = false, motionDynamic: Bool = false, motionReduced: Bool = false) {
        self.ingredients = ingredients; self.sketchStyle = sketchStyle; self.cutout = cutout; self.split = split; self.musicOff = musicOff; self.polish = polish; self.tighten = tighten; self.soften = soften
        self.motionDynamic = motionDynamic; self.motionReduced = motionReduced
    }
    private enum CodingKeys: String, CodingKey { case ingredients, sketchStyle, cutout, split, musicOff, polish, tighten, soften, motionDynamic, motionReduced }
    /// A request saved before polish and soften existed has no such keys: they read as off.
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        self.init(ingredients: try c.decodeIfPresent([String].self, forKey: .ingredients), sketchStyle: try c.decodeIfPresent(String.self, forKey: .sketchStyle), cutout: try c.decodeIfPresent(String.self, forKey: .cutout) ?? "off",
                  split: try c.decodeIfPresent(Bool.self, forKey: .split) ?? false, musicOff: try c.decodeIfPresent(Bool.self, forKey: .musicOff) ?? false, polish: try c.decodeIfPresent(Bool.self, forKey: .polish) ?? false,
                  tighten: try c.decodeIfPresent(Bool.self, forKey: .tighten) ?? false, soften: try c.decodeIfPresent(Bool.self, forKey: .soften) ?? false,
                  motionDynamic: try c.decodeIfPresent(Bool.self, forKey: .motionDynamic) ?? false, motionReduced: try c.decodeIfPresent(Bool.self, forKey: .motionReduced) ?? false)
    }
    public var isDefault: Bool { self == V2Choice() }

    /// The top-level request fields of a send-ready choice (see `V2Rules.sendReady`): `ingredients`, `sketch_style`, `music: "off"`, `cutout`, `layout: "split"`, `voice_polish: "on"`, `voice_polish_tighten: "on"` (only with
    /// polish), `soften: "on"`. Nothing at all for a default, never anything inside `edit`. `editFields` false: the cut-out and layout are left out (contract not live).
    public func fields(editFields: Bool = EDIT_FIELDS_ON) -> [String: Any] {
        var f: [String: Any] = [:]
        if let ingredients { f["ingredients"] = ingredients }
        if let sketchStyle { f["sketch_style"] = sketchStyle }
        if musicOff { f["music"] = "off" }
        if editFields {
            if cutout != "off" { f["cutout"] = cutout }
            if split { f["layout"] = "split" }
        }
        if polish { f["voice_polish"] = "on" }
        if polish && tighten { f["voice_polish_tighten"] = "on" }      // never without polish
        if soften { f["soften"] = "on" }
        // R341: only "dynamic" is ever sent (`motion_style`), and never while the phone asks for reduced motion: then `reduced_motion: true` is sent instead. Calm sends nothing.
        if motionDynamic { f["motion_style"] = "dynamic" } else if motionReduced { f["reduced_motion"] = true }
        return f
    }
}

public enum V2Rules {
    public static let stockVideo = "stock_video", stockPhoto = "stock_photo", ownMedia = "own_media", sketch = "sketch"
    public static let all = [stockVideo, stockPhoto, ownMedia, sketch]
    private static let fallbackDefaults = ["real": [stockVideo, stockPhoto, ownMedia], "whiteboard": [sketch]]

    /// The five tiles of the sheet. Sketch is the whiteboard look (renamed in the UI); Mix is the real look with sketch among its ingredients.
    public enum Tile: String, Sendable, CaseIterable, Identifiable { case auto, real, sketch, mix, cartoon
        public var id: String { rawValue }
    }

    public static func defaults(_ look: String, caps: V2Caps) -> [String] {
        if let d = caps.ingredients?.defaults[look], !d.isEmpty { return d }
        return fallbackDefaults[look] ?? []
    }

    /// The ingredients that are ON for this look: the picked set, else the look's defaults. own_media is only ever on with media attached, and cannot be off then under the real look. Empty for Auto and Cartoon.
    public static func effective(_ choice: LookChoice, _ v2: V2Choice, caps: V2Caps, ownAttached: Bool) -> [String] {
        guard choice.look == "real" || choice.look == "whiteboard" else { return [] }
        var base = Set(v2.ingredients ?? defaults(choice.look, caps: caps))
        if ownAttached && choice.look == "real" { base.insert(ownMedia) }
        if !ownAttached { base.remove(ownMedia) }
        return all.filter { base.contains($0) }
    }

    /// The tile that describes the current choice (a mix shows as Mix whichever way it was reached).
    public static func tileOf(_ choice: LookChoice, _ v2: V2Choice, caps: V2Caps, ownAttached: Bool) -> Tile {
        switch choice.look {
        case LookChoice.auto: return .auto
        case "cartoon": return .cartoon
        case "whiteboard", "real":
            let e = effective(choice, v2, caps: caps, ownAttached: ownAttached)
            if e.contains(sketch) && e.count > 1 { return .mix }
            if e == [sketch] || (choice.look == "whiteboard" && e.isEmpty) { return .sketch }
            return .real
        default: return .auto
        }
    }

    /// Applies a tile to the V2 side. The look itself is chosen through the form (`selectLook`, which keeps the length and plan rules); Mix is the real look plus the ingredient set with sketch.
    public static func afterTile(_ tile: Tile, _ v2: V2Choice, caps: V2Caps) -> V2Choice {
        var n = v2
        switch tile {
        case .auto: n.ingredients = nil; n.sketchStyle = nil; n.cutout = "off"; n.split = false      // "the agent chooses": everything goes back to the agent's choice
        case .real: n.ingredients = nil; n.sketchStyle = nil
        case .sketch: n.ingredients = nil
        case .mix: n.ingredients = all.filter { defaults("real", caps: caps).contains($0) || $0 == sketch }
        case .cartoon: n.ingredients = nil; n.sketchStyle = nil
        }
        return n
    }

    /// The look id the form should pick for a tile.
    public static func lookID(_ tile: Tile) -> String {
        switch tile { case .auto: "auto"; case .real, .mix: "real"; case .sketch: "whiteboard"; case .cartoon: "cartoon" }
    }

    /// Why nothing changed: `last` at least one stays on; `needMedia` My media without anything attached; `locked` My media is on while media is attached; `unavailable` the server lacks it; `notHere` Auto or Cartoon.
    public enum Blocked: Sendable, Equatable { case last, needMedia, locked, unavailable, notHere }
    public enum Toggle: Sendable, Equatable { case changed(LookChoice, V2Choice), blocked(Blocked) }

    /// A tap on an ingredient chip. Sketch alone is the whiteboard look; anything else (a mix included) is the real look.
    public static func toggle(_ id: String, _ choice: LookChoice, _ v2: V2Choice, caps: V2Caps, ownAttached: Bool) -> Toggle {
        guard choice.look == "real" || choice.look == "whiteboard" else { return .blocked(.notHere) }
        if let opt = caps.ingredients?.option(id), !opt.available { return .blocked(.unavailable) }
        let now = effective(choice, v2, caps: caps, ownAttached: ownAttached)
        if id == ownMedia && !ownAttached { return .blocked(.needMedia) }
        if id == ownMedia && now.contains(id) && choice.look == "real" { return .blocked(.locked) }
        let next = now.contains(id) ? now.filter { $0 != id } : now + [id]
        if next.isEmpty { return .blocked(.last) }
        let set = all.filter { next.contains($0) }
        let look = set == [sketch] ? "whiteboard" : "real"
        var c = choice
        if look != choice.look { c = LookChoice(look: look) }
        var n = v2; n.ingredients = set
        return .changed(c, n)
    }

    /// The sketch style row shows while the sketchboard is among the ingredients (or the look is Sketch).
    public static func showsStyle(_ choice: LookChoice, _ v2: V2Choice, caps: V2Caps, ownAttached: Bool) -> Bool {
        effective(choice, v2, caps: caps, ownAttached: ownAttached).contains(sketch) || choice.look == "whiteboard"
    }

    public static func isMix(_ choice: LookChoice, _ v2: V2Choice, caps: V2Caps, ownAttached: Bool) -> Bool { tileOf(choice, v2, caps: caps, ownAttached: ownAttached) == .mix }

    /// The person cut-out and the split layout are for a recording shown beside the sketchboard: a video is attached and the sketchboard is on.
    public static func showsCutout(_ choice: LookChoice, _ v2: V2Choice, caps: V2Caps, ownAttached: Bool, video: Bool) -> Bool {
        video && showsStyle(choice, v2, caps: caps, ownAttached: ownAttached)
    }

    public static let cutouts = ["off", "key", "person"]

    /// What may go on the wire: a hidden choice is dropped, a value equal to the default is dropped. Returns a copy of `v2` holding only what is sent (ingredients when picked and different from the look's
    /// defaults, style when the sketchboard is on, cut-out and split only with a recording and the sketchboard, music off only when the server lists music).
    public static func sendReady(_ v2: V2Choice, _ choice: LookChoice, caps: V2Caps, ownAttached: Bool, video: Bool, soundKept: Bool = true, reducedMotion: Bool = false) -> V2Choice {
        let look = choice.look
        let picked = (look == "real" || look == "whiteboard") ? v2.ingredients : nil
        let eff = effective(choice, v2, caps: caps, ownAttached: ownAttached)
        // compare without own_media (the server adds it when media is attached and drops it when none is)
        let sameAsDefault = picked.map { Set($0.filter { $0 != ownMedia }) == Set(defaults(look, caps: caps).filter { $0 != ownMedia }) } ?? false
        let cut = showsCutout(choice, v2, caps: caps, ownAttached: ownAttached, video: video)
        let polish = v2.polish && polishShown(caps, video: video, soundKept: soundKept)
        return V2Choice(ingredients: picked == nil || sameAsDefault ? nil : eff,
                        sketchStyle: (eff.contains(sketch) || look == "whiteboard") ? v2.sketchStyle : nil,
                        cutout: cut ? v2.cutout : "off", split: cut && v2.split, musicOff: v2.musicOff && caps.music != nil, polish: polish, tighten: polish && v2.tighten && caps.polish?.tightenAvailable == true, soften: v2.soften && softenShown(caps, video: video),
                        motionDynamic: v2.motionDynamic && motionShown(caps) && !reducedMotion, motionReduced: v2.motionDynamic && motionShown(caps) && reducedMotion)
    }

    /// R341: the Motion row is drawn only where the server says `capabilities.motion_style.available`; hidden entirely otherwise (and then nothing is sent).
    public static func motionShown(_ caps: V2Caps) -> Bool { caps.motion != nil }

    /// R378: "Polish my voice" is offered only with the person's own recording WITH its sound kept, and only where the server lists it (`capabilities.voice_polish.available`).
    public static func polishShown(_ caps: V2Caps, video: Bool, soundKept: Bool) -> Bool { video && soundKept && caps.polish?.available == true }
    /// R388: the sub-toggle "Trim pauses and fillers" shows only while Polish is on and offered, and only where `capabilities.voice_polish.tighten.available`.
    public static func tightenShown(_ caps: V2Caps, video: Bool, soundKept: Bool, polishOn: Bool) -> Bool { polishOn && polishShown(caps, video: video, soundKept: soundKept) && caps.polish?.tightenAvailable == true }
    /// R392: "Soften skin" is offered only with the person's own recording, and only where the server lists it (`capabilities.soften.available`).
    public static func softenShown(_ caps: V2Caps, video: Bool) -> Bool { video && caps.soften?.available == true }

    /// How many choices of the sheet are away from their defaults ("2 changed" on the chip): Extras, Sound and the recording rows. The look and the length are said on the chip itself.
    public static func changedCount(captions: Bool, coldOpen: Bool, resolution: String, language: String, ready: V2Choice, defaultResolution: String = "1080p") -> Int {
        [!captions, coldOpen, resolution != defaultResolution, language != "auto", ready.musicOff, ready.cutout != "off", ready.split, ready.polish, ready.soften, ready.motionDynamic || ready.motionReduced].filter { $0 }.count
    }

    // MARK: the one summary line of the dock chip

    public static let sep = " · "
    /// `{format} · {length}[ · {look and style}][ · N changed]`; the Auto look is omitted so defaults stay quiet.
    public static func summary(format: String, length: String, look: String?, changed: String?) -> String { [format, length, look, changed].compactMap { $0 }.joined(separator: sep) }
    /// The same words for VoiceOver: commas instead of the dot.
    public static func spoken(_ summary: String) -> String { summary.replacingOccurrences(of: sep, with: ", ") }
    /// "Sketch neon", "Mix paper", "Real", "Cartoon"; nil for Auto. `style` is the picked style's label (nil: not picked, nothing is said about it).
    public static func lookPart(_ tile: Tile, tileLabel: String, style: String?) -> String? {
        switch tile {
        case .auto: nil
        case .sketch, .mix: style.map { "\(tileLabel) \($0.lowercased())" } ?? tileLabel
        default: tileLabel
        }
    }
}

/// The layout rules of the Create screen with the flag on (docs/CREATE_UX_R362.md 5.1), testable without a screen.
public enum V2Layout {
    /// The tray in the layout flow: 56 pt thumbnails; with the keyboard open ONE row of 36 pt thumbnails and the duplicates note is dropped (the count stays).
    public struct Tray: Sendable, Equatable { public let thumb: Double; public let showDuplicates: Bool; public let showCounterRow: Bool }
    public static func tray(keyboardOpen: Bool) -> Tray { keyboardOpen ? Tray(thumb: 36, showDuplicates: false, showCounterRow: true) : Tray(thumb: 56, showDuplicates: true, showCounterRow: true) }

    /// The suggestion chips are one row, shown only while the prompt is empty, never overlaid by the tray: the order is tray, chips, chip, tools.
    public static func showSuggestions(promptEmpty: Bool, typing: Bool, listening: Bool, locked: Bool) -> Bool { promptEmpty && !typing && !listening && !locked }

    /// Order of the column above the keyboard, top to bottom: a test keeps "nothing hides behind the thumbnails" true.
    public static let dockOrder = ["status", "tray", "suggestions", "summaryChip", "tools"]

    /// The summary chip wraps to two lines at most; the platform name is never cut.
    public static let chipMaxLines = 2

    /// The duplicates line shows for a few seconds after a repeat was skipped (`seconds`), never while the keyboard is open.
    public static let duplicatesSeconds = 4.0
}
