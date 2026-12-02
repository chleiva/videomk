import AVFoundation
import Observation
import PhotosUI
import SwiftUI
import UniformTypeIdentifiers
import VideoMKCore

// R315 (part of R314): a phone video attached on Create goes up WHOLE, exactly as the Android app does it (Android R253: `wholeVideos`, a second `RawVideoController` with `transient = true`).
// Where the server says `capabilities.video_upload.whole_file`, a video longer than `whole_file_limits.light_seconds` (or of unknown length) is no longer cut to its first seconds on the phone: the
// picker's file is MOVED into this queue's private folder (never re-encoded, never read into memory) and the same `RawVideoQueue` and `BackgroundRawUploader` as My media send it, with
// `transient: true` (it is not shown in My media). The parts travel through the URLSession with a BACKGROUND configuration, the queue is saved to disk at every step, and a request that was
// created while a video was still on its way waits in the saved-request queue (`CreateQueueRunner`), which sends generate when the video is ready.

/// What the picker's callback needs to choose the road of a video: the server's rule and how many clips the clip road still takes. Read off the main actor, inside the callback.
final class WholeRoute: @unchecked Sendable {
    static let shared = WholeRoute()
    private let lock = NSLock()
    private var caps: VideoUploadCapabilities?
    private var clipRoom = 0
    func set(caps: VideoUploadCapabilities?, clipRoom: Int) { lock.withLock { self.caps = caps; self.clipRoom = clipRoom } }
    /// The road of one pick; a clip takes one place of the clip road.
    func decide(duration: Double?) -> VideoRoute {
        lock.withLock {
            let r = WholeRules.route(caps, duration: duration, clipRoom: clipRoom)
            if r == .clip { clipRoom -= 1 }
            return r
        }
    }
}

/// R371: a video chosen in Files is copied (while the file is open to us) into our own temporary folder before it is read, cut or moved.
enum FileMovieStage {
    static func copy(_ url: URL) throws -> URL {
        let scoped = url.startAccessingSecurityScopedResource(); defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("VMKFileStage", isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let ext = url.pathExtension.isEmpty ? "mov" : url.pathExtension.lowercased()
        let dest = dir.appendingPathComponent("\(UUID().uuidString).\(ext)")
        try FileManager.default.copyItem(at: url, to: dest)
        return dest
    }
}

/// The phone is too full to take a whole video in.
struct WholeNoSpace: Error {}

enum WholeDisk {
    /// What the phone can still give to something the person asked for.
    static func free() -> Int? {
        let home = URL(fileURLWithPath: NSHomeDirectory())
        return (try? home.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey]).volumeAvailableCapacityForImportantUsage).flatMap { $0 }.map { Int($0) }
    }
}

/// What the Photos picker hands over for a video on Create. The road is chosen INSIDE the callback, from the file the system hands over (it is deleted by the system when the callback returns):
/// a long video (or one whose length cannot be read) is MOVED whole into the whole-video folder under a random name; a short one takes the clip road exactly as before (`PickedMovie.ingest`).
struct PickedCreateMovie: Transferable {
    let url: URL
    let whole: Bool
    var filmed: VideoWhen? = nil
    var duration: Double? = nil

    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(contentType: .movie) { movie in SentTransferredFile(movie.url) } importing: { received in try await ingest(received.file) }
    }

    static func ingest(_ file: URL) async throws -> PickedCreateMovie {
        let length = try? await AVURLAsset(url: file).load(.duration)      // the header only
        let duration = length.flatMap { $0.isNumeric && $0.seconds > 0 ? $0.seconds : nil }
        guard WholeRoute.shared.decide(duration: duration) == .whole else {
            let clip = try await PickedMovie.ingest(file)
            return PickedCreateMovie(url: clip.url, whole: false, filmed: clip.filmed, duration: duration)
        }
        guard WholeRules.hasRoom(freeBytes: WholeDisk.free()) else { throw WholeNoSpace() }
        let dir = WholeVideosModel.directory
        let ext = file.pathExtension.isEmpty ? "mov" : file.pathExtension.lowercased()
        let dest = dir.appendingPathComponent("\(UUID().uuidString).\(ext)")
        do { try FileManager.default.moveItem(at: file, to: dest) }          // no second copy of a big file on the phone
        catch { try FileManager.default.copyItem(at: file, to: dest) }
        return PickedCreateMovie(url: dest, whole: true, filmed: nil, duration: duration)
    }
}

/// The whole phone videos of Create for one session: the queue (app scoped: it outlives the Create screen), the ones that belong to the draft, and the steps a person takes (pick, Try again, Remove).
@MainActor @Observable
final class WholeVideosModel {
    /// Where the private copies, their posters and the saved queue live: Application Support (never purged by the system), out of device backups.
    nonisolated static var directory: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("VMKWholeVideos", isDirectory: true)
        try? FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
        var v = URLResourceValues(); v.isExcludedFromBackup = true
        var d = base; try? d.setResourceValues(v)
        return base
    }

    /// A video that was picked and is still being handed over by the system (an export of a big file, a download from iCloud): a quiet tile, and Create waits for it.
    struct Arrival: Identifiable, Equatable { let id: String; let seq: Int? }

    let queue: RawVideoQueue
    private let api: any LibraryAPI
    /// Every video in the queue (the draft's and the ones saved requests are waiting for).
    private(set) var all: [RawItem] = []
    private(set) var arriving: [Arrival] = []
    /// The ids of the whole videos of THIS draft, in the order attached.
    private(set) var draft: [String] = []
    private var hidden: Set<String> = []
    private(set) var limits = WholeFileLimits.standard
    @ObservationIgnored private var runner: Task<Void, Never>?
    /// R357: the content identity of each whole video of the draft (by item id): the same recording is never attached twice, whatever the picker called its copy.
    @ObservationIgnored private var identities = TrayIdentities()
    /// Identities of the clips the tray holds by the other road: a repeat of one of those is skipped too.
    @ObservationIgnored var otherIdentities: (@MainActor () -> Set<String>)?
    private(set) var duplicatesSkipped = 0
    @ObservationIgnored var onDuplicateSkipped: (@MainActor (Int) -> Void)?
    var knownIdentities: Set<String> { identities.values }
    @ObservationIgnored private var started = false
    @ObservationIgnored private var posters: [String: UIImage] = [:]
    @ObservationIgnored private let meter = PathMeter()
    @ObservationIgnored private var background = UIBackgroundTaskIdentifier.invalid
    /// A video became ready or failed: the saved requests that wait for it look again at once.
    @ObservationIgnored var onChange: (@MainActor () -> Void)?

    init(api: any LibraryAPI) {
        self.api = api
        queue = RawVideoQueue(directory: Self.directory, api: api, uploader: BackgroundRawUploader.shared, network: meter, speed: DefaultsSpeedStore(), transient: true, keepDone: true, ladder: true)
    }

    /// The whole videos of the draft as the queue shows them now (not the ones waiting for their Undo window to end).
    var items: [RawItem] { let byID = Dictionary(all.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a }); return draft.filter { !hidden.contains($0) }.compactMap { byID[$0] } }
    var states: [WaitState] { items.map(WaitMapping.ofRaw) }
    /// Videos that count towards the one total of a video (one that failed for good does not).
    var counted: Int { items.filter { $0.phase != .failed || $0.failure?.problem.retry == true }.count + arriving.count }
    var isEmpty: Bool { items.isEmpty && arriving.isEmpty }

    func setLimits(_ l: WholeFileLimits) { limits = l }

    func start() async {
        guard !started else { await queue.networkChanged(); kick(); return }
        started = true
        await installDiscard()
        await queue.setObserver { [weak self] items, _ in Task { @MainActor in self?.apply(items) } }
        RawUploadWake.register { [weak self] in self?.wokenInBackground() }
        UploadCenter.shared.gate.observe { [weak self] in Task { @MainActor in if UploadCenter.shared.gate.mobileDataAllowed || MobilePolicy.load() == .always { self?.useMobileData() } } }
        meter.onChange { [weak self] satisfied in
            Task { @MainActor in guard let self else { return }; if satisfied { _ = await self.queue.retryOffline() }; await self.queue.networkChanged(); self.kick() }
        }
        kick()
    }

    /// A removed video stops its transfers, and one the server already holds as a transient copy is deleted there (a duplicate of a My media video is never ours to delete: `owned` says so).
    private func installDiscard() async {
        let api = self.api
        await queue.setOnDiscard { item in
            BackgroundRawUploader.shared.cancel(itemID: item.id)
            if item.owned, let lib = item.libID { Task { _ = try? await api.delete(ids: [lib]) } }
        }
    }

    /// Runs the queue (a second call while it runs only asks it to look again).
    func kick() {
        guard runner == nil else { Task { await queue.run() }; return }
        runner = Task { [weak self] in
            guard let self else { return }
            await queue.run()
            runner = nil
            if await queue.hasWork() { kick() }
        }
    }

    /// iOS woke the app for parts that finished while it was not running: the next parts start, and the app asks for the moment it takes to tell the server and send a waiting Create.
    private func wokenInBackground() {
        if UIApplication.shared.applicationState != .active, background == .invalid {
            background = UIApplication.shared.beginBackgroundTask(withName: "videomk.wholevideos") { [weak self] in Task { @MainActor in self?.endBackground() } }
            Task { [weak self] in try? await Task.sleep(for: .seconds(25)); self?.endBackground() }
        }
        kick()
        onChange?()      // a Create that waits for these videos looks again too
    }
    private func endBackground() { if background != .invalid { UIApplication.shared.endBackgroundTask(background); background = .invalid } }

    // MARK: the picker

    /// R357: is this recording already in the tray (as a whole video of the draft, or as a clip)? A draft video that has no identity yet (restored from an earlier session) is read now (two chunks).
    private func isRepeat(_ key: String?) async -> Bool {
        guard let key else { return false }
        for id in identities.byItem.keys where !draft.contains(id) || hidden.contains(id) { identities.forget(id) }      // removed videos no longer count
        for id in draft where identities.byItem[id] == nil {
            guard let item = all.first(where: { $0.id == id }) else { continue }
            let url = await queue.fileURL(item)
            identities.remember(id, await Task.detached { ContentIdentity.of(file: url) }.value)
        }
        return identities.isRepeat(key, also: otherIdentities?() ?? [])
    }

    /// The videos of one pick on Create, in the order chosen, where the server takes whole files. Each is a quiet tile at once; the system hands the files over one after the other (a big one
    /// takes a while, one that is only in iCloud is downloaded first) and each takes its road: whole (this queue) or, a short one, the clip road as before. Nothing is asked.
    func attach(_ picked: [PhotosPickerItem], seqs: [Int?], clips: ClipsModel, say: @MainActor (String) -> Void) async {
        await attach(loaders: picked.map { item in { try await item.loadTransferable(type: PickedCreateMovie.self) } }, seqs: seqs, clips: clips, say: say)
    }

    /// R371: the same intake for videos chosen in Files. The file is COPIED to a private temporary file first (the whole road moves its file, and the person's original is never ours to move).
    func attach(files: [URL], seqs: [Int?], clips: ClipsModel, say: @MainActor (String) -> Void) async {
        await attach(loaders: files.map { url in { try await Task.detached { try await PickedCreateMovie.ingest(try FileMovieStage.copy(url)) }.value } }, seqs: seqs, clips: clips, say: say)
    }

    private func attach(loaders picked: [@MainActor () async throws -> PickedCreateMovie?], seqs: [Int?], clips: ClipsModel, say: @MainActor (String) -> Void) async {
        guard !picked.isEmpty else { return }
        WholeRoute.shared.set(caps: clips.caps, clipRoom: clips.allowance)
        let marks = picked.indices.map { Arrival(id: "arriving-" + UUID().uuidString, seq: $0 < seqs.count ? seqs[$0] : nil) }
        arriving += marks
        let dates = PhotoMetaSettings.dates()
        var unreadable = 0, noSpace = false
        var whole: [RawItem] = []
        for (load, mark) in zip(picked, marks) {
            defer { arriving.removeAll { $0.id == mark.id } }
            let movie: PickedCreateMovie
            do { guard let m = try await load() else { unreadable += 1; continue }; movie = m }
            catch is WholeNoSpace { noSpace = true; continue }
            catch let e as PickedMovieError { let line = ClipFailure(e.problem).body(); say(line); continue }
            catch { if !WholeRules.hasRoom(freeBytes: WholeDisk.free()) { noSpace = true } else { unreadable += 1 }; continue }
            guard arriving.contains(mark) else { try? FileManager.default.removeItem(at: movie.url); continue }      // removed while it was being handed over
            guard movie.whole else {
                if let id = clips.reserve(1, seqs: [mark.seq]).first { clips.provide(id, file: movie.url, filmed: movie.filmed) } else { try? FileManager.default.removeItem(at: movie.url); say(VideoPick.shortfall(clips)) }
                continue
            }
            guard let size = (try? movie.url.resourceValues(forKeys: [.fileSizeKey]).fileSize), size > 0 else { try? FileManager.default.removeItem(at: movie.url); unreadable += 1; continue }
            let url = movie.url
            let key = await Task.detached { ContentIdentity.of(file: url) }.value
            if await isRepeat(key) { try? FileManager.default.removeItem(at: url); duplicatesSkipped += 1; onDuplicateSkipped?(duplicatesSkipped); continue }      // R357: skipped silently, counted once
            let probe = await RawProbe.read(movie.url, dates: dates, locations: PhotoMetaSettings.locations())
            var poster: String?
            if let data = probe.poster { let name = movie.url.deletingPathExtension().lastPathComponent + ".jpg"; try? data.write(to: Self.directory.appendingPathComponent(name)); poster = name }
            let ext = movie.url.pathExtension
            var raw = RawItem(file: movie.url.lastPathComponent, size: size, mime: RawVideoRules.contentType(mime: UTType(filenameExtension: ext)?.preferredMIMEType, ext: ext), taken: probe.filmed?.taken,
                              duration: probe.duration ?? movie.duration, posterFile: poster, hasAudio: probe.hasAudio, src: probe.filmed?.src, tz: probe.filmed?.tz, lat: probe.filmed?.lat, lon: probe.filmed?.lon)
            raw.seq = mark.seq
            whole.append(raw)
            draft.append(raw.id)
            identities.remember(raw.id, key)
            await enqueue([raw])      // each goes up as soon as it is here: the first does not wait for the last
        }
        if noSpace { say(tr("cx.wf.no_space")) }
        if unreadable > 0 { say(tr("attach.video_unreadable", unreadable)) }
    }

    /// The one network rule decides, as for My media: on mobile data with a lot to send the videos wait for Wi-Fi, unless the person chose "Always upload" or tapped "Use mobile data".
    private func enqueue(_ list: [RawItem]) async {
        let net = UploadCenter.shared.gate
        let wait = net.hold() == .wifi || UploadRules.hold(net: net.current(), bytesLeft: Int64(list.reduce(0) { $0 + $1.size }) + net.totalLeft(), policy: MobilePolicy.load(), mobileOK: net.mobileDataAllowed) == .wifi
        await queue.enqueue(list, maxBytes: limits.maxBytes, wifiOnly: wait, maxSeconds: limits.maxSeconds)
        all = await queue.snapshot()
        kick()
    }

    /// "Use mobile data": what waits for Wi-Fi goes now.
    func useMobileData() { let ids = all.map(\.id); Task { await queue.setWifiOnly(false, ids: ids); kick() } }

    // MARK: what the tiles do

    func retry(_ id: String) { Task { await queue.retry(id); await queue.tryNow(id); kick() } }
    func retryAll() { for x in items where x.phase == .failed || x.backingOff { retry(x.id) } }

    /// Taken off the screen while an Undo window is open: nothing stops and nothing is deleted until `commitRemove`.
    func hide(_ ids: [String]) { hidden.formUnion(ids.filter { draft.contains($0) }); arriving.removeAll { ids.contains($0.id) } }
    func unhide(_ ids: [String]) { hidden.subtract(ids) }
    /// The Undo window ended: the upload stops, the private copy goes, and a transient copy the server already holds is deleted there (only when the item says `transient: true`).
    func commitRemove(_ ids: [String]) {
        let gone = ids.filter { draft.contains($0) }
        guard !gone.isEmpty else { return }
        draft.removeAll { gone.contains($0) }; hidden.subtract(gone)
        for id in gone { posters[id] = nil }
        Task { for id in gone { await queue.remove(id) } }
    }
    /// Discarding the draft: every whole video of it stops uploading.
    func discard() { arriving = []; commitRemove(draft); identities.reset(); duplicatesSkipped = 0 }

    /// Create saved the request: it has the whole videos now (it waits for the ones still going up). Nothing is cancelled here.
    func clearAfterSend() { draft = []; hidden = []; identities.reset(); duplicatesSkipped = 0 }

    /// What the saved request takes: every whole video of the draft, ready or not (a ready one moves into the request as a library id at its first look).
    func waits(sound: Bool) -> [MediaWait] { items.map { MediaWait(id: $0.id, seconds: $0.duration, sound: sound && $0.hasAudio, bytes: $0.size) } }

    /// Whole videos survive a killed app in the saved queue. The ones no saved request is waiting for are this draft's again, in their old order; "Edit and send again" brings back the ones its request waited for.
    func restoreDraft(taken: Set<String>) async {
        let list = await queue.snapshot()
        all = list
        for x in list.sorted(by: { ($0.seq ?? .max) < ($1.seq ?? .max) }) where !taken.contains(x.id) && !draft.contains(x.id) { draft.append(x.id) }
        draft.removeAll { taken.contains($0) }
    }
    func adopt(_ ids: [String]) { for id in ids where !draft.contains(id) && all.contains(where: { $0.id == id }) { draft.append(id) } }

    func poster(for id: String) -> UIImage? {
        if let hit = posters[id] { return hit }
        guard let name = all.first(where: { $0.id == id })?.posterFile, let data = try? Data(contentsOf: Self.directory.appendingPathComponent(name)), let img = UIImage(data: data) else { return nil }
        posters[id] = img
        return img
    }

    /// Sign-out or a deleted account: everything goes, on the phone and in the system's transfers (the server's transient copies are removed by the server after their days).
    func wipe() async {
        await queue.setOnDiscard(nil)
        for x in all { BackgroundRawUploader.shared.cancel(itemID: x.id) }
        await queue.clear()
        if started { await installDiscard() }
        runner?.cancel(); runner = nil
        posters = [:]; arriving = []; draft = []; hidden = []; all = []
        if let names = try? FileManager.default.contentsOfDirectory(atPath: Self.directory.path) { for n in names { try? FileManager.default.removeItem(at: Self.directory.appendingPathComponent(n)) } }
    }

    private func apply(_ list: [RawItem]) {
        let before = Dictionary(all.map { ($0.id, $0.phase) }, uniquingKeysWith: { a, _ in a })
        all = list
        UploadCenter.shared.gate.report("whole", bytes: Int64(list.filter { $0.phase.isActive && !$0.uploaded }.reduce(0) { $0 + max(0, $1.size - $1.sent) }))
        let settled = list.contains { x in x.phase != before[x.id] && (x.phase == .ready || x.phase == .duplicate || x.phase == .failed) }
        if settled { onChange?() }
    }
}
