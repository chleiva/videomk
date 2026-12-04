import Foundation

// R252: the server quote (docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md), the iPhone twin of Android's core/Quote.kt and QuoteController.kt (R249). `POST /users/{me}/videos/quote` answers ONE price
// (`credits`), the time after the upload (`eta_seconds`), whether everything fits the chosen length (`capacity`), the plan's limits (`issues`) and a signed `price_token` Create sends back.
// With `capabilities.quote` false (an older server) nothing here is used: the price is worked out on the phone as before.

/// `capabilities.pricing`: how credits are counted. `creditScale` 1 is today's unit, 10 the x10 ledger. `quoteRequired`: the phone's own "one credit per started minute" would be wrong, so the number must come from the quote.
public struct PricingCaps: Sendable, Equatable {
    public var model: String = "v1"
    public var creditScale: Int = 1
    public var quoteRequired = false
    public var quotePath: String = "videos/quote"
    public var tokenTTLSeconds: Int = 600
    public init(model: String = "v1", creditScale: Int = 1, quoteRequired: Bool = false, quotePath: String = "videos/quote", tokenTTLSeconds: Int = 600) {
        self.model = model; self.creditScale = max(1, creditScale); self.quoteRequired = quoteRequired; self.quotePath = quotePath; self.tokenTTLSeconds = tokenTTLSeconds
    }
    init?(json o: [String: Any]?) {
        guard let o else { return nil }
        let path = (o["quote_path"] as? String)?.trimmingCharacters(in: CharacterSet(charactersIn: "/ ")) ?? ""
        self.init(model: (o["model"] as? String) ?? "v1", creditScale: Quote.int(o["credit_scale"]) ?? 1, quoteRequired: (o["quote_required"] as? Bool) ?? false,
                  quotePath: path.isEmpty ? "videos/quote" : path, tokenTTLSeconds: Quote.int(o["token_ttl_s"]) ?? 600)
    }
}

/// `capacity` of the quote: what fits a video of the chosen length. `suggestedMinutes` is the smallest standard length longer than this one where everything fits (nil: already fits, or none does).
public struct QuoteCapacity: Sendable, Equatable {
    public let fitsAll: Bool, photosFit: Int, clipsFit: Int, wouldLeaveOut: Int
    public let suggestedMinutes: Double?
    public init(fitsAll: Bool, photosFit: Int = 0, clipsFit: Int = 0, wouldLeaveOut: Int = 0, suggestedMinutes: Double? = nil) {
        self.fitsAll = fitsAll; self.photosFit = photosFit; self.clipsFit = clipsFit; self.wouldLeaveOut = wouldLeaveOut; self.suggestedMinutes = suggestedMinutes
    }
}

/// One plan limit the quote reports instead of refusing (`issues[]`: the body Create would 403 with).
public struct QuoteIssue: Sendable, Equatable {
    public let code: String, message: String
    public let plan: String?, requiresPlan: String?
    public let maxItems: Int?
    public let canUpgrade: Bool
    public init(code: String, message: String = "", plan: String? = nil, requiresPlan: String? = nil, maxItems: Int? = nil, canUpgrade: Bool = false) {
        self.code = code; self.message = message; self.plan = plan; self.requiresPlan = requiresPlan; self.maxItems = maxItems; self.canUpgrade = canUpgrade
    }
    public var isPhotoLimit: Bool { code.contains("photo") }
}

public struct QuoteLimits: Sendable, Equatable {
    public let maxTotal: Int?, plan: String?, maxMinutes: Double?
    public init(maxTotal: Int? = nil, plan: String? = nil, maxMinutes: Double? = nil) { self.maxTotal = maxTotal; self.plan = plan; self.maxMinutes = maxMinutes }
}

public struct QuoteResult: Sendable, Equatable {
    public let credits: Int
    public let balance: Int?
    public let enough: Bool?
    public let unlimited: Bool
    public let etaLowSeconds: Double?, etaHighSeconds: Double?
    public let capacity: QuoteCapacity?
    public let limits: QuoteLimits?
    public let allowed: Bool
    public let issues: [QuoteIssue]
    public let notReady: Int
    public let priceToken: String?
    public let creditScale: Int
    public let model: String?
    public let minutes: Double?
    /// R283: the length the server picked for `target_minutes: "auto"` (and why); nil for a quote of a number of minutes.
    public let auto: AutoQuote?
    /// Templates (R387): the server's notes about the template (`template.notes`) and its one suggestion (`template_suggestion`). nil when the answer has none.
    public let template: TemplateRules.Answer?
    public let templateSuggestion: TemplateRules.Suggestion?
    /// R408: the server's reading of the attached document (role, mode, pages, credits); empty when none was sent.
    public var documents: [QuoteDocument] = []

    public init(credits: Int, balance: Int? = nil, enough: Bool? = nil, unlimited: Bool = false, etaLowSeconds: Double? = nil, etaHighSeconds: Double? = nil, capacity: QuoteCapacity? = nil, limits: QuoteLimits? = nil,
                allowed: Bool = true, issues: [QuoteIssue] = [], notReady: Int = 0, priceToken: String? = nil, creditScale: Int = 1, model: String? = nil, minutes: Double? = nil, auto: AutoQuote? = nil, template: TemplateRules.Answer? = nil, templateSuggestion: TemplateRules.Suggestion? = nil) {
        self.template = template; self.templateSuggestion = templateSuggestion
        self.credits = credits; self.balance = balance; self.enough = enough; self.unlimited = unlimited; self.etaLowSeconds = etaLowSeconds; self.etaHighSeconds = etaHighSeconds; self.capacity = capacity; self.limits = limits
        self.allowed = allowed; self.issues = issues; self.notReady = notReady; self.priceToken = priceToken; self.creditScale = creditScale; self.model = model; self.minutes = minutes; self.auto = auto
    }

    /// Nil when the answer has no usable `credits` (the caller then falls back to the phone's own price). Lenient everywhere else: a missing block is absent, never an error.
    public init?(data: Data) {
        guard let o = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any], let credits = Quote.int(o["credits"]), credits >= 0 else { return nil }
        let cap = (o["capacity"] as? [String: Any]).map { c in
            QuoteCapacity(fitsAll: (c["fits_all"] as? Bool) ?? true, photosFit: Quote.int(c["photos_fit"]) ?? 0, clipsFit: Quote.int(c["clips_fit"]) ?? 0, wouldLeaveOut: Quote.int(c["would_leave_out"]) ?? 0,
                          suggestedMinutes: Quote.num(c["suggested_minutes"]).flatMap { $0 > 0 ? $0 : nil })
        }
        let lim = (o["limits"] as? [String: Any]).map { QuoteLimits(maxTotal: Quote.int($0["max_total"]), plan: $0["plan"] as? String, maxMinutes: Quote.num($0["max_minutes"])) }
        let issues: [QuoteIssue] = ((o["issues"] as? [Any]) ?? []).compactMap { e in
            guard let i = e as? [String: Any], let code = i["code"] as? String else { return nil }
            let limit = i["limit"] as? [String: Any]
            return QuoteIssue(code: code, message: (i["message"] as? String) ?? "", plan: i["plan"] as? String, requiresPlan: i["requires_plan"] as? String,
                              maxItems: Quote.int(limit?["max_items"]) ?? Quote.int(limit?["photos_per_video"]) ?? Quote.int(limit?["max"]), canUpgrade: (i["can_upgrade"] as? Bool) ?? false)
        }
        let eta = o["eta_seconds"] as? [String: Any]
        let token = (o["price_token"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        let docs = QuoteDocument.parse(o["documents"])
        self.init(credits: credits, balance: Quote.int(o["balance"]), enough: o["enough"] as? Bool, unlimited: (o["unlimited"] as? Bool) ?? false, etaLowSeconds: Quote.num(eta?["low"]), etaHighSeconds: Quote.num(eta?["high"]),
                  capacity: cap, limits: lim, allowed: (o["allowed"] as? Bool) ?? issues.isEmpty, issues: issues, notReady: (((o["attachments"] as? [String: Any])?["not_ready"]) as? [Any])?.count ?? 0,
                  priceToken: token, creditScale: max(1, Quote.int(o["credit_scale"]) ?? 1), model: o["model"] as? String, minutes: Quote.num(o["minutes"]), auto: AutoQuote(json: o["auto"] as? [String: Any]),
                  template: TemplateRules.answer(o["template"]), templateSuggestion: TemplateRules.suggestion(o["template_suggestion"]))
        self.documents = docs
    }
}

enum Quote {
    /// A real JSON boolean (true or false), not the number 0 or 1: on Apple platforms `NSNumber(1) is Bool` is true, so a plain `is Bool` check would drop credits 1, balance 0 or a length of 1.0 (R283).
    private static func isBoolean(_ v: Any?) -> Bool {
        if let n = v as? NSNumber { return CFGetTypeID(n) == CFBooleanGetTypeID() }
        return v is Bool
    }
    static func int(_ v: Any?) -> Int? {
        if let n = v as? NSNumber, !isBoolean(v) { return floorInt(n.doubleValue) }
        if let s = v as? String, let d = Double(s) { return floorInt(d) }
        return nil
    }
    /// R289: `Int(Double)` traps (ends the app) for NaN, infinity and anything beyond Int's range, and `Double("inf")` / `Double("nan")` parse. A number from the server must never be able to do that: nil instead.
    static func floorInt(_ d: Double) -> Int? {
        guard d.isFinite else { return nil }
        let f = d.rounded(.down)
        return f >= -9.0e18 && f <= 9.0e18 ? Int(f) : nil
    }
    /// The same guard for a number the phone itself rounds (a length in seconds): 0 for anything that is not a usable number.
    static func roundedInt(_ d: Double) -> Int {
        guard d.isFinite else { return 0 }
        let r = d.rounded()
        return r >= -9.0e18 && r <= 9.0e18 ? Int(r) : 0
    }
    static func num(_ v: Any?) -> Double? {
        if let n = v as? NSNumber, !isBoolean(v) { return n.doubleValue.isFinite ? n.doubleValue : nil }
        if let s = v as? String, let d = Double(s), d.isFinite { return d }
        return nil
    }
}

/// What the quote is asked: the length, the resolution, the look (for the time only) and the attachments. Items the phone has not finished uploading are DECLARED (a count of photos and the length of
/// each video); the person's My media items and the phone's READY clips go by id. Equal inputs are the same question (a change of nothing asks nothing).
public struct QuoteInputs: Sendable, Equatable {
    public var minutes: Double
    public var resolution: String
    public var style: String?
    public var libraryIDs: [String] = []
    public var libraryChoices: [String: LibraryChoice] = [:]
    public var clipIDs: [String] = []
    public var declaredPhotos = 0
    public var declaredVideos: [Double] = []
    /// R283: ask for the Auto length (`target_minutes: "auto"`); `prompt` is the request text, which can name a length ("a 2 minute video"). `minutes` is then only the fallback shown until the answer is in.
    public var auto = false
    public var prompt: String?
    /// R408: the attached document as the typed `documents` field (the server resolves its role and mode and prices its pages; the words steer the mode, so the prompt is sent with it).
    public var documents: [DocRef] = []
    /// R333: `cold_open: true` only when the toggle is on.
    public var coldOpen = false
    /// R364: the person's cut-out (`key`, `person`) and split layout (`split`): sent in the quote body and in `credits_for` so the price and its token bind to the choice. nil = not chosen.
    public var cutout: String?
    public var layout: String?
    /// R378 / R388 / R392: "Polish my voice", "Trim pauses and fillers" and "Soften skin": `"on"` only when chosen (free: no price line, but the price token binds to the choice).
    public var polish = false
    public var tighten = false
    public var soften = false
    /// R341: `motion_style: "dynamic"` (or `reduced_motion: true` instead, on a phone that reduces motion): top-level, so the price token binds to the choice (the price does not change).
    public var motionDynamic = false
    public var motionReduced = false
    /// Templates (R387): the template and the governed values as the options hold them; the body keeps the touched ones and adds `template`, so the quote expands exactly as Create will (same price token).
    public var template: TemplateChoice?
    public var templateFields: TemplateFields?
    /// Slice 7: `script_mode` (the price follows the text's own length); R475: `web_address` with its `documents` entry. nil: absent.
    public var scriptMode: String?
    public var webAddress: String?
    public init(minutes: Double, resolution: String, style: String? = nil, libraryIDs: [String] = [], libraryChoices: [String: LibraryChoice] = [:], clipIDs: [String] = [], declaredPhotos: Int = 0, declaredVideos: [Double] = [], auto: Bool = false, prompt: String? = nil, coldOpen: Bool = false) {
        self.auto = auto; self.prompt = prompt; self.coldOpen = coldOpen
        self.minutes = minutes; self.resolution = resolution; self.style = style; self.libraryIDs = libraryIDs; self.libraryChoices = libraryChoices; self.clipIDs = clipIDs; self.declaredPhotos = declaredPhotos; self.declaredVideos = declaredVideos
    }

    public var json: [String: Any] {
        var o: [String: Any] = ["target_minutes": auto ? "auto" : (minutes.isFinite ? minutes : CreateOptions.defaultMinutes), "resolution": resolution]
        if auto || !documents.isEmpty, let p = prompt?.trimmingCharacters(in: .whitespacesAndNewlines), !p.isEmpty { o["prompt"] = String(p.prefix(documents.isEmpty ? 1500 : 10_000)) }
        if !documents.isEmpty { o["documents"] = documents.map(\.json) }
        if let style { o["style"] = style }
        if let scriptMode { o["script_mode"] = scriptMode }
        if let webAddress { o["web_address"] = webAddress }
        if coldOpen { o["cold_open"] = true }
        if let cutout { o["cutout"] = cutout }
        if let layout { o["layout"] = layout }
        if polish { o["voice_polish"] = "on" }
        if polish && tighten { o["voice_polish_tighten"] = "on" }      // never without polish
        if soften { o["soften"] = "on" }
        if motionDynamic { o["motion_style"] = "dynamic" } else if motionReduced { o["reduced_motion"] = true }
        if !libraryIDs.isEmpty { o["library_media"] = LibraryMediaRequests.entries(libraryIDs, choices: libraryChoices) }
        if !clipIDs.isEmpty { o["video_assets"] = clipIDs }
        if declaredPhotos > 0 || !declaredVideos.isEmpty { o["declared"] = ["photos": declaredPhotos, "videos": declaredVideos.map { $0.isFinite ? ($0 * 10).rounded() / 10 : 0 }] as [String: Any] }
        if let template { var f = templateFields ?? TemplateFields(); f.auto = auto; f.length = minutes; return TemplateRules.shape(o, template, fields: f) }
        return o
    }
}

/// What the screen sees of the quote: the last good answer (kept while the next one is on its way), whether one is on its way, and whether the last try failed.
public struct QuoteView: Sendable, Equatable {
    public var result: QuoteResult?
    public var loading = false
    public var failed = false
    public init(result: QuoteResult? = nil, loading: Bool = false, failed: Bool = false) { self.result = result; self.loading = loading; self.failed = failed }
}

public enum QuoteRules {
    /// The request: the quote is for the options as Create would send them (`OptionsRules.forRequest` has already removed what does not apply). `pendingVideoSeconds`: phone videos still on their way
    /// (nil length counts as `usedSeconds`); each is declared at most `usedSeconds`, because the phone cuts them to that.
    public static func inputs(options: CreateOptions, libraryIDs: [String], libraryChoices: [String: LibraryChoice], readyClipIDs: [String], phonePhotos: Int, pendingVideoSeconds: [Double?], usedSeconds: Int, pendingWholeSeconds: [Double?] = []) -> QuoteInputs {
        let look = options.lookChoice.look
        let edit = options.v2?.fields() ?? [:]
        var q = QuoteInputs(minutes: options.minutes, resolution: options.resolution, style: look == LookChoice.auto ? nil : look,
                           libraryIDs: libraryIDs, libraryChoices: libraryChoices.filter { libraryIDs.contains($0.key) }, clipIDs: readyClipIDs,
                           declaredPhotos: phonePhotos, declaredVideos: pendingVideoSeconds.map { max(0, min($0 ?? Double(usedSeconds), Double(usedSeconds))) } + pendingWholeSeconds.map { max(0, $0 ?? Double(usedSeconds)) }, coldOpen: options.coldOpen == true)      // R315: a whole video still on its way is declared at its full length
        q.cutout = edit["cutout"] as? String; q.layout = edit["layout"] as? String
        q.polish = edit["voice_polish"] != nil; q.tighten = edit["voice_polish_tighten"] != nil; q.soften = edit["soften"] != nil
        q.motionDynamic = edit["motion_style"] != nil; q.motionReduced = edit["reduced_motion"] != nil
        q.scriptMode = options.extras?.scriptMode; q.webAddress = options.extras?.webAddress
        if let t = options.template {
            q.template = t
            q.templateFields = TemplateFields(options, hasMedia: !libraryIDs.isEmpty || !readyClipIDs.isEmpty || phonePhotos > 0 || !pendingVideoSeconds.isEmpty || !pendingWholeSeconds.isEmpty)
        }
        return q
    }

    /// The server's quote is the price here: `capabilities.quote` says it exists.
    public static func on(_ caps: CreateCapabilities) -> Bool { caps.quote }

    /// What the price on Create is and how it was got.
    public struct Price: Sendable, Equatable {
        public let credits: Int?
        public let fromServer: Bool
        public let pending: Bool
        public let needsRetry: Bool
        public let result: QuoteResult?
        /// Create cannot be tapped: not while a required price cannot be had.
        public var blocksCreate: Bool { needsRetry }
    }

    /// ONE price. Quote off: the phone's own number. Quote on: the server's number; while the first answer is on its way a server that needs the quote (`quoteRequired`) shows "..." and one that does not shows the
    /// local number (v1: the same number, so nothing flickers); a failed quote falls back to the local number silently, and only a required one shows the honest retry line.
    public static func price(caps: CreateCapabilities, view: QuoteView, local: Int) -> Price {
        guard on(caps) else { return Price(credits: local, fromServer: false, pending: false, needsRetry: false, result: nil) }
        let required = caps.pricing?.quoteRequired == true
        if let r = view.result, !view.failed { return Price(credits: r.credits, fromServer: true, pending: view.loading, needsRetry: false, result: r) }
        if view.failed { return required ? Price(credits: nil, fromServer: false, pending: false, needsRetry: true, result: nil) : Price(credits: local, fromServer: false, pending: false, needsRetry: false, result: nil) }
        if required { return Price(credits: nil, fromServer: false, pending: true, needsRetry: false, result: nil) }
        return Price(credits: local, fromServer: false, pending: view.loading, needsRetry: false, result: nil)
    }

    /// Whether the balance covers the price: the server's own `enough` while its answer is current, else the phone's wallet. Nil when unknown (nothing is said).
    public static func enough(_ price: Price, localBalance: Int?, localCredits: Int?) -> Bool? {
        if price.fromServer, let r = price.result {
            if let e = r.enough { return e }
            if let b = r.balance { return b >= r.credits }
            if let lb = localBalance, let lc = localCredits { return lb >= lc }
            return nil
        }
        guard let lb = localBalance, let lc = localCredits else { return nil }
        return lb >= lc
    }

    /// The time line is made from `eta.high`, never the optimistic end.
    public static func etaSeconds(_ price: Price) -> Double? { price.result?.etaHighSeconds }

    public enum Fit: Sendable, Equatable {
        case none
        /// "That's a lot for 2 min. Some won't make it in." with `useMinutes` as the one tap (nil when no standard length holds everything).
        case tooMuch(forMinutes: Double, useMinutes: Double?)
    }

    /// The one calm fit line: only when the server says some would be left out, once per length choice (`dismissedFor` is the length it was dismissed at). The suggestion is the server's
    /// `suggested_minutes`, kept only when this plan makes that length (`lengthAllowed`).
    public static func fit(_ price: Price, minutes: Double, dismissedFor: Double?, lengthAllowed: (Double) -> Bool) -> Fit {
        guard let cap = price.result?.capacity, cap.wouldLeaveOut > 0, !cap.fitsAll else { return .none }
        if let d = dismissedFor, abs(d - minutes) < 1e-9 { return .none }
        return .tooMuch(forMinutes: minutes, useMinutes: cap.suggestedMinutes.flatMap { lengthAllowed($0) ? $0 : nil })
    }

    public static func fitText(forMinutes m: Double) -> String { tr("cx.fit", LengthLabel.chip(m)) }
    public static func fitUseLabel(_ minutes: Double) -> String { tr("cx.fit.use", LengthLabel.chip(minutes)) }

    public enum Limit: Sendable, Equatable {
        case none
        /// The plan allows `max` photos and videos in one video: "Your Free plan allows 30 in one video."
        case planItems(plan: String, max: Int, canUpgrade: Bool)
        /// Any other plan limit, in the server's own words (length, resolution).
        case message(String, canUpgrade: Bool)
        /// "You need 12 credits and have 5."
        case credits(needed: Int, have: Int)
    }

    /// At most one limit line, in priority order: the plan's item count, another plan limit, the balance. A limit never blocks Create here (the server decides at Create).
    public static func limit(_ price: Price, balanceLocal: Int?) -> Limit {
        guard price.fromServer, let r = price.result else { return .none }
        if let i = r.issues.first(where: \.isPhotoLimit), let max = i.maxItems ?? r.limits?.maxTotal { return .planItems(plan: i.plan ?? r.limits?.plan ?? "", max: max, canUpgrade: i.canUpgrade) }
        if let i = r.issues.first(where: { !$0.message.isEmpty }) { return .message(i.message, canUpgrade: i.canUpgrade) }
        if r.enough == false || (r.enough == nil && (r.balance.map { $0 < r.credits } ?? false)) { return .credits(needed: r.credits, have: r.balance ?? balanceLocal ?? 0) }
        return .none
    }

    public static func limitText(_ l: Limit) -> String? {
        switch l {
        case .none: nil
        case .planItems(let plan, let max, _): tr("cx.cap.plan", plan.prefix(1).uppercased() + plan.dropFirst(), max)
        case .message(let t, _): t
        case .credits(let n, let h): tr("cx.need_credits", n, h)
        }
    }

    // MARK: credits words that follow the ledger (no hard-coded "1 credit per minute")

    public enum Explainer: Sendable, Equatable { case standard, scaled(Int), perAttachment }

    public static func explainer(_ p: PricingCaps?) -> Explainer {
        guard let p else { return .standard }
        if p.model != "v1" { return .perAttachment }
        return p.creditScale > 1 ? .scaled(p.creditScale) : .standard
    }

    /// The per-length price of the length menu: the phone's own number times the credit scale; nil (hidden) for a v2 server with something attached (the real price is on Create).
    public static func lengthRowCredits(caps: CreateCapabilities, localCredits: Int, attached: Bool) -> Int? {
        guard let p = caps.pricing else { return localCredits }
        if p.model != "v1", attached { return nil }
        return localCredits * p.creditScale
    }
}

/// The quote's state machine (R249 twin). The composer says what it wants priced (`ask`); this waits `debounce` after the LAST change, cancels a request that is no longer the question (a stale answer
/// is never shown), keeps the last good answer on screen while the next one is on its way, and says "failed" when the call fails so the screen can fall back to its own price (or, where the server
/// needs the quote, show the honest retry line). It never retries by itself: a new question, `retry` or `refresh` asks again.
@MainActor public final class QuoteController {
    public static let debounce: Duration = .milliseconds(400)
    public private(set) var view = QuoteView()
    /// How many calls were started (a test and a cost check read it: equal questions must not call again).
    public private(set) var calls = 0
    private var target: QuoteInputs?
    private var task: Task<Void, Never>?
    private let fetch: @Sendable (QuoteInputs) async throws -> QuoteResult
    private let onChange: @MainActor (QuoteView) -> Void
    private let debounce: Duration
    private let wait: @Sendable (Duration) async throws -> Void

    public init(debounce: Duration = QuoteController.debounce, wait: @escaping @Sendable (Duration) async throws -> Void = { try await Task.sleep(for: $0) },
                fetch: @escaping @Sendable (QuoteInputs) async throws -> QuoteResult, onChange: @escaping @MainActor (QuoteView) -> Void = { _ in }) {
        self.fetch = fetch; self.onChange = onChange; self.debounce = debounce; self.wait = wait
    }

    private func set(_ v: QuoteView) { view = v; onChange(v) }

    /// The inputs changed (or did not). The same question as the one already asked or answered does nothing. A new one cancels the one in flight and, after the quiet time, asks.
    /// nil switches the quote off (capabilities say there is none): the answer is forgotten.
    public func ask(_ inputs: QuoteInputs?) {
        guard inputs != target else { return }
        target = inputs
        task?.cancel(); task = nil
        guard let inputs else { set(QuoteView()); return }
        var v = view; v.loading = true; v.failed = false; set(v)
        start(inputs, debounced: true)
    }

    /// Try again with the same question (the retry line, or after a 409 `price_changed`: the price is looked at again at once).
    public func refresh() {
        guard let t = target else { return }
        task?.cancel()
        var v = view; v.loading = true; v.failed = false; set(v)
        start(t, debounced: false)
    }

    private func start(_ inputs: QuoteInputs, debounced: Bool) {
        task = Task { [weak self, fetch, wait, debounce] in
            do {
                if debounced, debounce > .zero { try await wait(debounce) }
                try Task.checkCancellation()
                await MainActor.run { self?.calls += 1 }
                let r = try await fetch(inputs)
                try Task.checkCancellation()
                await MainActor.run { if let self, self.target == inputs { self.set(QuoteView(result: r, loading: false, failed: false)) } }   // only the answer to the CURRENT question is ever shown
            } catch is CancellationError {
                return
            } catch {
                await MainActor.run { if let self, self.target == inputs { var v = self.view; v.loading = false; v.failed = true; self.set(v) } }
            }
        }
    }

    /// The screen is going away.
    public func cancel() { task?.cancel(); task = nil }
}

extension AnyJSON {
    /// The plain Foundation value (`[String: Any]`, `[Any]`, `Bool`, `Double`, `String`), for the lenient readers that work on dictionaries.
    var foundationObject: Any? {
        switch self {
        case .null: nil
        case .bool(let b): b
        case .number(let n): n
        case .string(let s): s
        case .array(let a): a.map { $0.foundationObject ?? NSNull() }
        case .object(let o): o.compactMapValues { $0.foundationObject }
        }
    }
}
