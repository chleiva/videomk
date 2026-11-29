import Foundation

// The first-video experience (R196, docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md) and the failed-video contract (R199): what the server says in `capabilities.first_video`, the Create
// settings of a person's very first video, the reveal when it is ready, the one-tap second video, the retry kinds of a failed card and the plain words of every refusal.
// Pure and unit-tested (FirstRunTests); the views only draw what these rules hand them. Mirrors the Android app's `FirstRun.kt` and `RetryContract.kt`.

/// One starter idea (`first_video.starters[]`): the title is the chip, the prompt is what goes in the field. Both arrive in the app language.
public struct FirstVideoStarter: Sendable, Equatable, Identifiable {
    public let id: String
    public let title: String
    public let prompt: String
    public let look: String
    public let tag: String?
    public let secondLook: String?
    public let secondTag: String?
    public init(id: String, title: String, prompt: String, look: String = FirstRun.sketch, tag: String? = nil, secondLook: String? = nil, secondTag: String? = nil) {
        self.id = id; self.title = title; self.prompt = prompt; self.look = look; self.tag = tag; self.secondLook = secondLook; self.secondTag = secondTag
    }
}

/// `capabilities.first_video`. Absent where the server has the policy off; then Create is exactly what it was.
public struct FirstVideoCapabilities: Sendable, Equatable {
    public let eligible: Bool
    public let allowedHere: Bool
    public let lengthMinutes: Double
    public let look: String
    public let phoneAspect: String
    public let starters: [FirstVideoStarter]
    public let secondVideo: Bool
    public let budgetPaused: Bool

    public init(eligible: Bool, allowedHere: Bool, lengthMinutes: Double = FirstRun.minutes, look: String = FirstRun.sketch, phoneAspect: String = FirstRun.phoneAspect, starters: [FirstVideoStarter], secondVideo: Bool, budgetPaused: Bool = false) {
        self.eligible = eligible; self.allowedHere = allowedHere; self.lengthMinutes = lengthMinutes; self.look = look; self.phoneAspect = phoneAspect
        self.starters = starters; self.secondVideo = secondVideo; self.budgetPaused = budgetPaused
    }

    /// Starters are shown and the first-run defaults apply: this person has no video yet and may make one here.
    public var active: Bool { eligible && allowedHere && !starters.isEmpty }

    /// Lenient: a missing or malformed part is simply absent, never a failure of the capabilities. nil when the server has the policy off.
    public init?(json: AnyJSON?) {
        guard case .object(let o)? = json else { return nil }
        if case .bool(false)? = o["enabled"] { return nil }
        func text(_ j: AnyJSON?) -> String? { guard case .string(let s)? = j else { return nil }; let t = s.trimmingCharacters(in: .whitespacesAndNewlines); return t.isEmpty ? nil : t }
        var seen = Set<String>()
        var list: [FirstVideoStarter] = []
        if case .array(let items)? = o["starters"] {
            for item in items {
                guard case .object(let s) = item, let id = text(s["id"]), let prompt = text(s["prompt"]), seen.insert(id).inserted else { continue }
                list.append(FirstVideoStarter(id: id, title: text(s["title"]) ?? prompt, prompt: prompt, look: text(s["look"]) ?? FirstRun.sketch, tag: text(s["tag"]), secondLook: text(s["second_look"]), secondTag: text(s["second_tag"])))
            }
        }
        var minutes = FirstRun.minutes, look = FirstRun.sketch, phone = FirstRun.phoneAspect
        if case .object(let p)? = o["policy"] {
            if case .number(let n)? = p["length_minutes"], n > 0 { minutes = n }
            if let l = text(p["look"]) { look = l }
            if case .object(let a)? = p["aspect"], let ph = text(a["phone"]) { phone = ph }
        }
        var second = false
        if case .object(let s)? = o["second_video"], text(s["param"]) == "from_video" { second = true }
        var paused = false
        if case .object(let b)? = o["budget"], case .bool(true)? = b["paused"] { paused = true }
        self.init(eligible: o["eligible"]?.flag ?? false, allowedHere: o["allowed_here"]?.flag ?? false, lengthMinutes: minutes, look: look, phoneAspect: phone, starters: list, secondVideo: second, budgetPaused: paused)
    }
}

public enum FirstRun {
    public static let sketch = "whiteboard"
    public static let real = "real"
    public static let minutes = 0.5
    public static let phoneAspect = "9:16"

    /// A person who has no video making or finished and whom the server lets make a first one here (a missing or failed list read never hides a server that says yes).
    public static func active(_ caps: CreateCapabilities, hasVideos: Bool) -> Bool { !hasVideos && caps.firstVideo?.active == true }

    /// The Create settings of a first video: 30 seconds (the nearest length the server lists), vertical on a phone (the Shorts platform, else the 9:16 format where it is made),
    /// the sketch look where the server lists it and the person's plan allows it, and the app's language so the starter's words and the voice agree. Nothing here is sent that
    /// the server does not list. The person can still change every choice (these are defaults, not touches).
    public static func apply(to form: inout CreateForm, caps: CreateCapabilities, appLanguage: String) {
        guard let fv = caps.firstVideo else { return }
        if let m = caps.lengthPresets.min(by: { abs($0 - fv.lengthMinutes) < abs($1 - fv.lengthMinutes) }) { form.minutes = m }
        if let shorts = PlatformChips.make(caps).first(where: { $0.members.contains("shorts") }), shorts.supported, shorts.aspect == fv.phoneAspect {
            form.platform = shorts.id; form.aspect = shorts.aspect; form.resolution = shorts.resolution
        } else if caps.readyAspects.contains(where: { $0.id == fv.phoneAspect }) { form.aspect = fv.phoneAspect }
        if caps.languages.contains(where: { $0.id == appLanguage }) { form.language = appLanguage }
        if let o = caps.looks?.option(fv.look), o.available, o.allowed { form.lookChoice = LookChoice(look: fv.look) }
        form.normalize(caps)
    }

    /// Five chips on a tall screen, three on a short one, none where not even one row fits.
    public static func starterCount(screenHeight: Double, available: Int, accessibilitySize: Bool) -> Int {
        min(available, screenHeight < 340 ? 0 : (screenHeight < 700 || accessibilitySize) ? 3 : 5)
    }

    /// The starters show while the field is empty and nothing else is going on (the same moments as the older example chips).
    public static func showStarters(active: Bool, textEmpty: Bool, typing: Bool, attached: Bool, listening: Bool, locked: Bool) -> Bool {
        active && textEmpty && !typing && !attached && !listening && !locked
    }

    /// The waiting sentence of a first video: its own two phrases for the long middle and the end ("Sketching your video", "Almost there"); the first two phrases stay the app's.
    public static func phaseKey(_ stage: VideoStatus.Stage) -> String? {
        switch stage { case .voiceAndVisuals: "first.phase.sketching"; case .rendering: "first.phase.almost"; default: nil }
    }

    // MARK: the reveal and the second video

    /// Is this video the person's first (the server said so when it took the request, or the item says so)?
    public static func isFirst(_ video: VideoItem, firstIDs: Set<String>) -> Bool { video.firstVideo == true || firstIDs.contains(video.id) }

    /// The reveal happens once, when a first video that is finished is opened.
    public static func shouldReveal(_ video: VideoItem, firstIDs: Set<String>, revealed: Set<String>) -> Bool {
        video.status == .complete && isFirst(video, firstIDs: firstIDs) && !revealed.contains(video.id)
    }

    /// Sound is on by default only where the phone's output can be heard (volume up); otherwise the reveal plays silently, the words are on the picture as captions.
    public static func revealVolume(outputVolume: Float) -> Float { outputVolume > 0.001 ? 1 : 0 }

    public enum Second: String, Sendable, Equatable { case real, sketch
        public var style: String { self == .real ? FirstRun.real : FirstRun.sketch }
        public var titleKey: String { self == .real ? "first.second_real" : "first.second_sketch" }
    }

    /// The one suggested next video: the same idea in the other look. Offered on a first video the server can repeat (`second_video`), until it was tapped. The look the first video
    /// had comes from the video's own record, else the first-video policy (a sketch).
    public static func secondChip(_ video: VideoItem, caps: CreateCapabilities, firstIDs: Set<String>, secondStarted: Set<String>) -> Second? {
        guard let fv = caps.firstVideo, fv.secondVideo, video.status == .complete, isFirst(video, firstIDs: firstIDs), !secondStarted.contains(video.id) else { return nil }
        let used = [video.look?.applied, video.look?.chosen].compactMap { $0 }.first { $0 != LookChoice.auto } ?? fv.look
        return used == real ? .sketch : .real
    }

    /// The body of the one-tap second video: only the source video (the server keeps the idea, the length, the shape and the language and flips the look).
    public static func secondBody(_ videoID: String) -> [String: Any] { ["from_video": videoID] }

    /// What a refusal of the first or second video says: plain words in the app's language. The budget refusal is the app's own sentence; a refusal that carries its own
    /// sentence (a plan limit, a 403) is already plain and localized by the server.
    public static func friendly(_ e: APIError) -> String {
        switch e {
        case .firstVideoBudget: tr("first.err_budget")
        case .notReady: tr("first.err_not_ready")
        default: e.message
        }
    }
}

/// R199: what a failed card may offer. `none` is also what a word the app does not know means: nothing but Remove.
public enum RetryKind: Sendable, Equatable {
    case tryAgain, `continue`, edit, none

    public static func fromServer(_ raw: String?) -> RetryKind? {
        guard let w = raw?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(), !w.isEmpty else { return nil }
        switch w { case "try_again": return .tryAgain; case "continue": return .continue; case "edit": return .edit; default: return RetryKind.none }
    }
}

public enum RetryRefusal {
    /// The sentence for a refused Try again or Continue: the friendly one (`user_message`), else the server's `message`, else the app's own general sentence.
    public static func sentence(userMessage: String?, message: String?) -> String {
        for s in [userMessage, message] { if let t = s?.trimmingCharacters(in: .whitespacesAndNewlines), !t.isEmpty { return t } }
        return tr("err.server")
    }
    /// A refusal that carries its own friendly sentence ends the retry for that video (the action is hidden); one without it may be a hiccup the person can try again.
    public static func isFinal(userMessage: String?) -> Bool { userMessage?.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty == false }
}

/// The answer of `generate {"from_video"}` (the one-tap second video) mapped to the app's errors, each with a plain sentence.
public enum FollowUpRules {
    private struct Body: Decodable { let code: String?; let message: String?; let user_message: String?; let status: String?; let balance: Int?; let needed: Int?; let retry_after: Int? }

    public static func result(status: Int, body: Data) throws -> StartedVideo {
        let b = try? JSONDecoder().decode(Body.self, from: body)
        let sentence = RetryRefusal.sentence(userMessage: b?.user_message, message: b?.message)
        switch status {
        case 200, 201, 202:
            guard let started = StartedVideo.decode(body) else { throw APIError.server }
            return started
        case 401: throw APIError.unauthorized
        case 402: throw APIError.insufficientCredits(balance: b?.balance ?? 0, needed: b?.needed ?? 1)
        case 404: throw APIError.notFound
        case 409: throw APIError.notReady(.running(.starting))
        case 429:
            if b?.code == "first_video_budget_spent" { throw APIError.firstVideoBudget }
            if b?.status == "paused" { throw APIError.paused(sentence, retryAfter: b?.retry_after) }
            throw APIError.quota(sentence)
        case 400, 403, 422:
            if b?.status == "blocked" { throw APIError.blocked(sentence) }
            throw APIError.invalid(sentence)
        default: throw APIError.server
        }
    }
}

/// What the phone remembers about the first video: which video it is, whether the reveal was shown, whether the second one was started. Plain ids, nothing else.
public protocol FirstRunStoring: AnyObject, Sendable {
    func firstIDs() -> Set<String>
    func revealed() -> Set<String>
    func secondStarted() -> Set<String>
    func addFirst(_ id: String)
    func markRevealed(_ id: String)
    func markSecondStarted(_ id: String)
}

public final class MemoryFirstRunStore: FirstRunStoring, @unchecked Sendable {
    private let lock = NSLock()
    private var first = Set<String>(), shown = Set<String>(), second = Set<String>()
    public init() {}
    public func firstIDs() -> Set<String> { lock.withLock { first } }
    public func revealed() -> Set<String> { lock.withLock { shown } }
    public func secondStarted() -> Set<String> { lock.withLock { second } }
    public func addFirst(_ id: String) { lock.withLock { _ = first.insert(id) } }
    public func markRevealed(_ id: String) { lock.withLock { _ = shown.insert(id) } }
    public func markSecondStarted(_ id: String) { lock.withLock { _ = second.insert(id) } }
}

/// The same, in a small defaults suite (ids only; cleared with the rest of the person's local data on sign-out and account deletion).
public final class DefaultsFirstRunStore: FirstRunStoring, @unchecked Sendable {
    public static let suiteKeyPrefix = "firstRun."
    private let defaults: UserDefaults
    private let lock = NSLock()
    public init(defaults: UserDefaults = .standard) { self.defaults = defaults }
    private func read(_ key: String) -> [String] { defaults.stringArray(forKey: Self.suiteKeyPrefix + key) ?? [] }
    private func add(_ key: String, _ id: String) { lock.withLock { var l = read(key).filter { $0 != id }; l.append(id); defaults.set(Array(l.suffix(20)), forKey: Self.suiteKeyPrefix + key) } }
    public func firstIDs() -> Set<String> { Set(read("first")) }
    public func revealed() -> Set<String> { Set(read("revealed")) }
    public func secondStarted() -> Set<String> { Set(read("second")) }
    public func addFirst(_ id: String) { add("first", id) }
    public func markRevealed(_ id: String) { add("revealed", id) }
    public func markSecondStarted(_ id: String) { add("second", id) }
    public static func clear(defaults: UserDefaults = .standard) { for k in ["first", "revealed", "second"] { defaults.removeObject(forKey: suiteKeyPrefix + k) } }
}
