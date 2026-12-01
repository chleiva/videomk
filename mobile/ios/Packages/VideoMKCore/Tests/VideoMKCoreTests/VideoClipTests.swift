import Foundation
import Testing
@testable import VideoMKCore

private let caps = VideoUploadCapabilities(maxBytes: 1000)          // a 1000-byte cap: a 2 KB test file is "over the limit" without a 25 MB array
private let bigCaps = VideoUploadCapabilities()
private func clipFile(_ name: String = "a.mp4", bytes: Int = 2048) throws -> URL {
    let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ClipTests-\(UUID().uuidString)", isDirectory: true)
    try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    // R357: every file is its own recording (a unique first chunk): the tray skips a repeat of the same content
    var d = Data((0..<bytes).map { UInt8($0 % 251) }); for (i, b) in Array(UUID().uuidString.utf8).prefix(min(36, bytes)).enumerated() { d[i] = b }
    let url = dir.appendingPathComponent(name); try d.write(to: url); return url
}
private func readyInfo(_ id: String = "c1", audio: Bool = false, state: String? = nil, used: Bool? = nil) -> ClipInfo {
    ClipInfo(id: id, status: "ready", useAudio: audio, duration: 5, sourceDuration: 18, trimmed: true, hasAudio: true, audioUsed: used ?? audio, audioState: state ?? (audio ? "speech" : "off"), width: 1080, height: 1920)
}
private let analysing = ClipInfo(id: "c1", status: "analysing")

private final class Clock: @unchecked Sendable { var t = 0.0 }

private final class ScriptedAPI: ClipServing, @unchecked Sendable {
    var statuses: [ClipInfo] = [analysing, readyInfo()]
    var slotError: Error?, statusError: Error?, duplicate: ClipInfo?
    var created: [(Int, String, Bool)] = [], hashes: [String?] = [], deleted: [String] = []
    var analysed = 0, looks = 0, left = 2
    var beforeStatus: (@Sendable () -> Void)?   // runs just before every status answer (a phone that slept through the wait)
    func createSlot(size: Int, contentType: String, useAudio: Bool, sha256: String?) async throws -> ClipSlotAnswer {
        if let slotError { throw slotError }
        created.append((size, contentType, useAudio)); hashes.append(sha256)
        if let duplicate { return .duplicate(duplicate) }
        defer { left -= 1 }
        return .slot(id: "c1", url: URL(string: "https://s3.test/in")!, fields: ["key": "in/u/c1"], clipsLeftToday: left)
    }
    func analyse(id: String) async throws -> ClipInfo { analysed += 1; return ClipInfo(id: id, status: "analysing") }
    func status(id: String) async throws -> ClipInfo { beforeStatus?(); if let statusError { throw statusError }; defer { looks += 1 }; return statuses[min(looks, statuses.count - 1)] }
    func delete(id: String) async throws { deleted.append(id) }
}

/// R296: remembers the time of the ORIGINAL the model handed to the slot call.
private final class FilmedAPI: ClipServing, @unchecked Sendable {
    private let lock = NSLock(); private var seen: [VideoWhen?] = []      // two clips go up at the same time: the list is guarded
    var filmed: [VideoWhen?] { lock.withLock { seen } }
    private func record(_ w: VideoWhen?) { lock.withLock { seen.append(w) } }
    func createSlot(size: Int, contentType: String, useAudio: Bool, sha256: String?) async throws -> ClipSlotAnswer { throw APIError.server }      // the new call is used
    func createSlot(size: Int, contentType: String, useAudio: Bool, sha256: String?, filmed: VideoWhen?) async throws -> ClipSlotAnswer {
        record(filmed)
        return .slot(id: "c1", url: URL(string: "https://s3.test/in")!, fields: ["key": "in/u/c1"], clipsLeftToday: 2)
    }
    func analyse(id: String) async throws -> ClipInfo { ClipInfo(id: id, status: "analysing") }
    func status(id: String) async throws -> ClipInfo { readyInfo() }
    func delete(id: String) async throws {}
}

private final class RecordingUploader: ClipUploading, @unchecked Sendable {
    var error: Error?; var seen: [(Bool, Int, String)] = []
    func upload(file: URL, to url: URL, fields: [String: String], contentType: String, progress: @escaping @Sendable (Double) -> Void) async throws {
        seen.append((FileManager.default.fileExists(atPath: file.path), (try? file.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0, contentType))
        progress(0.5); if let error { throw error }; progress(1)
    }
}

/// Holds every upload until `open()`, and remembers how many were in flight at once.
private final class HoldingUploader: ClipUploading, @unchecked Sendable {
    private let lock = NSLock(); private var inFlight = 0, opened = false; private var peak = 0
    var most: Int { lock.lock(); defer { lock.unlock() }; return peak }
    func open() { lock.lock(); opened = true; lock.unlock() }
    private func enter() { lock.lock(); inFlight += 1; peak = max(peak, inFlight); lock.unlock() }
    private func leave() { lock.lock(); inFlight -= 1; lock.unlock() }
    private var isOpen: Bool { lock.lock(); defer { lock.unlock() }; return opened }
    func upload(file: URL, to url: URL, fields: [String: String], contentType: String, progress: @escaping @Sendable (Double) -> Void) async throws {
        enter(); defer { leave() }
        while !isOpen { try await Task.sleep(for: .milliseconds(3)) }
    }
}

private final class FakeMedia: ClipMediaTools, @unchecked Sendable {
    var probeResult: ClipProbe? = ClipProbe(duration: 4, hasAudio: true, width: 1080, height: 1920, thumbnail: Data([1]))
    var trimOK = true, trimmedBytes = 600, trims = 0, keptAudio: Bool?
    func probe(_ file: URL) async -> ClipProbe? { probeResult }
    func trim(_ src: URL, to dst: URL, seconds: Double, keepAudio: Bool) async -> Bool { trims += 1; keptAudio = keepAudio; if trimOK { try? Data(count: trimmedBytes).write(to: dst) }; return trimOK }
    func thumbnail(_ file: URL) async -> Data? { Data([9]) }
}

@MainActor private func model(_ api: (any ClipServing)? = ScriptedAPI(), up: any ClipUploading = RecordingUploader(), media: FakeMedia = FakeMedia(), caps c: VideoUploadCapabilities = bigCaps, clock: Clock = Clock()) -> ClipsModel {
    var timing = ClipTiming(); timing.sleep = { clock.t += $0; await Task.yield() }; timing.now = { clock.t }
    let m = ClipsModel(media: media, directory: FileManager.default.temporaryDirectory.appendingPathComponent("clips-\(UUID().uuidString)"), uploader: up, timing: timing)
    m.attach(api: api); m.setCaps(c); return m
}
@MainActor private func settle(_ m: ClipsModel, until done: (ClipsModel) -> Bool) async { for _ in 0..<500 where !done(m) { try? await Task.sleep(for: .milliseconds(5)) } }
/// R252: nothing is asked: the one switch decides the sound, the clip goes up by itself.
@MainActor private func addAnswered(_ m: ClipsModel, keep: Bool, file: URL? = nil) async throws -> String {
    m.setSound(keep)
    #expect(m.add(file: try file ?? clipFile()))
    await settle(m) { !($0.entries.last?.phase.isBusy ?? true) }
    return m.entries.last!.id
}
@MainActor private func failure(_ m: ClipsModel) -> ClipProblem? { if case .failed(let f)? = m.entries.last?.phase { f.problem } else { nil } }

@Suite struct VideoClipRulesTests {
    @Test func capabilitiesCarryVideoUploadOnlyWhenTheServerSendsIt() throws {
        let off = try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{"aspects":[{"id":"16:9","label":"Landscape","ready":true}]}"#.utf8))
        #expect(off.videoUpload == nil)
        let on = try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{"aspects":[{"id":"16:9","label":"Landscape","ready":true}],"video_upload":{"enabled":true,"available":true,"paused":false,"clips_per_day":3,"clips_left_today":3,"clips_per_video":2,"max_bytes":26214400,"used_seconds":5.0,"formats":["video/mp4","video/quicktime"],"api_url":"https://nct71w0g7b.execute-api.eu-west-1.amazonaws.com"}}"#.utf8))
        let v = try #require(on.videoUpload)
        #expect(v.maxBytes == 26214400 && v.maxMB == 25 && v.clipsPerVideo == 2 && v.clipsLeftToday == 3 && v.usedSeconds == 5 && v.apiURL?.host == "nct71w0g7b.execute-api.eu-west-1.amazonaws.com")
        // the live QA answer today: feature off, clips_left_today null, api_url null
        let qa = try JSONDecoder().decode(VideoUploadCapabilities.self, from: Data(#"{"enabled":false,"available":false,"paused":false,"clips_per_day":25,"clips_left_today":null,"clips_per_video":6,"max_bytes":26214400,"used_seconds":5.0,"formats":["video/mp4"],"api_url":null,"requires_plan":null}"#.utf8))
        #expect(!qa.enabled && qa.apiURL == nil && qa.clipsPerVideo == 6)
    }

    @Test func theAddRowFollowsTheSwitchesThePlanTheDayAndTheVideo() {
        #expect(VideoClipRules.entry(nil, leftToday: nil) == .hidden)
        #expect(VideoClipRules.entry(VideoUploadCapabilities(enabled: false), leftToday: nil) == .hidden)
        #expect(VideoClipRules.entry(bigCaps, leftToday: nil) == .enabled)
        #expect(VideoClipRules.entry(VideoUploadCapabilities(available: false, paused: true), leftToday: nil) == .disabled(.paused))
        #expect(VideoClipRules.entry(VideoUploadCapabilities(clipsLeftToday: 0), leftToday: nil) == .disabled(.dailyLimit))
        #expect(VideoClipRules.entry(bigCaps, leftToday: 0) == .disabled(.dailyLimit))
        #expect(VideoClipRules.entry(VideoUploadCapabilities(available: false, clipsLeftToday: 0, requiresPlan: "pro"), leftToday: nil) == .disabled(.requiresPlan, plan: "pro"))
    }

    @Test func typeAndSanityAreCheckedOnTheOriginalAndAnythingLongerThanTheServersSecondsIsAlwaysCut() {
        let d = { (size: Int?, type: String?, dur: Double?) in VideoClipRules.decide(size: size, contentType: type, duration: dur, caps: bigCaps) }
        #expect(d(5_000_000, "video/mp4", 4) == .asIs && d(bigCaps.maxBytes, "video/quicktime", 15.5) == .asIs)
        #expect(d(5_000_000, "video/mp4", 15.6) == .trimFirst)                                                  // small and long: still cut (saves data and cost)
        #expect(d(900 * 1024 * 1024, "video/mp4", 90) == .trimFirst)                                           // a 900 MB original is fine: the size check is on the cut
        #expect(d(nil, "VIDEO/MP4; codecs=avc1", nil) == .trimFirst)                                           // unknown length: try the cut
        // R207: a long or huge original is a fine source for the first 5 seconds: it is cut, never refused for its length or size
        #expect(d(VideoClipRules.absurdBytes + 1, "video/mp4", 30) == .trimFirst)
        #expect(d(VideoClipRules.absurdBytes + 1, "video/mp4", 4) == .reject(.tooLarge))      // a short file this big is not a clip
        #expect(d(5_000_000, "video/mp4", 601) == .trimFirst)
        #expect(d(8_000_000_000, "video/quicktime", 1800) == .trimFirst)                       // 30 minutes of 4K
        #expect(d(5_000_000, "image/jpeg", 3) == .reject(.badFile) && d(5_000_000, nil, 3) == .reject(.badFile) && d(0, "video/mp4", 3) == .reject(.badFile))
        #expect(VideoClipRules.afterTrim(bytes: 1_000_000, caps: bigCaps) == nil)
        #expect(VideoClipRules.afterTrim(bytes: bigCaps.maxBytes + 1, caps: bigCaps) == .tooLarge && VideoClipRules.afterTrim(bytes: nil, caps: bigCaps) == .cutFailed)   // a failed cut is NOT a size problem
    }

    /// The tests of this package run in parallel, so none of them changes the global number: they check the pure rule and the decoding.
    @Test func theSecondsUsedFollowTheServerNeverAConstant() throws {
        #expect(VideoClipRules.defaultUsedSeconds == 15 && VideoClipRules.cutAfterSeconds == Double(VideoClipRules.usedSeconds) + 0.5, "until the server speaks: the number it says today")
        #expect(VideoClipRules.resolve(30) == 30 && VideoClipRules.resolve(nil) == 15 && VideoClipRules.resolve(0) == 15 && VideoClipRules.resolve(-3) == 15, "an invalid number is not said")
        let caps = try JSONDecoder().decode(VideoUploadCapabilities.self, from: Data(#"{"enabled":true,"used_seconds":15.0}"#.utf8))
        #expect(caps.usedSeconds == 15)
        #expect(try JSONDecoder().decode(VideoUploadCapabilities.self, from: Data(#"{"enabled":true,"used_seconds":30}"#.utf8)).usedSeconds == 30, "the number comes from the server's answer")
        #expect(try JSONDecoder().decode(VideoUploadCapabilities.self, from: Data(#"{"enabled":true}"#.utf8)).usedSeconds == 15)
    }

    @Test func createBodyHasExactlyTheWireFieldsAndTheChoiceIsNeverEmpty() {
        let b = VideoClipRules.createBody(size: 123, contentType: "video/mp4", useAudio: true, sha256: "ab12")
        #expect(Set(b.keys) == ["size_bytes", "content_type", "use_audio", "sha256"] && b["use_audio"] as? Bool == true && b["size_bytes"] as? Int == 123)
        let n = VideoClipRules.createBody(size: 1, contentType: "video/mp4", useAudio: false, sha256: nil)
        #expect(n["sha256"] == nil && n["use_audio"] as? Bool == false)
    }

    @Test func createNeverGoesOnSilentlyWithoutAClipThatIsNotReady() {
        func e(_ phase: ClipPhase, _ sid: String? = nil) -> ClipEntry { ClipEntry(phase: phase, serverID: sid) }
        #expect(VideoClipRules.createGate([]) == .go && VideoClipRules.createGate([e(.ready, "s1")]) == .go)
        #expect(VideoClipRules.createGate([e(.ready, "s1"), e(.failed(ClipFailure(.rejected)))]) == .remove)   // the owner's case: a refused clip next to photos, Create used to send the photos alone
        #expect(VideoClipRules.createGate([e(.failed(ClipFailure(.stalled)))]) == .go, "R192: a stalled clip (the server did not answer) never holds Create; it is not part of the video because it never was ready")
        #expect(VideoClipRules.createGate([e(.analysing(slow: true))]) == .wait)
        #expect(VideoClipRules.createGate([e(.failed(ClipFailure(.rejected))), e(.preparing)]) == .wait)
    }

    @Test func videoAssetsCarryReadyIdsOnlyInOrderAtMostThePlansLimit() {
        func e(_ phase: ClipPhase, _ sid: String?) -> ClipEntry { ClipEntry(phase: phase, serverID: sid) }
        let list = [e(.ready, "s1"), e(.analysing(slow: false), "s2"), e(.ready, "s3"), e(.failed(ClipFailure(.rejected)), "s4"), e(.ready, "s5"), e(.uploading(0.1), nil)]
        #expect(VideoClipRules.videoAssets(list, perVideo: 2) == ["s1", "s3"] && VideoClipRules.videoAssets(list, perVideo: 6) == ["s1", "s3", "s5"] && VideoClipRules.videoAssets([], perVideo: 2).isEmpty)
    }

    @Test func pollingIsEvery1SecondFor10SecondsThen2ThenFour() {
        #expect(VideoClipRules.pollInterval(elapsed: 0) == 1 && VideoClipRules.pollInterval(elapsed: 9.9) == 1 && VideoClipRules.pollInterval(elapsed: 10) == 2)
        #expect(VideoClipRules.pollInterval(elapsed: 29.9) == 2 && VideoClipRules.pollInterval(elapsed: 30) == 4 && VideoClipRules.slowAfter == 45)
    }

    @Test func thePickerAllowanceIsTheRoomInTheVideoAndTodaysClipsLeftNeverBelowZero() {
        let c = VideoUploadCapabilities(clipsPerDay: 10, clipsLeftToday: 4, clipsPerVideo: 6)
        func e(_ phase: ClipPhase = .ready, _ sid: String? = "s") -> ClipEntry { ClipEntry(phase: phase, serverID: sid) }
        #expect(VideoClipRules.allowance(c, leftToday: nil, entries: []) == 4)
        #expect(VideoClipRules.allowance(VideoUploadCapabilities(clipsPerDay: 10, clipsLeftToday: 10, clipsPerVideo: 6), leftToday: 10, entries: [e(), e(), e(), e()]) == 10, "R252: no cap on videos but the one total, which the caller applies")
        #expect(VideoClipRules.allowance(VideoUploadCapabilities(clipsPerDay: 10, clipsLeftToday: 10, clipsPerVideo: 6), leftToday: 10, entries: [e(), e(), e(), e(), e(.failed(ClipFailure(.rejected))), e(.preparing, nil)]) == 9, "today's clips not yet taken by clips still on their way")
        #expect(VideoClipRules.allowance(c, leftToday: 0, entries: []) == 0 && VideoClipRules.allowance(nil, leftToday: 5, entries: []) == 0)
        #expect(VideoClipRules.allowance(VideoUploadCapabilities(clipsPerDay: 0, clipsLeftToday: 0, clipsPerVideo: 6), leftToday: 0, entries: []) == Int.max)   // no daily limit
    }

    @Test func everyProblemHasItsOwnWordsInBothLanguages() {
        for lang in [AppLanguage.en, .es] {
            Localization.$override.withValue(lang) {
                var titles = Set<String>()
                for p in ClipProblem.allCases { let f = ClipFailure(p); #expect(!f.title.isEmpty && !f.body().isEmpty && !f.title.hasPrefix("vclip.") && !f.body().hasPrefix("vclip.") && titles.insert(f.title).inserted) }
            }
        }
        #expect(ClipFailure(.tooLarge).body(maxMB: 150) == "This video is still too large after cutting (limit 150 MB). Try a shorter or lower-resolution video.")
        #expect(ClipFailure(.rejected).title == "We couldn't use this video" && ClipFailure(.rejected).body() == "Try a different one." && ClipFailure(.plan, serverMessage: "Needs Pro").body() == "Needs Pro")
        #expect(ClipFailure(.prepFailed).title == "Couldn't prepare this video")
        Localization.$override.withValue(.es) { #expect(ClipFailure(.cutFailed).title == "No pudimos preparar este video") }
    }

    @Test func serverCodesBecomeTheRightProblems() {
        #expect(ClipProblem.from(http: 503, code: "video_upload_paused") == .paused && ClipProblem.from(http: 429, code: "video_upload_quota") == .dailyLimit && ClipProblem.from(http: 403, code: "video_upload_plan") == .plan)
        #expect(ClipProblem.from(http: 413, code: "too_big") == .tooLarge && ClipProblem.from(http: 400, code: "bad_request") == .badFile && ClipProblem.from(http: 400, code: "rejected") == .rejected && ClipProblem.from(http: 503, code: nil) == .paused)
        #expect(VideoClipRules.failure(for: ClipRefusal(http: 429, code: nil, text: "Your account is paused for a while.", accountPaused: true)).body() == "Your account is paused for a while.")
        #expect(VideoClipRules.failure(for: APIError.network).problem == .offline)
        #expect(!ClipProblem.rejected.canRetry && ClipProblem.prepFailed.canRetry && ClipProblem.offline.canRetry && !ClipProblem.dailyLimit.canRetry)
    }
}

@MainActor @Suite struct ClipJourneyTests {
    @Test func aClipWithSoundGoesUpByItselfWithNoQuestionAndIsCheckedAndReady() async throws {
        let api = ScriptedAPI(), up = RecordingUploader(), m = model(api, up: up)
        #expect(m.add(file: try clipFile()))
        await settle(m) { $0.entries.first?.phase == .ready }
        #expect(m.entries[0].serverID == "c1" && m.readyIDs == ["c1"] && api.analysed == 1 && api.hashes[0]?.count == 64)
        #expect(api.created[0].0 == 2048 && api.created[0].1 == "video/mp4" && api.created[0].2 == true, "the sound follows the one switch, on by default")
        #expect(up.seen.count == 1 && up.seen[0].0 && up.seen[0].1 == 2048 && up.seen[0].2 == "video/mp4")
        #expect(m.leftToday == 2)
    }

    @Test func aClipIsSentWithTheTimeItsOriginalWasFilmedAndAnOldServiceStillWorks() async throws {
        let api = FilmedAPI(), m = model(api)
        #expect(m.add(file: try clipFile("a.mp4"), filmed: VideoWhen(taken: "2026-07-15T09:30:00", tz: "+02:00")))
        #expect(m.add(file: try clipFile("b.mp4")))      // no time known: none is sent
        await settle(m) { $0.entries.count == 2 && $0.entries.allSatisfy { $0.phase == .ready } }
        #expect(Set(api.filmed.map { $0?.taken ?? "none" }) == ["2026-07-15T09:30:00", "none"])
        #expect(m.entries.first?.captured == VideoWhen(taken: "2026-07-15T09:30:00", tz: "+02:00") && m.entries.last?.captured == nil)
        // a service that has only the old call (the fakes, an older server client) gets the old call
        let old = ScriptedAPI(), m2 = model(old)
        #expect(m2.add(file: try clipFile("c.mp4"), filmed: VideoWhen(taken: "2026-07-15T09:30:00")))
        await settle(m2) { $0.entries.first?.phase == .ready }
        #expect(old.created.count == 1)
    }

    @Test func aBatchGoesUpWithNoQuestionAndTheSoundFollowsTheSwitchForEveryClip() async throws {
        let api = ScriptedAPI(), media = FakeMedia(); api.statuses = [readyInfo()]
        let m = model(api, media: media, caps: VideoUploadCapabilities(clipsPerDay: 10, clipsLeftToday: 10, clipsPerVideo: 6))
        let ids = m.reserve(4, seqs: [10, 11, 12, 13])
        #expect(ids.count == 4 && m.entries.map(\.phase) == Array(repeating: ClipPhase.inspecting, count: 4) && m.entries.map(\.seq) == [10, 11, 12, 13])   // the tiles are there at once, with their place in the order
        media.probeResult = ClipProbe(duration: 4, hasAudio: true, width: 100, height: 100)
        m.provide(ids[0], file: try clipFile("a.mp4"))
        await settle(m) { $0.entries[0].phase == .ready }
        media.probeResult = ClipProbe(duration: 4, hasAudio: false, width: 100, height: 100)
        m.provide(ids[1], file: try clipFile("b.mp4"))      // a file with no sound never asks for any
        await settle(m) { $0.entries[1].phase == .ready }
        #expect(api.created.map(\.2).sorted { !$0 && $1 } == [false, true])
        m.setSound(false)
        media.probeResult = ClipProbe(duration: 4, hasAudio: true, width: 100, height: 100)
        m.provide(ids[2], file: try clipFile("c.mp4"))       // a clip read later follows the switch
        await settle(m) { $0.entries[2].phase == .ready }
        #expect(api.created.last?.2 == false)
    }

    @Test func aBatchIsCutToTheAllowance() async throws {
        let m = model(caps: VideoUploadCapabilities(clipsPerDay: 3, clipsLeftToday: 2, clipsPerVideo: 5))
        #expect(m.reserve(5).count == 2 && m.reserve(1).isEmpty)
    }

    @Test func atMostTwoClipsAreSentAtATimeAndTheRestWait() async throws {
        let gate = HoldingUploader(), media = FakeMedia(); media.probeResult = ClipProbe(duration: 3, hasAudio: false, width: 100, height: 100)
        let m = model(ScriptedAPI(), up: gate, media: media, caps: VideoUploadCapabilities(clipsPerDay: 10, clipsLeftToday: 10, clipsPerVideo: 6))
        let ids = m.reserve(4)
        for (i, id) in ids.enumerated() { m.provide(id, file: try clipFile("c\(i).mp4")) }
        await settle(m) { gate.most == 2 && $0.entries.filter { if case .uploading = $0.phase { true } else { false } }.count == 2 && $0.entries.filter { $0.phase == .queued }.count == 2 }  // wait until both uploads have really entered the uploader, not only until the phase flips
        #expect(gate.most == 2 && m.isBusy)
        gate.open()
        await settle(m) { $0.entries.allSatisfy { $0.phase == .ready } }
        #expect(gate.most == 2 && m.readyCount == 4)
    }

    @Test func aFileWithoutSoundIsNeverAskedAndGoesUpSilent() async throws {
        let api = ScriptedAPI(), media = FakeMedia(); media.probeResult = ClipProbe(duration: 4, hasAudio: false, width: 1920, height: 1080)
        let m = model(api, media: media)
        #expect(m.add(file: try clipFile()))
        await settle(m) { $0.entries.first?.phase == .ready }
        #expect(api.created[0].2 == false)
    }

    @Test func anAlreadyReadyFileIsReadyAtOnceWithoutAnUpload() async throws {
        let api = ScriptedAPI(); api.duplicate = readyInfo("c7"); let up = RecordingUploader(), m = model(api, up: up)
        _ = try await addAnswered(m, keep: false)
        #expect(m.entries[0].phase == .ready && m.entries[0].serverID == "c7" && up.seen.isEmpty && api.analysed == 0 && m.leftToday == 3)
    }

    @Test func aClipLongerThan5SecondsIsAlwaysCutOnThePhoneFirst() async throws {
        let api = ScriptedAPI(), up = RecordingUploader(), media = FakeMedia(); media.trimmedBytes = 600; media.probeResult = ClipProbe(duration: 18, hasAudio: true, width: 3840, height: 2160, thumbnail: Data([1]))
        let m = model(api, up: up, media: media)   // the cap is huge: the file is small, and it is cut all the same
        _ = try await addAnswered(m, keep: false)
        #expect(media.trims == 1 && media.keptAudio == false && api.created[0].0 == 600 && api.created[0].1 == "video/mp4" && up.seen.first?.1 == 600)
        #expect(m.entries[0].phase == .ready && m.entries[0].trimmedOnPhone && m.filesOnDisk == 1)
    }

    @Test func aShortClipIsNotCut() async throws {
        let api = ScriptedAPI(), media = FakeMedia(); media.probeResult = ClipProbe(duration: 4, hasAudio: true, width: 3840, height: 2160, thumbnail: nil)
        let m = model(api, media: media)
        _ = try await addAnswered(m, keep: false)
        #expect(media.trims == 0 && api.created[0].0 == 2048)
    }

    @Test func aFailedCutSaysWeCouldNotPrepareItNeverTooLargeAndOffersUploadAnywayOnlyWhenTheOriginalFits() async throws {
        let api = ScriptedAPI(), media = FakeMedia(); media.trimOK = false; media.probeResult = ClipProbe(duration: 18, hasAudio: true, width: 1920, height: 1080, thumbnail: nil)
        let m = model(api, media: media)   // the 2 KB original is far under the cap
        _ = try await addAnswered(m, keep: true)
        guard case .failed(let f) = m.entries[0].phase else { Issue.record("not failed"); return }
        #expect(f.problem == .cutFailed && f.problem.canRetry && f.uploadAnyway && api.created.isEmpty && media.keptAudio == true)
        m.uploadAnyway(m.entries[0].id)
        await settle(m) { $0.entries.first?.phase == .ready }
        #expect(m.entries[0].phase == .ready && api.created[0].0 == 2048 && api.created[0].1 == "video/mp4" && media.trims == 1)   // the original goes up as it is, not cut twice
        // an original over the cap: only "Try again"
        let m2 = model(api, media: media, caps: caps)   // cap 1000 bytes, original 2048
        _ = try await addAnswered(m2, keep: false)
        guard case .failed(let f2) = m2.entries[0].phase else { Issue.record("not failed"); return }
        #expect(f2.problem == .cutFailed && !f2.uploadAnyway && m2.filesOnDisk == 1)   // the copy stays for Try again
        m2.uploadAnyway(m2.entries[0].id); #expect(failure(m2) == .cutFailed)   // ignored
        media.trimOK = true
        m2.retry(m2.entries[0].id)
        await settle(m2) { $0.entries.first?.phase == .ready }
        #expect(m2.entries[0].phase == .ready)
    }

    @Test func aCutThatIsStillTooBigIsBlockedWithTheSizeMessage() async throws {
        let api = ScriptedAPI(), media = FakeMedia(); media.trimmedBytes = 1001; media.probeResult = ClipProbe(duration: 18, hasAudio: true)
        let m = model(api, media: media, caps: caps)
        _ = try await addAnswered(m, keep: false)
        guard case .failed(let f) = m.entries[0].phase else { Issue.record("not failed"); return }
        #expect(f.problem == .tooLarge && !f.uploadAnyway && api.created.isEmpty)
    }

    @Test func anAbsurdTypeIsRefusedBeforeAnythingIsSentAndALongLengthIsNot() async throws {
        // R207: 700 seconds is no reason to refuse: the first seconds are cut from it
        let media = FakeMedia(); media.probeResult = ClipProbe(duration: 700, hasAudio: true)
        let m = model(media: media)
        #expect(m.add(file: try clipFile())); await settle(m) { $0.entries.first?.phase == .ready }
        #expect(failure(m) == nil && media.trims == 1)
        let m2 = model(); #expect(m2.add(file: try clipFile("a.png"))); await settle(m2) { !($0.entries.first?.phase.isBusy ?? true) }
        #expect(failure(m2) == .badFile)
    }

    @Test func aRefusedClipSaysOnlyTheGenericWordsAndOffersNoRetry() async throws {
        let api = ScriptedAPI(); api.statuses = [ClipInfo(id: "c1", status: "rejected", code: "rejected", message: "internal detail")]
        let m = model(api); _ = try await addAnswered(m, keep: false)
        guard case .failed(let f)? = m.entries.last?.phase else { Issue.record("not failed"); return }
        #expect(f.problem == .rejected && !f.problem.canRetry && f.body() == "Try a different one." && !(f.title + f.body()).contains("internal detail") && m.readyIDs.isEmpty)
    }

    @Test func aCheckThatCouldNotRunCanBeTriedAgainWithAFreshUpload() async throws {
        let api = ScriptedAPI(); api.statuses = [ClipInfo(id: "c1", status: "failed", code: "check_failed", message: "x")]; let up = RecordingUploader()
        let m = model(api, up: up); let id = try await addAnswered(m, keep: false)
        #expect(failure(m) == .prepFailed)
        api.statuses = [readyInfo("c2")]; api.looks = 0
        m.retry(id); await settle(m) { $0.entries.first?.phase == .ready }
        #expect(up.seen.count == 2 && api.deleted == ["c1"])
    }

    @Test func aLostConnectionDuringTheUploadIsARetryWithTheSameCopy() async throws {
        let up = RecordingUploader(); up.error = APIError.network; let api = ScriptedAPI()
        let m = model(api, up: up); let id = try await addAnswered(m, keep: false)
        #expect(failure(m) == .offline && m.filesOnDisk == 1)
        up.error = nil; api.statuses = [readyInfo("c1")]; api.looks = 0
        m.retry(id); await settle(m) { $0.entries.first?.phase == .ready }
        #expect(m.entries[0].phase == .ready)
    }

    @Test func quotaPauseAndPlanRefusalsAtTheDoorFailTheClip() async throws {
        for (e, want) in [(ClipRefusal(http: 429, code: "video_upload_quota"), ClipProblem.dailyLimit), (ClipRefusal(http: 503, code: "video_upload_paused"), .paused), (ClipRefusal(http: 403, code: "video_upload_plan", text: "Pro needed"), .plan)] {
            let api = ScriptedAPI(); api.slotError = e
            let m = model(api); _ = try await addAnswered(m, keep: false)
            #expect(failure(m) == want && !want.canRetry)
        }
    }

    @Test func pollingSaysStillPreparingAfter45SecondsStopsAt5MinutesAndCanKeepWaiting() async throws {
        let api = ScriptedAPI(); api.statuses = [analysing]; let clock = Clock()
        let m = model(api, clock: clock); let id = try await addAnswered(m, keep: false)
        #expect(failure(m) == .stalled && clock.t >= VideoClipRules.giveUp)
        api.statuses = [readyInfo("c1")]; api.looks = 0
        m.keepWaiting(id); await settle(m) { $0.entries.first?.phase == .ready }
        #expect(m.entries[0].phase == .ready)
    }

    @Test func aPhoneThatSleptPastTheFiveMinutesAsksOnceMoreBeforeItGivesUpAndFindsTheClipReady() async throws {   // R192
        let api = ScriptedAPI(); api.statuses = [readyInfo("c1")]; let clock = Clock()
        api.beforeStatus = { clock.t += 10 * 60 }          // the wait was a nap: ten minutes passed before the call
        let m = model(api, clock: clock); _ = try await addAnswered(m, keep: false)
        #expect(m.entries[0].phase == .ready, "the give-up is judged after a status call, never before it")
    }

    @Test func fiveFailedLooksInARowStopTheWait() async throws {
        let api = ScriptedAPI(); api.statusError = APIError.network
        let m = model(api); _ = try await addAnswered(m, keep: false)
        #expect(failure(m) == .stalled)
    }

    @Test func removingAClipStopsItDeletesTheCopyAndTheServerRecord() async throws {
        let api = ScriptedAPI(), m = model(api); let id = try await addAnswered(m, keep: false)
        #expect(m.filesOnDisk == 1)
        m.remove(id); try await Task.sleep(for: .milliseconds(50))
        #expect(m.entries.isEmpty && m.filesOnDisk == 0 && api.deleted == ["c1"] && m.readyIDs.isEmpty)
    }

    @Test func changingTheSwitchMakesAReadyClipAgainWithTheOtherChoice() async throws {
        let api = ScriptedAPI(), m = model(api); _ = try await addAnswered(m, keep: false)
        api.statuses = [readyInfo("c2", audio: true)]; api.looks = 0
        m.setSound(true)
        await settle(m) { $0.entries.first?.phase == .ready && $0.entries.first?.serverID == "c2" }
        #expect(api.created.map(\.2) == [false, true] && api.deleted == ["c1"] && m.entries[0].soundOn)
    }

    @Test func aClipWhoseSoundCouldNotBeUsedSaysSoAndStaysUsable() {
        #expect(readyInfo("c1", audio: true, state: "unscreened", used: false).soundDropped && !readyInfo("c1", audio: true).soundDropped && !readyInfo("c1").soundDropped)
    }

    @Test func afterAVideoIsStartedTheLocalCopiesGo() async throws {
        let m = model(); _ = try await addAnswered(m, keep: false)
        m.clearAfterSend(); #expect(m.entries.isEmpty && m.filesOnDisk == 0)
    }

    @Test func noApiIsACalmFailureNeverACrash() async throws {
        let m = model(nil); _ = try await addAnswered(m, keep: false)
        #expect(failure(m) == .other)
    }
}

/// The clip's processing is never described as a check: no video upload string and no string of videos in My media (`mvid.`), in any language of the catalog, says check, scan, verify, safe or review.
@Suite struct VideoClipWordingGate {
    @Test func noVideoUploadStringSaysCheckScanVerifySafeOrReview() throws {
        let forbidden = try NSRegularExpression(pattern: #"\b(check|checks|checking|checked|scan|scanning|scanned|verify|verifying|verified|verif|safe|safely|safety|review|reviewing|reviewed|compru|revis|escane|segur|analiz|chequ)"#, options: [.caseInsensitive])
        var seen = 0, languages = Set<String>()
        for (key, byLanguage) in LocalizationCatalog.shared.entries where key.hasPrefix("vclip.") || key.hasPrefix("mvid.") {
            for (lang, entry) in byLanguage {
                languages.insert(lang)
                for t in ([entry.value].compactMap { $0 } + Array(entry.plural.values)) {
                    seen += 1; #expect(forbidden.firstMatch(in: t, range: NSRange(t.startIndex..., in: t)) == nil, "\(key) [\(lang)]: \(t)")
                }
            }
        }
        #expect(seen > 150 && languages.isSuperset(of: ["en", "es"]))
    }
}

@Suite(.serialized) struct VideoClipWireTests {
    struct Auth: AuthorizationProviding { func authorization() async throws -> (idToken: String, userID: String) { ("tok-abc", "user-1") } }
    func api() -> ClipAPI {
        let c = URLSessionConfiguration.ephemeral; c.protocolClasses = [ClipStub.self]; ClipStub.requests = []
        let main = APIClient(config: AppConfig(apiBase: URL(string: "https://clip.test/prod")!, authDomain: URL(string: "https://auth.test")!, clientID: "cid"), auth: Auth(), session: URLSession(configuration: c), locale: { "en" })
        return ClipAPI(client: main, base: URL(string: "https://clip.test")!)
    }

    @Test func clipCallsGoToTheClipAPIWithTheSameTokenAndMapTheLiveShapes() async throws {
        let a = api()
        ClipStub.responses = [(201, #"{"id":"c9","upload":{"url":"https://s3.test/b","fields":{"key":"in/u/c9","Content-Type":"video/mp4"}},"expires_in":900,"max_bytes":26214400,"used_seconds":5.0,"use_audio":true,"clips_left_today":2}"#),
                              (200, #"{"duplicate":true,"clip":{"id":"c1","status":"ready","ready":true,"use_audio":false,"width":1920,"height":1080,"duration":5.0,"source_duration":5.0,"trimmed":false,"has_audio":false,"audio_used":false,"audio_state":"none"}}"#),
                              (202, #"{"clip":{"id":"c9","status":"analysing","ready":false,"use_audio":true}}"#), (200, #"{"clip":{"id":"c9","status":"rejected","code":"rejected","message":"x"}}"#), (204, "")]
        guard case .slot(let id, let url, let fields, let left) = try await a.createSlot(size: 2048, contentType: "video/mp4", useAudio: true, sha256: "deadbeef") else { Issue.record("no slot"); return }
        #expect(id == "c9" && url.host == "s3.test" && fields["key"] == "in/u/c9" && left == 2)
        guard case .duplicate(let clip) = try await a.createSlot(size: 10, contentType: "video/mp4", useAudio: false, sha256: "aa") else { Issue.record("no duplicate"); return }
        #expect(clip.ready && clip.width == 1920)
        let analysedStatus = try await a.analyse(id: "c9").status, polled = try await a.status(id: "c9").status
        #expect(analysedStatus == "analysing" && polled == "rejected")
        try await a.delete(id: "c9")
        let r = ClipStub.requests
        #expect(r.map(\.method) == ["POST", "POST", "POST", "GET", "DELETE"])
        #expect(r.map(\.path) == ["/users/user-1/video-uploads", "/users/user-1/video-uploads", "/users/user-1/video-uploads/c9/analyse", "/users/user-1/video-uploads/c9", "/users/user-1/video-uploads/c9"])
        let sent = try JSONSerialization.jsonObject(with: try #require(r[0].body)) as? [String: Any]
        #expect(Set((sent ?? [:]).keys) == ["size_bytes", "content_type", "use_audio", "sha256"])
    }

    @Test func everyRefusalBecomesTheRightProblem() async throws {
        let a = api()
        let cases: [(Int, String, ClipProblem)] = [(503, #"{"code":"video_upload_paused","message":"m"}"#, .paused), (429, #"{"code":"video_upload_quota","message":"m","can_upgrade":true}"#, .dailyLimit),
            (403, #"{"code":"video_upload_plan","message":"Needs Pro"}"#, .plan), (413, #"{"code":"too_big"}"#, .tooLarge), (400, #"{"code":"bad_request"}"#, .badFile), (400, #"{"code":"rejected"}"#, .rejected), (503, "", .paused)]
        for (code, body, want) in cases {
            ClipStub.responses = [(code, body)]
            do { _ = try await a.createSlot(size: 1, contentType: "video/mp4", useAudio: false, sha256: nil); Issue.record("no refusal") }
            catch { #expect(VideoClipRules.failure(for: error).problem == want) }
        }
        ClipStub.responses = [(429, #"{"status":"paused","message":"Your account is paused for a while.","retry_after":3600}"#)]
        do { _ = try await a.createSlot(size: 1, contentType: "video/mp4", useAudio: false, sha256: nil) } catch { #expect(VideoClipRules.failure(for: error).body() == "Your account is paused for a while.") }
    }

    @Test func generateSendsVideoAssetsOnlyWhenThereAreClips() async throws {
        let c = URLSessionConfiguration.ephemeral; c.protocolClasses = [ClipStub.self]; ClipStub.requests = []
        let main = APIClient(config: AppConfig(apiBase: URL(string: "https://clip.test/prod")!, authDomain: URL(string: "https://auth.test")!, clientID: "cid"), auth: Auth(), session: URLSession(configuration: c))
        ClipStub.responses = [(200, #"{"video_id":"v1"}"#), (200, #"{"video_id":"v2"}"#)]
        _ = try await main.startVideo(prompt: "A story about bees and honey in the garden", clientRequestID: "req-1", videoAssets: ["s1", "s3"])
        _ = try await main.startVideo(prompt: "A story about bees and honey in the garden", clientRequestID: "req-2")
        let a = try JSONSerialization.jsonObject(with: try #require(ClipStub.requests[0].body)) as? [String: Any]
        let b = try JSONSerialization.jsonObject(with: try #require(ClipStub.requests[1].body)) as? [String: Any]
        #expect(a?["video_assets"] as? [String] == ["s1", "s3"] && a?["client_request_id"] as? String == "req-1" && b?["video_assets"] == nil)
    }
}

final class ClipStub: URLProtocol, @unchecked Sendable {
    nonisolated(unsafe) static var requests: [(method: String, path: String, body: Data?)] = []
    nonisolated(unsafe) static var responses: [(Int, String)] = []
    override class func canInit(with request: URLRequest) -> Bool { request.url?.host == "clip.test" }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        var body = request.httpBody
        if body == nil, let s = request.httpBodyStream { s.open(); var d = Data(); var buf = [UInt8](repeating: 0, count: 4096); while s.hasBytesAvailable { let n = s.read(&buf, maxLength: buf.count); if n <= 0 { break }; d.append(buf, count: n) }; s.close(); body = d }
        Self.requests.append((request.httpMethod ?? "", request.url?.path ?? "", body))
        let (code, json) = Self.responses.isEmpty ? (200, "{}") : Self.responses.removeFirst()
        client?.urlProtocol(self, didReceive: HTTPURLResponse(url: request.url!, statusCode: code, httpVersion: nil, headerFields: nil)!, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(json.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() {}
}

// MARK: R357 the tray never holds the same file twice

private func bytes(_ n: Int, seed: Int = 0) -> Data { Data((0..<n).map { UInt8(($0 &* 31 &+ seed) % 251) }) }
private func fileWith(_ data: Data, name: String) throws -> URL {
    let dir = FileManager.default.temporaryDirectory.appendingPathComponent("DupTests-\(UUID().uuidString)", isDirectory: true)
    try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    let url = dir.appendingPathComponent(name); try data.write(to: url); return url
}

@Suite struct ContentIdentityTests {
    @Test func aCopyWithAnotherNameAndFolderHasTheSameIdentity() throws {
        let d = bytes(300_000)
        let a = try fileWith(d, name: "IMG_0001.MOV"), b = try fileWith(d, name: "7F3A-copy.mov")
        #expect(ContentIdentity.of(file: a) != nil && ContentIdentity.of(file: a) == ContentIdentity.of(file: b))
    }
    @Test func aDifferentSizeOrADifferentHeadOrTailIsAnotherFile() throws {
        let d = bytes(300_000)
        let base = ContentIdentity.of(file: try fileWith(d, name: "a.mov"))
        #expect(base != ContentIdentity.of(file: try fileWith(bytes(300_001), name: "b.mov")), "another size")
        var head = d; head[10] ^= 0xFF
        #expect(base != ContentIdentity.of(file: try fileWith(head, name: "c.mov")), "another first chunk")
        var tail = d; tail[tail.count - 5] ^= 0xFF
        #expect(base != ContentIdentity.of(file: try fileWith(tail, name: "d.mov")), "another last chunk")
    }
    @Test func smallAndTinyFilesAreRead() throws {
        #expect(ContentIdentity.of(file: try fileWith(bytes(10), name: "t.mov")) != nil)
        #expect(ContentIdentity.of(file: try fileWith(bytes(ContentIdentity.chunk), name: "e.mov")) != nil)
        #expect(ContentIdentity.of(file: try fileWith(bytes(ContentIdentity.chunk + 1), name: "f.mov")) != nil)
    }
    @Test func anEmptyOrMissingFileHasNoIdentityAndIsNeverARepeat() throws {
        #expect(ContentIdentity.of(file: try fileWith(Data(), name: "z.mov")) == nil)
        #expect(ContentIdentity.of(file: URL(fileURLWithPath: "/nonexistent/none.mov")) == nil)
        var t = TrayIdentities(); t.remember("a", nil)
        #expect(!t.isRepeat(nil) && !t.isRepeat(nil, except: "b"))
    }
    @Test func theTrayRemembersForgetsAndCounts() {
        var t = TrayIdentities()
        t.remember("a", "k1"); t.remember("b", "k2")
        #expect(t.isRepeat("k1") && !t.isRepeat("k1", except: "a") && !t.isRepeat("k3") && t.isRepeat("k3", also: ["k3"]))
        t.forget("a"); #expect(!t.isRepeat("k1"))
        t.skipOne(); t.skipOne(); #expect(t.skipped == 2)
        t.reset(); #expect(t.skipped == 0 && t.byItem.isEmpty)
    }
    @Test func theNoteIsPluralInBothLanguages() {
        #expect(TrayIdentities.note(0) == nil)
        #expect(TrayIdentities.note(1) == "1 duplicate skipped" && TrayIdentities.note(3) == "3 duplicates skipped")
        Localization.$override.withValue(.es) { #expect(TrayIdentities.note(1) == "Se omitió 1 duplicado" && TrayIdentities.note(3) == "Se omitieron 3 duplicados") }
    }
}

@MainActor @Suite struct ClipTrayDuplicateTests {
    @Test func theSameRecordingPickedTwiceIsOneTileAndTheRepeatIsCountedQuietly() async throws {
        let m = model(), told = Told()
        m.onDuplicateSkipped = { told.counts.append($0) }
        let d = bytes(50_000)
        #expect(m.add(file: try fileWith(d, name: "IMG_1.MOV")))
        #expect(m.add(file: try fileWith(d, name: "copy-of-IMG_1.MOV")))
        await settle(m) { $0.duplicatesSkipped == 1 && $0.entries.count == 1 && !($0.entries.first?.phase.isBusy ?? true) }
        #expect(m.entries.count == 1 && m.duplicatesSkipped == 1 && told.counts == [1])
        #expect(m.entries[0].phase == .ready)
    }
    @Test func twoDifferentRecordingsOfTheSameSizeAreBothKept() async throws {
        let m = model()
        #expect(m.add(file: try fileWith(bytes(50_000, seed: 1), name: "a.mov")))
        #expect(m.add(file: try fileWith(bytes(50_000, seed: 2), name: "b.mov")))
        await settle(m) { $0.entries.count == 2 && $0.entries.allSatisfy { !$0.phase.isBusy } }
        #expect(m.entries.count == 2 && m.duplicatesSkipped == 0)
    }
    @Test func aBatchOfThreeWithOneRepeatKeepsTwo() async throws {
        let m = model()
        let ids = m.reserve(3)
        let d = bytes(40_000, seed: 3), other = bytes(40_000, seed: 4)
        m.provide(ids[0], file: try fileWith(d, name: "1.mov")); m.provide(ids[1], file: try fileWith(other, name: "2.mov")); m.provide(ids[2], file: try fileWith(d, name: "3.mov"))
        await settle(m) { $0.duplicatesSkipped == 1 && $0.entries.count == 2 && $0.entries.allSatisfy { !$0.phase.isBusy } }
        #expect(m.entries.count == 2 && m.duplicatesSkipped == 1)
    }
    @Test func aRecordingHeldByTheOtherRoadIsAlsoARepeat() async throws {
        let m = model()
        let d = bytes(40_000, seed: 5)
        m.otherIdentities = { [ContentIdentity.of(file: try! fileWith(d, name: "w.mov"))!] }
        #expect(m.add(file: try fileWith(d, name: "again.mov")))
        await settle(m) { $0.duplicatesSkipped == 1 }
        #expect(m.entries.isEmpty && m.duplicatesSkipped == 1)
    }
    @Test func removingATileMakesThatFileAcceptableAgain() async throws {
        let m = model()
        let d = bytes(40_000, seed: 6)
        #expect(m.add(file: try fileWith(d, name: "1.mov")))
        await settle(m) { $0.entries.first?.phase == .ready }
        m.remove(m.entries[0].id)
        #expect(m.add(file: try fileWith(d, name: "2.mov")))
        await settle(m) { $0.entries.count == 1 && $0.entries[0].phase == .ready }
        #expect(m.entries.count == 1 && m.duplicatesSkipped == 0)
    }
    @Test func afterASendTheNextDraftStartsClean() async throws {
        let m = model()
        let d = bytes(40_000, seed: 7)
        #expect(m.add(file: try fileWith(d, name: "1.mov")))
        await settle(m) { $0.entries.first?.phase == .ready }
        m.clearAfterSend()
        #expect(m.duplicatesSkipped == 0 && m.knownIdentities.isEmpty)
        #expect(m.add(file: try fileWith(d, name: "2.mov")))
        await settle(m) { $0.entries.count == 1 && $0.entries[0].phase == .ready }
        #expect(m.entries.count == 1)
    }
}
private final class Told: @unchecked Sendable { var counts: [Int] = [] }
