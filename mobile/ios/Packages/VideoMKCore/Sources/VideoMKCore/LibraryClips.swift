import Foundation
import Observation

// A video of My media used in a new video (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6). The library keeps the whole video; here, once per video, the person says which 5 seconds
// (`start`, default 0) and whether to use its sound (`sound`, default no). The app then asks the server to prepare that cut (`from-library`), follows the clip until it is ready, and
// sends `library_media` entries as `{id, start, sound}`. A video with the same choices is prepared once (the server caches it), so a repeat costs nothing.
// Wording: never check, scan, verify, safe or review.

public struct LibraryChoice: Sendable, Equatable, Codable {
    public var start: Double
    public var sound: Bool
    public init(start: Double = 0, sound: Bool = false) { self.start = start; self.sound = sound }
    /// One decimal, never negative: what the server keeps.
    public var wireStart: Double { (max(0, start) * 10).rounded() / 10 }
}

public enum LibraryMediaRequests {
    /// `POST video-uploads/from-library`.
    public static func prepareBody(libraryID: String, start: Double, sound: Bool) -> [String: Any] {
        ["library_id": libraryID, "start": LibraryChoice(start: start).wireStart, "sound": sound]
    }

    /// `library_media` of `generate`: a photo (or a video with no choice) is its id; a video with a choice is `{id, start, sound}`.
    public static func entries(_ ids: [String], choices: [String: LibraryChoice]) -> [Any] {
        ids.map { id -> Any in
            guard let c = choices[id] else { return id }
            return ["id": id, "start": c.wireStart, "sound": c.sound] as [String: Any]
        }
    }

    public static func encodable(_ ids: [String], choices: [String: LibraryChoice]) -> [Entry] { ids.map { Entry(id: $0, choice: choices[$0]) } }

    /// One `library_media` entry as the brief request writes it.
    public struct Entry: Encodable, Sendable, Equatable {
        public let id: String
        public let choice: LibraryChoice?
        public init(id: String, choice: LibraryChoice?) { self.id = id; self.choice = choice }
        enum CodingKeys: String, CodingKey { case id, start, sound }
        public func encode(to e: Encoder) throws {
            guard let choice else { var c = e.singleValueContainer(); try c.encode(id); return }
            var c = e.container(keyedBy: CodingKeys.self)
            try c.encode(id, forKey: .id); try c.encode(choice.wireStart, forKey: .start); try c.encode(choice.sound, forKey: .sound)
        }
    }
}

/// The 5 seconds that fit: the latest start is the one that still leaves a whole `usedSeconds`; a video of that length or less has no start to choose.
public enum LibraryCut {
    public static func maxStart(duration: Double?) -> Double {
        guard let d = duration else { return 0 }
        return max(0, ((d - Double(VideoClipRules.usedSeconds)) * 2).rounded(.down) / 2)
    }
    public static func canChoose(duration: Double?) -> Bool { maxStart(duration: duration) >= 0.5 }
    /// The start kept inside the video's own length.
    public static func clamp(_ start: Double, duration: Double?) -> Double { min(max(0, start), maxStart(duration: duration)) }

    /// "0:12 - 0:17" for the screen reader and the slider's label.
    public static func range(start: Double, duration: Double?) -> String {
        let end = min(start + Double(VideoClipRules.usedSeconds), duration ?? (start + Double(VideoClipRules.usedSeconds)))
        return "\(DurationFormat.clock(start)) - \(DurationFormat.clock(end))"
    }
}

public enum LibraryPhase: Sendable, Equatable {
    /// Waiting for the one question.
    case needsChoice
    /// The server is preparing the cut; `slow` after 45 seconds.
    case preparing(slow: Bool)
    case ready
    case failed(ClipFailure)
}

public struct LibraryClip: Identifiable, Sendable, Equatable {
    public let video: LibraryPhoto
    public var choice: LibraryChoice?
    public var phase: LibraryPhase = .needsChoice
    public var clipID: String?
    public var id: String { video.id }
    public var isReady: Bool { phase == .ready }
    public init(video: LibraryPhoto, choice: LibraryChoice? = nil, phase: LibraryPhase = .needsChoice, clipID: String? = nil) { self.video = video; self.choice = choice; self.phase = phase; self.clipID = clipID }
}

public enum LibraryClipWords {
    /// "Sound on" / "Sound off" under an attached video.
    public static func sound(_ c: LibraryChoice) -> String { tr(c.sound ? "mvid.prep.sound_on" : "mvid.prep.sound_off") }

    /// What a tile in the Create strip says to a screen reader.
    public static func tile(_ e: LibraryClip) -> String {
        let base = [tr("mvid.a11y.video"), e.video.duration.flatMap { $0 > 0 ? DurationFormat.spoken($0) : nil }].compactMap { $0 }.joined(separator: ", ")
        switch e.phase {
        case .needsChoice, .preparing: return tr("mvid.prep.a11y.preparing", base)
        case .ready: return tr("mvid.prep.a11y.ready", base, [LibraryCut.range(start: e.choice?.start ?? 0, duration: e.video.duration), e.choice.map(sound) ?? ""].filter { !$0.isEmpty }.joined(separator: ", "))
        case .failed: return tr("mvid.prep.a11y.failed", base)
        }
    }

    /// The one line for a video that could not be prepared: what the server said when it said it (a limit is its words, never ours), else the app's own.
    public static func failure(_ f: ClipFailure) -> String {
        if let m = f.serverMessage, !m.trimmingCharacters(in: .whitespaces).isEmpty, [.dailyLimit, .plan, .paused, .other].contains(f.problem) { return m }
        return f.body()
    }

    public static func preparingLine(_ n: Int) -> String { tr("mvid.prep.n", n) }
}

/// All the My media videos of the draft. Lives in the Create model. `sync` follows the draft's library list; a new video asks its one question (`asking`); an answer (`choose`) starts
/// the preparation and the poll. `gate` is what Create may do (the same words as for clips taken in Create).
@MainActor @Observable
public final class LibraryClipsModel {
    public private(set) var entries: [LibraryClip] = []
    @ObservationIgnored private var api: (any ClipServing)?
    @ObservationIgnored private var tasks: [String: Task<Void, Never>] = [:]
    @ObservationIgnored private var reopened: [String] = []
    @ObservationIgnored private let timing: ClipTiming

    public init(timing: ClipTiming = ClipTiming()) { self.timing = timing }

    public func attach(api: (any ClipServing)?) { self.api = api }

    /// The draft's My media items changed: new videos come in (asking), videos that left go (their preparation stops). Photos are ignored.
    public func sync(_ items: [LibraryPhoto]) {
        var seen = Set<String>()
        let videos = items.filter(\.isVideo).filter { seen.insert($0.id).inserted }
        let keep = Set(videos.map(\.id))
        for e in entries where !keep.contains(e.id) { tasks[e.id]?.cancel(); tasks[e.id] = nil; reopened.removeAll { $0 == e.id } }
        let byID = Dictionary(entries.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        let next = videos.map { v -> LibraryClip in
            if var old = byID[v.id] {
                // the list answer has the real length; the detail may arrive later: keep what is known
                old = LibraryClip(video: v, choice: old.choice, phase: old.phase, clipID: old.clipID); return old
            }
            return LibraryClip(video: v)
        }
        if next != entries { entries = next }
    }

    /// The videos the one question is open for, in the order of the draft: the new ones, and one the person tapped to change.
    public var asking: [LibraryClip] { entries.filter { $0.phase == .needsChoice || reopened.contains($0.id) } }
    public var isEmpty: Bool { entries.isEmpty }
    public func entry(_ id: String) -> LibraryClip? { entries.first { $0.id == id } }

    public func reopen(_ id: String) { if entries.contains(where: { $0.id == id }), !reopened.contains(id) { reopened.append(id); touch() } }

    /// The sheet was closed without an answer: every video still unanswered uses the defaults (from the start, no sound); a video that was only being changed stays as it was.
    public func dismiss() {
        let pending = asking.filter { $0.phase == .needsChoice }
        reopened = []
        for e in pending { choose(e.id, LibraryChoice()) }
        touch()
    }

    /// The answer for one video. The same answer as before changes nothing.
    public func choose(_ id: String, _ choice: LibraryChoice) {
        guard let e = entry(id) else { return }
        reopened.removeAll { $0 == id }
        let c = LibraryChoice(start: LibraryCut.clamp(choice.start, duration: e.video.duration), sound: choice.sound && e.video.hasAudio)
        if e.choice == c, e.phase == .ready || { if case .preparing = e.phase { true } else { false } }() { touch(); return }
        tasks[id]?.cancel()
        update(id) { $0.choice = c; $0.phase = .preparing(slow: false); $0.clipID = nil }
        tasks[id] = Task { [weak self] in await self?.prepare(id) }
    }

    /// "Use for all": the same sound answer and start (kept inside each video's own length) for every video that is asking.
    public func chooseAll(_ choice: LibraryChoice) {
        for e in asking { choose(e.id, LibraryChoice(start: min(choice.start, LibraryCut.maxStart(duration: e.video.duration)), sound: choice.sound)) }
    }

    /// The preparation again with the same answer (after a failure, or when Create says the cut was not ready). A cut prepared before is cached by the server: it answers at once.
    public func retry(_ id: String) {
        guard let e = entry(id), e.choice != nil else { return }
        tasks[id]?.cancel()
        update(id) { $0.phase = .preparing(slow: false); $0.clipID = nil }
        tasks[id] = Task { [weak self] in await self?.prepare(id) }
    }

    public func reprepareAll() { for e in entries where e.choice != nil { retry(e.id) } }

    public func remove(_ id: String) { tasks[id]?.cancel(); tasks[id] = nil; reopened.removeAll { $0 == id }; entries.removeAll { $0.id == id } }

    public func clear() { tasks.values.forEach { $0.cancel() }; tasks = [:]; reopened = []; entries = [] }

    /// What Create may do: wait while a cut is being prepared or still asked about; ask the person to remove one that could not be prepared.
    public var gate: VideoClipRules.CreateGate {
        if entries.contains(where: { e in
            switch e.phase { case .needsChoice, .preparing: true; case .failed(let f): f.problem == .stalled; case .ready: false }
        }) { return .wait }
        return entries.contains { if case .failed = $0.phase { true } else { false } } ? .remove : .go
    }

    /// The choices of the videos that are ready, for `library_media`.
    public func choices() -> [String: LibraryChoice] {
        var out: [String: LibraryChoice] = [:]
        for e in entries where e.isReady { if let c = e.choice { out[e.id] = c } }
        return out
    }

    /// Waits (at most `seconds`) until nothing is being prepared. True when the gate is `go`.
    public func settled(timeout seconds: Double = 150) async -> Bool {
        let started = timing.now()
        while gate == .wait, timing.now() - started < seconds, !Task.isCancelled { try? await timing.sleep(1) }
        return gate == .go
    }

    // MARK: the work

    private func touch() { let e = entries; entries = e }
    private func update(_ id: String, _ f: (inout LibraryClip) -> Void) { if let i = entries.firstIndex(where: { $0.id == id }) { f(&entries[i]) } }
    private func fail(_ id: String, _ f: ClipFailure) { update(id) { $0.phase = .failed(f) } }

    private func prepare(_ id: String) async {
        guard let e = entry(id), let c = e.choice else { return }
        guard let api else { fail(id, ClipFailure(.other)); return }
        do {
            let clip = try await api.fromLibrary(libraryID: id, start: c.start, sound: c.sound)
            if clip.ready { ready(id, clip); return }
            if clip.status == "rejected" || clip.status == "failed" { finish(id, clip); return }
            await poll(id, clip.id)
        } catch is CancellationError { return }
        catch { fail(id, VideoClipRules.failure(for: error)) }
    }

    private func poll(_ id: String, _ clipID: String) async {
        guard let api else { return }
        let started = timing.now(); var errors = 0
        while !Task.isCancelled {
            let elapsed = timing.now() - started
            if elapsed > VideoClipRules.giveUp { fail(id, ClipFailure(.stalled)); return }
            if elapsed > VideoClipRules.slowAfter { update(id) { if $0.phase == .preparing(slow: false) { $0.phase = .preparing(slow: true) } } }
            do { try await timing.sleep(VideoClipRules.pollInterval(elapsed: elapsed)) } catch { return }
            do {
                let s = try await api.status(id: clipID); errors = 0
                if s.status != "analysing" && s.status != "pending" { finish(id, s); return }
            } catch is CancellationError { return }
            catch let r as ClipRefusal { fail(id, VideoClipRules.failure(for: r)); return }
            catch { errors += 1; if errors >= VideoClipRules.maxStatusErrors { fail(id, ClipFailure(.stalled)); return } }
        }
    }

    private func finish(_ id: String, _ clip: ClipInfo) {
        if clip.ready { ready(id, clip) }
        else if clip.status == "rejected" || clip.code == "rejected" { fail(id, ClipFailure(.rejected)) }
        else { fail(id, ClipFailure(.prepFailed, serverMessage: clip.message)) }
    }

    private func ready(_ id: String, _ clip: ClipInfo) { update(id) { $0.phase = .ready; if !clip.id.isEmpty { $0.clipID = clip.id } } }

    #if DEBUG
    public func debugSet(_ list: [LibraryClip]) { entries = list }
    #endif
}
