import ImageIO
import Observation
import PhotosUI
import SwiftUI
import VideoMKCore

/// One photo of the draft (R252): a small JPEG FILE of the draft folder (upright, at most 2048 px, no metadata), a thumbnail for the strip and grid, and what was read from the original. The bytes are never held
/// for the draft (500 photos used to be 100 to 500 MB of memory): `data` reads the file when something needs it (a Create, one upload).
struct AttachedPhoto: Identifiable, @unchecked Sendable {   // immutable after creation
    let id: String
    let file: URL
    let bytes: Int64
    let thumbnail: UIImage
    var meta: PhotoMeta? = nil   // capture time / approximate place from the original; travels only in the generate request
    var seq: Int? = nil          // the place in the order attached (one counter across photos, My media items and videos)
    var data: Data { (try? Data(contentsOf: file)) ?? Data() }

    init(id: String = UUID().uuidString, file: URL, bytes: Int64, thumbnail: UIImage, meta: PhotoMeta? = nil, seq: Int? = nil) { self.id = id; self.file = file; self.bytes = bytes; self.thumbnail = thumbnail; self.meta = meta; self.seq = seq }

    /// Tests and screenshots: the bytes are written to the draft folder like any prepared photo.
    init?(data: Data, thumbnail: UIImage, meta: PhotoMeta? = nil, seq: Int? = nil) {
        guard let (url, bytes) = DraftFiles.write(data) else { return nil }
        self.init(file: url, bytes: bytes, thumbnail: thumbnail, meta: meta, seq: seq)
    }
}

/// Where the prepared photos of the draft live: Application Support (never purged by the system), out of the device backups, protected until the first unlock.
enum DraftFiles {
    static var directory: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("VMKDraft", isDirectory: true)
        try? FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
        var v = URLResourceValues(); v.isExcludedFromBackup = true
        var url = base; try? url.setResourceValues(v)
        return base
    }

    static func write(_ jpeg: Data) -> (URL, Int64)? {
        let url = directory.appendingPathComponent("\(UUID().uuidString).jpg")
        do { try jpeg.write(to: url, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication]); return (url, Int64(jpeg.count)) } catch { return nil }
    }

    /// Files nobody remembers (a killed app's leftovers) are removed: only what the journal lists stays.
    static func sweep(keeping names: Set<String>) {
        guard let all = try? FileManager.default.contentsOfDirectory(atPath: directory.path) else { return }
        for n in all where n.hasSuffix(".jpg") && !names.contains(n) { try? FileManager.default.removeItem(at: directory.appendingPathComponent(n)) }
    }
}

/// The photos attached to the video being composed (up to `PhotoLimits.maxPhotos`, ONE total with the videos). The system photo picker needs no permission prompt: the app only ever receives the photos the
/// user taps. Originals are loaded and prepared a few at a time (never all at once); only the prepared JPEG (as a file) and a small thumbnail stay. R252: a prepared photo starts uploading at once
/// (`PhotoUploadQueue`, three at a time, in the order attached).
@MainActor @Observable
final class PhotoAttachments {
    private(set) var items: [AttachedPhoto] = []
    private(set) var loading = 0            // selected photos not prepared yet
    private(set) var batchTotal = 0         // size of the batch being prepared, for "Preparing 37 of 100"
    var libraryCount = 0                // photos chosen from My media: they share the one total of photos and videos
    var videosAttached = 0              // R230: clips from the phone and videos from My media: the same total, so they take room from the photos too
    private var photoNotice: String?        // unreadable photos
    private var videoNotice: String?        // a video the plan cannot take, a clip that could not be read, "Added 120. 500 is the most in one video." (kept apart, so a photo batch finishing later never wipes it)
    /// What did not go in, in plain words, shown under the strip (or on its own when nothing is attached).
    var notice: String? { let t = [photoNotice, videoNotice].compactMap { $0 }.joined(separator: " "); return t.isEmpty ? nil : t }
    /// The one place photos go up from. nil only in tests that do not need the network.
    @ObservationIgnored var queue: PhotoUploadQueue?
    /// What hands over one picked photo's original bytes (nil: unreadable, or an iCloud original that did not come). The picker's items become loaders, so tests drive the real intake with fake ones.
    typealias Loader = @Sendable () async -> Data?
    @ObservationIgnored private var waiting: [(load: Loader, seq: Int?)] = []
    @ObservationIgnored private var running = false
    @ObservationIgnored private var held: [String: (photo: AttachedPhoto, index: Int)] = [:]

    func add(_ picked: [PhotosPickerItem], seqs: [Int?] = []) {
        add(loaders: picked.map { item in { try? await item.loadTransferable(type: Data.self) } }, seqs: seqs)
    }

    func add(loaders: [Loader], seqs: [Int?] = []) {
        guard !loaders.isEmpty else { return }
        for (i, l) in loaders.enumerated() { waiting.append((l, i < seqs.count ? seqs[i] : nil)) }
        if !running { Task { await drain() } }
    }

    /// R371: pictures chosen in Files (not the photo picker): read while the file is open to us, prepared exactly like a picked photo (same JPEG, same metadata rules). What does not fit the one total is left out.
    func add(files urls: [URL], seqs: [Int?] = []) {
        let fit = PhotoLimits.fit(selected: urls.count, attached: items.count + libraryCount + videosAttached)
        let batch = Array(urls.prefix(fit.keep))
        guard !batch.isEmpty else { return }
        batchTotal += batch.count; loading += batch.count
        Task {
            var unreadable = 0
            for (i, url) in batch.enumerated() {
                let raw: Data? = await Task.detached {
                    let scoped = url.startAccessingSecurityScopedResource(); defer { if scoped { url.stopAccessingSecurityScopedResource() } }
                    return try? Data(contentsOf: url)
                }.value
                var photo: AttachedPhoto?
                if let raw { photo = await Self.prepare(raw); photo?.seq = i < seqs.count ? seqs[i] : nil }
                loading -= 1
                if let photo, items.count < PhotoLimits.maxPhotos { append(photo) } else if photo == nil { unreadable += 1 }
            }
            if loading == 0 { batchTotal = 0 }
            if unreadable > 0 { photoNotice = [photoNotice, tr("attach.unreadable", unreadable)].compactMap { $0 }.joined(separator: " ") }
        }
    }

    var remaining: Int { ComposerPhotos.room(phone: items.count + loading + waiting.count, library: libraryCount + videosAttached) }
    var isEmpty: Bool { items.isEmpty && loading == 0 }
    var preparingText: String? { loading > 0 ? tr("attach.preparing", batchTotal - loading + 1, batchTotal) : nil }
    /// Photos still being prepared: (done, total) of the batch on its way.
    var preparing: (done: Int, total: Int)? { loading > 0 ? (batchTotal - loading, batchTotal) : nil }

    /// "Edit and send again": photos that were still in memory when the request failed come back (up to the room left); they were prepared before, so nothing is done to them, but they go up again.
    func restore(_ list: [RestoredPhoto]) {
        for p in list.prefix(remaining) {
            guard let (url, bytes) = DraftFiles.write(p.data), let thumb = Self.thumbnail(of: p.data) else { continue }
            append(AttachedPhoto(file: url, bytes: bytes, thumbnail: thumb, meta: p.meta))
        }
    }

    /// A killed app finds its draft photos again (the journal beside the files): the ones that were up stay up, the rest go up again.
    func restoreDraft() {
        guard let queue, items.isEmpty else { return }
        queue.restore()
        for id in queue.ids {
            guard let e = queue.entry(id), let data = try? Data(contentsOf: e.file), let thumb = Self.thumbnail(of: data) else { continue }
            items.append(AttachedPhoto(id: e.id, file: e.file, bytes: e.bytes, thumbnail: thumb, meta: e.meta, seq: e.seq))
        }
        DraftFiles.sweep(keeping: Set(items.map { $0.file.lastPathComponent }))
    }

    private func append(_ photo: AttachedPhoto) {
        items.append(photo)
        queue?.add(DraftPhoto(id: photo.id, file: photo.file, bytes: photo.bytes, meta: photo.meta, seq: photo.seq))
    }

    // MARK: removal with Undo (the grid sheet)

    /// Off the screen at once, nothing deleted and no upload stopped while the Undo window is open.
    @discardableResult func hide(_ ids: [String]) -> [(Int, String)] {
        var moved: [(Int, String)] = []
        for id in ids { if let i = items.firstIndex(where: { $0.id == id }) { held[id] = (items[i], i); items.remove(at: i); moved.append((i, id)) } }
        queue?.hide(ids)
        return moved
    }
    func unhide(_ ids: [String]) {
        let back = ids.compactMap { id in held.removeValue(forKey: id).map { ($0.index, $0.photo) } }
        items = reinsert(items, back)
        queue?.unhide(ids)
    }
    /// The Undo window ended: the uploads are cancelled and the files deleted.
    func commitRemove(_ ids: [String]) { for id in ids { held[id] = nil }; queue?.commit(ids) }

    func remove(_ id: String) { items.removeAll { $0.id == id }; held[id] = nil; queue?.remove(id) }
    /// The draft is discarded: uploads stop and every file goes.
    func clear() { items = []; held = [:]; waiting = []; photoNotice = nil; videoNotice = nil; queue?.discard() }
    /// A video was started with these photos: the request has its own copies; the draft's files go (nothing on the server is touched).
    func clearAfterSend() { items = []; held = [:]; waiting = []; photoNotice = nil; videoNotice = nil; queue?.clearAfterSend() }
    /// A new pick starts: the sentence about the last one goes.
    func clearNotice() { photoNotice = nil; videoNotice = nil }
    /// One plain line under the strip (a video the plan cannot take, said after the pick).
    func say(_ message: String) { videoNotice = [videoNotice, message].compactMap { $0 }.joined(separator: " ") }
    /// A line that lives six seconds ("Added 120. 500 is the most in one video.").
    func sayBriefly(_ message: String) {
        videoNotice = message
        Task { try? await Task.sleep(for: .seconds(6)); if videoNotice == message { videoNotice = nil } }
    }

    /// The prepared photo's state in the queue, for the strip and the grid.
    func up(_ id: String) -> PhotoUp? { queue?.states[id] }

    private func drain() async {
        running = true; defer { running = false }
        while !waiting.isEmpty {
            let fit = PhotoLimits.fit(selected: waiting.count, attached: items.count + libraryCount + videosAttached)
            let batch = Array(waiting.prefix(fit.keep))
            waiting = []
            guard !batch.isEmpty else { continue }
            batchTotal = batch.count; loading = batch.count
            let prepared: [(AttachedPhoto?, Int?)] = await boundedMap(batch, concurrency: PhotoLimits.prepareParallelism, onEach: { [self] _, result in
                loading -= 1
                if let photo = result.0, items.count < PhotoLimits.maxPhotos { append(photo) }   // appended as each finishes: the strip fills while preparing
            }) { (_, entry) async -> (AttachedPhoto?, Int?) in
                guard let raw = await entry.load() else { return (nil, entry.seq) }
                var p = await Self.prepare(raw)
                p?.seq = entry.seq
                return (p, entry.seq)
            }
            let unreadable = prepared.filter { $0.0 == nil }.count
            if unreadable > 0 { photoNotice = [photoNotice, tr("attach.unreadable", unreadable)].compactMap { $0 }.joined(separator: " ") }
            batchTotal = 0
        }
    }

    nonisolated static func prepare(_ raw: Data, dates: Bool = PhotoMetaSettings.dates(), locations: Bool = PhotoMetaSettings.locations()) async -> AttachedPhoto? {
        await Task.detached(priority: .userInitiated) {
            let meta = PhotoMetaReader.read(from: raw, dates: dates, locations: locations)   // before the metadata is stripped
            guard let jpeg = PhotoPrep.jpeg(from: raw), let thumb = thumbnail(of: jpeg), let (url, bytes) = DraftFiles.write(jpeg) else { return nil }
            return AttachedPhoto(file: url, bytes: bytes, thumbnail: thumb, meta: meta)
        }.value
    }

    /// A small preview (192 px, enough for a 64 pt tile at 3x) decoded straight from the JPEG without inflating the full image.
    nonisolated static func thumbnail(of jpeg: Data, maxPixel: Int = 192) -> UIImage? {
        guard let src = CGImageSourceCreateWithData(jpeg as CFData, nil) else { return nil }
        let opts: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true,
                                     kCGImageSourceShouldCacheImmediately: true, kCGImageSourceThumbnailMaxPixelSize: maxPixel]
        return CGImageSourceCreateThumbnailAtIndex(src, 0, opts as CFDictionary).map { UIImage(cgImage: $0) }
    }

    #if DEBUG
    /// A large original (4032 x 3024 gradient with some noise-like bands) as JPEG bytes, built off the main thread like a picker's file read.
    nonisolated static func debugOriginal(seed: Int) -> Data {
        let size = CGSize(width: 4032, height: 3024)
        let fmt = UIGraphicsImageRendererFormat(); fmt.scale = 1; fmt.opaque = true
        let img = UIGraphicsImageRenderer(size: size, format: fmt).image { ctx in
            let hue = CGFloat(seed % 12) / 12
            UIColor(hue: hue, saturation: 0.6, brightness: 0.9, alpha: 1).setFill(); ctx.fill(CGRect(origin: .zero, size: size))
            for b in 0..<40 { UIColor(hue: fmod(hue + CGFloat(b) / 40, 1), saturation: 0.8, brightness: 0.5 + CGFloat(b % 5) / 10, alpha: 1).setFill(); ctx.fill(CGRect(x: CGFloat(b) * 100, y: 0, width: 60, height: size.height)) }
        }
        return img.jpegData(compressionQuality: 0.9) ?? Data()
    }

    func debugAppend(_ p: AttachedPhoto) { append(p) }

    /// UI tests: `VMK_DEBUG_PHOTO_FILES=/path/a.jpg:/path/b.jpg` attaches those files at launch (the system picker can't be driven from a test).
    func loadDebugFiles() async {
        // R434: `VMK_DEBUG_PICK_FAKE=30` feeds 30 generated 12-megapixel-class JPEGs (every 7th unreadable) through the REAL picker intake (`add(loaders:)` > `drain` > bounded preparation > queue), the road that trapped on a real
        // iPhone (a main-actor queue called from a background thread). The system picker itself can't be driven from a test.
        if let n = ProcessInfo.processInfo.environment["VMK_DEBUG_PICK_FAKE"].flatMap(Int.init), items.isEmpty, n > 0 {
            let loaders: [Loader] = (0..<min(n, PhotoLimits.maxPhotos)).map { i in
                { i % 7 == 6 ? nil : Self.debugOriginal(seed: i) }
            }
            add(loaders: loaders, seqs: Array(0..<loaders.count).map { Optional($0) })
            return
        }
        if let n = ProcessInfo.processInfo.environment["VMK_DEBUG_FAKE_PHOTOS"].flatMap(Int.init), items.isEmpty {
            for i in 0..<min(n, PhotoLimits.maxPhotos) {
                let img = MediaModel.fakeImage(seed: "attached\(i)", size: CGSize(width: 192, height: 192))
                if let p = AttachedPhoto(data: img.jpegData(compressionQuality: 0.7) ?? Data(), thumbnail: img, seq: i) { append(p) }
            }
        }
        guard items.isEmpty, let paths = ProcessInfo.processInfo.environment["VMK_DEBUG_PHOTO_FILES"], !paths.isEmpty else { return }
        for path in paths.split(separator: ":").prefix(PhotoLimits.maxPhotos) {
            if let raw = FileManager.default.contents(atPath: String(path)), let photo = await Self.prepare(raw) { append(photo) }
        }
    }
    #endif
}
