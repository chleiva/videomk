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
    /// R296: the file and when its ORIGINAL was filmed (read before any cut, so never the cut's own creation time). A source that does not know says nil.
    func loadMovieWithTime() async throws -> (url: URL, filmed: VideoWhen?)
}

public extension PickedMovieSource {
    func loadMovieWithTime() async throws -> (url: URL, filmed: VideoWhen?) { (try await loadMovie(), nil) }
}

/// R207: what happens to the videos of one "From your phone" pick. There is never a silent no-op: the tiles appear at once (with their spinner) and, for anything that does not
/// go in, ONE plain sentence is said (`say`), whatever the reason (the video is full, a file could not be read, iCloud did not deliver it).
public enum VideoPick {
    /// `sources` in the order picked. Clips and library videos share one cap; the file is handed to `provide` the moment it arrives.
    @MainActor public static func attach(_ sources: [any PickedMovieSource], to clips: ClipsModel, seqs: [Int?] = [], say: @MainActor (String) -> Void) async {
        guard !sources.isEmpty else { return }
        let byDay = clips.limitedByDay      // read BEFORE the tiles are reserved (they use up the allowance)
        let ids = clips.reserve(sources.count, seqs: seqs)
        if ids.count < sources.count { say(shortfall(clips, byDay: byDay && ids.count < sources.count)) }      // nothing or not all fits: the reason is said, never a quiet drop
        var unreadable = 0
        var said: [String] = []
        for (source, id) in zip(sources, ids) {
            guard clips.isWanted(id) else { continue }
            do {
                let (file, filmed) = try await source.loadMovieWithTime()
                if clips.isWanted(id) { clips.provide(id, file: file, filmed: filmed) } else { try? FileManager.default.removeItem(at: file) }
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

    /// Why not every picked video got a tile, in one plain sentence: the plan says no (off, paused, today's clips used, its plan), the plan's clips per video are full, or the one total is full.
    /// Read right after `reserve`, so a full video reads as full.
    /// R289: `byDay`: the clips left today (the server's own daily number) ran out before the one total did; "Full: 30 of 30" would then be untrue (a real QA account showed exactly that with 2 clips left of 3).
    @MainActor public static func shortfall(_ clips: ClipsModel, byDay: Bool = false) -> String {
        let entry = VideoClipRules.entry(clips.caps, leftToday: clips.leftToday)      // R230: photos and videos are one total; R252: no separate cap on videos
        if entry != .enabled { return VideoClipRules.refusal(entry) }
        if byDay { return VideoClipRules.refusal(.disabled(.dailyLimit)) }
        return VideoCap.fullMessage(attached: VideoCap.max)
    }
}
