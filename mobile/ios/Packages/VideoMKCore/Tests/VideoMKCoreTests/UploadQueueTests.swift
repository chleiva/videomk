import Foundation
import Testing
@testable import VideoMKCore

// R252: photos go up when they are attached (Android twin: PhotoUploadQueueTest, R249) and the one network rule (UploadGate).

// MARK: the network rule

@Suite struct UploadRulesTests {
    @Test func theRuleIsOfflineWaitsMeteredWithMoreThan100MBLeftWaitsForWifiElseItJustGoes() {
        let wifi = UploadNet(online: true, metered: false), mobile = UploadNet(online: true, metered: true), off = UploadNet(online: false, metered: false)
        let big = UploadRules.bigBytes + 1, small = UploadRules.bigBytes
        #expect(UploadRules.bigBytes == 100 * 1024 * 1024)
        #expect(UploadRules.hold(net: off, bytesLeft: 1, policy: .waitForWifi, mobileOK: false) == .offline && UploadRules.hold(net: off, bytesLeft: 1, policy: .always, mobileOK: true) == .offline, "offline waits whatever the choice")
        #expect(UploadRules.hold(net: wifi, bytesLeft: big * 50, policy: .waitForWifi, mobileOK: false) == .none, "Wi-Fi never holds")
        #expect(UploadRules.hold(net: mobile, bytesLeft: big, policy: .waitForWifi, mobileOK: false) == .wifi)
        #expect(UploadRules.hold(net: mobile, bytesLeft: small, policy: .waitForWifi, mobileOK: false) == .none, "up to 100 MB just goes on mobile data")
        #expect(UploadRules.hold(net: mobile, bytesLeft: big, policy: .waitForWifi, mobileOK: true) == .none, "Use mobile data")
        #expect(UploadRules.hold(net: mobile, bytesLeft: big, policy: .always, mobileOK: false) == .none, "Always upload is the Settings choice")
    }

    @Test func useMobileDataLastsOnlyForWhatIsQueuedAndIsForgottenWhenNothingIsLeft() {
        let net = Box(UploadNet(online: true, metered: true))
        let gate = UploadGate(net: { net.value })
        gate.report("a", bytes: UploadRules.bigBytes * 2)
        #expect(gate.hold() == .wifi && gate.totalLeft() == UploadRules.bigBytes * 2)
        gate.useMobileData()
        #expect(gate.hold() == .none && gate.mobileDataAllowed)
        gate.report("a", bytes: 0)
        #expect(!gate.mobileDataAllowed, "forgotten when nothing is left to send")
        gate.report("b", bytes: UploadRules.bigBytes * 2)
        #expect(gate.hold() == .wifi, "the next batch asks again")
        gate.report("b", bytes: 10); gate.report("c", bytes: UploadRules.bigBytes)
        #expect(gate.totalLeft() == UploadRules.bigBytes + 10 && gate.hold() == .wifi, "the bytes of every sender count together")
    }

    @Test func theSettingsChoiceIsStoredAndTheDefaultIsToWait() {
        let d = UserDefaults(suiteName: "mobile-policy-\(UUID().uuidString)")!
        #expect(MobilePolicy.load(d) == .waitForWifi)
        MobilePolicy.always.save(d); #expect(MobilePolicy.load(d) == .always)
        d.set("nonsense", forKey: MobilePolicy.defaultsKey); #expect(MobilePolicy.load(d) == .waitForWifi)
        #expect(tr("cx.settings.mobile") == "Uploads on mobile data" && tr("cx.settings.wait") == "Wait for Wi-Fi for big files" && tr("cx.settings.always") == "Always upload")
    }

    @Test func aWaitingSenderWakesWhenTheConnectionComesBackAndNoDialogIsEverNeeded() async {
        let net = Box(UploadNet(online: false, metered: false))
        let gate = UploadGate(net: { net.value })
        let seen = Seen()
        let task = Task { await gate.awaitOpen { seen.add($0) }; seen.add(.none) }
        try? await Task.sleep(for: .milliseconds(40))
        #expect(seen.all == [.offline])
        net.value = UploadNet(online: true, metered: true); gate.bump()
        try? await Task.sleep(for: .milliseconds(40))
        net.value = UploadNet(online: true, metered: false); gate.bump()
        await task.value
        #expect(seen.all.last == UploadRules.Hold.none)
    }

    final class Box: @unchecked Sendable {
        private let lock = NSLock(); private var n: UploadNet
        init(_ n: UploadNet) { self.n = n }
        var value: UploadNet { get { lock.withLock { n } } set { lock.withLock { n = newValue } } }
    }
    final class Seen: @unchecked Sendable {
        private let lock = NSLock(); private var h: [UploadRules.Hold] = []
        func add(_ x: UploadRules.Hold) { lock.withLock { if h.last != x { h.append(x) } } }
        var all: [UploadRules.Hold] { lock.withLock { h } }
    }
}

// MARK: the queue

private final class Sender: @unchecked Sendable {
    private let lock = NSLock()
    private var started: [String] = []
    private var current = 0, peakNow = 0
    private var gates: [String: CheckedContinuation<Void, Never>] = [:]
    private var released: Set<String> = []
    var holdAll = false
    private var failTimes: [String: Int] = [:]
    private var offlineTimes = 0
    var order: [String] { lock.withLock { started } }
    var peak: Int { lock.withLock { peakNow } }
    func failKey(_ k: String, times: Int) { lock.withLock { failTimes[k] = times } }
    func offline(times: Int) { lock.withLock { offlineTimes = times } }
    func release(_ key: String) { let c = lock.withLock { () -> CheckedContinuation<Void, Never>? in released.insert(key); return gates.removeValue(forKey: key) }; c?.resume() }
    func releaseAll() { let g = lock.withLock { () -> [CheckedContinuation<Void, Never>] in holdAll = false; let v = Array(gates.values); gates = [:]; return v }; g.forEach { $0.resume() } }

    func send(_ key: String, _ data: Data) async throws -> String {
        let (mustFail, goOffline) = lock.withLock { () -> (Bool, Bool) in
            started.append(key); current += 1; peakNow = max(peakNow, current)
            let off = offlineTimes > 0; if off { offlineTimes -= 1 }
            let f = (failTimes[key] ?? 0) > 0; if f { failTimes[key]! -= 1 }
            return (f, off)
        }
        defer { lock.withLock { current -= 1 } }
        if holdAll { await withCheckedContinuation { c in let go = lock.withLock { () -> Bool in if released.contains(key) || !holdAll { return true }; gates[key] = c; return false }; if go { c.resume() } } }
        if goOffline { throw APIError.network }
        if mustFail { throw APIError.server }
        return "id-" + key
    }
}

private func tmpDir() -> URL { let d = FileManager.default.temporaryDirectory.appendingPathComponent("draft-\(UUID().uuidString)", isDirectory: true); try? FileManager.default.createDirectory(at: d, withIntermediateDirectories: true); return d }
private func draft(_ dir: URL, _ id: String, size: Int = 10, seq: Int? = nil) -> DraftPhoto {
    let f = dir.appendingPathComponent("\(id).jpg"); try? Data(repeating: 7, count: min(size, 64)).write(to: f)      // the size the queue reports is what counts for the rule, so a big photo is not really written
    return DraftPhoto(id: id, file: f, bytes: Int64(size), seq: seq)
}
@MainActor private func settle(_ q: PhotoUploadQueue, _ done: (PhotoUploadQueue) -> Bool) async { for _ in 0..<600 where !done(q) { try? await Task.sleep(for: .milliseconds(5)) } }
@MainActor private func settle(_ q: PhotoUploadQueue, _ done: () -> Bool) async { for _ in 0..<600 where !done() { try? await Task.sleep(for: .milliseconds(5)) } }
/// How a photo's upload reads on its tile (the app's `PhotoUp.itemState`, repeated here: the app target is not part of the package).
private func tile(_ p: PhotoUp?) -> ItemState { switch p { case .queued?: .waiting; case .waiting(let h)?: h == .none ? .waiting : .held(wifi: h == .wifi); case .uploading?: .sending(percent: -1); case .failed(let r)?: .failed(canRetry: r); default: .ready } }

@MainActor @Suite struct PhotoUploadQueueTests {
    private func queue(_ s: Sender, gate: UploadGate? = nil, journal: (any PhotoJournal)? = nil, now: @escaping @Sendable () -> Date = { .now }, tries: Int = 3, stale: TimeInterval = PhotoUploadQueue.staleAfter) -> PhotoUploadQueue {
        PhotoUploadQueue(send: { try await s.send($0, $1) }, gate: gate ?? UploadGate(net: { UploadNet(online: true, metered: false) }), journal: journal, now: now, tries: tries, staleAfter: stale,
                         retryWait: { _ in }, offlineLook: { try? await Task.sleep(for: .milliseconds(20)) })
    }

    @Test func photosGoUpInTheOrderAttachedThreeAtATimeAndAFinishedOneLetsTheNextBegin() async {
        let dir = tmpDir(), s = Sender(); s.holdAll = true
        let q = queue(s)
        for i in 0..<7 { q.add(draft(dir, "p\(i)")) }
        await settle(q) { s.order.count == 3 }
        #expect(Set(s.order) == ["draft/p0", "draft/p1", "draft/p2"] && q.startOrder == ["p0", "p1", "p2"], "the first three, in the order attached")
        try? await Task.sleep(for: .milliseconds(30))
        #expect(s.order.count == 3 && q.states["p3"] == .queued, "three at a time")
        s.release("draft/p1")
        await settle(q) { s.order.count == 4 }
        #expect(s.order[3] == "draft/p3" && q.startOrder.last == "p3", "a finished one lets the next begin")
        s.releaseAll()
        await settle(q) { $0.idle }
        #expect(q.idle && s.peak <= 3 && q.peakInFlight <= 3 && q.startOrder == (0..<7).map { "p\($0)" })
        #expect(q.ids == (0..<7).map { "p\($0)" } && q.readyID("p4") == "id-draft/p4")
    }

    @Test func aFileIsReadOnlyWhenItsUploadBeginsAndAPhotoWhoseFileIsGoneDidntUploadWithNoTryAgain() async {
        let dir = tmpDir(), s = Sender()
        let q = queue(s)
        let gone = draft(dir, "gone"); try? FileManager.default.removeItem(at: gone.file)
        q.add(gone); q.add(draft(dir, "ok"))
        await settle(q) { $0.idle }
        #expect(q.states["gone"] == .failed(canRetry: false) && q.states["ok"] == .done(serverID: "id-draft/ok") && s.order == ["draft/ok"], "nothing was sent for it")
        q.retry("gone"); #expect(q.states["gone"] == .failed(canRetry: false), "there is nothing to try again")
        #expect(CreateAttach.trailing([AttachedItem(id: "gone", kind: .photo, origin: .phonePhoto, state: PhotoUp.failed(canRetry: false) == q.states["gone"] ? .failed(canRetry: false) : .ready)]) == .none)
    }

    @Test func threeFailedTriesAreDidntUploadTheOthersAreUntouchedAndTryAgainSendsItAgain() async {
        let dir = tmpDir(), s = Sender(); s.failKey("draft/b", times: 3)
        let q = queue(s)
        for id in ["a", "b", "c"] { q.add(draft(dir, id)) }
        await settle(q) { $0.idle }
        #expect(q.states["b"] == .failed(canRetry: true) && q.states["a"] == .done(serverID: "id-draft/a") && q.states["c"] == .done(serverID: "id-draft/c") && q.failedCount == 1)
        #expect(s.order.filter { $0 == "draft/b" }.count == 3 && !q.idle == false)
        q.retry("b")
        await settle(q) { $0.idle && $0.failedCount == 0 }
        #expect(q.states["b"] == .done(serverID: "id-draft/b") && s.order.filter { $0 == "draft/b" }.count == 4)
    }

    @Test func aLostConnectionIsNoTryThePhotoWaitsAndGoesOnByItself() async {
        let dir = tmpDir(), s = Sender(); s.offline(times: 4)
        let q = queue(s, tries: 1)       // a single try would end it if a lost connection counted
        q.add(draft(dir, "a"))
        await settle(q) { $0.idle }
        #expect(q.states["a"] == .done(serverID: "id-draft/a") && s.order.count == 5)
    }

    @Test func onMobileDataALotStillToSendWaitsForWifiOneTapSendsItASmallBatchJustGoes() async {
        let dir = tmpDir(), s = Sender()
        let net = UploadRulesTests.Box(UploadNet(online: true, metered: true))
        let gate = UploadGate(net: { net.value })
        let q = queue(s, gate: gate)
        for i in 0..<3 { q.add(draft(dir, "big\(i)", size: Int(UploadRules.bigBytes / 2))) }       // 150 MB in all
        try? await Task.sleep(for: .milliseconds(80))
        #expect(s.order.isEmpty && gate.hold() == .wifi, "nothing was sent")
        #expect(q.ids.allSatisfy { q.states[$0] == .waiting(.wifi) }, "every photo says why it waits")
        #expect(CreateAttach.status(q.ids.map { AttachedItem(id: $0, kind: .photo, origin: .phonePhoto, state: tile(q.states[$0])) }) == .waitingWifi)
        gate.useMobileData()
        await settle(q) { $0.idle }
        #expect(q.ids.allSatisfy { if case .done = q.states[$0] { true } else { false } } && s.order.count == 3)
        // a small batch on mobile data just goes
        let s2 = Sender(); let g2 = UploadGate(net: { net.value }); let q2 = queue(s2, gate: g2)
        q2.add(draft(dir, "tiny", size: 1000))
        await settle(q2) { $0.idle }
        #expect(q2.states["tiny"] == .done(serverID: "id-draft/tiny"))
    }

    @Test func wifiComingBackLiftsTheHoldByItselfAndAlwaysUploadIsTheSettingsChoice() async {
        let dir = tmpDir(), s = Sender()
        let net = UploadRulesTests.Box(UploadNet(online: true, metered: true))
        let policy = UploadRulesTests.Box(UploadNet(online: true, metered: true))     // (only to share the class: the policy is a plain variable below)
        _ = policy
        let gate = UploadGate(net: { net.value })
        let q = queue(s, gate: gate)
        q.add(draft(dir, "x", size: Int(UploadRules.bigBytes) + 10))
        try? await Task.sleep(for: .milliseconds(60)); #expect(s.order.isEmpty)
        net.value = UploadNet(online: true, metered: false); gate.bump()
        await settle(q) { $0.idle }
        #expect(q.states["x"] == .done(serverID: "id-draft/x"))
        let alwaysGate = UploadGate(net: { UploadNet(online: true, metered: true) }, policy: { .always })
        let s2 = Sender(), q2 = queue(s2, gate: alwaysGate)
        q2.add(draft(dir, "y", size: Int(UploadRules.bigBytes) + 10))
        await settle(q2) { $0.idle }
        #expect(q2.states["y"] == .done(serverID: "id-draft/y"))
    }

    @Test func removingAPhotoCancelsItsUploadAndDeletesItsFileAndUndoBringsItBackBeforeThat() async {
        let dir = tmpDir(), s = Sender(); s.holdAll = true
        let q = queue(s)
        let a = draft(dir, "a"), b = draft(dir, "b"), c = draft(dir, "c")
        q.add(a); q.add(b); q.add(c)
        await settle(q) { s.order.count == 3 }
        let moved = q.hide(["b"])
        #expect(moved.map(\.0) == [1] && q.ids == ["a", "c"] && FileManager.default.fileExists(atPath: b.file.path), "off the screen, nothing deleted while Undo is open")
        q.unhide(["b"]); #expect(q.ids == ["a", "b", "c"])
        q.hide(["b"]); q.commit(["b"])
        #expect(q.ids == ["a", "c"] && !FileManager.default.fileExists(atPath: b.file.path) && q.entry("b") == nil)
        s.releaseAll(); await settle(q) { $0.idle }
        #expect(q.states["a"] == .done(serverID: "id-draft/a") && q.states["b"] == nil)
    }

    @Test func aCreateTakesThePhotosOverWithTheIdsAlreadyGotAndTheDraftsFilesGoAfterTheRequestCopiedThem() async {
        let dir = tmpDir(), s = Sender()
        let q = queue(s)
        let a = draft(dir, "a"), b = draft(dir, "b")
        q.add(a); q.add(b)
        await settle(q) { $0.idle }
        #expect(q.readyID("a") == "id-draft/a" && q.readyID("b") == "id-draft/b")
        q.clearAfterSend()
        #expect(q.ids.isEmpty && !FileManager.default.fileExists(atPath: a.file.path) && !FileManager.default.fileExists(atPath: b.file.path))
    }

    @Test func discardingTheDraftStopsEveryUploadAndDeletesEveryFile() async {
        let dir = tmpDir(), s = Sender(); s.holdAll = true
        let q = queue(s)
        let cancelled = Cancelled(); q.onCancelled = { cancelled.add($0) }
        let a = draft(dir, "a"), b = draft(dir, "b")
        q.add(a); q.add(b)
        await settle(q) { s.order.count == 2 }
        q.discard()
        #expect(q.ids.isEmpty && !FileManager.default.fileExists(atPath: a.file.path) && !FileManager.default.fileExists(atPath: b.file.path) && Set(cancelled.ids) == ["a", "b"])
        s.releaseAll()
    }

    final class Cancelled: @unchecked Sendable { private let l = NSLock(); private var v: [String] = []; func add(_ x: String) { l.withLock { v.append(x) } }; var ids: [String] { l.withLock { v } } }

    @Test func theBytesStillToSendAreKnownToTheRuleAndFallToZeroAsPhotosFinish() async {
        let dir = tmpDir(), s = Sender(); s.holdAll = true
        let gate = UploadGate(net: { UploadNet(online: true, metered: false) })
        let q = queue(s, gate: gate)
        q.add(draft(dir, "a", size: 1000)); q.add(draft(dir, "b", size: 500))
        await settle(q) { s.order.count == 2 }
        #expect(gate.totalLeft() == 1500)
        s.release("draft/a"); await settle(q) { gate.totalLeft() == 500 }
        #expect(gate.totalLeft() == 500)
        s.releaseAll(); await settle(q) { $0.idle }
        #expect(gate.totalLeft() == 0)
    }

    // ---- the journal: a killed app finds its draft again

    @Test func aKilledAppFindsItsDraftPhotosAgainTheIdsTheServerGaveAreKeptTheRestGoUpAgain() async {
        let dir = tmpDir(), s = Sender()
        let journal = FilePhotoJournal(directory: dir, owner: { "me" })
        let q = queue(s, journal: journal)
        q.add(draft(dir, "a", seq: 0)); q.add(draft(dir, "b", seq: 1))
        await settle(q) { $0.idle }
        s.holdAll = true
        q.add(draft(dir, "c", seq: 2))
        await settle(q) { s.order.count == 3 }
        // the app is killed: a new queue reads the journal
        let s2 = Sender(), q2 = queue(s2, journal: FilePhotoJournal(directory: dir, owner: { "me" }))
        q2.restore()
        #expect(q2.ids == ["a", "b", "c"] && q2.entry("c")?.seq == 2)
        await settle(q2) { $0.idle }
        #expect(s2.order == ["draft/c"], "a and b keep their ids and are never sent again; only c goes up")
        #expect(q2.readyID("a") == "id-draft/a" && q2.states["c"] == .done(serverID: "id-draft/c"))
        s.releaseAll()
    }

    @Test func anIdOlderThanTheServerKeepsUnusedUploadsIsNotTrustedThePhotoIsSentAgain() async {
        let dir = tmpDir(), s = Sender()
        let clock = UploadRulesTests.Box(UploadNet(online: true, metered: false)); _ = clock
        let t0 = Date(timeIntervalSince1970: 1_000_000)
        let q = queue(s, journal: FilePhotoJournal(directory: dir), now: { t0 })
        q.add(draft(dir, "a"))
        await settle(q) { $0.idle }
        #expect(q.readyID("a") == "id-draft/a")
        let fresh = queue(Sender(), journal: FilePhotoJournal(directory: dir), now: { t0.addingTimeInterval(35 * 3600) })
        fresh.restore()
        #expect(fresh.readyID("a") == "id-draft/a", "35 hours: still trusted")
        await settle(fresh) { $0.idle }
        let s3 = Sender(), old = queue(s3, journal: FilePhotoJournal(directory: dir), now: { t0.addingTimeInterval(37 * 3600) })
        old.restore()
        await settle(old) { $0.idle }
        #expect(s3.order == ["draft/a"], "36 hours is the limit: the photo is sent again")
    }

    @Test func aJournalThatIsDamagedOrHasAMissingFileNeverBreaksTheDraft() async throws {
        let dir = tmpDir(), s = Sender()
        let a = draft(dir, "a"), b = draft(dir, "b")
        let journal = FilePhotoJournal(directory: dir)
        journal.save([a, b])
        try FileManager.default.removeItem(at: b.file)
        let q = queue(s, journal: journal); q.restore()
        #expect(q.ids == ["a"], "a photo whose file is gone is not in the draft")
        try Data("{ not json".utf8).write(to: dir.appendingPathComponent("journal.json"))
        let q2 = queue(Sender(), journal: FilePhotoJournal(directory: dir)); q2.restore()
        #expect(q2.ids.isEmpty)
        try Data(#"{"v":1,"photos":[{"id":"x","file":"../../etc/passwd"},{"id":"y"}]}"#.utf8).write(to: dir.appendingPathComponent("journal.json"))
        let q3 = queue(Sender(), journal: FilePhotoJournal(directory: dir)); q3.restore()
        #expect(q3.ids.isEmpty, "a file name that points elsewhere is never followed")
    }

    @Test func aDraftBelongsToTheAccountThatMadeItAnotherAccountNeverFindsItNeverSendsItAndItsFilesAreRemoved() async {
        let dir = tmpDir(), s = Sender()
        let mine = FilePhotoJournal(directory: dir, owner: { "alice" })
        let q = queue(s, journal: mine)
        let a = draft(dir, "a")
        q.add(a)
        await settle(q) { $0.idle }
        let s2 = Sender()
        let other = queue(s2, journal: FilePhotoJournal(directory: dir, owner: { "bob" })); other.restore()
        #expect(other.ids.isEmpty && s2.order.isEmpty && !FileManager.default.fileExists(atPath: a.file.path), "never found, never sent, its files removed")
    }
}
