import Foundation

// Templates on iPhone (R387, docs/TEMPLATES_R387.md, docs/TEMPLATES_ADD_IN_5_MINUTES.md): the twin of Android's core/Templates.kt and the web's lib/templates.ts, rule for rule.
// A template is DATA from `capabilities.templates` (items with slots, settings, changeable, scaffold, keywords, preview, experimental). Nothing about a template is hard-coded here: the app draws the
// gallery from the list, lays a template's settings into the Create form (SOFT), tracks which settings the PERSON changed afterwards (`touched`, HARD) and sends `template: {id, version, touched}`
// plus ONLY the touched settings as ordinary top-level fields (the server fills the rest and answers 400 `template_untouched_value` for an untouched one).
// Pure Swift (no UI, no network, no clock), so every rule runs in `swift test`. With templates off (`enabled` false, no items, or the Create v2 sheet off) nothing here is used and every request is byte
// for byte what it was (`TemplateRules.shape` with no template returns the same body).

// MARK: capabilities.templates

/// One slot of a template: what must be attached or typed. `kind`: video_own | photos_clips | deck | text | number (anything else is kept but never blocks).
public struct TplSlot: Sendable, Equatable {
    public var id: String, kind: String
    public var required: Bool
    public var label: String
    public var min: Int?, max: Int?, maxChars: Int?
    public init(id: String, kind: String, required: Bool, label: String, min: Int? = nil, max: Int? = nil, maxChars: Int? = nil) { self.id = id; self.kind = kind; self.required = required; self.label = label; self.min = min; self.max = max; self.maxChars = maxChars }
}

/// `image` and `loop` are https addresses only; `placeholder`: the server has no real preview yet (the app draws its own art).
public struct TplPreview: Sendable, Equatable {
    public var image: String?, loop: String?
    public var placeholder: Bool
    public init(image: String? = nil, loop: String? = nil, placeholder: Bool = true) { self.image = image; self.loop = loop; self.placeholder = placeholder }
}

public struct TplItem: Sendable, Equatable, Identifiable {
    public var id: String
    public var version: Int, order: Int
    public var name: String, promise: String
    public var gated: Bool, experimental: Bool
    public var slots: [TplSlot]
    public var settings: [String: AnyJSON]
    public var changeable: [String]
    public var scaffold: String
    public var keywords: [String]
    public var preview: TplPreview
    public init(id: String, version: Int, order: Int = 0, name: String, promise: String = "", gated: Bool = false, experimental: Bool = false, slots: [TplSlot] = [], settings: [String: AnyJSON] = [:], changeable: [String] = [], scaffold: String = "", keywords: [String] = [], preview: TplPreview = TplPreview()) {
        self.id = id; self.version = version; self.order = order; self.name = name; self.promise = promise; self.gated = gated; self.experimental = experimental; self.slots = slots; self.settings = settings; self.changeable = changeable; self.scaffold = scaffold; self.keywords = keywords; self.preview = preview
    }
    public func text(_ name: String) -> String? { if case .string(let s)? = settings[name] { return s }; return nil }
    public func flag(_ name: String) -> Bool? { if case .bool(let b)? = settings[name] { return b }; return nil }
    public func list(_ name: String) -> [String]? { if case .array(let a)? = settings[name] { return a.compactMap { if case .string(let s) = $0 { return s }; return nil } }; return nil }
    /// The setting names the template governs (a stable order).
    public var governs: [String] { settings.keys.sorted() }
}

public struct TemplatesCaps: Sendable, Equatable {
    public var items: [TplItem]
    public init(items: [TplItem]) { self.items = items }
    public func find(_ id: String?) -> TplItem? { id.flatMap { i in items.first { $0.id == i } } }
}

public enum TemplateParse {
    private static func httpsURL(_ v: String?) -> String? {
        guard let v, v.hasPrefix("https://"), v.count > 8, !v.contains(where: { $0.isWhitespace || "\"'<>".contains($0) }) else { return nil }
        return v
    }
    private static func obj(_ j: AnyJSON?) -> [String: AnyJSON]? { if case .object(let o)? = j { return o }; return nil }
    private static func arr(_ j: AnyJSON?) -> [AnyJSON]? { if case .array(let a)? = j { return a }; return nil }
    private static func str(_ j: AnyJSON?) -> String? { if case .string(let s)? = j { return s }; return nil }
    private static func nonBlank(_ j: AnyJSON?) -> String? { str(j).flatMap { $0.trimmingCharacters(in: .whitespaces).isEmpty ? nil : $0 } }
    private static func int(_ j: AnyJSON?) -> Int? { if case .number(let n)? = j, n.isFinite, abs(n) < 1e9 { return Int(n.rounded(.down)) }; return nil }
    private static func bool(_ j: AnyJSON?) -> Bool? { if case .bool(let b)? = j { return b }; return nil }
    private static func words(_ j: AnyJSON?) -> [String] { (arr(j) ?? []).compactMap { str($0) } }

    private static func item(_ r: [String: AnyJSON]) -> TplItem? {
        guard let id = nonBlank(r["id"]), let version = int(r["version"]), let name = nonBlank(r["name"]), let settings = obj(r["settings"]) else { return nil }
        let slots: [TplSlot] = (arr(r["slots"]) ?? []).compactMap { e in
            guard let s = obj(e), let sid = nonBlank(s["id"]), let kind = nonBlank(s["kind"]) else { return nil }
            return TplSlot(id: sid, kind: kind, required: bool(s["required"]) == true, label: nonBlank(s["label"]) ?? sid, min: int(s["min"]), max: int(s["max"]), maxChars: int(s["max_chars"]))
        }
        let pv = obj(r["preview"])
        let image = httpsURL(str(pv?["image"])), loop = httpsURL(str(pv?["loop"]))
        // `keywords_all` {en, es} (R402) when present, else the request-locale list: the lexical match reads both languages
        let all = obj(r["keywords_all"]).map { words($0["en"]) + words($0["es"]) }.flatMap { $0.isEmpty ? nil : $0 }
        return TplItem(id: id, version: version, order: int(r["order"]) ?? 0, name: name, promise: str(r["promise"]) ?? "", gated: bool(r["gated"]) == true, experimental: bool(r["experimental"]) == true,
                       slots: slots, settings: settings, changeable: Array(words(r["changeable"]).filter { settings[$0] != nil }.prefix(3)), scaffold: str(r["scaffold"]) ?? "", keywords: all ?? words(r["keywords"]),
                       preview: TplPreview(image: image, loop: loop, placeholder: bool(pv?["placeholder"]) == true || (image == nil && loop == nil)))
    }

    /// `capabilities.templates`, read leniently. Anything but `enabled: true` with at least one usable item is "not offered" (nil), so a server with the knob off changes nothing in the app.
    public static func fromJSON(_ raw: AnyJSON?) -> TemplatesCaps? {
        guard let raw = obj(raw), bool(raw["enabled"]) == true, let list = arr(raw["items"]) else { return nil }
        var seen = Set<String>()
        let items = list.compactMap { obj($0).flatMap(item) }.filter { seen.insert($0.id).inserted }.enumerated().sorted { ($0.element.order, $0.offset) < ($1.element.order, $1.offset) }.map(\.element)
        return items.isEmpty ? nil : TemplatesCaps(items: items)
    }
}

// MARK: what the request carries

/// The template of a Create in progress: `touched` holds the settings the PERSON changed (HARD); `governs` the setting names of the template (so a body can be shaped without the catalog).
public struct TemplateChoice: Sendable, Equatable, Codable {
    public var id: String
    public var version: Int
    public var touched: [String]
    public var governs: [String]
    public init(id: String, version: Int, touched: [String] = [], governs: [String] = []) { self.id = id; self.version = version; self.touched = touched; self.governs = governs }
    public static func of(_ item: TplItem) -> TemplateChoice { TemplateChoice(id: item.id, version: item.version, touched: [], governs: item.governs) }

    public func touch(_ names: [String]) -> TemplateChoice {
        let add = names.filter { governs.contains($0) && !touched.contains($0) }
        if add.isEmpty { return self }
        var c = self; c.touched = Array(Set(touched + add)).sorted(); return c
    }
    public func untouched() -> TemplateChoice { var c = self; c.touched = []; return c }

    /// `template: {id, version, touched}`: only names the template governs, sorted, no repeats.
    public var json: [String: Any] { ["id": id, "version": version, "touched": Array(Set(touched.filter { governs.contains($0) })).sorted()] }
}

/// The typed values of the governed settings as the options hold them (what Create would send for them, defaults omitted). The quote, the request check and Create all take the touched ones from here, so
/// their bodies agree and the price token bound to the quote equals Create's.
public struct TemplateFields: Sendable, Equatable {
    public var look: String?
    public var ingredients: [String]?
    public var sketchStyle: String?
    public var layout: String?
    public var cutout: String?
    public var voicePolish: Bool
    public var music: String?
    public var aspect: String
    public var captionsOff: Bool
    public var ownMediaOnly: Bool?
    public var length: Double
    public var auto: Bool
    public init(look: String? = nil, ingredients: [String]? = nil, sketchStyle: String? = nil, layout: String? = nil, cutout: String? = nil, voicePolish: Bool = false, music: String? = nil, aspect: String = "16:9", captionsOff: Bool = false, ownMediaOnly: Bool? = nil, length: Double = CreateOptions.defaultMinutes, auto: Bool = false) {
        self.look = look; self.ingredients = ingredients; self.sketchStyle = sketchStyle; self.layout = layout; self.cutout = cutout; self.voicePolish = voicePolish; self.music = music; self.aspect = aspect; self.captionsOff = captionsOff; self.ownMediaOnly = ownMediaOnly; self.length = length; self.auto = auto
    }
    /// `hasMedia`: something of the person's own is in the request (`own_media_only` travels only then, as in Create).
    public init(_ o: CreateOptions, hasMedia: Bool) {
        let f = o.v2?.fields() ?? [:]
        self.init(look: o.lookChoice.requestLook, ingredients: f["ingredients"] as? [String], sketchStyle: f["sketch_style"] as? String, layout: f["layout"] as? String, cutout: f["cutout"] as? String, voicePolish: f["voice_polish"] != nil,
                  music: f["music"] as? String, aspect: o.aspect, captionsOff: !o.captions, ownMediaOnly: hasMedia ? o.ownMediaOnly : nil, length: o.minutes, auto: o.autoLength == true)
    }
    public var json: [String: Any] {
        var f: [String: Any] = ["aspect": aspect, "target_minutes": auto ? "auto" : (length.isFinite ? length : CreateOptions.defaultMinutes)]
        if let look { f["look"] = look }
        if let ingredients { f["ingredients"] = ingredients }
        if let sketchStyle { f["sketch_style"] = sketchStyle }
        if let layout { f["layout"] = layout }
        if let cutout { f["cutout"] = cutout }
        if voicePolish { f["voice_polish"] = "on" }
        if let music { f["music"] = music }
        if captionsOff { f["captions"] = false }
        if let ownMediaOnly { f["own_media_only"] = ownMediaOnly }
        return f
    }
}

public enum TemplateRules {
    /// setting name -> the top-level request field(s) it fills (the server's ACTIVE table, common/templates.py).
    public static let fieldsOf: [String: [String]] = [
        "look": ["look"], "ingredients": ["ingredients"], "sketch_style": ["sketch_style"], "layout": ["layout"], "cutout": ["cutout"],
        "voice_polish": ["voice_polish"], "aspect": ["aspect"], "length": ["target_minutes"], "music": ["music"], "captions": ["captions"], "own_media_only": ["own_media_only"],
    ]

    private static func governedFields(_ governs: [String]) -> Set<String> { Set(governs.flatMap { fieldsOf[$0] ?? [] }) }

    /// The body as the server wants it for a template: every field of a governed setting is taken out of `body` (the server fills an UNTOUCHED one; sending it is a 400), the touched ones are put back from
    /// `fields` (the one canonical reading of the options), and, when `withTemplate`, `template` is added. With no template it returns `body` itself.
    /// A touched setting with no value in `fields` is "the plain default": nothing is sent for it and the server drops the template's value.
    public static func shape(_ body: [String: Any], _ choice: TemplateChoice?, fields: TemplateFields, withTemplate: Bool = true) -> [String: Any] {
        guard let choice else { return body }
        let hard = Set(choice.touched.filter { choice.governs.contains($0) })
        let all = governedFields(choice.governs)
        let keep = Set(hard.flatMap { fieldsOf[$0] ?? [] })
        var out = body.filter { !all.contains($0.key) }
        for (k, v) in fields.json where keep.contains(k) { out[k] = v }
        if withTemplate { out["template"] = choice.json }
        return out
    }

    // MARK: which settings the person changed (compared with the form before the change; the template's own application never counts)

    /// The governed settings that differ between `old` and `new`. A length counts only when the PERSON picked it (a length the platform chip or the deck moved is not a choice).
    public static func changed(_ old: CreateForm, _ new: CreateForm) -> [String] {
        var out: [String] = []
        if old.lookChoice.look != new.lookChoice.look { out.append("look") }
        if old.v2.ingredients != new.v2.ingredients { out.append("ingredients") }
        if old.v2.sketchStyle != new.v2.sketchStyle { out.append("sketch_style") }
        if old.v2.split != new.v2.split { out.append("layout") }
        if old.v2.cutout != new.v2.cutout { out.append("cutout") }
        if old.v2.polish != new.v2.polish { out.append("voice_polish") }
        if old.aspect != new.aspect { out.append("aspect") }
        if old.v2.musicOff != new.v2.musicOff { out.append("music") }
        if old.captions != new.captions { out.append("captions") }
        let pickedLength = (!old.lengthTouched && new.lengthTouched) || (new.lengthTouched && old.minutes != new.minutes) || (new.autoPick != nil && old.autoPick != new.autoPick)
        if pickedLength { out.append("length") }
        return out
    }

    // MARK: applying a template: its values become the Create state (so the chip and the sheet show them)

    /// The look a template starts with (look, ingredients and sketch style), kept only if this server lists it; nil: the template does not set a look (the person's own stays).
    public static func lookFor(_ item: TplItem, picker: LookCapabilities?, v2: V2Caps) -> (choice: LookChoice, ingredients: [String]?)? {
        let look = item.text("look"), ing = item.list("ingredients"), style = item.text("sketch_style")
        if look == nil && ing == nil && style == nil { return nil }
        let choice = LookChoice(look: look ?? LookChoice.auto)
        if let picker, choice.look != LookChoice.auto, picker.option(choice.look) == nil { return nil }       // a look this server does not list: leave the person's own
        let ok = ing?.filter { id in V2Rules.all.contains(id) && v2.ingredients?.option(id)?.available != false }
        return (choice, (ok?.isEmpty ?? true) ? nil : ok)
    }

    /// `form` with the template's values laid in. Length is NOT applied (the chip says the template's length until the person picks one; untouched, it is never sent).
    public static func apply(_ item: TplItem, to form: CreateForm, caps: CreateCapabilities) -> CreateForm {
        var f = form
        if let (choice, ing) = lookFor(item, picker: caps.looks, v2: caps.v2) {
            f.lookChoice = choice; f.v2.ingredients = ing; f.v2.sketchStyle = item.text("sketch_style")
        }
        if let a = item.text("aspect"), caps.readyAspects.contains(where: { $0.id == a }) { f.platform = "other"; f.aspect = a }
        if let c = item.flag("captions") { f.captions = c }
        if let l = item.text("layout") { f.v2.split = l == "split" }
        if let c = item.text("cutout"), V2Rules.cutouts.contains(c) { f.v2.cutout = c }
        if let p = item.text("voice_polish") { f.v2.polish = p == "on"; if p != "on" { f.v2.tighten = false } }
        if let m = item.text("music"), m == "auto" || m == "off" { f.v2.musicOff = m == "off" }
        f.template = TemplateChoice.of(item)
        return f
    }

    // MARK: the chip and the detail rows

    public enum Length: Sendable, Equatable {
        case recording, media, deck, auto
        /// "30 s", "1 min": the number and unit as the catalog wrote them.
        case about(String)
    }

    public static func length(_ value: String?) -> Length {
        switch value {
        case "recording": return .recording
        case "auto_by_media": return .media
        case "deck_suggested": return .deck
        default:
            guard let v = value, let m = v.wholeMatch(of: /(\d+(?:\.\d+)?) ?(s|min)/) else { return .auto }
            return .about("\(m.1) \(m.2)")
        }
    }

    /// One "It sets" row of the detail. `value` is a token the UI turns into words: look:sketchboard|real|cartoon|auto, style neon|paper|night, own_media, split, person|key|off, polished, aspect:<id>, on|off.
    public struct SettingRow: Sendable, Equatable {
        public var field: String, value: String
        public var style: String?
        public var length: Length?
        public init(field: String, value: String, style: String? = nil, length: Length? = nil) { self.field = field; self.value = value; self.style = style; self.length = length }
    }

    /// The "It sets" rows: a label and a value per setting a person would recognise. Settings with no plain words are left out.
    public static func rows(_ item: TplItem) -> [SettingRow] {
        var rows: [SettingRow] = []
        if item.text("look") != nil || item.text("sketch_style") != nil {
            let base: String
            switch item.text("look") { case "whiteboard": base = "sketchboard"; case "real": base = "real"; case "cartoon": base = "cartoon"; default: base = "auto" }
            let style = item.text("sketch_style").flatMap { ["neon", "paper", "night"].contains($0) ? $0 : nil }
            rows.append(SettingRow(field: "look", value: base, style: style))
        }
        if item.flag("own_media_only") == true { rows.append(SettingRow(field: "own_media_only", value: "own_media")) }
        if let l = item.text("layout") { rows.append(SettingRow(field: "layout", value: l == "split" ? "split" : "auto")) }
        if let c = item.text("cutout") { rows.append(SettingRow(field: "cutout", value: c == "person" ? "person" : c == "key" ? "key" : "off")) }
        if item.text("voice_polish") == "on" { rows.append(SettingRow(field: "voice_polish", value: "polished")) }
        if let a = item.text("aspect") { rows.append(SettingRow(field: "aspect", value: "aspect:\(a)")) }
        if item.settings["length"] != nil { rows.append(SettingRow(field: "length", value: "length", length: length(item.text("length")))) }
        if let m = item.text("music") { rows.append(SettingRow(field: "music", value: m == "off" ? "off" : "auto")) }
        if let c = item.flag("captions") { rows.append(SettingRow(field: "captions", value: c ? "on" : "off")) }
        return rows
    }

    /// R411: what the template will use for sound and background, as tokens (the same reading as the web `soundLine`): `musicOff`, and `background` one of `neon`, `night`, `paper` (a sketch look names its board),
    /// `own` (the real look) or `auto` (chosen for the video).
    public struct SoundLine: Sendable, Equatable { public var musicOff: Bool; public var background: String }

    public static func soundLine(_ item: TplItem) -> SoundLine {
        let s = item.settings
        var board = item.text("look") == "whiteboard" || s["sketch_style"] != nil
        if case .array(let ing)? = s["ingredients"], ing.contains(where: { if case .string("sketch") = $0 { true } else { false } }) { board = true }
        let bg: String
        if board { switch item.text("sketch_style") { case "neon": bg = "neon"; case "night": bg = "night"; default: bg = "paper" } }
        else { bg = item.text("look") == "real" ? "own" : "auto" }
        return SoundLine(musicOff: item.text("music") == "off", background: bg)
    }

    /// "Music: Off · Background: Black with neon drawings", in the app's words (strings tpl.sound_line, tpl.val.music_auto, tpl.bg.*).
    public static func soundText(_ item: TplItem) -> String {
        let l = soundLine(item)
        let music = l.musicOff ? tr("tpl.val_off") : tr("tpl.val_music_auto")
        let bg: String
        switch l.background { case "neon": bg = tr("tpl.bg_neon"); case "night": bg = tr("tpl.bg_night"); case "paper": bg = tr("tpl.bg_paper"); case "own": bg = tr("tpl.bg_own"); default: bg = tr("tpl.bg_auto") }
        return tr("tpl.sound_line", music, bg)
    }

    /// The settings sheet section a "Change this" row opens.
    public static func sectionOf(_ field: String) -> String {
        switch field {
        case "cutout", "layout", "voice_polish": "recording"
        case "aspect", "length": "size"
        case "music": "sound"
        case "captions": "extras"
        default: "look"
        }
    }

    // MARK: the scaffold: editable [placeholders]

    public static func placeholders(of scaffold: String) -> [String] {
        var seen: [String] = []
        for m in scaffold.matches(of: /\[[^\[\]\n]{1,60}\]/) { let s = String(m.0); if !seen.contains(s) { seen.append(s) } }
        return seen
    }
    /// The first placeholder of the scaffold that is still in the text (a bracket the person typed themselves never counts).
    public static func unreplaced(text: String, scaffold: String) -> String? { placeholders(of: scaffold).first { text.contains($0) } }

    public struct Inserted: Sendable, Equatable { public var text: String; public var inserted: String?
        public init(text: String, inserted: String?) { self.text = text; self.inserted = inserted } }
    /// Choosing a template: the scaffold fills an EMPTY prompt (never overwrites what was typed); a prompt that still holds the previous template's untouched scaffold is replaced.
    public static func scaffoldInsert(text: String, scaffold: String, previous: String?) -> Inserted {
        if scaffold.isEmpty { return Inserted(text: text, inserted: nil) }
        if text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || (previous != nil && text == previous) { return Inserted(text: scaffold, inserted: scaffold) }
        return Inserted(text: text, inserted: nil)
    }
    /// Removing a template takes out the scaffold it inserted, but only while it is untouched.
    public static func scaffoldRemove(text: String, inserted: String?) -> String { inserted != nil && text == inserted ? "" : text }

    // MARK: what is still missing (blocks Create inline, never a modal)

    public struct AttachCounts: Sendable, Equatable {
        public var photos: Int, videos: Int, total: Int
        public var deck: Bool
        public var text: String
        public init(photos: Int, videos: Int, total: Int, deck: Bool, text: String) { self.photos = photos; self.videos = videos; self.total = total; self.deck = deck; self.text = text }
    }
    public enum Block: Sendable, Equatable {
        case slot(TplSlot, have: Int, need: Int)
        case placeholder(String)
    }

    /// The first unmet required slot (a video, photos and clips, a presentation, a required text), then the first unreplaced placeholder; nil: nothing stands in the way.
    public static func block(_ item: TplItem, _ c: AttachCounts) -> Block? {
        for slot in item.slots where slot.required {
            let need = Swift.max(slot.min ?? 1, 1)
            let have: Int
            switch slot.kind {
            case "video_own": have = c.videos
            case "photos_clips": have = c.total
            case "deck": have = c.deck ? 1 : 0
            case "text": have = c.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? 0 : 1
            default: continue
            }
            if have < need { return .slot(slot, have: have, need: need) }
        }
        return unreplaced(text: c.text, scaffold: item.scaffold).map { .placeholder($0) }
    }

    /// The attach slots still empty (they become dashed "add" tiles in the tray).
    public static func emptySlots(_ item: TplItem, _ c: AttachCounts) -> [TplSlot] {
        item.slots.filter { s in
            s.required && ((s.kind == "video_own" && c.videos < 1) || (s.kind == "photos_clips" && c.total < Swift.max(s.min ?? 1, 1)) || (s.kind == "deck" && !c.deck))
        }
    }

    // MARK: the server's answers: notes, suggestion, errors

    public struct Note: Sendable, Equatable { public var key: String, text: String; public var fields: [String]
        public init(key: String, text: String, fields: [String] = []) { self.key = key; self.text = text; self.fields = fields } }
    public struct Answer: Sendable, Equatable {
        public var id: String
        public var notes: [Note]
        public var adaptation: String?
        /// One quiet line (the first note; the server sends few).
        public var line: String? { notes.first?.text }
    }

    /// `template` in a quote, brief or Create answer: {id, version, touched, experimental, notes[], adaptation}.
    public static func answer(_ raw: Any?) -> Answer? {
        guard let r = raw as? [String: Any], let id = r["id"] as? String, !id.trimmingCharacters(in: .whitespaces).isEmpty else { return nil }
        var notes: [Note] = []
        for e in (r["notes"] as? [Any]) ?? [] {
            guard let n = e as? [String: Any], let t = n["text"] as? String else { continue }
            let text = t.trimmingCharacters(in: .whitespacesAndNewlines)
            if text.isEmpty { continue }
            notes.append(Note(key: (n["key"] as? String) ?? "", text: String(text.prefix(300)), fields: ((n["fields"] as? [Any]) ?? []).compactMap { $0 as? String }))
        }
        return Answer(id: id, notes: notes, adaptation: r["adaptation"] as? String)
    }

    public struct Suggestion: Sendable, Equatable { public var template: String, rule: String, line: String
        public init(template: String, rule: String, line: String) { self.template = template; self.rule = rule; self.line = line } }
    /// `template_suggestion` of a quote: {template, rule, line} (the line is already in the app's language).
    public static func suggestion(_ raw: Any?) -> Suggestion? {
        guard let r = raw as? [String: Any], let t = r["template"] as? String, !t.trimmingCharacters(in: .whitespaces).isEmpty, let l = r["line"] as? String else { return nil }
        let line = l.trimmingCharacters(in: .whitespacesAndNewlines)
        if line.isEmpty { return nil }
        return Suggestion(template: t, rule: (r["rule"] as? String) ?? "", line: line)
    }

    public static let errors = ["template_invalid", "template_unknown", "template_version_old", "template_touched_invalid", "template_untouched_value", "template_slot_missing", "template_slot_too_many", "template_slot_kind"]
    public static func isError(_ code: String?) -> Bool { code.map { errors.contains($0) } ?? false }
    /// A slot error keeps the template (the person adds what is missing); every other template error means the choice cannot be used as it is: the template is dropped and the person starts again from the gallery.
    public static func clearsTemplate(_ code: String?) -> Bool { isError(code) && !["template_slot_missing", "template_slot_too_many", "template_slot_kind"].contains(code!) }

    // MARK: suggestions (a port of common/template_suggest.py: same rules, same vectors)

    public struct Video: Sendable, Equatable { public var durationS: Double; public var hasSpeech: Bool?
        public init(_ durationS: Double, _ hasSpeech: Bool?) { self.durationS = durationS; self.hasSpeech = hasSpeech } }
    public struct Facts: Sendable, Equatable {
        public var photos: Int, decks: Int
        public var videos: [Video]
        public init(photos: Int = 0, decks: Int = 0, videos: [Video] = []) { self.photos = photos; self.decks = decks; self.videos = videos }
    }
    public struct SuggestOpts: Sendable, Equatable {
        public var available: [String]?
        public var chosen: String?
        public var touched: Bool
        public var dismissed: [String]
        public var uploading: Bool
        public init(available: [String]? = nil, chosen: String? = nil, touched: Bool = false, dismissed: [String] = [], uploading: Bool = false) { self.available = available; self.chosen = chosen; self.touched = touched; self.dismissed = dismissed; self.uploading = uploading }
    }
    public struct Suggested: Sendable, Equatable { public var template: String, rule: String }

    public static let minWordsT1 = 4
    public static let minScore = 3.0
    public static let minMargin = 1.5
    public static let videoMinS = 15.0
    public static let videoMaxS = 600.0
    public static let familyMin = 8
    public static let familyMax = 500
    public static let familyMinPhotos = 5
    public static let speechVideosMax = 2
    private static let ruleTemplate = ["A1": "slides", "A2": "lightboard", "A3": "family_trip"]

    /// Lowercase, no accents, no punctuation, single spaces.
    public static func normalise(_ text: String?) -> String {
        let folded = (text ?? "").lowercased().folding(options: .diacriticInsensitive, locale: nil)
        let cleaned = String(folded.map { ($0.isASCII && ($0.isLetter || $0.isNumber)) ? $0 : " " })
        return cleaned.split(separator: " ").joined(separator: " ")
    }

    /// 1 per single-word keyword hit, 2 per phrase hit. A keyword of 5+ letters matches a word that STARTS with it; a shorter one must be the whole word.
    public static func lexicalScores(_ prompt: String, _ items: [TplItem], ids: Set<String>? = nil) -> [(id: String, score: Double)] {
        let text = normalise(prompt)
        let words = text.split(separator: " ").map(String.init)
        var out: [(String, Double)] = []
        for it in items {
            if let ids, !ids.contains(it.id) { continue }
            var seen = Set<String>(); var score = 0.0
            for kw in it.keywords {
                let k = normalise(kw)
                if k.isEmpty || seen.contains(k) { continue }
                let hit: Bool, pts: Double
                if k.contains(" ") { hit = text.hasPrefix(k) || text.contains(" " + k); pts = 2 }
                else { hit = words.contains { $0 == k || (k.count >= 5 && $0.hasPrefix(k)) }; pts = 1 }
                if hit { seen.insert(k); score += pts }
            }
            out.append((it.id, score))
        }
        return out
    }

    /// Which template to suggest, pure and deterministic; never face detection (A2 uses speech, length and one video only; `hasSpeech` nil means unknown: no A2).
    public static func suggest(_ facts: Facts?, prompt: String?, items: [TplItem], opts: SuggestOpts = SuggestOpts()) -> Suggested? {
        if opts.chosen != nil || opts.touched || opts.uploading { return nil }
        let ids = Set(items.map(\.id))
        let ok = opts.available.map { a in ids.filter { a.contains($0) } } ?? ids
        let dismissed = Set(opts.dismissed)
        func allowed(_ id: String) -> Bool { ok.contains(id) && !dismissed.contains(id) }
        let photos = Swift.max(0, facts?.photos ?? 0), decks = Swift.max(0, facts?.decks ?? 0), videos = facts?.videos ?? [], total = photos + videos.count
        var match: String?
        if decks == 1 && total == 0 { match = "A1" }
        else if decks == 0 && videos.count == 1 && photos == 0 {
            let v = videos[0]
            if v.durationS >= videoMinS && v.durationS <= videoMaxS && v.hasSpeech == true { match = "A2" }
        } else if decks == 0 && (familyMin...familyMax).contains(total) && photos >= familyMinPhotos && videos.filter({ $0.hasSpeech == true }).count <= speechVideosMax { match = "A3" }
        if let match { let t = ruleTemplate[match]!; return allowed(t) ? Suggested(template: t, rule: match) : nil }      // an attachment rule decides (attachments beat words), even when its template is not offered
        let attached = decks + total > 0
        func fits(_ t: TplItem) -> Bool {
            if !attached { return true }
            for sl in t.slots where sl.required {
                let need = sl.min ?? 1
                let have: Int
                switch sl.kind { case "deck": have = decks; case "video_own": have = videos.count; case "photos_clips": have = total; default: continue }
                if have < need { return false }
            }
            return true
        }
        let cands = Set(items.filter { allowed($0.id) && fits($0) }.map(\.id))
        if normalise(prompt).split(separator: " ").count < minWordsT1 { return nil }
        let ranked = lexicalScores(prompt ?? "", items, ids: cands).sorted { $0.score != $1.score ? $0.score > $1.score : $0.id < $1.id }
        guard let top = ranked.first, top.score >= minScore else { return nil }
        let second = ranked.count > 1 ? ranked[1].score : 0
        return top.score - second < minMargin ? nil : Suggested(template: top.id, rule: "T1")
    }
}
