import Foundation

// "Make another" (docs/MAKE_ANOTHER.md section 7, W2.3 / W3.2) and "Make shorts" (docs/CLIP_SHORTS.md section 8, W3.3) on iPhone. The twins of the web's `lib/makeAnother.ts` and
// `lib/clipShorts.ts`: pure rules first (tested in MakeAnotherTests), then the calls. Everything is offered only when the server says so; an older server answers nothing and the chips
// stay the shortcut (Create filled in, nothing charged until Create).

// MARK: the shortcut: GET videos/{id}/draft -> Create

public struct VideoDraft: Sendable, Equatable {
    public let prompt: String
    public let options: [String: AnyJSON]
    public let library: [LibraryPhoto]
    public let gone: Int
    public let deckUsed: Bool

    public static func parse(_ raw: Any?) -> VideoDraft? {
        guard let b = raw as? [String: Any], let prompt = b["prompt"] as? String else { return nil }
        let items: [LibraryPhoto] = ((b["library_items"] as? [Any]) ?? []).compactMap { e in
            guard let m = e as? [String: Any], let id = m["id"] as? String else { return nil }
            let video = (m["kind"] as? String) == "video"
            return LibraryPhoto(id: id, thumbURL: (m["thumb_url"] as? String).flatMap(URL.init(string:)), kind: video ? "video" : "photo", duration: video ? Quote.num(m["duration"]) : nil, hasAudio: (m["has_audio"] as? Bool) == true)
        }
        var opts: [String: AnyJSON] = [:]
        if let o = b["options"] as? [String: Any], let data = try? JSONSerialization.data(withJSONObject: o), let j = try? JSONDecoder().decode([String: AnyJSON].self, from: data) { opts = j }
        return VideoDraft(prompt: prompt, options: opts, library: items, gone: max(0, Quote.int(b["gone"]) ?? 0) + max(0, Quote.int(b["phone_photos"]) ?? 0), deckUsed: (b["deck_used"] as? Bool) == true)
    }

    /// The choices of the first video laid on the form, with the chip's change on top (the web's `draftPatch`). Anything this server no longer offers is put right by `normalize`.
    /// A voice is dropped when the language changes (a voice of the first language does not speak the new one).
    public func apply(to form: CreateForm, caps: CreateCapabilities, change: (aspect: String?, minutes: Double?, language: String?)) -> CreateForm {
        var f = form
        func s(_ k: String) -> String? { options[k]?.word }
        if let a = s("aspect") { f.aspect = a }
        if let p = s("platform") { f.platform = p }
        if let r = s("resolution") { f.setResolution(r) }
        if let l = s("language") { f.language = l }
        if case .number(let m)? = options["target_minutes"], m > 0 { f.setMinutes(m) }
        if let c = options["captions"]?.flag { f.captions = c }
        if let t = s("theme") { f.look = VideoLook(rawValue: t) }
        if let look = s("look") { f.lookChoice = LookChoice(look: look, cast: options["cast"]?.words ?? [], extras: options["extras"]?.words ?? []) }
        var v2 = f.v2
        if let ing = options["ingredients"]?.words { v2.ingredients = ing }
        if let st = s("sketch_style") { v2.sketchStyle = st }
        if s("music") == "off" { v2.musicOff = true }
        if s("motion_style") == "dynamic" { v2.motionDynamic = true }
        f.v2 = v2
        if let a = change.aspect { f.aspect = a; if let chip = PlatformChips.make(caps).first(where: { $0.aspect == a && $0.supported }) { f.platform = chip.id } }
        if let m = change.minutes { f.setMinutes(m) }
        if let l = change.language { f.language = l }
        var sound = SoundChoice()
        if let v = s("voice"), !(change.language != nil && change.language != s("language")) { sound.voice = v }
        sound.mood = s("music_mood"); sound.track = s("music_track"); sound.pace = s("pace")
        f.sound = sound
        f.normalize(caps)
        return f
    }
}

// MARK: the reuse: POST videos/quote {reuse_of} -> the offer; POST videos/generate {reuse}

public struct ReuseOption: Sendable, Equatable, Identifiable { public let id: String, label: String }
public struct ReusePart: Sendable, Equatable {
    public let credits: Int, from: String, options: [ReuseOption], minutes: Double
    public func initial(_ wanted: String) -> String? { options.contains { $0.id == wanted } ? wanted : options.first?.id }
}
public struct ReuseOffer: Sendable, Equatable {
    public enum Kind: String, Sendable { case shape, language }
    public let videoID: String
    public let seconds: Double
    public let shape: ReusePart?
    public let language: ReusePart?
    public let balance: Int
    public let unlimited: Bool
    public func part(_ k: Kind) -> ReusePart? { k == .shape ? shape : language }

    static func part(_ v: Any?) -> ReusePart? {
        guard let o = v as? [String: Any], (o["available"] as? Bool) == true, let c = Quote.num(o["credits"]), c >= 1 else { return nil }
        let opts: [ReuseOption] = ((o["options"] as? [Any]) ?? []).compactMap { e in
            guard let x = e as? [String: Any], let id = x["id"] as? String, !id.isEmpty else { return nil }
            return ReuseOption(id: id, label: (x["label"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? id)
        }
        guard !opts.isEmpty else { return nil }
        return ReusePart(credits: Int(c.rounded(.up)), from: (o["from"] as? String) ?? "", options: opts, minutes: Quote.num(o["minutes"]) ?? 1)
    }
    /// The server's offer, or nil (an older server, the knob off, anything unreadable): the chips then stay the shortcut, nothing more is said.
    public static func parse(_ raw: Any?) -> ReuseOffer? {
        guard let r = (raw as? [String: Any])?["reuse"] as? [String: Any], let id = r["video_id"] as? String else { return nil }
        let o = ReuseOffer(videoID: id, seconds: Quote.num(r["seconds"]) ?? 0, shape: part(r["shape"]), language: part(r["language"]), balance: Quote.int(r["balance"]) ?? 0, unlimited: (r["unlimited"] as? Bool) == true)
        return o.shape != nil || o.language != nil ? o : nil
    }

    /// What the shape chip offers: a Short (vertical) for a wide or square video, a landscape version for a tall one.
    public static func shapeTarget(_ fromAspect: String?) -> (aspect: String, tall: Bool) { ["9:16", "4:5"].contains(fromAspect ?? "") ? ("16:9", true) : ("9:16", false) }
    /// The language chip: the other of English and Spanish from the app's language; with an offer, the first language it offers when that one is not.
    public static func languageTarget(appLanguage: String, offer: ReuseOffer?) -> String {
        let pref = appLanguage == "es" ? "en" : "es"
        guard let l = offer?.language else { return pref }
        return l.options.contains { $0.id == pref } ? pref : l.options[0].id
    }
}

public enum StartAnswer: Sendable, Equatable {
    case started(videoIDs: [String], credits: Int, stopped: String?)
    case priceChanged(Int)
    case needsCredits(needed: Int, balance: Int)
    case gone
    case error

    public static func reuse(status: Int, body: Any?) -> StartAnswer {
        let o = body as? [String: Any]
        if (200..<300).contains(status), let id = o?["video_id"] as? String { return .started(videoIDs: [id], credits: Quote.int(o?["credits"]) ?? 0, stopped: nil) }
        return common(status, o)
    }
    public static func shorts(status: Int, body: Any?) -> StartAnswer {
        let o = body as? [String: Any]
        if (200..<300).contains(status) {
            let ids = ((o?["videos"] as? [Any]) ?? []).compactMap { ($0 as? [String: Any])?["video_id"] as? String }
            if !ids.isEmpty { return .started(videoIDs: ids, credits: Quote.int(o?["credits"]) ?? 0, stopped: (o?["stopped"] as? String).flatMap { $0.isEmpty ? nil : $0 }) }
        }
        return common(status, o)
    }
    private static func common(_ status: Int, _ o: [String: Any]?) -> StartAnswer {
        if status == 409, (o?["code"] as? String) == "price_changed", let c = Quote.num(o?["credits"]), c > 0 { return .priceChanged(Int(c.rounded(.up))) }
        if status == 402 { return .needsCredits(needed: Quote.int(o?["needed"]) ?? 0, balance: Quote.int(o?["balance"]) ?? 0) }
        if status == 409 || status == 404 { return .gone }
        return .error
    }
}

// MARK: Make shorts: POST videos/quote {shorts_of[, peek]}; POST videos/generate {shorts}

public struct ShortClip: Sendable, Equatable, Identifiable {
    public let id: String
    public let start: Double, end: Double, seconds: Double
    public let title: String, why: String
    public let hook: Double
    public let credits: Int
    public let previewT: Double?
    public init(id: String, start: Double, end: Double, seconds: Double, title: String, why: String, hook: Double, credits: Int, previewT: Double?) {
        self.id = id; self.start = start; self.end = end; self.seconds = seconds; self.title = title; self.why = why; self.hook = hook; self.credits = credits; self.previewT = previewT
    }
}
public enum ShortsOffer: Sendable, Equatable {
    case available
    case ready(clips: [ShortClip], selectCredits: Int, balance: Int, unlimited: Bool)
    case none(reason: String)

    /// nil: the knob is off, an older server, a video that cannot give shorts, anything unreadable: nothing is shown at all.
    public static func parse(_ raw: Any?) -> ShortsOffer? {
        guard let s = (raw as? [String: Any])?["shorts"] as? [String: Any], let vid = s["video_id"] as? String, !vid.isEmpty else { return nil }
        switch s["status"] as? String {
        case "available": return .available
        case "none": return .none(reason: (s["reason"] as? String) ?? "not_found")
        case "ready":
            let clips: [ShortClip] = ((s["clips"] as? [Any]) ?? []).compactMap { e in
                guard let v = e as? [String: Any], let id = v["id"] as? String, id.hasPrefix("c"), id.dropFirst().allSatisfy(\.isNumber), id.count > 1,
                      let st = Quote.num(v["start_s"]), let en = Quote.num(v["end_s"]), en > st, let cr = Quote.num(v["credits"]), cr >= 1,
                      let title = (v["title"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines), !title.isEmpty else { return nil }
                let p = Quote.num(v["preview_t"])
                return ShortClip(id: id, start: st, end: en, seconds: Quote.num(v["seconds"]) ?? ((en - st) * 100).rounded() / 100, title: title, why: ((v["why"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines),
                                 hook: max(0, min(100, Quote.num(v["hook"]) ?? 0)), credits: Int(cr.rounded(.up)), previewT: p.flatMap { $0 >= 0 ? $0 : nil })
            }
            if clips.isEmpty { return .none(reason: "not_found") }
            return .ready(clips: clips, selectCredits: max(0, Int((Quote.num(s["select_credits"]) ?? 0).rounded(.up))), balance: Quote.int(s["balance"]) ?? 0, unlimited: (s["unlimited"] as? Bool) == true)
        default: return nil
        }
    }
    public var offered: Bool { if case .none = self { false } else { true } }
}

public enum ShortsRules {
    public static let maxDefaultTicked = 2
    /// The first ticks: the strong moments (hook 70 or more) in the server's order, at most two; at least the first. Never all five (each is paid).
    public static func defaultTicked(_ clips: [ShortClip]) -> [String] {
        let strong = clips.filter { $0.hook >= 70 }.prefix(maxDefaultTicked).map(\.id)
        return strong.isEmpty ? Array(clips.prefix(1).map(\.id)) : Array(strong)
    }
    /// The ticked clips' credits plus the selection's once (0 when nothing is ticked): exactly the server's price.
    public static func total(_ clips: [ShortClip], selectCredits: Int, ticked: Set<String>) -> Int {
        let chosen = clips.filter { ticked.contains($0.id) }
        return chosen.isEmpty ? 0 : chosen.reduce(0) { $0 + $1.credits } + selectCredits
    }
    public static func ordered(_ clips: [ShortClip], ticked: Set<String>) -> [String] { clips.filter { ticked.contains($0.id) }.map(\.id) }
    /// 0:42, 12:03
    public static func clock(_ seconds: Double) -> String { let s = max(0, Int(seconds.rounded())); return String(format: "%d:%02d", s / 60, s % 60) }
    public static func body(from: String, clips: [String], captions: Bool, titleCard: Bool, credits: Int, requestID: String) -> [String: Any] {
        ["shorts": ["from": from, "clips": clips, "captions": captions, "title_card": titleCard] as [String: Any], "credits": credits, "client_request_id": requestID]
    }
}

public enum ReuseRules {
    public static func body(from: String, kind: ReuseOffer.Kind, to: String, credits: Int, requestID: String) -> [String: Any] {
        var r: [String: Any] = ["from": from, "kind": kind.rawValue]
        r[kind == .shape ? "aspect" : "language"] = to
        return ["reuse": r, "credits": credits, "client_request_id": requestID]
    }
}

// MARK: calls

public protocol MakeAnotherServing: Sendable {
    func videoDraft(_ id: String) async -> VideoDraft?
    func reuseOffer(_ id: String) async -> ReuseOffer?
    func startReuse(_ body: [String: Any]) async -> StartAnswer
    func shortsOffer(_ id: String, peek: Bool) async throws -> ShortsOffer?
    func makeShorts(_ body: [String: Any]) async -> StartAnswer
}

extension APIClient: MakeAnotherServing {
    private func json(_ method: String, _ path: [String], _ body: [String: Any]? = nil) async throws -> (Int, Any?) {
        let data = try body.map { try JSONSerialization.data(withJSONObject: $0) }
        let (out, http) = try await perform(method, path, body: data)
        return (http.statusCode, try? JSONSerialization.jsonObject(with: out))
    }
    public func videoDraft(_ id: String) async -> VideoDraft? {
        guard let (st, b) = try? await json("GET", ["videos", id, "draft"]), st == 200 else { return nil }
        return VideoDraft.parse(b)
    }
    public func reuseOffer(_ id: String) async -> ReuseOffer? {
        guard let (st, b) = try? await json("POST", ["videos", "quote"], ["reuse_of": id]), st == 200 else { return nil }
        return ReuseOffer.parse(b)
    }
    public func startReuse(_ body: [String: Any]) async -> StartAnswer {
        guard let (st, b) = try? await json("POST", ["videos", "generate"], body) else { return .error }
        return StartAnswer.reuse(status: st, body: b)
    }
    /// Peek: no model call. Without `peek`: the first ask makes ONE selection call (kept on the row). Throws on a network failure (the sheet's error state).
    public func shortsOffer(_ id: String, peek: Bool) async throws -> ShortsOffer? {
        var b: [String: Any] = ["shorts_of": id]
        if peek { b["peek"] = true }
        let (st, out) = try await json("POST", ["videos", "quote"], b)
        guard st == 200 else { if st >= 500 { throw APIError.server }; return nil }
        return ShortsOffer.parse(out)
    }
    public func makeShorts(_ body: [String: Any]) async -> StartAnswer {
        guard let (st, b) = try? await json("POST", ["videos", "generate"], body) else { return .error }
        return StartAnswer.shorts(status: st, body: b)
    }
}
