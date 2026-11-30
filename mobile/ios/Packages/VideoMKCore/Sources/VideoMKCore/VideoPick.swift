import Foundation

/// One video the system picker handed over: a way to get its file (copied into our own folder). The app wraps a `PhotosPickerItem`; tests use fakes.
/// A video that could not be turned into a usable clip file, and why in the app's own calm words (`ClipFailure(problem).body()`): the first seconds could not be cut from a huge original,
/// the file is too big to look at, and so on. Anything else a source throws is "could not be read".
public struct PickedMovieError: Error, Equatable, Sendable {
    public let problem: ClipProblem
    public init(_ problem: ClipProblem) { self.problem = problem }
}

public protocol PickedMovieSource: Sendable {
    func loadMovie() async throws -> URL
}

/// R207: what happens to the videos of one "From your phone" pick. There is never a silent no-op: the tiles appear at once (with their spinner) and, for anything that does not
/// go in, ONE plain sentence is said (`say`), whatever the reason (the video is full, a file could not be read, iCloud did not deliver it).
public enum VideoPick {
    /// `sources` in the order picked. Clips and library videos share one cap; the file is handed to `provide` the moment it arrives.
    @MainActor public static func attach(_ sources: [any PickedMovieSource], to clips: ClipsModel, say: @MainActor (String) -> Void) async {
        guard !sources.isEmpty else { return }
        let ids = clips.reserve(sources.count)
        if ids.count < sources.count { say(shortfall(clips)) }      // nothing or not all fits: the reason is said, never a quiet drop
        var unreadable = 0
        var said: [String] = []
        for (source, id) in zip(sources, ids) {
            guard clips.isWanted(id) else { continue }
            do {
                let file = try await source.loadMovie()
                if clips.isWanted(id) { clips.provide(id, file: file) } else { try? FileManager.default.removeItem(at: file) }
            } catch {
                guard clips.isWanted(id) else { continue }
                let problem = (error as? PickedMovieError)?.problem ?? .badFile
                clips.provideFailed(id, problem: problem)
                if problem == .badFile { unreadable += 1 } else { let line = ClipFailure(problem).body(); if !said.contains(line) { said.append(line) } }
            }
        }
        if unreadable > 0 { say(tr("attach.video_unreadable", unreadable)) }
        for line in said { say(line) }
    }

    /// Why not every picked video got a tile, in one plain sentence: the plan says no (off, paused, today's clips used, its plan), the plan's clips per video are full, or the cap of six.
    /// Read right after `reserve`, so a full video reads as full.
    @MainActor public static func shortfall(_ clips: ClipsModel) -> String {
        let entry = VideoClipRules.entry(clips.caps, leftToday: clips.leftToday, clipsInVideo: clips.counted + clips.libraryVideos + clips.photosAttached)   // R230: photos and videos are one total
        if entry != .enabled { return VideoClipRules.refusal(entry, clipsPerVideo: clips.caps?.clipsPerVideo) }
        return VideoCap.message()
    }
}
