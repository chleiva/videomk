import Foundation
import Observation

// A video of My media used in a new video (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6). The library keeps the whole video; here, once per video, the person says which 5 seconds
// (`start`, default 0) and whether to use its sound (`sound`, default no). The app sends `library_media` entries as `{id, start, sound}` and the SERVER prepares that cut after Create
// has been accepted (R192, docs/CREATE_FIRE_AND_FORGET_DESIGN.md); a video with the same choices is prepared once (the server caches it), so a repeat costs nothing. Nothing here calls
// the server and nothing here ever holds Create back.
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
    /// Waiting for the one question (optional: closing the sheet uses the first 5 seconds, no sound).
    case needsChoice
    /// The choice is made (or defaulted). Nothing is prepared by the app.
    case ready
}

public struct LibraryClip: Identifiable, Sendable, Equatable {
    public let video: LibraryPhoto
    public var choice: LibraryChoice?
    public var phase: LibraryPhase = .needsChoice
    public var id: String { video.id }
    public var isReady: Bool { phase == .ready }
    public init(video: LibraryPhoto, choice: LibraryChoice? = nil, phase: LibraryPhase = .needsChoice) { self.video = video; self.choice = choice; self.phase = phase }
}

public enum LibraryClipWords {
    /// "Sound on" / "Sound off" under an attached video.
    public static func sound(_ c: LibraryChoice) -> String { tr(c.sound ? "mvid.prep.sound_on" : "mvid.prep.sound_off") }

    /// What a tile in the Create strip says to a screen reader.
    public static func tile(_ e: LibraryClip) -> String {
        let base = [tr("mvid.a11y.video"), e.video.duration.flatMap { $0 > 0 ? DurationFormat.spoken($0) : nil }].compactMap { $0 }.joined(separator: ", ")
        switch e.phase {
        case .needsChoice: return base
        case .ready: return tr("mvid.prep.a11y.ready", base, [LibraryCut.range(start: e.choice?.start ?? 0, duration: e.video.duration), e.choice.map(sound) ?? ""].filter { !$0.isEmpty }.joined(separator: ", "))
        }
    }
}

/// All the My media videos of the draft. Lives in the Create model. `sync` follows the draft's library list; a new video asks its one question (`asking`); an answer (`choose`) records the cut.
/// There is no preparing, no waiting and no gate: Create sends `{id, start, sound}` with `prepare_after_create` and the server prepares the cut after it has accepted the request.
@MainActor @Observable
public final class LibraryClipsModel {
    public private(set) var entries: [LibraryClip] = []
    @ObservationIgnored private var reopened: [String] = []

    public init() {}

    /// The draft's My media items changed: new videos come in (asking), videos that left go. Photos are ignored.
    public func sync(_ items: [LibraryPhoto]) {
        var seen = Set<String>()
        let videos = items.filter(\.isVideo).filter { seen.insert($0.id).inserted }
        let keep = Set(videos.map(\.id))
        for e in entries where !keep.contains(e.id) { reopened.removeAll { $0 == e.id } }
        let byID = Dictionary(entries.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        let next = videos.map { v -> LibraryClip in
            if let old = byID[v.id] { return LibraryClip(video: v, choice: old.choice, phase: old.phase) }   // the list answer has the real length; the detail may arrive later: keep what is known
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

    /// The answer for one video.
    public func choose(_ id: String, _ choice: LibraryChoice) {
        guard let e = entry(id) else { return }
        reopened.removeAll { $0 == id }
        let c = LibraryChoice(start: LibraryCut.clamp(choice.start, duration: e.video.duration), sound: choice.sound && e.video.hasAudio)
        update(id) { $0.choice = c; $0.phase = .ready }
    }

    /// "Use for all": the same sound answer and start (kept inside each video's own length) for every video that is asking.
    public func chooseAll(_ choice: LibraryChoice) {
        for e in asking { choose(e.id, LibraryChoice(start: min(choice.start, LibraryCut.maxStart(duration: e.video.duration)), sound: choice.sound)) }
    }

    public func remove(_ id: String) { reopened.removeAll { $0 == id }; entries.removeAll { $0.id == id } }

    public func clear() { reopened = []; entries = [] }

    /// The choices of the videos the person answered, for `library_media` (an unanswered video is sent as its id: from the start, no sound).
    public func choices() -> [String: LibraryChoice] {
        var out: [String: LibraryChoice] = [:]
        for e in entries { if let c = e.choice { out[e.id] = c } }
        return out
    }

    private func touch() { let e = entries; entries = e }
    private func update(_ id: String, _ f: (inout LibraryClip) -> Void) { if let i = entries.firstIndex(where: { $0.id == id }) { f(&entries[i]) } }

    #if DEBUG
    public func debugSet(_ list: [LibraryClip]) { entries = list }
    #endif
}
