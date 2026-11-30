import Foundation
import Observation

// A video of My media used in a new video (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6). The library keeps the whole video. R252: nothing is asked; the app sends `library_media` entries as
// `{id, start 0, sound}` where `sound` is the one Options switch "Use the sound of my videos" (and the video has sound), and the SERVER prepares the cut after Create has been accepted
// (R192, docs/CREATE_FIRE_AND_FORGET_DESIGN.md); a video with the same choices is prepared once (the server caches it). Nothing here calls the server and nothing here ever holds Create back.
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

public struct LibraryClip: Identifiable, Sendable, Equatable {
    public let video: LibraryPhoto
    public var choice: LibraryChoice
    public var id: String { video.id }
    public init(video: LibraryPhoto, choice: LibraryChoice) { self.video = video; self.choice = choice }
}

public enum LibraryClipWords {
    /// What a tile in the Create strip says to a screen reader.
    public static func tile(_ e: LibraryClip) -> String {
        [tr("mvid.a11y.video"), e.video.duration.flatMap { $0 > 0 ? DurationFormat.spoken($0) : nil }].compactMap { $0 }.joined(separator: ", ")
    }
}

/// All the My media videos of the draft. Lives in the Create model. `sync` follows the draft's library list: a new video is ready at once with `{start 0, sound}` (no question); `setSound` follows
/// the Options switch for every video. There is no preparing, no waiting and no gate: Create sends `{id, start, sound}` with `prepare_after_create` and the server prepares the cut after it has accepted the request.
@MainActor @Observable
public final class LibraryClipsModel {
    public private(set) var entries: [LibraryClip] = []
    public private(set) var sound = true

    public init() {}

    /// The draft's My media items changed: new videos come in (ready), videos that left go. Photos are ignored.
    public func sync(_ items: [LibraryPhoto]) {
        var seen = Set<String>()
        let videos = items.filter(\.isVideo).filter { seen.insert($0.id).inserted }
        let byID = Dictionary(entries.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        let next = videos.map { v -> LibraryClip in
            if let old = byID[v.id] { return LibraryClip(video: v, choice: old.choice) }      // the list answer has the real length; the detail may arrive later: keep what is known
            return LibraryClip(video: v, choice: LibraryChoice(start: 0, sound: sound && v.hasAudio))
        }
        if next != entries { entries = next }
    }

    public var isEmpty: Bool { entries.isEmpty }
    public func entry(_ id: String) -> LibraryClip? { entries.first { $0.id == id } }

    /// The Options switch: every video of the draft follows it (a video with no sound never uses any).
    public func setSound(_ on: Bool) {
        sound = on
        entries = entries.map { LibraryClip(video: $0.video, choice: LibraryChoice(start: 0, sound: on && $0.video.hasAudio)) }
    }

    public func remove(_ id: String) { entries.removeAll { $0.id == id } }

    public func clear() { entries = [] }

    /// The choices of the videos, for `library_media` (`{id, start, sound}`).
    public func choices() -> [String: LibraryChoice] {
        var out: [String: LibraryChoice] = [:]
        for e in entries { out[e.id] = e.choice }
        return out
    }

    #if DEBUG
    public func debugSet(_ list: [LibraryClip]) { entries = list }
    #endif
}
