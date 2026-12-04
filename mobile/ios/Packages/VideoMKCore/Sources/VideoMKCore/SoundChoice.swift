import Foundation

// R476 / R477 (docs/VOICE_MUSIC_PICKER.md) and AI flow slice 8 (docs/NARRATION_PACE.md): the Voice picker, the Music mood/track picker, No narration and Pace of the Video settings sheet.
// The iPhone twin of the web's `lib/soundPicker.ts`: pure rules (tested in `SoundChoiceTests`). Everything offered comes from capabilities (`voice.by_language`, `voice.no_narration`,
// `voice.pace`, `music.moods`, `music.tracks`); an older server lists none of it and the Sound section stays exactly as it was. A choice is sent only when it is not the default.
// Previews are files bundled with the app (`Previews/`, a copy of `frontend/public/previews/`): never fetched from the API.

public struct SoundCaps: Sendable, Equatable {
    public struct Voice: Sendable, Equatable, Identifiable { public let id: String, name: String, label: String; public let preview: String?
        public init(id: String, name: String, label: String = "", preview: String? = nil) { self.id = id; self.name = name; self.label = label; self.preview = preview } }
    public struct Mood: Sendable, Equatable, Identifiable { public let id: String, label: String
        public init(id: String, label: String) { self.id = id; self.label = label } }
    public struct Track: Sendable, Equatable, Identifiable { public let id: String, title: String, mood: String; public let preview: String?
        public init(id: String, title: String, mood: String, preview: String? = nil) { self.id = id; self.title = title; self.mood = mood; self.preview = preview } }
    public struct NoNarration: Sendable, Equatable { public let label: String, note: String }
    public struct Pace: Sendable, Equatable { public let title: String; public let options: [Mood] }

    /// narration language -> the two to four voices offered; a language with fewer than two is absent (its row stays "Chosen for you")
    public var voices: [String: [Voice]] = [:]
    /// the moods WITHOUT the default; `moodAuto` is the default's label ("Any"). A mood with no track is not a choice.
    public var moods: [Mood] = []
    public var moodAuto: String?, moodTitle: String?, trackTitle: String?, trackAuto: String?, voiceAuto: String?
    public var tracks: [Track] = []
    public var noNarration: NoNarration?
    public var pace: Pace?

    public static let auto = "auto", none = "none", normal = "normal", minVoices = 2
    public init() {}

    private static func str(_ v: Any?) -> String? { (v as? String).flatMap { !$0.isEmpty && $0.count <= 80 ? $0 : nil } }
    /// `voice/en/Ruth.mp3` or `music/jazz-cafe.mp3`: a plain relative path inside the bundled folder, nothing else.
    static func previewPath(_ v: Any?) -> String? {
        guard let s = v as? String, s.count <= 90, !s.contains(".."), s.hasSuffix(".mp3"), s.hasPrefix("voice/") || s.hasPrefix("music/") else { return nil }
        let allowed = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-/.")
        return s.unicodeScalars.allSatisfy(allowed.contains) ? s : nil
    }

    /// `capabilities.voice` and `capabilities.music` as the pickers read them; nil when the server offers neither picker. Anything malformed is dropped, never shown.
    public static func parse(voice: Any?, music: Any?) -> SoundCaps? {
        var c = SoundCaps()
        let v = voice as? [String: Any], m = music as? [String: Any]
        if let v, (v["param"] as? String) == "voice", let by = v["by_language"] as? [String: Any] {
            for (lang, raw) in by {
                guard lang.count == 2, lang.allSatisfy({ $0.isLowercase && $0.isLetter }), let list = raw as? [Any] else { continue }
                let ok: [Voice] = list.compactMap { e in
                    guard let x = e as? [String: Any], let id = str(x["id"]), id != auto, id != none else { return nil }
                    return Voice(id: id, name: str(x["name"]) ?? id, label: str(x["label"]) ?? "", preview: previewPath(x["preview"]))
                }
                if ok.count >= minVoices { c.voices[lang] = Array(ok.prefix(4)) }
            }
            c.voiceAuto = str(v["auto_label"])
        }
        let moodsObj = m?["moods"] as? [String: Any], tracksObj = m?["tracks"] as? [String: Any]
        let rawMoods: [[String: Any]] = (moodsObj?["param"] as? String) == "music_mood" ? ((moodsObj?["options"] as? [Any]) ?? []).compactMap { $0 as? [String: Any] }.filter { str($0["id"]) != nil && str($0["label"]) != nil } : []
        let moods = rawMoods.filter { str($0["id"]) != auto }.map { Mood(id: str($0["id"])!, label: str($0["label"])!) }
        let known = Set(moods.map(\.id))
        let rawTracks: [Any] = (tracksObj?["param"] as? String) == "music_track" ? (tracksObj?["options"] as? [Any]) ?? [] : []
        c.tracks = rawTracks.compactMap { e in
            guard let x = e as? [String: Any], let id = str(x["id"]), let title = str(x["title"]), let mood = str(x["mood"]), known.contains(mood) else { return nil }
            return Track(id: id, title: title, mood: mood, preview: previewPath(x["preview"]))
        }
        c.moods = moods.filter { md in c.tracks.contains { $0.mood == md.id } }
        guard !c.voices.isEmpty || !c.moods.isEmpty else { return nil }
        c.moodAuto = rawMoods.first { str($0["id"]) == auto }.flatMap { str($0["label"]) }
        c.moodTitle = str(moodsObj?["title"]); c.trackTitle = str(tracksObj?["title"]); c.trackAuto = str(tracksObj?["auto_label"])
        if let nn = v?["no_narration"] as? [String: Any], (nn["id"] as? String) == none, let label = str(nn["label"]) {
            c.noNarration = NoNarration(label: label, note: String(((nn["note"] as? String) ?? "").prefix(120)))
        }
        if let p = v?["pace"] as? [String: Any], (p["param"] as? String) == "pace", let title = str(p["title"]) {
            let opts = ((p["options"] as? [Any]) ?? []).compactMap { $0 as? [String: Any] }.compactMap { o -> Mood? in
                guard let id = str(o["id"]), ["slower", normal, "faster"].contains(id), let label = str(o["label"]) else { return nil }
                return Mood(id: id, label: label)
            }
            if opts.count == 3 { c.pace = Pace(title: title, options: opts) }
        }
        return c
    }
}

/// What the person chose in the pickers; nil = the default (chosen for you / any / normal). Kept with the form; restored from a draft.
public struct SoundChoice: Sendable, Equatable, Codable {
    public var voice: String?, mood: String?, track: String?, pace: String?
    public init(voice: String? = nil, mood: String? = nil, track: String? = nil, pace: String? = nil) { self.voice = voice; self.mood = mood; self.track = track; self.pace = pace }
    public var isDefault: Bool { self == SoundChoice() }
}

public enum SoundRules {
    public typealias Live = (voice: String, mood: String, track: String, pace: String)

    /// The language the voice list is for: the narration language chosen in the form, else (the form says "same as my description") the language the app is shown in.
    public static func voiceLanguage(formLanguage: String, appLanguage: String) -> String {
        String((formLanguage != SoundCaps.auto && !formLanguage.isEmpty ? formLanguage : appLanguage).prefix(2)).lowercased()
    }
    /// The voices offered for that language: [] hides the picker (fewer than two voices, or none listed).
    public static func voices(_ caps: SoundCaps?, language: String) -> [SoundCaps.Voice] { let l = caps?.voices[language] ?? []; return l.count >= SoundCaps.minVoices ? l : [] }
    public static func tracks(_ caps: SoundCaps?, mood: String?) -> [SoundCaps.Track] {
        guard let caps, let mood, mood != SoundCaps.auto else { return [] }
        return caps.tracks.filter { $0.mood == mood }
    }

    /// The choice as it can be shown and sent NOW: a voice not offered for the current language, a mood not listed, a track of another mood go back to the default.
    /// No narration only with the capability and a voice list; no pace without narration.
    public static func live(_ x: SoundChoice, caps: SoundCaps?, language: String) -> Live {
        let list = voices(caps, language: language)
        let voice = x.voice.flatMap { v in list.contains { $0.id == v } || (v == SoundCaps.none && caps?.noNarration != nil && !list.isEmpty) ? v : nil } ?? SoundCaps.auto
        let mood = x.mood.flatMap { m in caps?.moods.contains { $0.id == m } == true ? m : nil } ?? SoundCaps.auto
        let track = x.track.flatMap { t in mood != SoundCaps.auto && tracks(caps, mood: mood).contains { $0.id == t } ? t : nil } ?? SoundCaps.auto
        let pace = x.pace.flatMap { p in caps?.pace?.options.contains { $0.id == p } == true && voice != SoundCaps.none ? p : nil } ?? SoundCaps.normal
        return (voice, mood, track, pace)
    }

    /// Choosing a mood forgets a track of another mood; choosing Any forgets the track.
    public static func chooseMood(_ x: SoundChoice, mood: String, caps: SoundCaps?) -> SoundChoice {
        var n = x
        let keep = x.track.map { t in mood != SoundCaps.auto && caps?.tracks.contains { $0.id == t && $0.mood == mood } == true } ?? false
        n.mood = mood == SoundCaps.auto ? nil : mood
        n.track = keep ? x.track : nil
        return n
    }

    /// The request keys: only a choice that is not the default; a track goes with its mood; no music key while Music is Off.
    public static func request(_ x: SoundChoice, caps: SoundCaps?, language: String, musicOff: Bool) -> [String: String] {
        guard caps != nil else { return [:] }
        let l = live(x, caps: caps, language: language)
        var out: [String: String] = [:]
        if l.voice != SoundCaps.auto { out["voice"] = l.voice }
        if l.pace != SoundCaps.normal { out["pace"] = l.pace }
        if !musicOff, l.mood != SoundCaps.auto { out["music_mood"] = l.mood; if l.track != SoundCaps.auto { out["music_track"] = l.track } }
        return out
    }
    /// For "N changed": one for a voice, one for a mood, one for a pace.
    public static func changed(_ x: SoundChoice, caps: SoundCaps?, language: String, musicOff: Bool) -> Int {
        let r = request(x, caps: caps, language: language, musicOff: musicOff)
        return [r["voice"], r["music_mood"], r["pace"]].compactMap { $0 }.count
    }
    /// The closed Mood row's value: "Any", "Calm", or "Calm · Jazz cafe".
    public static func moodValue(_ l: Live, caps: SoundCaps, any: String) -> String {
        if l.mood == SoundCaps.auto { return caps.moodAuto ?? any }
        let mood = caps.moods.first { $0.id == l.mood }?.label ?? l.mood
        if l.track != SoundCaps.auto, let t = caps.tracks.first(where: { $0.id == l.track })?.title { return "\(mood) · \(t)" }
        return mood
    }
}

// MARK: brand kit switch (R474, docs/BRAND_KIT.md)

/// `capabilities.brand` for Create: the switch is shown only for an account that saved a brand; it starts on. nil on an older server.
public struct BrandCaps: Sendable, Equatable {
    public let exists: Bool, defaultOn: Bool
    public init(exists: Bool, defaultOn: Bool = true) { self.exists = exists; self.defaultOn = defaultOn }
    public static func parse(_ raw: Any?) -> BrandCaps? {
        guard let o = raw as? [String: Any] else { return nil }
        return BrandCaps(exists: (o["exists"] as? Bool) == true, defaultOn: (o["default_on"] as? Bool) != false)
    }
}

// MARK: what Create sends for these features

/// The new request fields of Create, already send-ready (a hidden or default choice is absent). Optional on `CreateOptions` so a request queued before this existed still decodes.
public struct CreateExtras: Sendable, Equatable, Codable {
    /// `brand: false` (this video without the saved brand); nil sends nothing. Never `true`, never a brand object.
    public var brandOff: Bool?
    public var voice: String?, musicMood: String?, musicTrack: String?, pace: String?
    /// `script_mode`: `as_written` or `about`; nil = auto (sends nothing).
    public var scriptMode: String?
    /// R475: the read page (`web_address`), sent with its `documents` entry.
    public var webAddress: String?
    public init(brandOff: Bool? = nil, voice: String? = nil, musicMood: String? = nil, musicTrack: String? = nil, pace: String? = nil, scriptMode: String? = nil, webAddress: String? = nil) {
        self.brandOff = brandOff; self.voice = voice; self.musicMood = musicMood; self.musicTrack = musicTrack; self.pace = pace; self.scriptMode = scriptMode; self.webAddress = webAddress
    }
    public var isEmpty: Bool { self == CreateExtras() }

    /// The top-level fields of `generate` (and of the quote, except the brand, which never changes a price).
    public func fields(includeBrand: Bool = true) -> [String: Any] {
        var f: [String: Any] = [:]
        if includeBrand, brandOff == true { f["brand"] = false }
        if let voice { f["voice"] = voice }
        if let musicMood { f["music_mood"] = musicMood }
        if let musicTrack { f["music_track"] = musicTrack }
        if let pace { f["pace"] = pace }
        if let scriptMode { f["script_mode"] = scriptMode }
        if let webAddress { f["web_address"] = webAddress }
        return f
    }

    /// Builds the send-ready extras from the form's choices and what the server offers now.
    public static func make(sound: SoundChoice, soundCaps: SoundCaps?, language: String, musicOff: Bool, brandOn: Bool, brandCaps: BrandCaps?, script: ScriptAnswer, webAddress: String?) -> CreateExtras? {
        let s = SoundRules.request(sound, caps: soundCaps, language: language, musicOff: musicOff)
        let e = CreateExtras(brandOff: brandCaps?.exists == true && !brandOn ? true : nil, voice: s["voice"], musicMood: s["music_mood"], musicTrack: s["music_track"], pace: s["pace"],
                             scriptMode: script == .auto ? nil : script.rawValue, webAddress: webAddress)
        return e.isEmpty ? nil : e
    }
}
