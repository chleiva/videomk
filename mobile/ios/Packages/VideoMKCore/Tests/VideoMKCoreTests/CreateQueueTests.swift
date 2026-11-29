import Foundation
import Testing
@testable import VideoMKCore

// R205, the durable Create queue on the iPhone: persist, send, retry with backoff, resume file by file, an idempotent create, offline then online, the app being killed. USD 0.

private final class Net: @unchecked Sendable {
    private let lock = NSLock()
    private var _uploads = 0, _uploadCalls = 0
    private var _startCalls: [(brief: String, id: String, media: [String])] = []
    private var failUploadsAfter: Int?
    private var failUploadsWith: APIError = .network
    private var startError: APIError?
    private var startErrorOnce = false
    private var firstVideo = false
    var uploads: Int { lock.withLock { _uploads } }
    var startCalls: [(brief: String, id: String, media: [String])] { lock.withLock { _startCalls } }

    func setFailAfter(_ n: Int?, _ e: APIError = .network) { lock.withLock { failUploadsAfter = n; failUploadsWith = e } }
    func setStart(_ e: APIError?, once: Bool = false) { lock.withLock { startError = e; startErrorOnce = once } }
    func setFirst(_ v: Bool) { lock.withLock { firstVideo = v } }

    func upload() throws -> String {
        try lock.withLock {
            _uploadCalls += 1
            if let n = failUploadsAfter, _uploads >= n { throw failUploadsWith }
            defer { _uploads += 1 }
            return "media\(_uploads)"
        }
    }
    func start(_ j: QueuedCreate, _ media: [String]) throws -> StartedVideo {
        try lock.withLock {
            _startCalls.append((j.brief, j.id, media))
            if let e = startError { if startErrorOnce { startError = nil }; throw e }
            return StartedVideo(videoID: "new-video", firstVideo: firstVideo)
        }
    }
}

private struct FakeTransport: CreateQueueTransport {
    let net: Net
    func uploadPhoto(key: String, data: Data, waiting: @escaping @Sendable () -> Void) async throws -> String { try net.upload() }
    func startVideo(_ job: QueuedCreate, media: [String], mediaMeta: [String: PhotoMeta]) async throws -> StartedVideo { try net.start(job, media) }
}

private final class Clock: @unchecked Sendable { var t = Date(timeIntervalSince1970: 1_800_000_000); func advance(_ s: TimeInterval) { t = t.addingTimeInterval(s) } }
private final class Recorder: @unchecked Sendable, CreateQueueScheduling, CreateQueueNotifying {
    private let lock = NSLock()
    private var _plans: [TimeInterval] = [], _sent: [String] = [], _failed: [String] = []
    var plans: [TimeInterval] { lock.withLock { _plans } }
    var sentIDs: [String] { lock.withLock { _sent } }
    var failedIDs: [String] { lock.withLock { _failed } }
    func schedule(after seconds: TimeInterval) { lock.withLock { _plans.append(seconds) } }
    func sent(_ job: QueuedCreate) { lock.withLock { _sent.append(job.id) } }
    func couldNotSend(_ job: QueuedCreate) { lock.withLock { _failed.append(job.id) } }
}

private final class Events: @unchecked Sendable {
    private let lock = NSLock(); private var _all: [QueueEvent] = []
    var all: [QueueEvent] { lock.withLock { _all } }
    func add(_ e: QueueEvent) { lock.withLock { _all.append(e) } }
    var states: [PendingVideo.State] { all.compactMap { if case .changed(let j) = $0 { j.toPending().state } else { nil } } }
}

private let brief = "Explain absolutely all the history of the kotisark on these images"
private func job(_ id: String = "req-0001", brief b: String = brief, options: CreateOptions = CreateOptions(), library: [String] = []) -> QueuedCreate {
    QueuedCreate(id: id, owner: "me", brief: b, options: options, library: library, createdAt: Date(timeIntervalSince1970: 1_800_000_000))
}
private func photos(_ n: Int) -> [Data] { (1...n).map { Data([UInt8($0)]) } }

private struct Rig {
    let net = Net(); let store: any CreateQueueStore; let clock = Clock(); let rec = Recorder(); let events = Events()
    init(store: any CreateQueueStore = MemoryCreateQueueStore()) { self.store = store }
    func runner(owner: String? = "me", tries: Int = QueueBackoff.maxTries, store: (any CreateQueueStore)? = nil) async -> CreateQueueRunner {
        let c = clock
        let r = CreateQueueRunner(store: store ?? self.store, transport: FakeTransport(net: net), owner: { owner }, now: { c.t }, replayDelay: .milliseconds(1), maxTries: tries, scheduler: rec, notifier: rec)
        let ev = events
        await r.setListener { ev.add($0) }
        return r
    }
}

@Suite struct CreateQueueTests {
    // ---- persist

    @Test func tappingCreateSavesEverythingInTheFormARestartedAppReadsBack() async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("vmk-queue-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let rig = Rig(store: FileCreateQueueStore(directory: dir))
        var options = CreateOptions(minutes: 2, look: .paper, captions: false, platform: "tiktok", aspect: "9:16", resolution: "720p", language: "es", creditsMultiplier: 2, deck: DeckPrice(suggestedMinutes: 3, suggestedCredits: 4), lookChoice: LookChoice(look: "cartoon", cast: ["fox"], extras: ["rain"]), ownMediaOnly: true)
        options.captions = false
        var j = job(options: options, library: ["L1"])
        j.choices = ["L1": LibraryChoice(start: 2.5, sound: true)]; j.intake = ["tone": "warm"]; j.deckID = "deck-1"; j.dictation = ["d1"]; j.clips = ["c1"]; j.shownTitle = "My trip"
        let saved = try await rig.runner().enqueue(j, photos: photos(3), metas: [PhotoMeta(taken: "2025-01-02T03:04:05", lat: 48.86, lon: 2.29), nil, nil])
        #expect(saved.files.count == 3)
        // a new process: nothing in memory, only the folder
        let reopened = FileCreateQueueStore(directory: dir)
        let back = try #require(reopened.load("req-0001"))
        #expect(back.brief == brief && back.options == options && back.shownTitle == "My trip")
        #expect(back.choices == j.choices && back.intake == j.intake && back.deckID == "deck-1" && back.dictation == ["d1"] && back.clips == ["c1"] && back.library == ["L1"])
        #expect(back.files[0].meta == PhotoMeta(taken: "2025-01-02T03:04:05", lat: 48.86, lon: 2.29) && back.files[1].meta == nil)
        #expect(back.files.allSatisfy { reopened.readFile($0.ref) != nil })
        #expect(back.status == .waiting && reopened.all().count == 1)
    }

    @Test func aBrokenFileIsIgnoredAndAHostileReferenceCannotLeaveTheFolder() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("vmk-queue-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        try Data("{not json".utf8).write(to: dir.appendingPathComponent("broken.json"))
        let store = FileCreateQueueStore(directory: dir)
        #expect(store.all().isEmpty && store.load("../etc") == nil && store.readFile("../../secret") == nil && store.readFile("/etc/hosts") == nil)
    }

    @Test func theCardAppearsAsWaitingAndAnOnlySafetyNetIsPlannedForAKilledApp() async throws {
        let rig = Rig(); let r = await rig.runner()
        try await r.enqueue(job(), photos: photos(2), metas: [])
        #expect(rig.events.states == [.waiting])
        #expect(rig.rec.plans.count == 1)
    }

    // ---- send

    @Test func everyPhotoGoesUpOnceThenGenerateIsCalledOnceWithTheRequestIDAndTheIDsInOrder() async throws {
        let rig = Rig(); let r = await rig.runner()
        try await r.enqueue(job(), photos: photos(4), metas: [PhotoMeta(taken: "2025-01-02T03:04:05"), nil, nil, nil])
        guard case .accepted(let done) = await r.run("req-0001") else { Issue.record("not accepted"); return }
        #expect(rig.net.uploads == 4)
        let call = try #require(rig.net.startCalls.first)
        #expect(rig.net.startCalls.count == 1 && call.id == "req-0001" && Set(call.media).count == 4)
        #expect(done.status == .accepted && done.videoID == "new-video")
        #expect(rig.rec.sentIDs == ["req-0001"])
    }

    @Test func thePhotoFilesAreRemovedFromThePhoneOnceTheServerHasTheRequest() async throws {
        let store = MemoryCreateQueueStore(); let rig = Rig(store: store); let r = await rig.runner()
        try await r.enqueue(job(), photos: photos(3), metas: [])
        #expect(store.fileCount == 3)
        _ = await r.run("req-0001")
        #expect(store.fileCount == 0)
    }

    // ---- no connection: paused, never failed

    @Test func aLostConnectionPausesWithAGrowingWaitUpTo30MinutesAndNeverTurnsIntoAFailure() async throws {
        let rig = Rig(); let r = await rig.runner()
        try await r.enqueue(job(), photos: photos(2), metas: [])
        rig.net.setFailAfter(0)
        var waits: [TimeInterval] = []
        for _ in 1...14 { guard case .retry(let j, let after) = await r.run("req-0001") else { Issue.record("expected a pause"); return }; #expect(j.status == .paused); waits.append(after) }
        #expect(Array(waits.prefix(7)) == [15, 30, 60, 120, 300, 600, 1200] && waits.dropFirst(7).allSatisfy { $0 == 1800 })
        let s = try #require(await r.job("req-0001"))
        #expect(s.status == .paused && s.attempts == 0 && s.networkFailures == 14 && s.message == nil && s.toPending().state == .paused)
        #expect(rig.rec.failedIDs.isEmpty && (rig.net.startCalls).isEmpty)
    }

    @Test func theConnectionComesBackAndTheRequestGoesOnByItselfWithoutANewSelection() async throws {
        let rig = Rig(); let r = await rig.runner()
        try await r.enqueue(job(), photos: photos(3), metas: [])
        rig.net.setFailAfter(0); _ = await r.run("req-0001"); rig.net.setFailAfter(nil)
        rig.clock.advance(1); await r.resumeAll(ignoreWait: false)
        #expect((rig.net.startCalls).isEmpty)                        // the planned time has not come
        await r.resumeAll(ignoreWait: true)                                // the connection is back
        #expect(rig.net.startCalls.count == 1)
        #expect(await r.job("req-0001")?.status == .accepted)
        // and when the planned time has come, the plain resume runs it too
        let r2 = await rig.runner(); try await r2.enqueue(job("req-0002"), photos: [], metas: [])
        rig.net.setStart(.network); _ = await r2.run("req-0002"); rig.net.setStart(nil)
        rig.clock.advance(16); await r2.resumeAll(ignoreWait: false)
        #expect(await r2.job("req-0002")?.status == .accepted)
    }

    // ---- resume at file granularity

    @Test func onlyTheFilesThatAreNotOnTheServerYetAreSentAgain() async throws {
        let rig = Rig(); let r = await rig.runner()
        try await r.enqueue(job(), photos: photos(5), metas: [])
        rig.net.setFailAfter(3)                       // the connection drops after three photos
        guard case .retry = await r.run("req-0001") else { Issue.record("expected a pause"); return }
        let partial = await r.job("req-0001")
        #expect(partial?.filesDone == 3 && rig.net.uploads == 3)
        rig.net.setFailAfter(nil)
        _ = await r.run("req-0001")
        #expect(rig.net.uploads == 5)                  // two more went up; the three already there were not sent again
        let call = try #require(rig.net.startCalls.last)
        #expect(call.media.count == 5 && Set(call.media).count == 5)
    }

    @Test func progressIsSavedAfterEveryFileAndShownAsSendingNOfM() async throws {
        let rig = Rig(); let r = await rig.runner()
        try await r.enqueue(job(), photos: photos(3), metas: [])
        _ = await r.run("req-0001")
        let s = rig.events.states
        #expect(s.contains(.uploading(done: 0, total: 3)) && s.contains(.uploading(done: 1, total: 3)) && s.contains(.uploading(done: 2, total: 3)))
    }

    @Test func aPhotoThatIsGoneFromThePhoneIsLeftOutAndTheRestGoesOn() async throws {
        let store = MemoryCreateQueueStore(); let rig = Rig(store: store); let r = await rig.runner()
        var saved = try await r.enqueue(job(), photos: photos(3), metas: [])
        saved.files.append(QueuedFile(ref: "req-0001/p9.jpg")); try store.save(saved)
        guard case .accepted = await r.run("req-0001") else { Issue.record("not accepted"); return }
        #expect(rig.net.startCalls.first?.media.count == 3)
    }

    // ---- idempotent create

    @Test func aCreateWhoseAnswerWasLostIsAskedAgainWithTheSameRequestIDAndMakesOneVideo() async throws {
        let rig = Rig(); let r = await rig.runner()
        try await r.enqueue(job(), photos: [], metas: [])
        rig.net.setStart(.network, once: true)       // the request got through, the answer did not
        guard case .accepted = await r.run("req-0001") else { Issue.record("not accepted"); return }
        let calls = rig.net.startCalls
        #expect(calls.count == 2 && Set(calls.map(\.id)) == ["req-0001"])
    }

    @Test func everyRetryOfAnUnknownOutcomeAfterMinutesAfterARestartCarriesTheSameRequestID() async throws {
        let store = MemoryCreateQueueStore(); let rig = Rig(store: store)
        try await rig.runner().enqueue(job(), photos: photos(1), metas: [])
        rig.net.setStart(.network)
        _ = await rig.runner().run("req-0001")             // both asks of the first run fail
        rig.clock.advance(60)
        _ = await rig.runner().run("req-0001")             // a new process, later: still failing
        rig.net.setStart(nil)
        guard case .accepted = await rig.runner().run("req-0001") else { Issue.record("not accepted"); return }
        #expect(Set(rig.net.startCalls.map(\.id)) == ["req-0001"])
        #expect(rig.net.uploads == 1)                // the one photo went up once, not once per try
    }

    @Test func twoAskersAtOnceMakeOneVideo() async throws {
        let rig = Rig(); let r = await rig.runner()
        try await r.enqueue(job(), photos: photos(2), metas: [])
        async let a = r.run("req-0001"); async let b = r.run("req-0001"); async let c = r.run("req-0001")
        let results = await [a, b, c]
        #expect(results.allSatisfy { if case .accepted = $0 { true } else { false } })
        #expect(rig.net.startCalls.count == 1 && (rig.net.uploads) == 2)
    }

    @Test func aRequestThatIsAlreadyWithTheServerIsNeverSentAgain() async throws {
        let rig = Rig(); let r = await rig.runner()
        try await r.enqueue(job(), photos: [], metas: []); _ = await r.run("req-0001")
        guard case .accepted = await r.run("req-0001"), case .accepted = await r.retryNow("req-0001") else { Issue.record("expected accepted twice"); return }
        #expect(rig.net.startCalls.count == 1)
    }

    // ---- the app is killed

    @Test func aRequestBeingSentWhenTheAppWasKilledContinuesFromTheSavedStateInANewProcess() async throws {
        let store = MemoryCreateQueueStore(); let rig = Rig(store: store)
        try await rig.runner().enqueue(job(), photos: photos(4), metas: [])
        rig.net.setFailAfter(2); _ = await rig.runner().run("req-0001")
        var killed = try #require(store.load("req-0001")); killed.status = .sending; try store.save(killed)   // the process died while it was sending
        let second = await rig.runner()                    // a brand new runner: it finds the request on its own
        let found = await second.jobs()
        #expect(found.map(\.id) == ["req-0001"] && found.first?.filesDone == 2)
        rig.net.setFailAfter(nil)
        await second.resumeAll(ignoreWait: true)
        let finished = await second.job("req-0001")
        #expect(finished?.status == .accepted && rig.net.uploads == 4)
        #expect(rig.net.startCalls.first?.brief == brief)
    }

    @Test func aRequestIsOnlySentByTheAccountThatMadeIt() async throws {
        let store = MemoryCreateQueueStore(); let rig = Rig(store: store)
        try await rig.runner().enqueue(job(), photos: [], metas: [])
        let other = await rig.runner(owner: "someone-else")
        let theirs = await other.jobs(), attempt = await other.run("req-0001")
        #expect(theirs.isEmpty && attempt == .gone && rig.net.startCalls.isEmpty)
        #expect(await rig.runner(owner: nil).run("req-0001") == .signedOut)
        #expect(store.load("req-0001")?.status == .waiting)   // nothing was lost: still saved for its owner
        guard case .accepted = await rig.runner(owner: "me").run("req-0001") else { Issue.record("not accepted"); return }
    }

    @Test func anExpiredSessionLeavesTheRequestWaitingForTheNextSignInInsteadOfFailingIt() async throws {
        let rig = Rig(); let r = await rig.runner()
        try await r.enqueue(job(), photos: [], metas: [])
        rig.net.setStart(.unauthorized)
        #expect(await r.run("req-0001") == .signedOut)
        #expect(await r.job("req-0001")?.status == .waiting)
        rig.net.setStart(nil)
        guard case .accepted = await r.run("req-0001") else { Issue.record("not accepted"); return }
    }

    // ---- real failures: after the tries, one clear action

    @Test func aServerThatKeepsFailingEndsInCouldntSendAfter5TriesWithTheRequestKeptAndTryAgainResumingIt() async throws {
        let rig = Rig(); let r = await rig.runner()
        try await r.enqueue(job(), photos: photos(2), metas: [])
        rig.net.setStart(.server)
        var results: [QueueRunResult] = []
        for _ in 1...QueueBackoff.maxTries { results.append(await r.run("req-0001")) }
        for (i, res) in results.dropLast().enumerated() { guard case .retry(let j, let after) = res else { Issue.record("expected a retry"); return }; #expect(j.status == .waiting && after == QueueBackoff.delay(failures: i + 1)) }
        guard case .terminal = results.last! else { Issue.record("expected the end"); return }
        let failed = try #require(await r.job("req-0001"))
        let text = "Couldn't send after 5 tries. Your words and photos are saved."
        #expect(failed.status == .failed && failed.message == text && !failed.editable && failed.toPending().state == .failed(text))
        #expect(rig.net.uploads == 2)
        await r.resumeAll(ignoreWait: true); #expect(rig.net.startCalls.count == QueueBackoff.maxTries)   // it does not retry by itself any more
        rig.net.setStart(nil)
        guard case .accepted = await r.retryNow("req-0001") else { Issue.record("not accepted"); return }
        #expect(rig.net.uploads == 2)                  // Try again: the two photos are not sent again
        #expect(Set(rig.net.startCalls.map(\.id)) == ["req-0001"] && (rig.net.startCalls.last?.brief) == brief)
        #expect(await r.job("req-0001")?.attempts == 0)
    }

    @Test func theServerRefusingTheRequestItselfFailsItAtOnce() async throws {
        let rig = Rig(); let r = await rig.runner()
        try await r.enqueue(job(), photos: [], metas: [])
        rig.net.setStart(.blocked("We can't make this one."))
        guard case .terminal(let j, let e) = await r.run("req-0001") else { Issue.record("expected the end"); return }
        #expect(e == .blocked("We can't make this one.") && j.toPending().state == .failed("We can't make this one.") && j.toPending().editable)
        let r2 = await rig.runner(); try await r2.enqueue(job("req-0002"), photos: [], metas: [])
        rig.net.setStart(.quota("Daily limit reached")); _ = await r2.run("req-0002")
        let q = try #require(await r2.job("req-0002")?.toPending())
        #expect(q.state == .failed("Daily limit reached") && !q.editable)
    }

    @Test func whatEachErrorMeansTheNetworkWaitsAHiccupRetriesARefusalEnds() {
        #expect(QueueVerdict.of(.network, uploading: true) == .network)
        #expect(QueueVerdict.of(.server, uploading: false) == .transient)
        #expect(QueueVerdict.of(.invalid("Upload failed"), uploading: true) == .transient)
        if case .terminal = QueueVerdict.of(.invalid("Your request is not valid"), uploading: false) {} else { Issue.record("a refused request ends") }
        #expect(QueueVerdict.of(.unauthorized, uploading: false) == .signedOut)
        if case .terminal(_, let editable) = QueueVerdict.of(.tooManyVideos(max: 6), uploading: false) { #expect(editable) } else { Issue.record("terminal") }
        if case .terminal(_, let editable) = QueueVerdict.of(.insufficientCredits(balance: 0, needed: 3), uploading: false) { #expect(!editable) } else { Issue.record("terminal") }
    }

    @Test func theWaitsAre15SecondsUpTo30Minutes() {
        #expect(QueueBackoff.delay(failures: 1) == 15 && QueueBackoff.delay(failures: 8) == 1800 && QueueBackoff.delay(failures: 500) == 1800 && QueueBackoff.delay(failures: 0) == 15)
    }

    // ---- notifications and clean up

    @Test func aDoneSendAndACouldNotSendAreAnnouncedAPauseIsNot() async throws {
        let rig = Rig(); let r = await rig.runner()
        for id in ["req-0001", "req-0002", "req-0003"] { try await r.enqueue(job(id), photos: [], metas: []) }
        _ = await r.run("req-0001")
        rig.net.setStart(.blocked("No.")); _ = await r.run("req-0002")
        rig.net.setStart(.network); _ = await r.run("req-0003")
        #expect(rig.rec.sentIDs == ["req-0001"] && rig.rec.failedIDs == ["req-0002"])
    }

    @Test func removingARequestDeletesItAndItsPhotosAndStopsAnyFurtherRun() async throws {
        let store = MemoryCreateQueueStore(); let rig = Rig(store: store); let r = await rig.runner()
        try await r.enqueue(job(), photos: photos(2), metas: [])
        await r.remove("req-0001")
        #expect(store.load("req-0001") == nil && store.fileCount == 0)
        #expect(await r.run("req-0001") == .gone && (rig.net.startCalls).isEmpty)
        #expect(rig.events.all.contains(.removed("req-0001")))
    }

    @Test func theFirstVideoFlagTravelsWithTheAcceptedRequest() async throws {
        let rig = Rig(); let r = await rig.runner()
        rig.net.setFirst(true)
        try await r.enqueue(job(), photos: [], metas: [])
        guard case .accepted(let j) = await r.run("req-0001") else { Issue.record("not accepted"); return }
        #expect(j.firstVideo)
        #expect(rig.events.all.contains { if case .accepted(_, let s) = $0 { s?.firstVideo == true } else { false } })
    }

    @Test func theCardSaysWhatIsHappening() {
        var base = job(); base.files = ["a", "b", "c"].map { QueuedFile(ref: $0) }
        #expect(base.toPending().state == .waiting)
        base.status = .sending; #expect(base.toPending().state == .uploading(done: 0, total: 3))
        base.files[0].serverID = "x"; #expect(base.toPending().state == .uploading(done: 1, total: 3))
        base.files = base.files.map { var f = $0; f.serverID = "x"; return f }; #expect(base.toPending().state == .sending)
        base.status = .paused; #expect(base.toPending().state == .paused)
        base.status = .accepted; base.videoID = "v1"; #expect(base.toPending().state == .accepted(videoID: "v1"))
    }
}
