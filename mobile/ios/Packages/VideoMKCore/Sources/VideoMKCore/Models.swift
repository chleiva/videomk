import Foundation

/// What the user needs to know about a video's state. The server has finer statuses; we only distinguish what changes the UI.
public enum VideoStatus: Sendable, Equatable {
    case running(Stage)
    case complete
    case failed
    case rejected
    /// The person stopped it while it was being made (`POST .../cancel`): the credits of that attempt are back. Shown like one that did not finish
    /// (Try again when the server allows it, Remove), with its own word.
    case cancelled

    public enum Stage: Int, Sendable, CaseIterable, Comparable {
        case starting, writing, voiceAndVisuals, rendering
        public static func < (a: Stage, b: Stage) -> Bool { a.rawValue < b.rawValue }

        /// Fits on one line in a list row.
        public var shortTitle: String {
            switch self {
            case .starting: tr("stage.short.starting")
            case .writing: tr("stage.short.writing")
            case .voiceAndVisuals: tr("stage.short.voice_visuals")
            case .rendering: tr("stage.short.rendering")
            }
        }

        public var title: String {
            switch self {
            case .starting: tr("stage.long.starting")
            case .writing: tr("stage.long.writing")
            case .voiceAndVisuals: tr("stage.long.voice_visuals")
            case .rendering: tr("stage.long.rendering")
            }
        }
    }

    public init(serverStatus raw: String) {
        switch raw.uppercased() {
        case "COMPLETE", "PREVIEW_READY": self = .complete
        case "FAILED", "EDIT_FAILED": self = .failed
        case "CANCELLED": self = .cancelled
        case "REJECTED": self = .rejected
        case "PLOT_CREATION": self = .running(.writing)
        case "ASSETS_CREATION", "STORYBOARD_CREATION": self = .running(.voiceAndVisuals)
        case "RENDERING": self = .running(.rendering)
        default: self = .running(.starting)
        }
    }

    public var isRunning: Bool { if case .running = self { true } else { false } }
}

/// Which part of making a video stopped (`failed_stage`). An unknown word from a newer server reads as "not said".
public enum FailedStage: String, Sendable, Equatable { case planning, producing, finishing }

public struct VideoItem: Sendable, Equatable, Identifiable, Decodable {
    public let id: String
    public let status: VideoStatus
    public let title: String?
    public let durationSeconds: Double?
    public let createdAt: Date?
    public let videoURL: URL?
    public let previewGifURL: URL?
    public let rejectReason: String?
    public let editable: Bool
    /// The frame shape the video was made in ("16:9", "9:16", "1:1", "4:5") and its resolution; nil for videos from before formats existed.
    public let aspect: String?
    public let resolution: String?
    /// While a video made from a presentation is being planned (`PLOT_CREATION`): reading the slides, then writing the narration. nil for every other video.
    public let deckStage: DeckStage?
    /// The server's answer to "is Try again worth offering" (retries left, not a presentation); nil from a server that does not say (older ones).
    public let canRetry: Bool?
    /// While it is being made: scenes, the live line, the narration line, scene pictures. nil from a server that does not send it (and once it is finished).
    public let making: MakingInfo?
    /// The look the video was made in (the video record's `look`, once the plan exists): shown in Info. nil from a server that does not say.
    public let look: AppliedLook?
    /// R275: the server says the look this video got is experimental (`experimental: true`): a small tag in its Info. false from a server that does not say.
    public let experimental: Bool
    /// R277: the one-time goodwill refund of this video (an offer, or refunded); nil with the switch off or from an older server. Set after decoding, so every initialiser stays as it was.
    public var experimentalRefund: VideoRefund? = nil
    /// R406: the server says a word of this finished video can be fixed (`can_fix_word: true`, a saved plan): the menu entry "A word or name is wrong" is drawn only then. false from a server that does not say.
    public var canFixWord = false
    /// What the card says this video is: its title, else the first words of the person's own request (the server never sends it empty for new videos). nil from an older server.
    public let titleOrPreview: String?
    /// false once a failed or cancelled video was refunded; nil from a server that does not say.
    public let charged: Bool?
    /// What was asked for, on a video that is not finished (it has no `duration_s` yet): length in minutes and frame shape. nil from an older server.
    public let requestedMinutes: Double?
    public let requestedAspect: String?
    /// A failed video only: can it continue from where it stopped, which part stopped, and how many continues are left. nil from a server without video recovery.
    public let resumable: Bool?
    public let failedStage: FailedStage?
    public let resumesLeft: Int?
    /// R192: the server is still making the request's My media videos ready (before any plan exists): the card says "Getting your videos ready". false from a server that does not say.
    public let preparing: Bool
    /// R192: how many of the request's My media videos the video was made without (one that could not be prepared is left out, the rest is made). 0 when none or unknown.
    public let skippedMedia: Int
    /// R196: the server says this is the person's first video (`first_video: true`); absent on a list item today, so the app also remembers the id the start answer named.
    public let firstVideo: Bool?
    /// R199 (failed videos): what the card may offer (`retry_kind`) and the friendly sentence to show (`user_message`). nil from a server that does not say: the card behaves as it always did.
    public let retryKind: RetryKind?
    public let userMessage: String?
    /// R196: the first-video gate refused it twice and the credit is back (`gate_failed`).
    public let gateFailed: Bool
    /// R252 (spec 3.14): after completion the server says how much of what was attached was left out: `left_out {count}` and its own words in `left_out_line` (en/es). Shown once, quietly, under the title,
    /// only when something was left out. `partialLine`: "We couldn't use 1 of your videos. The rest are in your video."
    public let leftOutCount: Int
    public let leftOutLine: String?
    public let partialLine: String?

    public enum DeckStage: String, Sendable, Equatable { case reading = "deck_reading", writing = "deck_writing" }

    enum CodingKeys: String, CodingKey {
        case videoID = "video_id", status, title, durationS = "duration_s", createdAt = "created_at"
        case videoURL = "video_url", previewGifURL = "preview_gif_url", rejectReason = "reject_reason", editable, aspect, resolution, stage, canRetry = "can_retry", making, look, experimental, experimentalRefund = "experimental_refund", canFixWord = "can_fix_word"
        case titleOrPreview = "title_or_preview", charged, requestedMinutes = "requested_minutes", requestedAspect = "requested_aspect", resumable, failedStage = "failed_stage", resumesLeft = "resumes_left"
        case phase, skippedMedia = "skipped_media"
        case firstVideo = "first_video", retryKind = "retry_kind", userMessage = "user_message", gateFailed = "gate_failed"
        case leftOut = "left_out", leftOutLine = "left_out_line", partialLine = "partial_line"
    }

    public init(id: String, status: VideoStatus, title: String? = nil, durationSeconds: Double? = nil, createdAt: Date? = nil,
                videoURL: URL? = nil, previewGifURL: URL? = nil, rejectReason: String? = nil, editable: Bool = false, aspect: String? = nil, resolution: String? = nil, deckStage: DeckStage? = nil, canRetry: Bool? = nil, making: MakingInfo? = nil, look: AppliedLook? = nil, experimental: Bool = false,
                titleOrPreview: String? = nil, charged: Bool? = nil, requestedMinutes: Double? = nil, requestedAspect: String? = nil, resumable: Bool? = nil, failedStage: FailedStage? = nil, resumesLeft: Int? = nil,
                preparing: Bool = false, skippedMedia: Int = 0, firstVideo: Bool? = nil, retryKind: RetryKind? = nil, userMessage: String? = nil, gateFailed: Bool = false, leftOutCount: Int = 0, leftOutLine: String? = nil, partialLine: String? = nil) {
        self.leftOutCount = leftOutCount; self.leftOutLine = leftOutLine; self.partialLine = partialLine
        self.firstVideo = firstVideo; self.retryKind = retryKind; self.userMessage = userMessage; self.gateFailed = gateFailed
        self.preparing = preparing; self.skippedMedia = skippedMedia
        self.titleOrPreview = titleOrPreview; self.charged = charged; self.requestedMinutes = requestedMinutes; self.requestedAspect = requestedAspect
        self.resumable = resumable; self.failedStage = failedStage; self.resumesLeft = resumesLeft
        self.look = look; self.experimental = experimental; self.deckStage = deckStage; self.canRetry = canRetry; self.making = making
        self.id = id; self.status = status; self.title = title; self.durationSeconds = durationSeconds; self.createdAt = createdAt
        self.videoURL = videoURL; self.previewGifURL = previewGifURL; self.rejectReason = rejectReason; self.editable = editable; self.aspect = aspect; self.resolution = resolution
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .videoID)
        status = VideoStatus(serverStatus: (try? c.decode(String.self, forKey: .status)) ?? "")
        title = try? c.decode(String.self, forKey: .title)
        durationSeconds = try? c.decode(Double.self, forKey: .durationS)
        createdAt = (try? c.decode(String.self, forKey: .createdAt)).flatMap(Self.parseDate)
        videoURL = (try? c.decode(String.self, forKey: .videoURL)).flatMap(URL.init(string:))
        previewGifURL = (try? c.decode(String.self, forKey: .previewGifURL)).flatMap(URL.init(string:))
        rejectReason = try? c.decode(String.self, forKey: .rejectReason)
        editable = (try? c.decode(Bool.self, forKey: .editable)) ?? false
        aspect = try? c.decode(String.self, forKey: .aspect)
        resolution = try? c.decode(String.self, forKey: .resolution)
        deckStage = (try? c.decode(String.self, forKey: .stage)).flatMap(DeckStage.init(rawValue:))
        canRetry = try? c.decode(Bool.self, forKey: .canRetry)
        making = MakingInfo(json: try? c.decode(AnyJSON.self, forKey: .making))       // lenient: a malformed "making" never fails the video
        look = AppliedLook(json: try? c.decode(AnyJSON.self, forKey: .look))
        experimental = (try? c.decode(Bool.self, forKey: .experimental)) == true
        experimentalRefund = VideoRefund(json: try? c.decode(AnyJSON.self, forKey: .experimentalRefund))      // lenient: a malformed block is the same as none
        canFixWord = (try? c.decode(Bool.self, forKey: .canFixWord)) == true
        // video recovery (all optional, each one read on its own: a wrong type in one never fails the video)
        titleOrPreview = (try? c.decode(String.self, forKey: .titleOrPreview)).flatMap { $0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : $0 }
        charged = try? c.decode(Bool.self, forKey: .charged)
        requestedMinutes = (try? c.decode(Double.self, forKey: .requestedMinutes)).flatMap { $0 > 0 ? $0 : nil }
        requestedAspect = (try? c.decode(String.self, forKey: .requestedAspect)).flatMap { $0.isEmpty ? nil : $0 }
        resumable = try? c.decode(Bool.self, forKey: .resumable)
        failedStage = (try? c.decode(String.self, forKey: .failedStage)).flatMap(FailedStage.init(rawValue:))
        resumesLeft = try? c.decode(Int.self, forKey: .resumesLeft)
        preparing = (try? c.decode(String.self, forKey: .phase)) == "preparing"
        skippedMedia = (try? c.decode([SkippedMedia].self, forKey: .skippedMedia))?.count ?? 0
        firstVideo = try? c.decode(Bool.self, forKey: .firstVideo)
        retryKind = RetryKind.fromServer(try? c.decode(String.self, forKey: .retryKind))
        userMessage = (try? c.decode(String.self, forKey: .userMessage)).map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.flatMap { $0.isEmpty ? nil : $0 }
        gateFailed = (try? c.decode(Bool.self, forKey: .gateFailed)) ?? false
        leftOutCount = (try? c.decode(LeftOut.self, forKey: .leftOut))?.count ?? 0
        func line(_ k: CodingKeys) -> String? { (try? c.decode(String.self, forKey: k)).map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.flatMap { $0.isEmpty ? nil : $0 } }
        leftOutLine = line(.leftOutLine); partialLine = line(.partialLine)
    }

    private struct LeftOut: Decodable { let count: Int? }

    /// The server's line about what was left out, shown only when something was (never when everything was used).
    public var leftOutText: String? { leftOutCount > 0 ? leftOutLine : nil }

    private struct SkippedMedia: Decodable { let id: String? }

    static func parseDate(_ s: String) -> Date? {
        let f = ISO8601DateFormatter()
        return f.date(from: s)
    }

    /// Width over height of the picture (16:9 when unknown or unreadable), so cards and the player never distort a vertical or square video.
    public var aspectRatio: Double { Self.ratio(aspect) }
    public var isPortrait: Bool { aspectRatio < 1 }

    public static func ratio(_ aspect: String?) -> Double {
        let p = (aspect ?? "").split(separator: ":").compactMap { Double($0) }
        return p.count == 2 && p[0] > 0 && p[1] > 0 ? p[0] / p[1] : 16.0 / 9.0
    }

    public var displayTitle: String { (title?.isEmpty == false ? title! : nil) ?? tr("video.untitled") }
}

struct VideoListResponse: Decodable { let items: [VideoItem] }
struct StartResponse: Decodable { let videoID: String; enum CodingKeys: String, CodingKey { case videoID = "video_id" } }
struct PlaybackResponse: Decodable { let url: String; let description: String? }

public struct PlaybackInfo: Sendable, Equatable {
    public let url: URL
    /// Title-less description with chapters, linked image credits and sources.
    public let description: String?
    /// Slice 5: "What we did with your request" (`delivery`, `delivery_state` of the same answer); nil without a record.
    public var delivery: DeliveryView?
    /// R481: the server says this is a recording-led video (`edit_route.route == "recording"`), so "Make shorts" may be asked; false from an older server.
    public var recordingLed = false
    public init(url: URL, description: String?, delivery: DeliveryView? = nil) { self.url = url; self.description = description; self.delivery = delivery }
}
struct MessageResponse: Decodable { let message: String? ; let status: String? }

/// The three looks the video engine offers (docs/mobile/DESIGN_BRIEF.md).
public enum VideoLook: String, CaseIterable, Sendable, Identifiable, Codable {
    case midnight, paper, sunrise
    public var id: String { rawValue }
    public var title: String { tr("look." + rawValue) }
}

public struct CreateOptions: Sendable, Equatable, Codable {
    /// What the app offers until the server says otherwise (capabilities carry `lengths.presets`, from 15 seconds up).
    public static let lengths: [Double] = [1, 2, 3, 5, 8, 12]
    public static let defaultMinutes: Double = 1
    public var minutes: Double
    public var look: VideoLook?  // nil = let the Producer choose
    public var captions: Bool    // subtitles on the video; the creator decides
    public var platform: String  // what the video is for (youtube, linkedin, x, other, ...)
    public var aspect: String    // 16:9, 9:16, 1:1, 4:5
    public var resolution: String // 720p or 1080p
    public var language: String  // "auto" (the description's language) or a language id

    /// What the chosen resolution costs relative to 1080p (2 for 4K), from the capabilities.
    public var creditsMultiplier: Int
    /// A presentation is attached: its price at its own length (the server's number), the usual rule for any other length.
    public var deck: DeckPrice?
    /// The chosen, enforced look (`look`, `cast`, `extras`); Auto sends nothing.
    public var lookChoice: LookChoice
    /// R194 "Only use my media": nil = the toggle was not shown (nothing of the person's own is attached): nothing is sent. Otherwise sent as true or false.
    public var ownMediaOnly: Bool?
    /// R207 Background (as on Android): the server's own phrase for a moving background ("with a purple 3D background"), added to the end of the description when the video is sent. nil: the director decides.
    public var backgroundWish: String?
    /// R283: the length is "Auto": the request says `target_minutes: "auto"` and the server resolves it (the quote showed the number). `minutes` is then the number shown. nil = a number of minutes (optional so a request queued before this existed still decodes).
    public var autoLength: Bool?
    /// R333 "Start with the best moment": the best sentence plays first. nil or false = off; only `true` is sent as `cold_open` (optional so a request queued before this existed still decodes).
    public var coldOpen: Bool?
    /// R363: what the Video settings sheet chose beyond the look tile (ingredients, sketch style, music off, cut-out, split layout). nil = nothing chosen = nothing sent; optional so a request queued before this existed still decodes.
    public var v2: V2Choice?
    /// Templates (R387): the chosen template and what the PERSON changed after choosing it; nil = no template = nothing is added to any request. Optional so a request queued before this existed still decodes.
    public var template: TemplateChoice?
    /// R485: the Background picture (`backdrop`): nil = Automatic = nothing sent; optional so a request queued before this existed still decodes.
    public var backdrop: BackdropChoice?
    /// The new features' send-ready fields (brand off, voice, mood, track, pace, script mode, web address). nil = nothing chosen; optional so a queued request still decodes.
    public var extras: CreateExtras?
    /// The raw picker choice and the brand switch, kept for "Edit and send again" and the draft (the send-ready values are in `extras`).
    public var soundChoice: SoundChoice?
    public var brandOff: Bool?

    public init(minutes: Double = CreateOptions.defaultMinutes, look: VideoLook? = nil, captions: Bool = true, platform: String = "youtube", aspect: String = "16:9", resolution: String = "1080p", language: String = "auto", creditsMultiplier: Int = 1, deck: DeckPrice? = nil, lookChoice: LookChoice = LookChoice(), ownMediaOnly: Bool? = nil, backgroundWish: String? = nil, coldOpen: Bool? = nil, v2: V2Choice? = nil, template: TemplateChoice? = nil) {
        self.template = template; self.v2 = v2; self.coldOpen = coldOpen; self.backgroundWish = backgroundWish; self.ownMediaOnly = ownMediaOnly; self.lookChoice = lookChoice; self.deck = deck; self.creditsMultiplier = max(1, creditsMultiplier); self.minutes = minutes; self.look = look; self.captions = captions; self.platform = platform; self.aspect = aspect; self.resolution = resolution; self.language = language
    }
}

public extension CreateOptions {
    /// 1 credit per started minute, at least 1 (matches the server; the server's number is the one that is charged).
    /// Times the resolution's multiplier: 3 minutes is 3 credits at 1080p and 6 at 4K.
    var credits: Int { if let deck { return deck.credits(minutes: minutes, multiplier: creditsMultiplier) }; return max(1, min(12, Quote.roundedInt(minutes.rounded(.up)))) * creditsMultiplier }
}

public struct WalletBucket: Sendable, Equatable, Decodable {
    public enum Kind: String, Sendable { case daily, signup, paid, refund, other }
    public let kindName: String
    public let remaining: Int
    public let expiresAt: Date?
    public var kind: Kind { Kind(rawValue: kindName) ?? .other }
    enum CodingKeys: String, CodingKey { case kindName = "kind", remaining, expiresAt = "expires_at" }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        kindName = try c.decode(String.self, forKey: .kindName)
        remaining = try c.decode(Int.self, forKey: .remaining)
        expiresAt = (try? c.decode(Double.self, forKey: .expiresAt)).map(Date.init(timeIntervalSince1970:))
    }
    public init(kind: String, remaining: Int, expiresAt: Date? = nil) { kindName = kind; self.remaining = remaining; self.expiresAt = expiresAt }
}

public struct WalletInfo: Sendable, Equatable, Decodable {
    public let balance: Int
    public let buckets: [WalletBucket]
    public let nextFreeAt: Date?
    /// How many free credits arrive at `nextFreeAt` (the server's `next_free_credits`; 0 when daily credits are off). Nil from an older server.
    public let nextFreeCredits: Int?
    public let dailyCredits: Int
    public let signupCredits: Int
    /// Test and staff accounts the server never charges.
    public let unlimited: Bool
    enum CodingKeys: String, CodingKey { case balance, buckets, nextDailyAt = "next_daily_at", nextFreeCreditAt = "next_free_credit_at", nextFreeCredits = "next_free_credits", rules, unlimited }
    private struct Rules: Decodable { let daily: Int?; let signup: Int? }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        balance = try c.decode(Int.self, forKey: .balance)
        buckets = (try? c.decode([WalletBucket].self, forKey: .buckets)) ?? []
        // `next_free_credit_at` (ISO 8601, UTC) is the documented field; `next_daily_at` (the same moment in epoch seconds) is read when it is absent
        let iso = (try? c.decode(String.self, forKey: .nextFreeCreditAt)).flatMap(WalletInfo.parseISO)
        nextFreeAt = iso ?? (try? c.decode(Double.self, forKey: .nextDailyAt)).map(Date.init(timeIntervalSince1970:))
        nextFreeCredits = try? c.decode(Int.self, forKey: .nextFreeCredits)
        let r = try? c.decode(Rules.self, forKey: .rules)
        dailyCredits = r?.daily ?? 1; signupCredits = r?.signup ?? 5
        unlimited = (try? c.decode(Bool.self, forKey: .unlimited)) ?? false
    }
    public init(balance: Int, buckets: [WalletBucket] = [], nextFreeAt: Date? = nil, nextFreeCredits: Int? = nil, dailyCredits: Int = 1, signupCredits: Int = 5, unlimited: Bool = false) {
        self.balance = balance; self.buckets = buckets; self.nextFreeAt = nextFreeAt; self.nextFreeCredits = nextFreeCredits; self.dailyCredits = dailyCredits; self.signupCredits = signupCredits; self.unlimited = unlimited
    }

    static func parseISO(_ s: String) -> Date? {
        let f = ISO8601DateFormatter()
        if let d = f.date(from: s) { return d }
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f.date(from: s)
    }

    /// What the Credits sheet says about the next free credits: how many and when. Nil when the server says there are none coming
    /// (daily credits off: `next_free_credits` 0, or no date and no daily rule).
    public var nextFree: (credits: Int, at: Date?)? {
        if let n = nextFreeCredits { return n > 0 && nextFreeAt != nil ? (n, nextFreeAt) : nil }
        guard dailyCredits > 0 else { return nil }
        return (dailyCredits, nextFreeAt)
    }

    /// Whether `credits` can be paid right now.
    public func canAfford(_ credits: Int) -> Bool { unlimited || balance >= credits }
}

/// R407: the longest request text is ONE runtime number, `capabilities.prompt_max_chars` (2,000 to 50,000); the built-in 10,000 is only the fallback of an older server.
/// `paste_to_file_chars` (default 5,000) is the paste length over which the text becomes an attached file.
public enum PromptLimits {
    public static let fallbackMax = 10_000
    public static let fallbackPaste = 5_000
    private static let lock = NSLock()
    nonisolated(unsafe) private static var _max = fallbackMax
    nonisolated(unsafe) private static var _paste = fallbackPaste
    /// Tests: `PromptLimits.$override.withValue((max: 3_000, paste: 1_000)) { ... }` runs a block with other limits without touching the shared numbers (parallel-safe).
    @TaskLocal public static var override: (max: Int, paste: Int)?
    public static var max: Int { override?.max ?? lock.withLock { _max } }
    public static var paste: Int { override?.paste ?? lock.withLock { _paste } }
    /// An absent or unusable number is the fallback (never smaller than 2,000, never above 50,000; the paste threshold stays below the prompt limit).
    public static func resolve(max m: Int?, paste p: Int?) -> (max: Int, paste: Int) {
        let mx = m.map { Swift.min(50_000, Swift.max(2_000, $0)) } ?? fallbackMax
        return (mx, Swift.min(p.map { Swift.max(1, $0) } ?? fallbackPaste, Swift.max(1, mx - 1)))
    }
    /// Follows the server's answer.
    public static func follow(max m: Int?, paste p: Int?) {
        let r = resolve(max: m, paste: p)
        lock.withLock { _max = r.max; _paste = r.paste }
    }
}

public enum Brief {
    public static let minLength = 10
    public static var maxLength: Int { PromptLimits.max }
    /// Mirrors the server's whitespace collapse so the counter matches what is sent.
    public static func normalized(_ text: String) -> String { text.split(whereSeparator: \.isWhitespace).joined(separator: " ") }
    public static func isValid(_ text: String) -> Bool { (minLength...maxLength).contains(normalized(text).count) }
    /// R252: whether a description is enough to send. With photos or videos attached (`hasMedia`) the words are optional (the server then tells the story of the media itself, also for a description shorter than
    /// `minLength`); only a description that is too long is refused. Without media nothing changes: `minLength` to `maxLength`.
    public static func sendable(_ text: String, hasMedia: Bool) -> Bool { isValid(text) || (hasMedia && normalized(text).count <= maxLength) }
}
