import Foundation
import Testing
@testable import VideoMKCore

// R315 (part of R314): the iPhone uploads a whole phone video exactly as Android does. The road of a pick, the same-file key (the vector shared with Android and the server), the parts, the
// automatic tries, how the server's answers read, what the request check is told, the "Attach your recording" title, and the decision of a Create tapped while a video is still on its way.

private func spanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }
private func object(_ data: Data) -> [String: Any] { (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:] }

private final class Clock: @unchecked Sendable {
    private let lock = NSLock(); private var t = 2_000_000.0
    var value: Double { lock.withLock { t } }
    func advance(_ s: Double) { lock.withLock { t += s } }
}

/// The uploader of the tests: it records what was sent and can fail the first calls of a video (by its size).
private final class Sender: RawUploading, @unchecked Sendable {
    private let lock = NSLock()
    private var _puts: [(n: Int, offset: Int, length: Int)] = [], _posts = 0, _calls = 0
    private var failFirst: [Int: Int] = [:], always: Set<Int> = []
    var puts: [(n: Int, offset: Int, length: Int)] { lock.withLock { _puts } }
    var posts: Int { lock.withLock { _posts } }
    var calls: Int { lock.withLock { _calls } }
    func fail(size: Int, times: Int) { lock.withLock { failFirst[size] = times } }
    func failAlways(size: Int) { lock.withLock { _ = always.insert(size) } }
    private func gate(_ item: RawItem) throws {
        try lock.withLock {
            _calls += 1
            if always.contains(item.size) { throw LibraryAPIError.network }
            if let left = failFirst[item.size], left > 0 { failFirst[item.size] = left - 1; throw LibraryAPIError.network }
        }
    }
    func post(item: RawItem, file: URL, url: URL, fields: [String: String], progress: @escaping @Sendable (Int) -> Void) async throws {
        try gate(item); lock.withLock { _posts += 1 }; progress(item.size)
    }
    func putPart(item: RawItem, n: Int, file: URL, offset: Int, length: Int, url: URL, progress: @escaping @Sendable (Int) -> Void) async throws -> String {
        try gate(item); lock.withLock { _puts.append((n, offset, length)) }; progress(length)
        return "\"etag-\(n)\""
    }
}

private func tempDir() -> URL { FileManager.default.temporaryDirectory.appendingPathComponent("whole-\(UUID().uuidString)", isDirectory: true) }

/// A private copy of `size` bytes inside the queue's folder, like the one the picker moves in.
private func video(_ dir: URL, size: Int, duration: Double? = 95, audio: Bool = true) throws -> RawItem {
    try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    let name = "\(UUID().uuidString).mov"
    try Data((0..<size).map { UInt8(($0 * 31 + 7) % 251) }).write(to: dir.appendingPathComponent(name))
    return RawItem(file: name, size: size, mime: "video/quicktime", taken: "2026-05-02T09:30:00", duration: duration, hasAudio: audio, src: "gallery", tz: "+02:00")
}

/// The whole-video queue as the app builds it (`transient`, finished videos kept until a request has taken them, the automatic tries), in virtual time: only the ladder's sleeps move the clock.
private func wholeQueue(_ dir: URL, api: FakeLibraryAPI, sender: Sender, clock: Clock = Clock(), hashLimit: Int = RawVideoRules.hashLimitBytes, ladder: Bool = true) -> RawVideoQueue {
    RawVideoQueue(directory: dir, api: api, uploader: sender, hashLimit: hashLimit, wait: { s in if s >= 1 { clock.advance(s) }; await Task.yield() }, now: { clock.value }, parallel: 3, tries: 2, backoff: { _ in 0 },
                  transient: true, keepDone: true, ladder: ladder, jitter: { 0.5 })
}

// MARK: the road of a pick

@Suite struct WholeRouteTests {
    private func caps(_ json: String) throws -> VideoUploadCapabilities { try JSONDecoder().decode(VideoUploadCapabilities.self, from: Data(json.utf8)) }

    @Test func theServerSaysWholeFileAndItsLimits() throws {
        let c = try caps(#"{"enabled":true,"available":true,"whole_file":true,"whole_file_limits":{"max_bytes":20000000000,"max_seconds":14400,"light_seconds":20,"transient_days":7,"transient_bytes":20000000000}}"#)
        #expect(c.wholeFile && c.whole == WholeFileLimits(maxBytes: 20_000_000_000, maxSeconds: 14_400, lightSeconds: 20, transientDays: 7, transientBytes: 20_000_000_000))
        let old = try caps(#"{"enabled":true,"available":true}"#)
        #expect(!old.wholeFile && old.whole == .standard, "an older server: a phone video is cut on the phone, as before")
        let odd = try caps(#"{"enabled":true,"whole_file":true,"whole_file_limits":{"light_seconds":0,"max_seconds":"x","max_bytes":5000}}"#)
        #expect(odd.whole.lightSeconds == 20 && odd.whole.maxSeconds == 14_400 && odd.whole.maxBytes == 5000, "a missing or invalid number takes the default")
        #expect(WholeFileLimits.standard.lightSeconds == 20 && WholeFileLimits.standard.transientDays == 7)
    }

    @Test func aVideoLongerThanTheLightThresholdOrOfUnknownLengthGoesWhole() {
        let on = VideoUploadCapabilities(wholeFile: true), off = VideoUploadCapabilities()
        #expect(WholeRules.isWhole(on, duration: 20.1) && WholeRules.isWhole(on, duration: 5400) && WholeRules.isWhole(on, duration: nil))
        #expect(!WholeRules.isWhole(on, duration: 20) && !WholeRules.isWhole(on, duration: 4), "up to the light threshold: today's clip road")
        #expect(!WholeRules.isWhole(off, duration: 5400) && !WholeRules.isWhole(off, duration: nil) && !WholeRules.isWhole(nil, duration: 5400), "the server does not say whole_file: nothing changes")
        var custom = on; custom.whole.lightSeconds = 60
        #expect(!WholeRules.isWhole(custom, duration: 45) && WholeRules.isWhole(custom, duration: 61), "the threshold is the server's number")
    }

    @Test func aShortVideoKeepsTheClipRoadUnlessThatRoadIsFull() {
        let on = VideoUploadCapabilities(wholeFile: true)
        #expect(WholeRules.route(on, duration: 12, clipRoom: 2) == .clip && WholeRules.route(on, duration: 120, clipRoom: 2) == .whole && WholeRules.route(on, duration: nil, clipRoom: 2) == .whole)
        #expect(WholeRules.route(on, duration: 12, clipRoom: 0) == .whole, "today's clips are used: a short video goes up whole, it is never refused for that")
        #expect(WholeRules.route(VideoUploadCapabilities(), duration: 600, clipRoom: 0) == .clip && WholeRules.route(nil, duration: 600, clipRoom: 3) == .clip)
    }

    @Test func thePhoneMustHaveRoomAndTheLongestVideoIsSaidInPlainWords() {
        #expect(WholeRules.hasRoom(freeBytes: 5_000_000_000) && WholeRules.hasRoom(freeBytes: nil) && !WholeRules.hasRoom(freeBytes: 100_000_000))
        #expect(WholeRules.lengthText(30) == "1 min" && WholeRules.lengthText(14_400) == "4 h" && WholeRules.lengthText(15_000) == "4 h 10 min")
        #expect(WholeRules.tooLongText(seconds: 18_000, max: 14_400) == "This video is 5 h. The most we can use is 4 h.")
        spanish { #expect(WholeRules.tooLongText(seconds: 18_000, max: 14_400) == "Este video dura 5 h. Lo máximo que podemos usar es 4 h.") }
    }
}

// MARK: the slot, the same-file key, the parts

@Suite struct WholeUploadTests {
    @Test func theSameFileKeyIsTheOneAndroidAndTheServerCompute() throws {
        // The vectors shared with Android (RawVideosTest.kt, "the sampled fingerprint is the servers own, one shared test vector") and the server (library_video_raw.fingerprint): byte i = (i * 31 + 7) mod 251.
        // The 13,000,000 byte vector (b656aa40...cbee) is asserted on this same function in RawVideosTests (`RawFingerprintTests`), from memory and from a real file; here the small vector and what is read.
        func bytes(_ off: Int, _ len: Int) -> Data { Data((off..<(off + len)).map { UInt8(($0 * 31 + 7) % 251) }) }
        #expect(try VideoClipRules.fingerprint(size: 1_000_000, read: bytes) == "607bd71e7d4f5231b70d41a8f9d5f7bf343626ea63500ac2deefed9dd0e658b6", "up to three blocks: the whole file")
        var reads: [[Int]] = []
        _ = try VideoClipRules.fingerprint(size: 13_000_000) { o, l in reads.append([o, l]); return Data(count: l) }
        let block = 4 * 1024 * 1024
        #expect(reads == [[0, block], [13_000_000 / 2 - block / 2, block], [13_000_000 - block, block]], "the first, the middle and the last 4 MiB")
        #expect(VideoClipRules.fingerprintBlock == block && RawVideoRules.hashLimitBytes == 150 * 1024 * 1024, "a full hash up to 150 MB, the sampled key above")
    }

    @Test func theSlotIsAskedWithTransientTheKeyAndWhenItWasFilmed() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = Sender()
        let q = wholeQueue(dir, api: api, sender: up, hashLimit: 150)
        let small = try video(dir, size: 120), big = try video(dir, size: 400)
        let wantSmall = try VideoClipRules.sha256(of: dir.appendingPathComponent(small.file))
        let wantBig = try VideoClipRules.fingerprint(size: 400) { o, l in Data((o..<(o + l)).map { UInt8(($0 * 31 + 7) % 251) }) }
        await q.enqueue([small, big])
        await q.run()
        let asked = try #require(await api.rawInitCalls.first)
        #expect(asked.count == 2 && asked.allSatisfy { $0.transient && $0.taken == "2026-05-02T09:30:00" && $0.src == "gallery" && $0.tz == "+02:00" })
        #expect(asked[0].sha256 == wantSmall && wantSmall.count == 64, "up to the hash limit: the full hash")
        #expect(asked[1].sha256 == wantBig && wantBig != wantSmall, "above the hash limit: the sampled key, never a full hash")
        let body = RawRequests.initBody(asked)["items"] as? [[String: Any]]
        #expect(body?.allSatisfy { $0["transient"] as? Bool == true } == true)
        let plain = RawRequests.initBody([RawInit(sizeBytes: 5, contentType: "video/mp4")])["items"] as? [[String: Any]]
        #expect(plain?[0]["transient"] == nil, "a My media video never carries the flag")
        let enc = object(try JSONEncoder().encode(RawInit(sizeBytes: 5, contentType: "video/mp4", transient: true))), bare = object(try JSONEncoder().encode(RawInit(sizeBytes: 5, contentType: "video/mp4")))
        #expect(enc["transient"] as? Bool == true && bare["transient"] == nil)
    }

    @Test func partsFollowTheSlotsPartSizeOneAtATimeAndAResumeSendsOnlyWhatIsMissing() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = Sender()
        await api.setRawMultipart(above: 100, partSize: 64)
        let q = wholeQueue(dir, api: api, sender: up)
        await q.enqueue([try video(dir, size: 200)])
        await q.run()
        #expect(up.puts.map(\.n) == [1, 2, 3, 4] && up.puts.map(\.offset) == [0, 64, 128, 192] && up.puts.map(\.length) == [64, 64, 64, 8] && up.posts == 0)
        let done = try #require(await api.rawCompletes.first)
        #expect(done.parts.map(\.n) == [1, 2, 3, 4] && done.parts.map(\.etag) == ["\"etag-1\"", "\"etag-2\"", "\"etag-3\"", "\"etag-4\""], "every part's ETag is kept and sent in order")

        // the server already has part 1 (`parts_done`): it is not sent again
        let dir2 = tempDir(), api2 = FakeLibraryAPI.demo(count: 1, videos: 0), up2 = Sender()
        await api2.setRawMultipart(above: 100, partSize: 64); await api2.setRawResume(size: 150)
        let q2 = wholeQueue(dir2, api: api2, sender: up2)
        await q2.enqueue([try video(dir2, size: 150)])
        await q2.run()
        #expect(up2.puts.map(\.n) == [2, 3] && up2.puts.map(\.offset) == [64, 128] && up2.puts.map(\.length) == [64, 22])
        // one small file is one form
        let dir3 = tempDir(), api3 = FakeLibraryAPI.demo(count: 1, videos: 0), up3 = Sender()
        let q3 = wholeQueue(dir3, api: api3, sender: up3)
        await q3.enqueue([try video(dir3, size: 90)]); await q3.run()
        #expect(up3.posts == 1 && up3.puts.isEmpty)
    }

    @Test func aFinishedVideoIsKeptWithItsLibraryIDUntilARequestHasTakenItAlsoAfterAKill() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = Sender()
        let q = wholeQueue(dir, api: api, sender: up)
        let v = try video(dir, size: 80)
        await q.enqueue([v]); await q.run()
        let ready = try #require(await q.snapshot().first)
        #expect(ready.phase == .ready && ready.libID != nil && ready.transient && !ready.owned)
        #expect(WaitMapping.ofRaw(ready) == .ready(serverID: ready.libID ?? ""))
        // the app was killed: a new queue reads the journal and still knows the video and its id
        let again = wholeQueue(dir, api: api, sender: Sender())
        let kept = try #require(await again.snapshot().first)
        #expect(kept.id == v.id && kept.phase == .ready && kept.libID == ready.libID, "a Create that waited for it can send it after a restart")
        await again.acknowledge([v.id])
        let left = await again.snapshot(), reread = await wholeQueue(dir, api: api, sender: Sender()).snapshot()
        #expect(left.isEmpty && reread.isEmpty, "taken by its request: it leaves the journal")
    }

    @Test func aKilledUploadCarriesOnFromTheJournalWithThePartsThatArrived() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = Sender(), clock = Clock()
        await api.setRawMultipart(above: 100, partSize: 64)
        let v = try video(dir, size: 200)
        // what the journal holds after parts 1 and 2 arrived and the app was killed
        var saved = v; saved.transient = true; saved.phase = .uploading; saved.serverID = "r1"; saved.slotAt = clock.value; saved.etags = [1: "\"a\"", 2: "\"b\""]; saved.sent = 128
        saved.plan = .multipart(partSize: 64, parts: FakeLibraryAPI.fakeParts(200, "r1", part: 64))
        try JSONEncoder().encode([saved]).write(to: dir.appendingPathComponent("raw-queue.json"))
        _ = try await api.rawInit([saved.toInit()])      // the server knows the slot
        let q = wholeQueue(dir, api: api, sender: up, clock: clock)
        await q.run()
        #expect(up.puts.map(\.n) == [3, 4], "only the parts that had not arrived")
        #expect(await q.snapshot().first?.phase == .ready)
        let last = try #require(await api.rawCompletes.last)
        #expect(last.parts.map(\.etag) == ["\"a\"", "\"b\"", "\"etag-3\"", "\"etag-4\""])
    }

    @Test func aVideoLongerThanTheServerCanUseFailsAtOnceWithNoCall() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = Sender()
        let q = wholeQueue(dir, api: api, sender: up)
        await q.enqueue([try video(dir, size: 60, duration: 18_000)], maxSeconds: 14_400)
        await q.run()
        let x = try #require(await q.snapshot().first)
        #expect(x.phase == .failed && x.failure?.problem == .tooLong && x.failure?.text == "This video is 5 h. The most we can use is 4 h." && x.failure?.problem.retry == false)
        #expect(await api.rawInitCalls.isEmpty && up.calls == 0)
        #expect(WaitMapping.ofRaw(x) == .failed(canRetry: false, text: "This video is 5 h. The most we can use is 4 h."))
    }

    @Test func removingAnAttachmentDeletesTheServerCopyOnlyWhenTheItemSaysTransient() async throws {
        final class Box: @unchecked Sendable { private let l = NSLock(); private var v: [RawItem] = []; func add(_ x: RawItem) { l.withLock { v.append(x) } }; var all: [RawItem] { l.withLock { v } } }
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = Sender(), gone = Box()
        var ours = LibraryPhoto(id: "r1", kind: "video"); ours.transient = true
        await api.setRawPollOverride("r1", RawPoll(id: "r1", status: .ready, item: ours))
        await api.setRawPollOverride("r2", RawPoll(id: "r2", status: .duplicate, item: LibraryPhoto(id: "mine-7", kind: "video")))
        let q = wholeQueue(dir, api: api, sender: up)
        await q.setOnDiscard { gone.add($0) }
        let a = try video(dir, size: 70), b = try video(dir, size: 71)
        await q.enqueue([a, b]); await q.run()
        await q.remove(a.id); await q.remove(b.id)
        let first = try #require(gone.all.first { $0.id == a.id }), second = try #require(gone.all.first { $0.id == b.id })
        #expect(first.owned && first.libID == "r1", "a transient copy is ours to delete")
        #expect(!second.owned && second.libID == "mine-7", "a duplicate of a My media video is never deleted: the request would use that item's id")
        let item = try JSONDecoder().decode(LibraryPhoto.self, from: Data(#"{"id":"v1","kind":"video","added":"x","w":1,"h":1,"bytes":1,"transient":true}"#.utf8))
        #expect(item.transient && !LibraryPhoto(id: "v2").transient)
    }
}

// MARK: the automatic tries

@Suite struct UploadBackoffTests {
    @Test func theLadderIsAndroids() {
        #expect((1...9).map { UploadBackoff.base(failures: $0) } == [5, 15, 30, 60, 120, 300, 600, 900, 900] && UploadBackoff.base(failures: 0) == 0)
        func near(_ a: Double, _ b: Double) -> Bool { abs(a - b) < 0.001 }
        #expect(near(UploadBackoff.delay(failures: 4, unit: 0.5), 60) && near(UploadBackoff.delay(failures: 4, unit: 0), 48) && near(UploadBackoff.delay(failures: 4, unit: 1), 72), "plus or minus 20 %")
        #expect(near(UploadBackoff.delay(failures: 20, unit: 7), 1080) && near(UploadBackoff.delay(failures: 20, unit: -3), 720))
        #expect(UploadBackoff.giveUp == 3600 && RawVideoRules.processingGiveUp == 1800 && RawVideoRules.linkFresh == 6000 && RawVideoRules.maxReslots == 4 && RawVideoRules.pollSeconds == 2 && RawVideoRules.parallel == 3 && RawVideoRules.batch == 50)
    }

    @Test func aFailureARetryCanFixIsTriedAgainAndAfterAnHourThePersonIsAsked() {
        #expect(UploadBackoff.decide(retryable: true, failures: 0, since: 0, now: 1000, unit: 0.5) == .retry(at: 1005, failures: 1, since: 1000))
        #expect(UploadBackoff.decide(retryable: true, failures: 3, since: 1000, now: 1100, unit: 0.5) == .retry(at: 1160, failures: 4, since: 1000))
        #expect(UploadBackoff.decide(retryable: true, failures: 9, since: 1000, now: 4600, unit: 0.5) == .giveUp, "an hour of failures in a row")
        #expect(UploadBackoff.decide(retryable: false, failures: 0, since: 0, now: 1000, unit: 0.5) == .giveUp)
        let again: [RawProblem] = [.offline, .upload, .server, .paused, .other], never: [RawProblem] = [.fileGone, .tooBig, .tooLong, .rejected, .plan, .daily, .full, .storageFull, .unsupported, .transientFull]
        #expect(again.allSatisfy(UploadBackoff.autoRetry) && !never.contains(where: UploadBackoff.autoRetry))
    }

    @Test func aLostConnectionIsNotShownAsFailedAndTheUploadCarriesOnByItself() async throws {
        final class Seen: @unchecked Sendable { private let l = NSLock(); private var failed = false, waited = false
            func note(_ items: [RawItem]) { l.withLock { if items.contains(where: { $0.phase == .failed }) { failed = true }; if items.contains(where: \.backingOff) { waited = true } } }
            var sawFailed: Bool { l.withLock { failed } }; var sawBackoff: Bool { l.withLock { waited } } }
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = Sender(), clock = Clock(), seen = Seen()
        await api.setRawMultipart(above: 100, partSize: 64)
        up.fail(size: 200, times: 4)      // two rounds of two quick tries fail, then the line is back
        let q = wholeQueue(dir, api: api, sender: up, clock: clock)
        await q.setObserver { items, _ in seen.note(items) }
        let t0 = clock.value
        await q.enqueue([try video(dir, size: 200)]); await q.run()
        let x = try #require(await q.snapshot().first)
        #expect(x.phase == .ready && x.tries == 0 && x.retryAt == 0 && up.puts.map(\.n) == [1, 2, 3, 4])
        #expect(seen.sawBackoff && !seen.sawFailed, "it waited for its next automatic try; the person never saw a failure")
        #expect(clock.value - t0 >= 20 && clock.value - t0 < 60, "5 s, then 15 s")
    }

    @Test func afterAnHourOfFailuresTheVideoIsThePersonsWithTryAgain() async throws {
        let dir = tempDir(), api = FakeLibraryAPI.demo(count: 1, videos: 0), up = Sender(), clock = Clock()
        up.failAlways(size: 90)
        let q = wholeQueue(dir, api: api, sender: up, clock: clock)
        let t0 = clock.value
        await q.enqueue([try video(dir, size: 90)]); await q.run()
        let x = try #require(await q.snapshot().first)
        #expect(x.phase == .failed && x.failure?.problem == .offline && x.failure?.problem.retry == true)
        #expect(clock.value - t0 >= 3600 && clock.value - t0 < 3600 + 1000)
        #expect(WaitMapping.ofRaw(x) == .held(wifi: false), "no connection reads as waiting for one, never as a broken video")
        // without the ladder (My media, as before) the first failure is shown at once
        let dir2 = tempDir(), up2 = Sender(); up2.failAlways(size: 90)
        let plain = wholeQueue(dir2, api: FakeLibraryAPI.demo(count: 1, videos: 0), sender: up2, ladder: false)
        await plain.enqueue([try video(dir2, size: 90)]); await plain.run()
        #expect(await plain.snapshot().first?.phase == .failed)
    }
}

// MARK: how the server's answers read

@Suite struct WholeStatusTests {
    @Test func everyStatusOfTheServerIsKnown() {
        let wire = ["uploading", "processing", "ready", "failed", "rejected", "duplicate", "not_found"]
        #expect(wire.map { RawStatus(wire: $0) } == [.uploading, .processing, .ready, .failed, .rejected, .duplicate, .notFound] && RawStatus(wire: "new") == .error && RawStatus(wire: nil) == .error)
        #expect(RawProblem.of(code: "transient_full") == .transientFull && RawProblem.of(code: "too_long") == .tooLong && RawProblem.of(code: "too_big") == .tooBig)
        #expect(RawProblem.transientFull.retry && !RawProblem.tooLong.retry)
        #expect(RawFailure(.transientFull).text == "You have a lot of videos waiting to be used. Try again after your video is made.")
        spanish { #expect(RawFailure(.transientFull).text == "Tienes muchos videos esperando ser usados. Vuelve a intentarlo cuando tu video esté listo.") }
        #expect(RawFailure(.transientFull, serverText: "The server's own words.").text == "The server's own words.")
    }

    @Test func aWholeVideoReadsAsReadyOnItsWayHeldOrFailed() {
        func item(_ f: (inout RawItem) -> Void) -> RawItem { var x = RawItem(file: "f.mov", size: 1000, mime: "video/quicktime"); f(&x); return x }
        #expect(WaitMapping.ofRaw(nil) == .lost)
        #expect(WaitMapping.ofRaw(item { $0.phase = .ready; $0.libID = "lib1"; $0.serverID = "s1" }) == .ready(serverID: "lib1"))
        #expect(WaitMapping.ofRaw(item { $0.phase = .ready; $0.serverID = "s1" }) == .ready(serverID: "s1"))
        #expect(WaitMapping.ofRaw(item { $0.phase = .duplicate; $0.libID = "mine-7" }) == .ready(serverID: "mine-7"), "a duplicate uses the existing item's id")
        #expect(WaitMapping.ofRaw(item { $0.phase = .duplicate }) == .failed(canRetry: false, text: nil))
        #expect(WaitMapping.ofRaw(item { $0.phase = .uploading; $0.sent = 420 }) == .busy(percent: 42) && WaitMapping.ofRaw(item { $0.phase = .processing; $0.sent = 1000 }) == .busy(percent: 99))
        #expect(WaitMapping.ofRaw(item { $0.phase = .waiting; $0.held = true }) == .held(wifi: true) && WaitMapping.ofRaw(item { $0.phase = .waiting; $0.retryAt = 5; $0.sent = 300 }) == .backoff(percent: 30))
        #expect(WaitMapping.ofRaw(item { $0.phase = .failed; $0.failure = RawFailure(.offline) }) == .held(wifi: false))
        #expect(WaitMapping.ofRaw(item { $0.phase = .failed; $0.failure = RawFailure(.rejected) }) == .failed(canRetry: false, text: RawFailure(.rejected).text))
        // the tile: "Uploading 42%" is the real share of the bytes that are up
        #expect(WaitMapping.itemState(item { $0.phase = .uploading; $0.sent = 420 }) == .sending(percent: 42) && WaitMapping.itemState(item { $0.phase = .waiting }) == .waiting)
        #expect(WaitMapping.itemState(item { $0.phase = .ready; $0.serverID = "s" }) == .ready && WaitMapping.itemState(item { $0.phase = .failed; $0.failure = RawFailure(.upload) }) == .failed(canRetry: true))
    }
}

// MARK: what the request check is told, and its title

@Suite struct WholeBriefTests {
    @Test func aReadyVideoIsALibraryEntryAndTheOnesOnTheirWayAreCounted() throws {
        let ready = BriefRequest(prompt: "Keep my recording whole and add subtitles", options: CreateOptions(), mediaCount: 0, libraryMedia: ["photo-1", "vid-9"], libraryChoices: ["vid-9": LibraryChoice(start: 0, sound: true)], videosPending: 2)
        let o = object(try JSONEncoder().encode(ready))
        let media = try #require(o["library_media"] as? [Any])
        #expect(media.count == 2 && media[0] as? String == "photo-1")
        let entry = try #require(media[1] as? [String: Any])
        #expect(entry["id"] as? String == "vid-9" && entry["start"] as? Double == 0 && entry["sound"] as? Bool == true && entry.count == 3)
        #expect(o["videos_pending"] as? Int == 2)
        let none = object(try JSONEncoder().encode(BriefRequest(prompt: "A calm story about a lighthouse", options: CreateOptions(), mediaCount: 0)))
        #expect(none["videos_pending"] == nil && none.keys.contains("videos_pending") == false, "sent only when above 0: an older server sees the request it always saw")
        let many = object(try JSONEncoder().encode(BriefRequest(prompt: "p", options: CreateOptions(), mediaCount: 0, videosPending: 250)))
        #expect(many["videos_pending"] as? Int == 100, "capped at 100")
    }

    @Test func videosPendingCountsWhatHasNoIDYet() {
        let states: [WaitState] = [.ready(serverID: "a"), .busy(percent: 10), .held(wifi: true), .backoff(percent: 3), .failed(canRetry: true, text: nil), .failed(canRetry: false, text: nil), .lost]
        #expect(CreateHold.videosPending(states) == 4 && CreateHold.videosPending(states, clipsBusy: 2, arriving: 1) == 7)
        #expect(CreateHold.videosPending([]) == 0 && CreateHold.videosPending(Array(repeating: .busy(percent: 1), count: 300)) == 100)
    }

    @Test func needsMediaHasItsOwnTitleAndNoSuggestion() async {
        let answer = Data(#"{"status":"not_supported","reason":"needs_media","message":"For this, VideoMK needs your recording. Attach it and tap Create again.","suggestion":""}"#.utf8)
        #expect(BriefResponse.decode(answer) == .needsMedia(message: "For this, VideoMK needs your recording. Attach it and tap Create again."))
        #expect(BriefResponse.decode(Data(#"{"status":"not_supported","message":"m","suggestion":"s"}"#.utf8)) == .notSupported(message: "m", suggestion: "s"), "no reason (an older server): the sheet it always was")
        #expect(BriefResponse.decode(Data(#"{"status":"not_supported","reason":"other","message":"m"}"#.utf8)) == .notSupported(message: "m", suggestion: nil))
        #expect(KindTitle.refused(needsMedia: true) == "Attach your recording" && KindTitle.refused(needsMedia: false) == tr("create.cant_make_title"))
        spanish { #expect(KindTitle.refused(needsMedia: true) == "Adjunta tu grabación") }
        let request = BriefRequest(prompt: "Add subtitles to my recording", options: CreateOptions(), mediaCount: 0)
        #expect(await CreateChecker(api: FakeCreateAPI(responses: [.needsMedia(message: "m")])).check(request) == .needsMedia(message: "m"))
    }
}

// MARK: Create tapped while a video is still on its way

private final class FakeSource: MediaSource, @unchecked Sendable {
    private let lock = NSLock()
    private var states: [String: WaitState] = [:]
    private var _released: [String] = [], _cancelled: [String] = [], _retried: [String] = []
    var released: [String] { lock.withLock { _released } }
    var cancelled: [String] { lock.withLock { _cancelled } }
    var retried: [String] { lock.withLock { _retried } }
    func set(_ id: String, _ s: WaitState) { lock.withLock { states[id] = s } }
    func state(_ w: MediaWait) async -> WaitState { lock.withLock { states[w.id] ?? .lost } }
    func retry(_ w: MediaWait) async { lock.withLock { _retried.append(w.id) } }
    func release(_ w: MediaWait) async { lock.withLock { _released.append(w.id) } }
    func cancel(_ w: MediaWait) async { lock.withLock { _cancelled.append(w.id) } }
}

private final class Wire: CreateQueueTransport, @unchecked Sendable {
    private let lock = NSLock(); private var _starts: [QueuedCreate] = []
    var starts: [QueuedCreate] { lock.withLock { _starts } }
    func uploadPhoto(key: String, data: Data, waiting: @escaping @Sendable () -> Void) async throws -> String { "media-" + key }
    func startVideo(_ job: QueuedCreate, media: [String], mediaMeta: [String: PhotoMeta]) async throws -> StartedVideo { lock.withLock { _starts.append(job) }; return StartedVideo(videoID: "video-1") }
}

private func until(_ what: @Sendable () async -> Bool) async -> Bool {
    for _ in 0..<400 { if await what() { return true }; try? await Task.sleep(for: .milliseconds(5)) }
    return false
}

@Suite struct PendingCreateTests {
    private func runner(_ store: MemoryCreateQueueStore, _ wire: Wire, _ source: FakeSource?) -> CreateQueueRunner {
        CreateQueueRunner(store: store, transport: wire, owner: { "me" }, replayDelay: .milliseconds(1), media: source, waitPoll: .milliseconds(5))
    }
    private func job(waits: [MediaWait]) -> QueuedCreate {
        var j = QueuedCreate(id: "req-0001", owner: "me", brief: "Keep my recording whole and add subtitles", options: CreateOptions(), library: ["photo-1"])
        j.waits = waits
        return j
    }

    @Test func theDecisionOfATapOnCreate() {
        #expect(CreateHold.decide(clips: .go, whole: [], arriving: 0) == .go)
        #expect(CreateHold.decide(clips: .go, whole: [.busy(percent: 12), .held(wifi: true), .backoff(percent: 0), .ready(serverID: "a")], arriving: 0) == .go, "a whole video still uploading goes with the saved request")
        #expect(CreateHold.decide(clips: .go, whole: [.busy(percent: 12)], arriving: 1) == .hold, "a picked video is still being handed over: Create waits and goes on by itself")
        #expect(CreateHold.decide(clips: .wait, whole: [], arriving: 0) == .hold)
        #expect(CreateHold.decide(clips: .go, whole: [.failed(canRetry: false, text: nil)], arriving: 0) == .remove && CreateHold.decide(clips: .go, whole: [.failed(canRetry: true, text: nil)], arriving: 0) == .remove)
        #expect(CreateHold.decide(clips: .go, whole: [.lost], arriving: 0) == .remove && CreateHold.decide(clips: .remove, whole: [], arriving: 0) == .remove)
        #expect(CreateHold.decide(clips: .remove, whole: [], arriving: 2) == .hold, "first everything arrives, then the person is asked")
    }

    @Test func readyVideosMoveIntoTheRequestAsLibraryEntries() {
        let j = job(waits: [MediaWait(id: "w1", seconds: 95, sound: true, bytes: 10), MediaWait(id: "w2", sound: false), MediaWait(id: "w3")])
        let (next, taken) = MediaWaits.take(j, states: [.ready(serverID: "lib-1"), .busy(percent: 40), .ready(serverID: "photo-1")])
        #expect(taken.map(\.id) == ["w1", "w3"] && next.waits?.map(\.id) == ["w2"])
        #expect(next.library == ["photo-1", "lib-1"] && next.choices["lib-1"] == LibraryChoice(start: 0, sound: true) && next.choices["photo-1"] == LibraryChoice(start: 0, sound: false))
        let (all, _) = MediaWaits.take(next, states: [.ready(serverID: "lib-2")])
        #expect(all.waits == nil && all.library == ["photo-1", "lib-1", "lib-2"])
        let v = MediaWaits.view([.busy(percent: 40), .ready(serverID: "x"), .held(wifi: true)])
        #expect(v.total == 3 && v.ready == 1 && !v.finished && !v.blocked && v.percent == 46 && v.note == .uploading(percent: 46))
        #expect(MediaWaits.view([.held(wifi: true)]).note == .wifi && MediaWaits.view([.held(wifi: false)]).note == .offline && MediaWaits.view([.failed(canRetry: true, text: "x"), .busy(percent: 1)]).blocked == false)
        #expect(MediaWaits.failedText(MediaWaits.view([.failed(canRetry: false, text: "It is longer than we can use.")])) == "1 video didn’t upload. It is longer than we can use.")
        spanish { #expect(MediaWaits.failedText(MediaWaits.view([.lost, .lost])) == "2 videos no se subieron") }
    }

    @Test func generateIsSentOnlyWhenEveryAttachedVideoIsReady() async throws {
        let store = MemoryCreateQueueStore(), wire = Wire(), source = FakeSource()
        let r = runner(store, wire, source)
        source.set("w1", .busy(percent: 30)); source.set("w2", .ready(serverID: "lib-2"))
        try await r.enqueue(job(waits: [MediaWait(id: "w1", seconds: 95, sound: true), MediaWait(id: "w2", seconds: 40, sound: false)]), photos: [], metas: [])
        guard case .retry(let waiting, _) = await r.run("req-0001") else { Issue.record("it must wait"); return }
        #expect(wire.starts.isEmpty, "nothing is sent while an attached video is still uploading")
        #expect(waiting.waits?.map(\.id) == ["w1"] && waiting.library == ["photo-1", "lib-2"] && source.released == ["w2"], "the ready one is saved in the request at once")
        #expect(waiting.toPending().state == .uploadingVideos(percent: 30) && store.load("req-0001")?.waits?.count == 1)
        let unfinished = await r.hasUnfinished(), held = await r.waitingVideoIDs(), others = await r.waitingVideoIDs(except: "req-0001")
        #expect(unfinished && held == ["w1"] && others.isEmpty)
        source.set("w1", .held(wifi: true))
        let wifi = await until { store.load("req-0001")?.toPending().state == .waitingWifi }
        #expect(wifi, "the card follows what holds the video")
        #expect(wire.starts.isEmpty)
        source.set("w1", .ready(serverID: "lib-1"))      // the upload finished: the request goes by itself
        let went = await until { wire.starts.count == 1 }
        #expect(went)
        let sent = try #require(wire.starts.first)
        #expect(sent.library == ["photo-1", "lib-2", "lib-1"] && sent.choices["lib-1"] == LibraryChoice(start: 0, sound: true) && sent.choices["lib-2"] == LibraryChoice(start: 0, sound: false) && sent.waits == nil)
        let accepted = await until { store.load("req-0001")?.status == .accepted }
        #expect(accepted && source.released.sorted() == ["w1", "w2"] && source.cancelled.isEmpty)
    }

    @Test func aVideoThatFailedForGoodStopsTheRequestAndNothingIsSentWithoutIt() async throws {
        let store = MemoryCreateQueueStore(), wire = Wire(), source = FakeSource()
        let r = runner(store, wire, source)
        source.set("w1", .failed(canRetry: false, text: "This video is 5 h. The most we can use is 4 h."))
        try await r.enqueue(job(waits: [MediaWait(id: "w1")]), photos: [], metas: [])
        guard case .terminal(let failed, _) = await r.run("req-0001") else { Issue.record("it must stop"); return }
        #expect(wire.starts.isEmpty && failed.status == .failed && failed.editable, "Edit and send again: the person decides, the recording is never left out silently")
        #expect(failed.message == "1 video didn’t upload. This video is 5 h. The most we can use is 4 h." && failed.waits?.count == 1)
        // one that Try again can fix: the card offers Try again, and the video carries on
        let store2 = MemoryCreateQueueStore(), wire2 = Wire(), source2 = FakeSource(), r2 = runner(store2, wire2, source2)
        source2.set("w1", .failed(canRetry: true, text: nil))
        try await r2.enqueue(job(waits: [MediaWait(id: "w1")]), photos: [], metas: [])
        guard case .terminal(let again, _) = await r2.run("req-0001") else { Issue.record("it must stop"); return }
        #expect(!again.editable && wire2.starts.isEmpty)
        source2.set("w1", .ready(serverID: "lib-1"))
        guard case .accepted = await r2.retryNow("req-0001") else { Issue.record("Try again sends it"); return }
        #expect(source2.retried == ["w1"] && wire2.starts.first?.library == ["photo-1", "lib-1"])
    }

    @Test func removingTheRequestStopsItsVideosUnlessAnEditedRequestTookThemOver() async throws {
        let store = MemoryCreateQueueStore(), wire = Wire(), source = FakeSource(), r = runner(store, wire, source)
        source.set("w1", .busy(percent: 5))
        try await r.enqueue(job(waits: [MediaWait(id: "w1")]), photos: [], metas: [])
        _ = await r.run("req-0001")
        await r.remove("req-0001")
        #expect(source.cancelled == ["w1"] && store.load("req-0001") == nil && wire.starts.isEmpty)
        let store2 = MemoryCreateQueueStore(), source2 = FakeSource(), r2 = runner(store2, Wire(), source2)
        source2.set("w1", .busy(percent: 5))
        try await r2.enqueue(job(waits: [MediaWait(id: "w1")]), photos: [], metas: [])
        _ = await r2.run("req-0001")
        await r2.remove("req-0001", cancelWaits: false)
        #expect(source2.cancelled.isEmpty, "Edit and send again: the uploads never stop")
        #expect(SavedRequest.snapshot(job: job(waits: [MediaWait(id: "w1")]), photos: [], memory: nil).whole == ["w1"])
    }

    @Test func aSavedRequestOfAnOlderBuildStillReads() throws {
        let old = #"{"id":"req-9","brief":"b","shownTitle":"b","options":\#(String(data: try JSONEncoder().encode(CreateOptions()), encoding: .utf8) ?? "{}"),"files":[],"library":[],"choices":{},"deckSendsMinutes":true,"dictation":[],"clips":[],"createdAt":1800000000,"status":"waiting","attempts":0,"networkFailures":0,"editable":false,"firstVideo":false}"#
        let d = JSONDecoder(); d.dateDecodingStrategy = .secondsSince1970
        let j = try d.decode(QueuedCreate.self, from: Data(old.utf8))
        #expect(j.waits == nil && j.videoNote == nil && j.toPending().state == .waiting)
        var item = RawItem(file: "f.mov", size: 9, mime: "video/quicktime"); item.transient = true; item.libID = "lib"; item.owned = true; item.tries = 2; item.failSince = 5; item.retryAt = 9; item.seq = 4
        let back = try JSONDecoder().decode(RawItem.self, from: JSONEncoder().encode(item))
        #expect(back.transient && back.libID == "lib" && back.owned && back.tries == 2 && back.failSince == 5 && back.retryAt == 9 && back.seq == 4)
        let legacy = try JSONDecoder().decode(RawItem.self, from: Data(#"{"id":"a","file":"f.mov","size":9,"mime":"video/mp4","phase":"waiting"}"#.utf8))
        #expect(!legacy.transient && legacy.libID == nil && !legacy.owned && legacy.retryAt == 0)
    }
}
