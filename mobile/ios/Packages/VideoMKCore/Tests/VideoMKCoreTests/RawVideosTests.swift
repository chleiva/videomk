import CryptoKit
import Foundation
import Testing
@testable import VideoMKCore

// Raw videos in My media (R186, docs/MEDIA_VIDEOS_RAW_2026-11-29.md): the wire shapes, the bulk queue (slots in bulks of 50, three at a time, one part at a time, one poll for all),
// one failure never stopping the others, resume from `parts_done` and from the saved queue, the plain words of every failure, and the wording gate.

private func spanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }

// MARK: wire shapes

@Suite struct RawWireTests {
    private func obj(_ s: String) -> [String: Any] { (try? JSONSerialization.jsonObject(with: Data(s.utf8)) as? [String: Any]) ?? [:] }

    @Test func aSlotAnswerIsAPostOrNumberedPartsWithWhatAlreadyArrived() {
        guard case .upload(let id, .post(let url, let fields), let done) = RawSlot.parse(obj(#"{"index":0,"status":"upload","id":"v1","upload":{"type":"post","url":"https://s3/x","fields":{"key":"k","Content-Type":"video/mp4"}},"expires_in":7200}"#)) else { Issue.record("not a post"); return }
        #expect(id == "v1" && url == "https://s3/x" && fields["key"] == "k" && done.isEmpty)
        guard case .upload(_, .multipart(let size, let parts), let resumed) = RawSlot.parse(obj(#"{"status":"upload","id":"v2","upload":{"type":"multipart","part_size":33554432,"parts":[{"n":2,"url":"u2","bytes":10},{"n":1,"url":"u1","bytes":33554432}]},"parts_done":[{"n":1,"bytes":33554432,"etag":"\"abc\""}]}"#)) else { Issue.record("not multipart"); return }
        #expect(size == 33_554_432 && parts.map(\.n) == [1, 2] && parts[0].url == "u1" && resumed == [1: "\"abc\""])
    }

    @Test func everyOtherAnswerOfASlotIsReadOnItsOwn() {
        #expect(RawSlot.parse(obj(#"{"status":"duplicate","item":{"id":"v9","kind":"video","added":"x","w":1,"h":1,"bytes":1}}"#)) == .duplicate(LibraryPhoto(id: "v9", added: "x", w: 1, h: 1, bytes: 1, kind: "video")))
        #expect(RawSlot.parse(obj(#"{"status":"processing","id":"v3"}"#)) == .processing(id: "v3"))
        #expect(RawSlot.parse(obj(#"{"status":"failed","id":"v4"}"#)) == .failed(id: "v4"))
        #expect(RawSlot.parse(obj(#"{"status":"error","code":"library_videos_full","message":"Full."}"#)) == .refused(code: "library_videos_full", message: "Full."))
        #expect(RawSlot.parse(obj(#"{"status":"error"}"#)) == .refused(code: "bad_request", message: nil))
        #expect(RawSlot.parse(obj(#"{"status":"upload","id":"v1","upload":{"type":"nope"}}"#)) == .refused(code: "bad_request", message: nil), "a plan we do not understand is a refusal, never a hang")
    }

    @Test func aPollAnswerCarriesTheItemOrTheNeutralLine() {
        let r = RawPoll.parse(obj(#"{"id":"v1","status":"ready","item":{"id":"v1","kind":"video","added":"x","w":1920,"h":1080,"bytes":5,"duration":42.5,"original":true,"used_seconds":5}}"#))
        #expect(r.status == .ready && r.item?.original == true && r.item?.usedSeconds == 5 && r.item?.duration == 42.5)
        let x = RawPoll.parse(obj(#"{"id":"v2","status":"rejected","code":"unsupported","message":"We could not add this video."}"#))
        #expect(x.status == .rejected && x.message == "We could not add this video.")
        #expect(RawPoll.parse(obj(#"{"id":"v3","status":"not_found"}"#)).status == .notFound && RawPoll.parse(obj(#"{"id":"v3","status":"???"}"#)).status == .error)
    }

    @Test func theBodiesAreExactlyWhatTheServerReads() throws {
        let b = RawRequests.initBody([RawInit(sizeBytes: 10, contentType: "video/quicktime", sha256: "ab", taken: "2024-07-14T10:00:00"), RawInit(sizeBytes: 5, contentType: "video/mp4")])
        let items = b["items"] as? [[String: Any]]
        #expect(items?.count == 2 && items?[0]["size_bytes"] as? Int == 10 && items?[0]["content_type"] as? String == "video/quicktime" && items?[0]["sha256"] as? String == "ab" && items?[0]["taken"] as? String == "2024-07-14T10:00:00")
        #expect(items?[1]["sha256"] == nil && items?[1]["taken"] == nil, "what the phone does not know is not sent")
        #expect(RawRequests.completeBody([]).isEmpty)
        let c = RawRequests.completeBody([RawPart(n: 2, etag: "\"b\""), RawPart(n: 1, etag: "\"a\"")])
        #expect((c["parts"] as? [[String: Any]])?.map { $0["n"] as? Int } == [1, 2], "parts go in order with their ETags")
        #expect(RawRequests.pollIDs(["a", "b", "c"]) == "a,b,c")
        let enc = try JSONSerialization.jsonObject(with: JSONEncoder().encode(RawInit(sizeBytes: 3, contentType: "video/mp4"))) as? [String: Any]
        #expect(enc?["size_bytes"] as? Int == 3 && enc?.count == 2)
    }

    @Test func theTypeIsTheFilesOwnOrOneOfTheFourTheServerTakes() {
        #expect(RawVideoRules.contentType(mime: "video/quicktime", ext: "mov") == "video/quicktime")
        #expect(RawVideoRules.contentType(mime: nil, ext: "MOV") == "video/quicktime" && RawVideoRules.contentType(mime: "video/*", ext: "mp4") == "video/mp4")
        #expect(RawVideoRules.contentType(mime: "video/mp4; codecs=avc1", ext: nil) == "video/mp4")
        #expect(RawVideoRules.contentType(mime: "application/octet-stream", ext: nil) == "application/octet-stream", "an odd type is sent as it is: the server answers unsupported_type")
        #expect(RawVideoRules.contentType(mime: nil, ext: nil) == "video/mp4")
    }

    @Test func aRawVideoLibraryItemDecodesItsOriginalAndPoster() throws {
        let v = try JSONDecoder().decode(LibraryPhoto.self, from: Data(#"{"id":"v1","kind":"video","added":"x","w":1,"h":1,"bytes":1,"duration":61,"original":true,"used_seconds":5,"url":"https://m/o.mov","poster_url":"https://m/p.jpg"}"#.utf8))
        #expect(v.original && v.usedSeconds == 5 && v.posterURL?.absoluteString == "https://m/p.jpg" && v.url?.absoluteString == "https://m/o.mov")
        #expect(!VideoLabels.showsMutedMark(LibraryPhoto(id: "v", kind: "video", hasAudio: true, original: true)) && VideoLabels.showsMutedMark(LibraryPhoto(id: "v", kind: "video", hasAudio: true)))
        let old = try JSONDecoder().decode(LibraryPhoto.self, from: Data(#"{"id":"v1","kind":"video","added":"x","w":1,"h":1,"bytes":1,"duration":4}"#.utf8))
        #expect(!old.original && old.usedSeconds == nil && old.posterURL == nil)
    }

    @Test func errorsOfTheRawCallsMapByTheirCode() {
        func map(_ status: Int, _ body: String) -> LibraryAPIError { LibraryAPIError.map(status: status, body: Data(body.utf8)) }
        #expect(map(400, #"{"code":"unfinished","message":"Not all there."}"#) == .rawRefused(code: "unfinished", message: "Not all there."))
        #expect(map(400, #"{"code":"unsupported_type"}"#) == .rawRefused(code: "unsupported_type", message: nil))
        #expect(map(413, #"{"code":"too_big","message":"Up to 20 GB."}"#) == .rawRefused(code: "too_big", message: "Up to 20 GB."))
        #expect(map(429, #"{"code":"library_video_adds"}"#) == .rawRefused(code: "library_video_adds", message: nil))
        #expect(map(502, #"{"code":"check_failed"}"#) == .rawRefused(code: "check_failed", message: nil))
        #expect(map(413, "") == .tooLarge && map(429, "") == .rateLimited(retryAfter: nil) && map(400, #"{"message":"Bad."}"#) == .invalid("Bad."))
        #expect(LibraryAPIError.rawRefused(code: "check_failed", message: nil).canRetry && !LibraryAPIError.rawRefused(code: "too_big", message: nil).canRetry)
    }
}

// MARK: the queue

private final class ScriptUploader: RawUploading, @unchecked Sendable {
    private let lock = NSLock()
    private(set) var posts: [String] = []
    private(set) var puts: [(id: String, n: Int, offset: Int, length: Int)] = []
    private var active = 0
    private(set) var maxActive = 0
    var refuse: [Int: Int] = [:]          // item size -> how many calls answer a 4xx before it works
    var fail: [Int: Error] = [:]          // item size -> error
    var gone: Set<Int> = []
    func send(_ item: RawItem, _ record: () -> Void) async throws {
        lock.withLock { active += 1; maxActive = max(maxActive, active); record() }
        defer { lock.withLock { active -= 1 } }
        try await Task.sleep(for: .milliseconds(8))
        let outcome: Error? = lock.withLock {
            if gone.contains(item.size) { return RawSourceGone() }
            if let left = refuse[item.size], left > 0 { refuse[item.size] = left - 1; return RawUploadRefused() }
            return fail[item.size]
        }
        if let outcome { throw outcome }
    }
    func post(item: RawItem, file: URL, url: URL, fields: [String: String], progress: @escaping @Sendable (Int) -> Void) async throws {
        try await send(item) { posts.append(item.id) }
        progress(item.size)
    }
    func putPart(item: RawItem, n: Int, file: URL, offset: Int, length: Int, url: URL, progress: @escaping @Sendable (Int) -> Void) async throws -> String {
        try await send(item) { puts.append((item.id, n, offset, length)) }
        progress(length)
        return "\"etag-\(item.id)-\(n)\""
    }
    var partCount: Int { lock.lock(); defer { lock.unlock() }; return puts.count }
}

private final class Clock: @unchecked Sendable {
    private let lock = NSLock(); private var t = 1_000_000.0
    var value: Double { lock.lock(); defer { lock.unlock() }; return t }
    func advance(_ s: Double) { lock.lock(); t += s; lock.unlock() }
}

private func tempDir() -> URL { FileManager.default.temporaryDirectory.appendingPathComponent("raw-\(UUID().uuidString)", isDirectory: true) }

/// A private copy of `count` bytes inside the queue's folder, like the one the picker makes. Distinct sizes tell the videos apart.
private func video(_ dir: URL, size: Int, seed: UInt8 = 1, duration: Double = 12) throws -> RawItem {
    try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    let name = "\(UUID().uuidString).mov"
    try Data((0..<size).map { UInt8(($0 &+ Int(seed)) % 251) }).write(to: dir.appendingPathComponent(name))
    return RawItem(file: name, size: size, mime: "video/quicktime", taken: "2024-07-14T10:00:00", duration: duration, hasAudio: true)
}

private func makeQueue(_ dir: URL, api: FakeLibraryAPI, uploader: ScriptUploader, clock: Clock = Clock(), parallel: Int = 3, batch: Int = 50, wait: @escaping @Sendable (Double) async -> Void = { _ in await Task.yield() }) -> RawVideoQueue {
    RawVideoQueue(directory: dir, api: api, uploader: uploader, wait: wait, now: { clock.value }, parallel: parallel, tries: 3, backoff: { _ in 0 }, batchSize: batch)
}

private func phases(_ q: RawVideoQueue) async -> [RawPhase] { await q.snapshot().map(\.phase) }

@Suite struct RawQueueTests {
    @Test func aBulkOfFiveGoesInOneSlotCallOnePollPerRoundAndEverythingEndsReady() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 2, videos: 0), up = ScriptUploader()
        // the poll waits 0.3 s when nothing is being worked on: here it waits long enough for the five uploads, so its first call must hold all five ids
        let q = makeQueue(dir, api: api, uploader: up, wait: { s in if s == 0.3 { try? await Task.sleep(for: .milliseconds(150)) } else { await Task.yield() } })
        let list = try (0..<5).map { try video(dir, size: 100 + $0) }
        await q.enqueue(list)
        await q.run()
        #expect(await phases(q) == Array(repeating: .ready, count: 5))
        let inits = await api.rawInitCalls
        #expect(inits.map(\.count) == [5], "one slot call for the whole bulk")
        #expect(inits[0].allSatisfy { $0.sha256?.count == 64 && $0.contentType == "video/quicktime" && $0.taken == "2024-07-14T10:00:00" })
        let completesCount = await api.rawCompletes.count
        #expect(completesCount == 5)
        let polls = await api.rawPollCalls
        #expect(!polls.isEmpty && polls.allSatisfy { $0.count <= 5 } && polls.first?.count == 5, "every video the server is working on is asked about in ONE call")
        let b = await q.batch()
        #expect(b.total == 5 && b.done == 5 && b.failed == 0 && !b.active)
        #expect(RawWords.settled(b) == tr("mvid.status.added_n", 5))
        let snap = await q.snapshot()
        #expect(snap.allSatisfy { $0.item?.original == true }, "the ready tile carries the library's video")
        for x in snap { #expect(!FileManager.default.fileExists(atPath: dir.appendingPathComponent(x.file).path), "the private copy goes once the original is on the server") }
    }

    @Test func slotsAskedInBulksOfFiftyAndNeverMore() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        let q = makeQueue(dir, api: api, uploader: up)
        await q.enqueue(try (0..<60).map { try video(dir, size: 100 + $0) })
        await q.run()
        #expect(await api.rawInitCalls.map(\.count) == [50, 10])
        let all = await phases(q), polls = await api.rawPollCalls
        #expect(all.allSatisfy { $0 == .ready } && polls.allSatisfy { $0.count <= 50 })
        #expect(up.maxActive <= 3 && up.maxActive >= 2, "three at a time, not one after another (saw \(up.maxActive))")
    }

    @Test func oneRefusedVideoFailsAloneInItsOwnWordsAndTheRestGoOn() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        await api.setRawRefuse(size: 102, code: "unsupported_type", message: "That file type is not supported.")
        let q = makeQueue(dir, api: api, uploader: up)
        await q.enqueue(try (0..<4).map { try video(dir, size: 100 + $0) })
        await q.run()
        let items = await q.snapshot()
        #expect(items.filter { $0.phase == .ready }.count == 3)
        let bad = try #require(items.first { $0.size == 102 })
        #expect(bad.phase == .failed && bad.failure?.problem == .unsupported && bad.failure?.text == "That file type is not supported." && bad.failure?.problem.retry == false)
        let b = await q.batch()
        #expect(b.done == 3 && b.failed == 1 && RawWords.settled(b) == nil, "a failed video is said by its own card, never by a summary line")
        await q.retry(bad.id)
        #expect(await q.snapshot().first { $0.id == bad.id }?.phase == .failed, "a video the server does not take offers no Try again")
    }

    @Test func aFailedUploadIsTriedAgainAndOnlyThatOneMoves() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        up.fail[101] = URLError(.badServerResponse)
        let q = makeQueue(dir, api: api, uploader: up)
        await q.enqueue(try (0..<3).map { try video(dir, size: 100 + $0) })
        await q.run()
        let bad = try #require(await q.snapshot().first { $0.size == 101 })
        #expect(bad.phase == .failed && bad.failure?.problem == .upload && bad.failure?.problem.retry == true)
        #expect(await q.snapshot().filter { $0.phase == .ready }.count == 2)
        up.fail[101] = nil
        await q.retry(bad.id); await q.run()
        #expect(await phases(q) == Array(repeating: .ready, count: 3))
        #expect(await api.rawInitCalls.map(\.count) == [3], "the retry carries on with the slot it has: no second slot call")
    }

    @Test func aLostConnectionIsRetriedThenSaysSoAndCarriesOn() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        up.fail[100] = LibraryAPIError.network
        let q = makeQueue(dir, api: api, uploader: up)
        await q.enqueue([try video(dir, size: 100)])
        await q.run()
        let x = try #require(await q.snapshot().first)
        #expect(x.phase == .failed && x.failure?.problem == .offline && x.failure?.text == tr("mvid.raw.err.offline"))
        #expect(up.posts.count == 3, "three tries before giving up")
        up.fail[100] = nil
        #expect(await q.retryOffline() == 1)
        await q.run()
        #expect(await phases(q) == [.ready])
    }

    @Test func aBigVideoGoesUpPartByPartWithItsETagsAndAnInterruptedOneResumes() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        await api.setRawMultipart(above: 500, partSize: 400)
        await api.setRawResume(size: 1000)
        let q = makeQueue(dir, api: api, uploader: up)
        await q.enqueue([try video(dir, size: 1000)])
        await q.run()
        let parts = up.puts.sorted { $0.n < $1.n }
        #expect(parts.map(\.n) == [2, 3], "part 1 had arrived (parts_done): only 2 and 3 are sent")
        #expect(parts.map(\.offset) == [400, 800] && parts.map(\.length) == [400, 200])
        let done = try #require(await api.rawCompletes.first)
        #expect(done.parts.map(\.n) == [1, 2, 3] && done.parts[0].etag == "\"etag-1\"" && done.parts[1].etag.contains("-2\""), "the completion lists every part with its ETag, in order")
        #expect(await phases(q) == [.ready])
    }

    @Test func partsAreSentOneAtATimePerVideo() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        await api.setRawMultipart(above: 500, partSize: 300)
        let q = makeQueue(dir, api: api, uploader: up, parallel: 3)
        await q.enqueue([try video(dir, size: 1000)])
        await q.run()
        #expect(up.maxActive == 1 && up.partCount == 4)
    }

    @Test func expiredLinksAskForAFreshSlotAndGiveUpAfterFourTimes() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        up.refuse[100] = 1
        let q = makeQueue(dir, api: api, uploader: up)
        await q.enqueue([try video(dir, size: 100)])
        await q.run()
        #expect(await phases(q) == [.ready])
        let initCalls = await api.rawInitCalls.count, linkCalls = await api.rawLinksCalls.count
        #expect(initCalls == 1 && linkCalls == 1, "a 4xx from storage: fresh links for the SAME slot are asked for by its id (R216), not a second slot")
        let dir2 = tempDir(), api2 = FakeLibraryAPI.demo(count: 1, videos: 0), up2 = ScriptUploader()
        up2.refuse[100] = 99
        let q2 = makeQueue(dir2, api: api2, uploader: up2)
        await q2.enqueue([try video(dir2, size: 100)])
        await q2.run()
        let x = try #require(await q2.snapshot().first)
        #expect(x.phase == .failed && x.failure?.problem == .upload && x.reslots == RawVideoRules.maxReslots && x.reslots == 4)
        let init2 = await api2.rawInitCalls.count, links2 = await api2.rawLinksCalls.count
        #expect(init2 == 1 && links2 == 4)
    }

    @Test func theServerSayingTheFileIsNotAllThereSendsItAgain() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        await api.setRawCompleteError(size: 100, .rawRefused(code: "unfinished", message: nil))
        let q = makeQueue(dir, api: api, uploader: up)
        await q.enqueue([try video(dir, size: 100)])
        await q.run()
        let initCalls = await api.rawInitCalls.count, linkCalls = await api.rawLinksCalls.count
        #expect(initCalls == 1 && linkCalls == RawVideoRules.maxReslots, "unfinished: fresh links for the same slot again and again (up to four times), then a plain failure")
        #expect(await q.snapshot().first?.phase == .failed)
    }

    @Test func aVideoTheServerCouldNotFinishOffersTryAgainWhichOnlyCompletesAgain() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        let q = makeQueue(dir, api: api, uploader: up)
        await q.enqueue([try video(dir, size: 100)])
        await api.setRawPollOverride("r1", RawPoll(id: "r1", status: .failed, code: "check_failed"))
        await q.run()
        let x = try #require(await q.snapshot().first)
        #expect(x.phase == .failed && x.failure?.problem == .server && x.uploaded && x.failure?.text == tr("mvid.raw.err.server"))
        await api.setRawPollOverride("r1", nil)
        await q.retry(x.id); await q.run()
        #expect(await phases(q) == [.ready])
        #expect(up.posts.count == 1, "the bytes are on the server: nothing is uploaded twice")
        let completes = await api.rawCompletes.count, inits = await api.rawInitCalls.count
        #expect(completes == 2 && inits == 1)
    }

    @Test func aRejectedVideoSaysTheNeutralLineAndOffersOnlyRemove() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        let q = makeQueue(dir, api: api, uploader: up)
        await q.enqueue([try video(dir, size: 100)])
        await api.setRawPollOverride("r1", RawPoll(id: "r1", status: .rejected, code: "rejected", message: "We could not add this video."))
        await q.run()
        let x = try #require(await q.snapshot().first)
        #expect(x.failure?.problem == .rejected && x.failure?.text == "We could not add this video." && !x.failure!.problem.retry)
        await q.remove(x.id)
        let left = await q.snapshot()
        #expect(left.isEmpty && !FileManager.default.fileExists(atPath: dir.appendingPathComponent(x.file).path))
    }

    @Test func aVideoAlreadyInTheLibraryIsDoneWithoutAByteSent() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        let item = try video(dir, size: 100)
        let sha = try VideoClipRules.sha256(of: dir.appendingPathComponent(item.file))
        await api.registerRawDuplicate(sha256: sha, item: LibraryPhoto(id: "v-old", added: "x", w: 1, h: 1, bytes: 100, kind: "video", duration: 9, original: true))
        let q = makeQueue(dir, api: api, uploader: up)
        await q.enqueue([item])
        await q.run()
        let completes = await api.rawCompletes
        #expect(await phases(q) == [.duplicate] && up.posts.isEmpty && up.partCount == 0 && completes.isEmpty)
        let b = await q.batch()
        #expect(b.duplicates == 1 && b.done == 0 && RawWords.settled(b) == tr("mvid.status.dupes", 1))
    }

    @Test func theQueueSurvivesARestartAndCarriesOnFromTheSavedSlot() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        await api.setRawMultipart(above: 500, partSize: 400)
        let first = makeQueue(dir, api: api, uploader: up)
        await first.enqueue([try video(dir, size: 1000), try video(dir, size: 50)])
        up.fail[1000] = LibraryAPIError.network              // the connection goes after the slot was given
        up.fail[50] = nil
        await first.run()
        let saved = try #require(await first.snapshot().first { $0.size == 1000 })
        #expect(saved.phase == .failed && saved.plan != nil && saved.serverID != nil)
        // the app is killed here; a new process loads the folder
        up.fail[1000] = nil
        let second = makeQueue(dir, api: api, uploader: up)
        let loaded = await second.snapshot()
        #expect(loaded.count == 1 && loaded[0].size == 1000, "the finished one is not saved again; the failed one is")
        #expect(loaded[0].serverID == saved.serverID && loaded[0].plan == saved.plan, "the slot comes back from disk")
        await second.retry(loaded[0].id)
        await second.run()
        #expect(await second.snapshot().first?.phase == .ready)
        #expect(await api.rawInitCalls.count == 1, "no second slot: the saved links are still good")
    }

    @Test func aVideoWhoseFileVanishedIsFailedNeverDroppedSilently() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        let q = makeQueue(dir, api: api, uploader: up)
        let v = try video(dir, size: 100)
        await q.enqueue([v])
        try FileManager.default.removeItem(at: dir.appendingPathComponent(v.file))
        let again = makeQueue(dir, api: api, uploader: up)       // nothing ran: the saved state has it waiting
        let x = try #require(await again.snapshot().first)
        #expect(x.phase == .failed && x.failure?.problem == .fileGone && x.failure?.text == tr("mvid.raw.err.gone") && !x.failure!.problem.retry)
    }

    @Test func anOldLinkIsNotReusedOnTryAgain() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader(), clock = Clock()
        up.fail[100] = URLError(.badServerResponse)
        let q = makeQueue(dir, api: api, uploader: up, clock: clock)
        await q.enqueue([try video(dir, size: 100)])
        await q.run()
        clock.advance(RawVideoRules.linkFresh + 60)
        up.fail[100] = nil
        let id = try #require(await q.snapshot().first?.id)
        await q.retry(id)
        #expect(await q.snapshot().first?.plan == nil, "links last two hours: an old one is asked for again")
        await q.run()
        let inits = await api.rawInitCalls.count, links = await api.rawLinksCalls.count, ph = await phases(q)
        #expect(ph == [.ready] && inits == 1 && links == 1, "the old links are renewed by id: one slot, one renewal")
    }

    @Test func removingAVideoStopsItAndTheBatchLineFollows() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        await api.setRawRefuse(size: 100, code: "library_videos_full")
        let q = makeQueue(dir, api: api, uploader: up)
        await q.enqueue(try (0..<3).map { try video(dir, size: 100 + $0) })
        await q.run()
        let full = try #require(await q.snapshot().first { $0.size == 100 })
        #expect(full.failure?.problem == .full && full.failure?.text == tr("mvid.raw.err.full") && full.failure!.problem.retry)
        await q.remove(full.id)
        await q.acknowledge(await q.snapshot().map(\.id))
        let left = await q.snapshot(), b = await q.batch()
        #expect(left.isEmpty && b == .empty)
    }

    @Test func aBatchIsNotDoneUntilEveryVideoIsAndTheStatusLineCounts() async throws {
        #expect(RawWords.status(RawBatch(total: 25, done: 7, active: true)) == tr("mvid.status.adding_done", 25, 7))
        #expect(RawWords.status(RawBatch(total: 25, done: 0, active: true)) == tr("mvid.status.adding_n", 25))
        #expect(RawWords.status(RawBatch(total: 1, done: 0, active: true)) == tr("mvid.status.adding_n", 1))
        #expect(RawWords.status(RawBatch(total: 25, done: 7, active: true)).contains("25") && RawWords.status(RawBatch(total: 25, done: 7, active: true)).contains("7"))
        #expect(RawWords.settled(RawBatch(total: 25, done: 20, active: true)) == nil && RawWords.settled(RawBatch(total: 25, done: 20, failed: 5)) == nil)
        #expect(RawWords.settled(RawBatch(total: 2, done: 2, duplicates: 0)) == tr("mvid.status.added_n", 2))
        #expect(RawWords.settled(RawBatch(total: 3, done: 2, duplicates: 1))?.contains(". ") == true)
        #expect(RawWords.settled(.empty) == nil)
    }

    @Test func aPickThatCouldNotBeReadIsAFailedTileWithItsOwnSentence() async throws {
        let q = makeQueue(tempDir(), api: FakeLibraryAPI.demo(count: 1, videos: 0), uploader: ScriptUploader())
        await q.addUnreadable(count: 2)
        let list = await q.snapshot()
        #expect(list.count == 2 && list.allSatisfy { $0.phase == .failed && $0.failure?.problem == .unsupported })
        let failed = await q.batch().failed
        #expect(failed == 2 && RawWords.failedLine(2) == tr("mvid.raw.failed_n", 2))
    }

    @Test func aHundredVideosAreOneBatchAndNoPlanCapIsEverAppliedLocally() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        let q = makeQueue(dir, api: api, uploader: up, parallel: 3)
        await q.enqueue(try (0..<100).map { try video(dir, size: 100 + $0, duration: 3) })
        await q.run()
        let all = await phases(q), inits = await api.rawInitCalls.map(\.count)
        #expect(all.allSatisfy { $0 == .ready } && up.posts.count == 100 && inits == [50, 50])
    }
}

// MARK: words

@Suite struct RawWordsTests {
    private let forbidden = try! NSRegularExpression(pattern: #"\b(check|checks|checking|checked|scan|scanning|scanned|verify|verifying|verified|safe|safely|safety|review|reviewing|reviewed|moderat|compru|revis|escane|segur|analiz|chequ)"#, options: [.caseInsensitive])

    private var everything: [String] {
        let problems: [RawProblem] = [.unsupported, .tooBig, .full, .storageFull, .plan, .paused, .daily, .offline, .upload, .server, .rejected, .fileGone, .other]
        var out = problems.map { RawFailure($0).text }
        out += [RawVideoRules.tooBigText(size: 24_800_000_000, max: 20_000_000_000), tr("mvid.raw.waiting_wifi"), RawUploadAdvice.estimate(seconds: 30), RawUploadAdvice.estimate(seconds: 7800), RawUploadAdvice.estimate(seconds: 10800)]
        var item = RawItem(file: "a", size: 100, mime: "video/mp4", duration: 12)
        for p in [RawPhase.waiting, .uploading, .processing, .ready, .duplicate] { item.phase = p; item.sent = 42; out.append(RawWords.tile(item)) }
        item.phase = .waiting; item.held = true; out.append(RawWords.tile(item)); item.held = false
        item.phase = .failed; for p in problems { item.failure = RawFailure(p); out.append(RawWords.tile(item)) }
        out += [RawWords.status(RawBatch(total: 25, done: 7)), RawWords.status(RawBatch(total: 1)), RawWords.settled(RawBatch(total: 5, done: 3, duplicates: 2)) ?? "", RawWords.failedLine(3), tr("mvid.add.videos.hint"), tr("mvid.empty.videos.text")]
        return out
    }

    @Test func noWordInEitherLanguageSaysCheckScanVerifySafeOrReview() {
        let both = everything + spanish { everything }
        #expect(both.count > 60)
        for t in both { #expect(forbidden.firstMatch(in: t, range: NSRange(t.startIndex..., in: t)) == nil, Comment(rawValue: t)) }
    }

    @Test func theServerSentenceWinsForLimitsAndEverythingElseIsTheAppsOwn() {
        #expect(RawFailure(.tooBig, serverText: "Up to 20 GB.").text == "Up to 20 GB." && RawFailure(.tooBig).text == tr("mvid.raw.err.too_big"))
        #expect(RawFailure(.offline, serverText: "x").text == tr("mvid.raw.err.offline"), "the connection line is the app's: it says where it carries on")
        #expect(RawFailure(.rejected).text == tr("mvid.err.generic") && RawFailure(.rejected, serverText: "  ").text == tr("mvid.err.generic"))
        #expect(RawFailure(.daily).text == tr("mvid.raw.err.daily") && RawFailure(.plan).text == tr("mvid.err.plan"))
    }

    @Test func aTileSaysItsStateToAScreenReader() {
        var item = RawItem(file: "a", size: 200, mime: "video/mp4", duration: 12)
        item.phase = .uploading; item.sent = 84
        #expect(RawWords.tile(item) == tr("mvid.raw.a11y.uploading", "\(tr("mvid.a11y.video")), \(tr("mvid.seconds", 12))", 42))
        item.phase = .failed; item.failure = RawFailure(.upload)
        #expect(RawWords.tile(item).hasSuffix(tr("mvid.raw.err.upload") + " " + (Localization.shared.language == .es ? "Toca dos veces para intentar de nuevo." : "Double tap to try again.")))
        item.failure = RawFailure(.rejected)
        #expect(!RawWords.tile(item).contains(Localization.shared.language == .es ? "dos veces" : "Double tap"), "no Try again is offered for what cannot be retried")
    }

    @Test func spanishUsesTheLibraryWordAndSharedPhrasesWithAndroid() {
        spanish {
            #expect(RawWords.status(RawBatch(total: 25, done: 7)) == "Agregando 25 videos, 7 listos")
            #expect(RawFailure(.offline).text == "Sin conexión. Inténtalo de nuevo y sigue desde donde se detuvo.")
            #expect(RawFailure(.server).text == "No pudimos terminar de agregar este video. Inténtalo de nuevo.")
            #expect(RawWords.settled(RawBatch(total: 2, done: 1, duplicates: 1)) == "1 video agregado. 1 video ya estaba en tu biblioteca de VideoMK.")
        }
        #expect(RawWords.status(RawBatch(total: 25, done: 7)) == "Adding 25 videos, 7 done" || Localization.shared.language == .es)
    }
}


// MARK: R216: long 4K/60 phone videos (docs/MEDIA_LARGE_VIDEO_UPLOAD_2026-11-29.md)

private extension RawUploadAdvice { func `let`<T>(_ f: (Self) -> T) -> T { f(self) } }

private final class FakeNet: RawNetworkState, @unchecked Sendable {
    private let lock = NSLock(); private var m: Bool
    init(metered: Bool) { m = metered }
    func isMetered() -> Bool { lock.withLock { m } }
    func set(_ v: Bool) { lock.withLock { m = v } }
}

/// Reads a clock that moves 2 seconds at every look: a part is "sent" in exactly 2 seconds.
private final class TickClock: @unchecked Sendable {
    private let lock = NSLock(); private var t = 1_000_000.0
    func read() -> Double { lock.withLock { t += 2; return t } }
}

/// A script uploader that can run something after a given part (the way a test turns Wi-Fi off in the middle of an upload).
private final class HookUploader: RawUploading, @unchecked Sendable {
    private let lock = NSLock()
    private(set) var puts: [(n: Int, offset: Int, length: Int)] = []
    var afterPart: [Int: @Sendable () -> Void] = [:]
    /// The part number at which the connection drops (every call of it).
    var failAt: Int?
    func post(item: RawItem, file: URL, url: URL, fields: [String: String], progress: @escaping @Sendable (Int) -> Void) async throws { progress(item.size) }
    func putPart(item: RawItem, n: Int, file: URL, offset: Int, length: Int, url: URL, progress: @escaping @Sendable (Int) -> Void) async throws -> String {
        if n == failAt { throw LibraryAPIError.network }
        lock.withLock { puts.append((n, offset, length)) }
        progress(length)
        afterPart[n]?()
        return "\"etag-\(n)\""
    }
}

/// A queue item that CLAIMS `size` bytes but whose file is tiny (the fakes never read it): a 6.4 GB video without 6.4 GB of disk.
private func claimed(_ dir: URL, size: Int, duration: Double = 900) throws -> RawItem {
    try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    let name = "\(UUID().uuidString).mov"
    try Data(repeating: 7, count: 16).write(to: dir.appendingPathComponent(name))
    return RawItem(file: name, size: size, mime: "video/quicktime", taken: "2024-07-14T10:00:00", duration: duration, hasAudio: true)
}

private func queue2(_ dir: URL, api: FakeLibraryAPI, uploader: any RawUploading, network: any RawNetworkState = AlwaysUnmetered(), speed: any UploadSpeedStoring = MemorySpeedStore(), now: @escaping @Sendable () -> Double = { 1_000_000 }) -> RawVideoQueue {
    RawVideoQueue(directory: dir, api: api, uploader: uploader, wait: { _ in await Task.yield() }, now: now, parallel: 3, tries: 3, backoff: { _ in 0 }, batchSize: 50, network: network, speed: speed)
}

@Suite struct RawLargeVideoTests {
    // ---- the ceiling and the plain refusal
    @Test func theLargestSizeIsTwentyGigabytesAndOneByteMoreIsRefusedBeforeAnyCall() async throws {
        #expect(RawVideoRules.defaultMaxFileBytes == 20_000_000_000 && RawVideoRules.defaultMaxSeconds == 14_400 && RawVideoRules.maxReslots == 4)
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        await api.setRawMultipart(above: 100_000_000, partSize: 64 << 20)
        let q = queue2(dir, api: api, uploader: up)
        await q.enqueue([try claimed(dir, size: 20_000_000_000), try claimed(dir, size: 20_000_000_001), try claimed(dir, size: 24_800_000_000)])
        await q.run()
        let snap = await q.snapshot()
        #expect(snap[0].phase == .ready, "exactly 20 GB goes in")
        #expect(snap[1].phase == .failed && snap[1].failure?.problem == .tooBig && snap[2].phase == .failed && snap[2].failure?.problem == .tooBig)
        #expect(snap[2].failure?.text == tr("mvid.raw.err.too_big_size", "24.8 GB", "20 GB") && snap[2].failure?.text.contains("24.8 GB") == true)
        #expect(snap[1].failure?.problem.retry == false && snap[2].failure?.problem.retry == false, "only Remove: trying again cannot help")
        let inits = await api.rawInitCalls
        #expect(inits.map(\.count) == [1] && inits[0][0].sizeBytes == 20_000_000_000, "the refused ones never reached the server")
        let b = await q.batch()
        #expect(b.failed == 2 && b.done == 1)
        spanish { #expect(RawVideoRules.tooBigText(size: 24_800_000_000, max: 20_000_000_000) == "Este video pesa 24,8 GB. Lo máximo que podemos agregar es 20 GB.") }
        #expect(RawVideoRules.tooBigText(size: 24_800_000_000, max: 20_000_000_000) == "This video is 24.8 GB. The most we can add is 20 GB.")
    }

    @Test func aBiggerLimitFromTheServerWins() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        let q = queue2(dir, api: api, uploader: up)
        await q.enqueue([try claimed(dir, size: 30_000_000_000)], maxBytes: 30_000_000_000)
        await q.enqueue([try claimed(dir, size: 30_000_000_001)], maxBytes: 30_000_000_000)
        await q.run()
        let ph = await phases(q)
        #expect(ph == [.ready, .failed])
        let status = try JSONDecoder().decode(VideoLibraryStatus.self, from: Data(#"{"enabled":true,"can_add":true,"limit_items":10,"max_file_bytes":30000000000,"max_seconds":7200}"#.utf8))
        #expect(status.maxFileBytes == 30_000_000_000 && status.maxSeconds == 7200)
        let old = try JSONDecoder().decode(VideoLibraryStatus.self, from: Data(#"{"enabled":true,"can_add":true}"#.utf8))
        #expect(old.maxFileBytes == 20_000_000_000 && old.maxSeconds == 14_400, "an older answer without the fields keeps the defaults")
    }

    @Test func partOffsetsFollowTheSlotsSixtyFourMebibyteParts() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        await api.setRawMultipart(above: 100_000_000, partSize: 64 << 20)
        let q = queue2(dir, api: api, uploader: up)
        let size = 6_400_000_000
        await q.enqueue([try claimed(dir, size: size)])
        await q.run()
        let puts = up.puts.sorted { $0.n < $1.n }, ps = 64 << 20
        #expect(puts.count == 96 && puts.map(\.n) == Array(1...96))
        #expect(puts.allSatisfy { $0.offset == ($0.n - 1) * ps }, "never a constant 32 MiB")
        #expect(puts.dropLast().allSatisfy { $0.length == ps } && puts.last?.length == size - 95 * ps && puts.reduce(0) { $0 + $1.length } == size)
        #expect(await phases(q) == [.ready])
    }

    @Test func aHugeUploadMayAskForFreshLinksFourTimes() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        up.refuse[100] = 4
        let q = queue2(dir, api: api, uploader: up)
        await q.enqueue([try video(dir, size: 100)])
        await q.run()
        let ph = await phases(q), calls = await api.rawInitCalls.count, links = await api.rawLinksCalls.count
        #expect(ph == [.ready] && calls == 1 && links == 4, "four refused links, the fifth works; one slot all along")
    }

    // ---- what the person is told
    @Test func noQuestionIsAskedAtAnySizeAndOnlyWhatIsTooBigIsRefused() {
        let two = 600_000_000
        let gate = RawPickGate.decide([RawItem(file: "a", size: two, mime: "video/mp4"), RawItem(file: "b", size: two, mime: "video/mp4")], maxBytes: 20_000_000_000)
        #expect(gate.ok.count == 2 && gate.tooBig.isEmpty, "a gigabyte and more goes up by itself, with nothing to answer (R252)")
        let mixed = RawPickGate.decide([RawItem(file: "a", size: 24_000_000_000, mime: "video/mp4"), RawItem(file: "b", size: 5, mime: "video/mp4")], maxBytes: 20_000_000_000)
        #expect(mixed.tooBig.map(\.file) == ["a"] && mixed.ok.map(\.file) == ["b"], "what is too big is refused at once, with its plain sentence")
        let only = RawPickGate.decide([RawItem(file: "a", size: 24_000_000_000, mime: "video/mp4")], maxBytes: 20_000_000_000)
        #expect(only.ok.isEmpty)
    }

    @Test func sizeAndTimeAreInPlainWords() {
        #expect(RawUploadAdvice.estimate(seconds: 20) == "Under a minute" && RawUploadAdvice.estimate(seconds: 59) == "Under a minute")
        #expect(RawUploadAdvice.estimate(seconds: 7800) == "About 2 h 10 min on this connection" && RawUploadAdvice.estimate(seconds: 10_800) == "About 3 h on this connection")
        #expect(RawUploadAdvice.estimate(seconds: 90) == "About 2 min on this connection")
        #expect(RawUploadAdvice.sizeText(20_000_000_000) == "20 GB" && RawUploadAdvice.sizeText(20_100_000_000) == "20.1 GB" && RawUploadAdvice.sizeText(24_800_000_000) == "24.8 GB" && RawUploadAdvice.sizeText(640_000_000) == "640 MB")
        spanish {
            #expect(RawUploadAdvice.estimate(seconds: 1500) == "Unos 25 min con esta conexión" && RawUploadAdvice.estimate(seconds: 7800) == "Unas 2 h 10 min con esta conexión" && RawUploadAdvice.estimate(seconds: 5) == "Menos de un minuto")
            #expect(RawUploadAdvice.sizeText(6_400_000_000) == "6,4 GB")
        }
    }

    @Test func theSpeedIsAMovingAverageOfWhatWasSeenAndSmallTransfersSayNothing() {
        let store = MemorySpeedStore()
        #expect(UploadSpeed.record(bytes: 8 << 20, seconds: 1, into: store) == Double(8 << 20) && store.bytesPerSecond == Double(8 << 20), "the first sample is the speed")
        let second = UploadSpeed.record(bytes: 16 << 20, seconds: 1, into: store)
        #expect(second == 0.7 * Double(8 << 20) + 0.3 * Double(16 << 20), "alpha 0.3")
        let before = store.bytesPerSecond
        #expect(UploadSpeed.record(bytes: (8 << 20) - 1, seconds: 0.01, into: store) == nil && UploadSpeed.record(bytes: 64 << 20, seconds: 0, into: store) == nil && store.bytesPerSecond == before)
        let d = UserDefaults(suiteName: "vmk.r216.\(UUID().uuidString)")!
        let disk = DefaultsSpeedStore(defaults: d)
        #expect(disk.bytesPerSecond == nil); disk.save(1234); #expect(DefaultsSpeedStore(defaults: d).bytesPerSecond == 1234)
    }

    @Test func theQueueLearnsTheSpeedFromFinishedParts() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader(), store = MemorySpeedStore(), clock = TickClock()
        await api.setRawMultipart(above: 100_000_000, partSize: 64 << 20)
        let q = queue2(dir, api: api, uploader: up, speed: store, now: { clock.read() })
        await q.enqueue([try claimed(dir, size: 3 * (64 << 20))])
        await q.run()
        let v = try #require(store.bytesPerSecond)
        #expect(abs(v - Double(64 << 20) / 2) < 1, "each 64 MiB part took 2 clock seconds")
        let seen = await q.observedSpeed()
        #expect(seen == v)
    }

    // ---- Wi-Fi only
    @Test func aWifiOnlyVideoWaitsOnMobileDataAndGoesWhenWifiComes() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader(), net = FakeNet(metered: true)
        let q = queue2(dir, api: api, uploader: up, network: net)
        await q.enqueue([try video(dir, size: 100), try video(dir, size: 101)], wifiOnly: true)
        await q.enqueue([try video(dir, size: 102)])
        await q.run()
        let snap = await q.snapshot()
        #expect(snap.map(\.phase) == [.waiting, .waiting, .ready], "the one not chosen for Wi-Fi is not held")
        #expect(snap[0].held && snap[1].held && !snap[2].held && snap[0].wifiOnly)
        #expect(await api.rawInitCalls.flatMap { $0 }.map(\.sizeBytes) == [102], "a held video gets no slot and sends no byte")
        let b = await q.batch()
        #expect(b.held == 2 && !b.active, "nothing spins for videos that only wait for Wi-Fi")
        let idle = await q.hasWork()
        #expect(!idle && RawWords.heldLine(b) == "Waiting for Wi-Fi")
        spanish { #expect(RawWords.heldLine(b) == "Esperando Wi-Fi") }
        #expect(RawWords.tile(snap[0]) == tr("mvid.raw.a11y.held", "\(tr("mvid.a11y.video")), \(tr("mvid.seconds", 12))"))
        net.set(false)
        await q.networkChanged()
        let busy = await q.hasWork()
        #expect(busy)
        await q.run()
        #expect(await phases(q) == [.ready, .ready, .ready])
        let after = await q.batch()
        #expect(after.held == 0 && !after.active)
    }

    @Test func aWifiOnlyVideoStopsBetweenPartsWhenWifiGoesAndKeepsWhatArrived() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = HookUploader(), net = FakeNet(metered: false)
        await api.setRawMultipart(above: 500, partSize: 300)
        up.afterPart[1] = { net.set(true) }
        let q = queue2(dir, api: api, uploader: up, network: net)
        await q.enqueue([try video(dir, size: 1000)], wifiOnly: true)
        await q.run()
        var x = try #require(await q.snapshot().first)
        #expect(x.phase == .waiting && x.held && x.etags.keys.sorted() == [1] && up.puts.map(\.n) == [1], "part 1 arrived, then it waited")
        net.set(false); await q.networkChanged()
        await q.run()
        x = try #require(await q.snapshot().first)
        #expect(x.phase == .ready && up.puts.map(\.n) == [1, 2, 3, 4], "it carried on with part 2: nothing was sent twice")
        #expect(await api.rawInitCalls.count == 1, "the same slot, no new one")
    }

    @Test func addNowReleasesWhatWaitedAndTheChoiceIsSavedWithTheQueue() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader(), net = FakeNet(metered: true)
        let q = queue2(dir, api: api, uploader: up, network: net)
        let item = try video(dir, size: 100)
        await q.enqueue([item], wifiOnly: true)
        let reopened = queue2(dir, api: api, uploader: up, network: net)
        let saved = await reopened.snapshot().first
        #expect(saved?.wifiOnly == true && saved?.held == true, "saved with the queue")
        await q.setWifiOnly(false, ids: [item.id])
        await q.run()
        #expect(await phases(q) == [.ready], "'Add now' uses mobile data")
        let old = try JSONDecoder().decode(RawItem.self, from: Data(#"{"id":"x","file":"f","size":5}"#.utf8))
        #expect(old.wifiOnly == false && old.held == false, "a queue saved before R216 still loads")
    }

    @Test func theMeteredRuleIsExpensiveOrConstrained() {
        #expect(RawNetworkRule.metered(expensive: true, constrained: false) && RawNetworkRule.metered(expensive: false, constrained: true) && RawNetworkRule.metered(expensive: true, constrained: true) && !RawNetworkRule.metered(expensive: false, constrained: false))
    }

    // ---- a bulk answer that was too big
    @Test func aSlotAnsweredBatchFullIsAskedForAgainAndNeverShownAsAFailure() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        await api.setRawBatchFull(size: 101, times: 1)
        let q = queue2(dir, api: api, uploader: up)
        await q.enqueue([try video(dir, size: 100), try video(dir, size: 101)])
        await q.run()
        #expect(await phases(q) == [.ready, .ready])
        let inits = await api.rawInitCalls
        #expect(inits.map { $0.map(\.sizeBytes) } == [[100, 101], [101]], "the second bulk carries only the one that was sent next")
        let b = await q.batch()
        #expect(b.failed == 0 && b.done == 2)
    }

    @Test func aFaultThatNeverLetsOneThroughEndsInsteadOfLoopingForever() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader()
        await api.setRawBatchFull(size: 101, times: 999)
        let q = queue2(dir, api: api, uploader: up)
        await q.enqueue([try video(dir, size: 100), try video(dir, size: 101)])
        await q.run()
        let ph = await phases(q)
        #expect(ph == [.ready, .failed])
        #expect(await api.rawInitCalls.count == 4, "asked three more times, then it stops")
    }

    // ---- the words exist in both languages
    @Test func everyNewStringExistsInEnglishAndSpanish() {
        let keys: [(String, [CVarArg])] = [("mvid.raw.err.too_big", []), ("mvid.raw.err.too_big_size", ["24.8 GB", "20 GB"]), 
                                          ("mvid.advice.est.under", []), ("mvid.advice.est.min", [25]), ("mvid.advice.est.h", [3]), ("mvid.advice.est.hmin", [2, 10]), ("mvid.raw.waiting_wifi", []), ("mvid.raw.a11y.held", ["Video"])]
        let en = keys.map { Localization.shared.string($0.0, $0.1) }
        let es = spanish { keys.map { Localization.shared.string($0.0, $0.1) } }
        for (i, k) in keys.enumerated() {
            #expect(en[i] != k.0 && es[i] != k.0, Comment(rawValue: k.0))
            #expect(en[i] != es[i], Comment(rawValue: "same text in both languages: \(k.0)"))
        }
        #expect(!en.joined().contains("2 GB") && !es.joined().contains("2 GB"), "no hard-coded old limit")
    }
}


// MARK: R216: fresh links by id (no new slot, no hash)

@Suite struct RawRefreshTests {
    private final class Counter: @unchecked Sendable { private let l = NSLock(); private var n = 0; func bump() { l.withLock { n += 1 } }; var value: Int { l.withLock { n } } }

    private func queue(_ dir: URL, api: FakeLibraryAPI, uploader: any RawUploading, clock: Clock, hashes: Counter = Counter()) -> RawVideoQueue {
        RawVideoQueue(directory: dir, api: api, uploader: uploader, hasher: { _ in hashes.bump(); return String(repeating: "a", count: 64) }, wait: { _ in await Task.yield() }, now: { clock.value },
                      parallel: 3, tries: 3, backoff: { _ in 0 }, batchSize: 50)
    }

    @Test func theAnswerToFreshLinksIsParsedLikeASlotOrAState() {
        func obj(_ s: String) -> [String: Any] { (try? JSONSerialization.jsonObject(with: Data(s.utf8)) as? [String: Any]) ?? [:] }
        guard case .upload(.multipart(let size, let parts), let done) = RawLinks.parse(obj(#"{"status":"upload","id":"v1","expires_in":7200,"upload":{"type":"multipart","part_size":67108864,"parts":[{"n":2,"url":"u2","bytes":5},{"n":1,"url":"u1","bytes":67108864}]},"parts_done":[{"n":1,"bytes":67108864,"etag":"\"a\""}]}"#), id: "v1") else { Issue.record("not an upload"); return }
        #expect(size == 67_108_864 && parts.map(\.n) == [1, 2] && done == [1: "\"a\""])
        #expect(RawLinks.parse(obj(#"{"id":"v1","status":"processing"}"#), id: "v1") == .state(RawPoll(id: "v1", status: .processing)))
        #expect(RawLinks.parse(obj(#"{"status":"failed"}"#), id: "v1") == .state(RawPoll(id: "v1", status: .failed)), "no id in the answer: the one asked about")
        #expect(RawLinks.parse(obj(#"{"id":"v1","status":"rejected","message":"No."}"#), id: "v1") == .state(RawPoll(id: "v1", status: .rejected, message: "No.")))
        #expect(RawRequests.linksBody()["links"] as? Bool == true && RawRequests.linksBody().count == 1)
    }

    @Test func aTwentyGigabyteVideoResumesAfterARestartByIdWithoutHashingAndWithoutANewSlot() async throws {
        let size = 20_000_000_000, ps = 64 << 20
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), clock = Clock(), hashes = Counter()
        await api.setRawMultipart(above: 100_000_000, partSize: ps)
        await api.setRawLinksDone(size: size, [1: "\"etag-1\"", 2: "\"etag-2\""])
        let first = HookUploader()
        first.failAt = 3
        let q1 = queue(dir, api: api, uploader: first, clock: clock, hashes: hashes)
        await q1.enqueue([try claimed(dir, size: size)])
        await q1.run()
        let x1 = try #require(await q1.snapshot().first)
        #expect(x1.phase == .failed && x1.failure?.problem == .offline && x1.serverID != nil && x1.etags.keys.sorted() == [1, 2], "two parts arrived, then the connection dropped")
        // the app is closed and opened again three hours later: a new queue reads the saved state
        clock.advance(3 * 3600)
        let second = HookUploader()
        let q2 = queue(dir, api: api, uploader: second, clock: clock, hashes: hashes)
        #expect(await q2.retryOffline() == 1)
        await q2.run()
        #expect(hashes.value == 0, "a 20 GB file is never read through for a hash")
        let inits = await api.rawInitCalls.count, links = await api.rawLinksCalls.count
        #expect(inits == 1 && links == 1, "one slot ever; the resume asked for fresh links by its id")
        #expect(second.puts.map(\.n).first == 3 && second.puts.count == 297 && second.puts.allSatisfy { $0.offset == ($0.n - 1) * ps }, "it carried on from part 3")
        let done = try #require(await api.rawCompletes.first)
        #expect(done.parts.count == 299 && done.parts.map(\.n) == Array(1...299))
        #expect(await phases(q2) == [.ready])
    }

    @Test func aSlotTheServerForgotFallsBackToANewSlotTheOldWay() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader(), clock = Clock(), hashes = Counter()
        await api.setRawMultipart(above: 500, partSize: 400)
        await api.setRawLinksNotFound(size: 1000)
        up.fail[1000] = URLError(.badServerResponse)
        let q = queue(dir, api: api, uploader: up, clock: clock, hashes: hashes)
        await q.enqueue([try video(dir, size: 1000)])
        await q.run()
        let id = try #require(await q.snapshot().first?.id), sid = try #require(await q.snapshot().first?.serverID)
        clock.advance(RawVideoRules.linkFresh + 60)
        up.fail[1000] = nil
        await q.retry(id)
        await q.run()
        let links = await api.rawLinksCalls, inits = await api.rawInitCalls.count
        #expect(links == [sid] && inits == 2, "asked by id, the server said 404, a new slot was asked for")
        #expect(await phases(q) == [.ready])
        let b = await q.batch()
        #expect(b.failed == 0)
    }

    @Test func aFailedRenewalOfflineIsRetryableAndNeverFallsBackToReadingTheWholeFile() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = ScriptUploader(), clock = Clock(), hashes = Counter()
        await api.setRawMultipart(above: 100_000_000, partSize: 64 << 20)
        up.fail[5_000_000_000] = URLError(.badServerResponse)
        let q = queue(dir, api: api, uploader: up, clock: clock, hashes: hashes)
        await q.enqueue([try claimed(dir, size: 5_000_000_000)])
        await q.run()
        clock.advance(RawVideoRules.linkFresh + 60)
        up.fail[5_000_000_000] = nil
        await api.setRawLinksError(.network)
        let id = try #require(await q.snapshot().first?.id)
        await q.retry(id)
        await q.run()
        let x = try #require(await q.snapshot().first)
        #expect(x.phase == .failed && x.failure?.problem == .offline && x.failure?.problem.retry == true && hashes.value == 0)
        #expect(await api.rawInitCalls.count == 1)
    }

    @Test func linksOlderThanOneHundredMinutesAreRenewedBeforeAPartAndItIsNotAReslot() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), clock = Clock(), up = HookUploader()
        await api.setRawMultipart(above: 500, partSize: 300)
        await api.setRawLinksDone(size: 1000, [1: "\"etag-1\"", 2: "\"etag-2\""])
        up.afterPart[2] = { clock.advance(RawVideoRules.linkFresh + 60) }
        let q = queue(dir, api: api, uploader: up, clock: clock)
        await q.enqueue([try video(dir, size: 1000)])
        await q.run()
        let x = try #require(await q.snapshot().first)
        #expect(x.phase == .ready && x.reslots == 0, "a renewal before a part does not use one of the four reslots")
        let inits = await api.rawInitCalls.count, links = await api.rawLinksCalls.count
        #expect(inits == 1 && links == 1)
        #expect(up.puts.map(\.n) == [1, 2, 3, 4], "every part once: what arrived was not sent again")
        let done = try #require(await api.rawCompletes.first)
        #expect(done.parts.map(\.n) == [1, 2, 3, 4])
    }

    @Test func aRenewalThatFailsKeepsTheOldLinksAndIsNotTriedOnEveryPart() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), clock = Clock(), up = HookUploader()
        await api.setRawMultipart(above: 500, partSize: 100)
        await api.setRawLinksError(.server)
        up.afterPart[1] = { clock.advance(RawVideoRules.linkFresh + 60) }
        let q = queue(dir, api: api, uploader: up, clock: clock)
        await q.enqueue([try video(dir, size: 1000)])
        await q.run()
        #expect(await phases(q) == [.ready] && up.puts.count == 10)
        let links = await api.rawLinksCalls.count
        #expect(links == 1, "tried once, then left alone for five minutes")
    }
}

// MARK: R271: a big video is recognised by its sampled fingerprint before anything is uploaded

@Suite struct RawFingerprintTests {
    private func at(_ i: Int) -> UInt8 { UInt8((i &* 31 &+ 7) % 251) }

    @Test func theFingerprintIsTheServersOneSharedTestVector() throws {
        func bytes(_ off: Int, _ len: Int) -> Data { Data((0..<len).map { at(off + $0) }) }
        #expect(try VideoClipRules.fingerprint(size: 13_000_000, read: bytes) == "b656aa407ceb505ab1e72945a9eb49f1cfed183d0100cb10997c3bc29277cbee")
        #expect(try VideoClipRules.fingerprint(size: 1_000_000, read: bytes) == "607bd71e7d4f5231b70d41a8f9d5f7bf343626ea63500ac2deefed9dd0e658b6", "up to three blocks: the whole file")
        var reads: [Int] = []
        _ = try VideoClipRules.fingerprint(size: 13_000_000) { o, l in reads.append(l); return bytes(o, l) }
        #expect(reads == [4 << 20, 4 << 20, 4 << 20], "12 MiB are read, not the file")
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("fp-\(UUID().uuidString)")
        try bytes(0, 13_000_000).write(to: url); defer { try? FileManager.default.removeItem(at: url) }
        #expect(try VideoClipRules.fingerprint(of: url) == "b656aa407ceb505ab1e72945a9eb49f1cfed183d0100cb10997c3bc29277cbee", "the real file reader gives the same key")
    }

    @Test func aVideoOverTheHashLimitIsAskedForWithItsFingerprintAsItsSameFileKey() async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("raw-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let bytes = Data((0..<100).map { UInt8($0) }), name = "big.mov"; try bytes.write(to: dir.appendingPathComponent(name))
        let api = FakeLibraryAPI.demo(count: 1, videos: 0)
        let q = RawVideoQueue(directory: dir, api: api, uploader: ScriptUploader(), hasher: { _ in "a" }, hashLimit: 50,   // the limit is 150 MB in the app; 50 bytes here
                              wait: { _ in await Task.yield() }, now: { 1 }, parallel: 3, tries: 3, backoff: { _ in 0 }, batchSize: 50)
        await q.enqueue([RawItem(file: name, size: 100, mime: "video/quicktime", duration: 12)])
        await q.run()
        let want = try VideoClipRules.fingerprint(size: 100) { o, l in bytes.subdata(in: o..<(o + l)) }
        let sent = await api.rawInitCalls.flatMap { $0 }.map(\.sha256)
        #expect(sent == [want] && want.count == 64 && want != "a", "the fingerprint, never a full hash and never nothing")
    }
}
