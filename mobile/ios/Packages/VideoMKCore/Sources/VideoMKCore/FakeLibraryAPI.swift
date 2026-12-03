import Foundation

/// An in-memory library for unit tests, previews and screenshots. Behaves like the contract (quota, duplicates, search chips, collections).
public actor FakeLibraryAPI: LibraryAPI {
    public private(set) var photos: [LibraryPhoto]
    public private(set) var collectionList: [LibraryCollection]
    public var limitBytes: Int
    public var canUpgrade = false
    public var failNext: LibraryAPIError?
    public private(set) var uploadRequests: [[UploadRequestItem]] = []
    public private(set) var searches: [(query: String, drop: [String], cursor: String?, kind: MediaKind)] = []
    /// What the fake server says about videos in the summary (nil: an older server, no video UI). The used numbers follow the items.
    public var videoStatus: VideoLibraryStatus?
    /// Screenshots: keep `can_add` exactly as set (otherwise it follows the plan numbers like the real server).
    public var fixedCanAdd = false
    public private(set) var itemKinds: [MediaKind] = []          // the `kind` of every list call (the apps must always send one)
    public private(set) var keeps: [String] = []                 // clip ids asked to be kept
    private var keptClips: [String: String] = [:]                // clip id -> library id
    public var semanticMode = false
    public private(set) var lastCursorSeen: String?
    private var hashes: [String: String] = [:]
    // Smart collections: a scripted preview, applied in chunks like the server does (about 300 photos per call).
    public private(set) var pref: OrganizePref = .ask
    public private(set) var organizeCalls: [(mode: String, since: String?, name: String?, collectionID: String?)] = []
    private var script: OrganizePreview?
    private var scriptRemaining = 0
    private var scriptChunk = 300
    private var scriptStarted = false
    private var singleID: String?
    private var organizeDelay: Duration = .zero
    private var fixedCounts: [String: Int] = [:]
    /// Uploaded photos only appear in summary() and items() after this many list calls (the server needs seconds to prepare them).
    public var readyAfter = 0
    private var listCalls = 0
    private var visibleAt: [String: Int] = [:]
    private var serial = 0

    public init(photos: [LibraryPhoto] = [], collections: [LibraryCollection] = [], limitBytes: Int = 2_000_000_000, fixedCounts: [String: Int] = [:], videoStatus: VideoLibraryStatus? = nil, fixedCanAdd: Bool = false) {
        self.photos = photos; self.collectionList = collections; self.limitBytes = limitBytes; self.fixedCounts = fixedCounts; self.videoStatus = videoStatus; self.fixedCanAdd = fixedCanAdd
    }

    /// Pretend this content is already in the library (the real server learns a hash only once the file has arrived).
    public func registerExisting(sha256: String, id: String = "existing") { hashes[sha256] = id }
    public func setReadyAfter(_ n: Int) { readyAfter = n }
    public var summaryCalls: Int { listCalls }
    public func setOrganizeScript(_ p: OrganizePreview?, chunk: Int = 300) { script = p; scriptRemaining = p?.organized ?? 0; scriptChunk = chunk; scriptStarted = false; singleID = nil }
    public func setOrganizeDelay(_ d: Duration) { organizeDelay = d }
    public func setPref(_ p: OrganizePref) { pref = p }
    public func setFailNext(_ e: LibraryAPIError?) { failNext = e }
    public func setLimit(_ n: Int) { limitBytes = n }
    public func setSemantic(_ b: Bool) { semanticMode = b }
    public func setCanUpgrade(_ b: Bool) { canUpgrade = b }
    public func setVideoStatus(_ v: VideoLibraryStatus?) { videoStatus = v }

    /// A believable library: `count` photos over 2023 to 2025 in a few places, 1.4 MB each.
    public static func demo(count: Int = 150, videos videoCount: Int = 0, status: VideoLibraryStatus? = nil, fixedCanAdd: Bool = false) -> FakeLibraryAPI {
        let places = ["Phuket, Thailand", "Palma, Spain", "Lisbon, Portugal", "Kyoto, Japan", nil]
        let photos = (0..<count).map { n -> LibraryPhoto in
            let year = 2025 - (n * 3 / max(count, 1)), month = 1 + (n * 7) % 12, day = 1 + (n * 5) % 27
            return LibraryPhoto(id: String(format: "p%05d", n), taken: n % 9 == 8 ? nil : String(format: "%04d-%02d-%02dT1%d:%02d:00", year, month, day, n % 10, n % 60),
                                added: String(format: "%04d-%02d-%02dT09:00:00Z", year, month, day), place: places[n % places.count], w: 1536, h: 2048, bytes: 1_400_000,
                                thumbURL: URL(string: "fake://thumb/p\(String(format: "%05d", n))"), collections: [])
        }
        let autos = [("London · May 2026", 71, "p00003"), ("London · Apr 2026", 214, "p00005"), ("Lisbon · 3-6 Oct 2025", 96, "p00007"), ("Jun 2025", 52, "p00011"), ("Phuket · 14-21 Jul 2024", 188, "p00013")]
        var collections = autos.enumerated().map { LibraryCollection(id: "a\($0.offset + 1)", name: $0.element.0, count: $0.element.1, coverID: $0.element.2, auto: true) }
        collections += [LibraryCollection(id: "c1", name: "Family", emoji: "👨‍👩‍👧", count: 40, coverID: "p00017"), LibraryCollection(id: "c2", name: "Thailand", emoji: "🏝", count: 25, coverID: "p00019")]
        let all = photos + (0..<videoCount).map(demoVideo)
        let api = FakeLibraryAPI(photos: all, collections: collections, fixedCounts: Dictionary(uniqueKeysWithValues: collections.map { ($0.id, $0.count) }),
                                 videoStatus: status ?? (videoCount > 0 ? VideoLibraryStatus(enabled: true, paused: false, limitItems: 10, usedItems: videoCount, limitBytes: 100_000_000, usedBytes: videoCount * 3_200_000, canAdd: videoCount < 10) : nil), fixedCanAdd: fixedCanAdd)
        return api
    }

    /// A believable clip: 3 to 5 s, some with sound kept, some with sound dropped, some silent; one summary line and one line per second.
    public static func demoVideo(_ n: Int) -> LibraryPhoto {
        let scenes = [("Waves roll onto a beach.", ["Waves reach the sand.", "Foam slides back.", "A gull crosses the sky.", "The light turns gold."]),
                      ("A cat naps on the sofa.", ["A cat lies on a sofa.", "Its ear twitches.", "It stretches a paw.", "It settles again."]),
                      ("Kids run through a park.", ["Two kids start running.", "One waves at the camera.", "They reach the swings.", "Everyone laughs."]),
                      ("A street market at dusk.", ["Lights come on over the stalls.", "A seller arranges fruit.", "People walk past slowly."]),
                      ("A train pulls into a station.", ["The train slows down.", "Doors open.", "People step out onto the platform."])]
        let (summary, lines) = scenes[n % scenes.count]
        // the first three are the newest items of the library (so "All" shows a clip at the top), the rest are spread over earlier months
        let recent = n < 3
        let year = recent ? 2026 : 2025 - (n % 3), month = recent ? 11 : 1 + (n * 5) % 12, day = recent ? 27 - n : 3 + (n * 4) % 24
        let durations: [Double] = [4.0, 5.0, 3.2, 4.6, 5.0]
        let audio = n % 3 != 2, kept = n % 3 == 0
        return LibraryPhoto(id: String(format: "v%05d", n), taken: String(format: "%04d-%02d-%02dT1%d:%02d:00", year, month, day, n % 10, (n * 7) % 60),
                            added: String(format: "%04d-%02d-%02dT09:00:00Z", year, month, day), w: 1080, h: 1920, bytes: 3_200_000, thumbURL: URL(string: "fake://thumb/v\(String(format: "%05d", n))"),
                            kind: "video", duration: durations[n % durations.count], hasAudio: audio, sound: audio && kept, descriptionText: summary, lines: lines)
    }

    private func check() throws { if let e = failNext { failNext = nil; throw e } }
    private var used: Int { photos.reduce(0) { $0 + $1.bytes } }
    private func listed() -> [LibraryPhoto] { photos.filter { (visibleAt[$0.id] ?? 0) <= listCalls } }
    private func listItem(_ p: LibraryPhoto) -> LibraryPhoto { var q = p; q.lines = []; return q }     // the per-second lines come only with the single-item read
    private func ofKind(_ list: [LibraryPhoto], _ k: MediaKind) -> [LibraryPhoto] { k == .all ? list : list.filter { $0.isVideo == (k == .video) } }
    private func countsOf(_ list: [LibraryPhoto]) -> MediaCounts { let v = list.filter(\.isVideo).count; return MediaCounts(photo: list.count - v, video: v) }
    private func sorted() -> [LibraryPhoto] { listed().sorted { ($0.taken ?? $0.added) > ($1.taken ?? $1.added) } }
    private func refreshCollections() { for n in collectionList.indices { let id = collectionList[n].id; let all = photos.filter { $0.collections.contains(id) }; let m = all.filter { !$0.isVideo }; collectionList[n].count = fixedCounts[id] ?? m.count; collectionList[n].counts = fixedCounts[id] == nil ? countsOf(all) : MediaCounts(photo: fixedCounts[id]!, video: all.filter(\.isVideo).count); if fixedCounts[id] == nil { collectionList[n].coverID = m.first?.id; collectionList[n].coverThumbURL = m.first?.thumbURL } } }

    public func summary() async throws -> LibrarySummary {
        try check(); listCalls += 1; refreshCollections()
        let years = Dictionary(grouping: photos.compactMap { ($0.taken ?? $0.added).prefix(4) }.compactMap { Int($0) }, by: { $0 }).map { LibrarySummary.Year(year: $0.key, count: $0.value.count) }.sorted { $0.year > $1.year }
        let places = Dictionary(grouping: photos.compactMap(\.place), by: { $0 }).map { LibrarySummary.Place(name: String($0.key.split(separator: ",").first ?? ""), country: $0.key.split(separator: ",").last.map { $0.trimmingCharacters(in: .whitespaces) }, count: $0.value.count) }
        let now = countsOf(listed())
        var videos = videoStatus
        videos?.usedItems = now.video; videos?.usedBytes = listed().filter(\.isVideo).reduce(0) { $0 + $1.bytes }
        if var v = videos, v.enabled, !fixedCanAdd { v.canAdd = !v.paused && now.video < v.limitItems && used <= limitBytes; videos = v }
        return LibrarySummary(plan: "free", limitBytes: limitBytes, usedBytes: used, count: now.photo, canUpgrade: canUpgrade, readOnly: used > limitBytes, prefs: LibraryPrefs(organize: pref), years: years, places: places, collections: collectionList, counts: now, videos: videos)
    }

    public func requestUploads(_ items: [UploadRequestItem]) async throws -> UploadsResponse {
        try check(); uploadRequests.append(items)
        var reserved = used
        if reserved >= limitBytes && !items.isEmpty { throw LibraryAPIError.storageFull(usedBytes: reserved, limitBytes: limitBytes) }
        var out: [UploadSlotResult] = []
        for (n, item) in items.enumerated() {
            if let dup = hashes[item.sha256] { out.append(UploadSlotResult(index: n, status: .duplicate, duplicateOf: dup)); continue }
            if reserved + item.size > limitBytes { out.append(UploadSlotResult(index: n, status: .noSpace)); continue }
            serial += 1
            let id = "u\(serial)"
            reserved += item.size
            visibleAt[id] = listCalls + readyAfter
            photos.append(LibraryPhoto(id: id, taken: item.taken, added: "2026-11-25T10:00:00Z", w: 0, h: 0, bytes: item.size, thumbURL: URL(string: "fake://thumb/\(id)")))
            out.append(UploadSlotResult(index: n, status: .upload, id: id, url: URL(string: "https://media.example/upload")!, fields: ["key": "u/me/o/\(id).jpg", "policy": "P"]))
        }
        return UploadsResponse(uploads: out, usedBytes: reserved, limitBytes: limitBytes)
    }

    public func items(limit: Int, cursor: String?, filter: ItemsFilter) async throws -> ItemsPage {
        try check(); listCalls += 1; lastCursorSeen = cursor; itemKinds.append(filter.kind)
        var all = sorted()
        if let c = filter.collection { all = all.filter { $0.collections.contains(c) } }
        if let p = filter.place { all = all.filter { ($0.place ?? "").localizedCaseInsensitiveContains(p) }.filter { !$0.isVideo } }     // clips carry no place
        if let f = filter.from { all = all.filter { ($0.taken ?? $0.added) >= f } }
        if let t = filter.to { all = all.filter { String(($0.taken ?? $0.added).prefix(10)) <= t } }
        let counts = filter.counts ? countsOf(all) : nil
        all = ofKind(all, filter.kind)
        let start = cursor.flatMap { Int($0.replacingOccurrences(of: "pos:", with: "")) } ?? 0
        let page = Array(all.dropFirst(start).prefix(limit)).map(listItem)
        return ItemsPage(items: page, cursor: start + page.count < all.count ? "pos:\(start + page.count)" : nil, counts: counts)
    }

    public func item(id: String) async throws -> LibraryPhoto {
        try check()
        guard var p = photos.first(where: { $0.id == id }) else { throw LibraryAPIError.notFound }
        p.url = URL(string: "fake://full/\(id)"); return p       // a video: the mp4 link (fake runs play a bundled sample), with its per-second lines
    }

    public func delete(ids: [String]) async throws -> DeleteResult {
        try check()
        let before = photos.count
        photos.removeAll { ids.contains($0.id) }
        hashes = hashes.filter { !ids.contains($0.value) }
        return DeleteResult(deleted: before - photos.count, usedBytes: used)
    }

    public func search(query: String, limit: Int?, drop: [String], cursor: String?, kind: MediaKind) async throws -> SearchResponse {
        try check(); searches.append((query, drop, cursor, kind))
        var chips: [SearchChip] = []
        var matched = sorted()
        let words = query.lowercased().split(whereSeparator: { !$0.isLetter && !$0.isNumber }).map(String.init)
        for place in Set(photos.compactMap { $0.place?.split(separator: ",").first.map(String.init) }) where words.contains(place.lowercased()) {
            let chip = SearchChip(kind: "place", label: place)
            if !drop.contains(chip.label) { chips.append(chip); matched = matched.filter { ($0.place ?? "").hasPrefix(place) } }
        }
        for w in words where w.count == 4 && Int(w) != nil {
            let chip = SearchChip(kind: "date", label: w)
            if !drop.contains(chip.label) { chips.append(chip); matched = matched.filter { ($0.taken ?? $0.added).hasPrefix(w) } }
        }
        // a video is found by the words of its description (the fake's literal match); a place chip leaves videos out (clips carry no place)
        let textWords = words.filter { w in !(w.count == 4 && Int(w) != nil) && !chips.contains { $0.label.lowercased() == w } && w.count > 2 && !["the", "and", "my", "for", "photos", "photo", "videos", "video", "from", "with"].contains(w) }
        if !textWords.isEmpty {
            // a video is found only by the words of its description: the vector part of the real search is not faked
            let hits = sorted().filter { p in p.isVideo && textWords.allSatisfy { (p.descriptionText ?? "").lowercased().contains($0) || p.lines.joined(separator: " ").lowercased().contains($0) } }
            matched = (matched.filter { !$0.isVideo } + hits).sorted { ($0.taken ?? $0.added) > ($1.taken ?? $1.added) }
        }
        if chips.contains(where: { $0.kind == "place" }) { matched = matched.filter { !$0.isVideo } }
        let counts = countsOf(matched)
        matched = ofKind(matched, kind).map(listItem)
        let understood = SearchUnderstood(places: chips.filter { $0.kind == "place" }.map(\.label), chips: chips)
        if semanticMode { return SearchResponse(understood: understood, items: Array(matched.reversed().prefix(min(limit ?? 60, 100))), mode: "semantic", counts: counts) }   // relevance order (here: oldest first), no cursor
        let start = cursor.flatMap { Int($0.replacingOccurrences(of: "pos:", with: "")) } ?? 0
        let page = Array(matched.dropFirst(start).prefix(limit ?? 60))
        return SearchResponse(understood: understood, items: page, mode: "timeline", cursor: start + page.count < matched.count ? "pos:\(start + page.count)" : nil, counts: counts)
    }

    public func keepClip(clipID: String, taken: String?) async throws -> KeepResult {
        try check(); keeps.append(clipID)
        if let id = keptClips[clipID], let p = photos.first(where: { $0.id == id }) { return KeepResult(status: .duplicate, item: listItem(p)) }
        if let v = videoStatus {
            if v.paused { throw LibraryAPIError.videoPaused(nil) }
            let n = photos.filter(\.isVideo).count
            if n >= v.limitItems { throw LibraryAPIError.videosFull(message: nil, limitItems: v.limitItems, usedItems: n, requiresPlan: nil) }
        }
        if used + 3_200_000 > limitBytes { throw LibraryAPIError.storageFull(usedBytes: used, limitBytes: limitBytes) }
        serial += 1
        var item = Self.demoVideo(serial + 100)
        item = LibraryPhoto(id: "k\(serial)", taken: taken, added: "2026-11-28T10:00:00Z", w: item.w, h: item.h, bytes: item.bytes, thumbURL: URL(string: "fake://thumb/k\(serial)"), kind: "video", duration: item.duration, hasAudio: item.hasAudio, sound: item.sound, descriptionText: item.descriptionText, lines: item.lines)
        photos.append(item); keptClips[clipID] = item.id
        return KeepResult(status: .added, item: listItem(item))
    }

    // MARK: raw videos (docs/MEDIA_VIDEOS_RAW_2026-11-29.md)

    public private(set) var rawInitCalls: [[RawInit]] = []
    public private(set) var rawCompletes: [(id: String, parts: [RawPart])] = []
    public private(set) var rawPollCalls: [[String]] = []
    /// Items of this size are refused at the slot (code, message): the way a test makes one video of a bulk fail.
    public var rawRefuseSizes: [Int: (code: String, message: String?)] = [:]
    /// What the poll answers for a server id (otherwise: processing for `rawReadyAfterPolls` polls, then ready).
    public var rawPollOverride: [String: RawPoll] = [:]
    public var rawReadyAfterPolls = 1
    /// Sizes whose `complete` answers with this error.
    public var rawCompleteErrors: [Int: LibraryAPIError] = [:]
    /// Sizes that the slot answers as `parts_done` for part 1 (a resumed multipart).
    public var rawResumeSizes: Set<Int> = []
    /// Videos bigger than this go up in parts of `rawPartSize` (the real server: 100 MB and 32 MiB); small numbers let a test use small files.
    public var rawMultipartAbove = 100_000_000
    public var rawPartSize = 32 << 20
    /// Items of this size are answered `batch_full` this many times (nothing reserved), then get a slot: the server's answer to too many large videos in one bulk (R216).
    public var rawBatchFullTimes: [Int: Int] = [:]
    public func setRawBatchFull(size: Int, times: Int) { rawBatchFullTimes[size] = times }
    public func setRawMultipart(above: Int, partSize: Int) { rawMultipartAbove = above; rawPartSize = partSize }
    private var rawRows: [String: (req: RawInit, polls: Int, completed: Bool)] = [:]
    private var rawBySHA: [String: String] = [:]
    public func setRawRefuse(size: Int, code: String, message: String? = nil) { rawRefuseSizes[size] = (code, message) }
    public func setRawPollOverride(_ id: String, _ p: RawPoll?) { rawPollOverride[id] = p }
    public func setRawReadyAfterPolls(_ n: Int) { rawReadyAfterPolls = n }
    public func setRawCompleteError(size: Int, _ e: LibraryAPIError?) { rawCompleteErrors[size] = e }
    public func setRawResume(size: Int) { rawResumeSizes.insert(size) }
    public func registerRawDuplicate(sha256: String, item: LibraryPhoto) { rawBySHA[sha256] = item.id; if !photos.contains(where: { $0.id == item.id }) { photos.append(item) } }

    public func rawInit(_ items: [RawInit]) async throws -> [RawSlot] {
        try check(); rawInitCalls.append(items)
        precondition((1...RawVideoRules.batch).contains(items.count))
        return items.map { i in
            if let r = rawRefuseSizes[i.sizeBytes] { return .refused(code: r.code, message: r.message) }
            if let left = rawBatchFullTimes[i.sizeBytes], left > 0 { rawBatchFullTimes[i.sizeBytes] = left - 1; return .refused(code: "batch_full", message: "Many large videos at once. This one is sent next.") }
            if let h = i.sha256, let id = rawBySHA[h], let p = photos.first(where: { $0.id == id }) { return .duplicate(p) }
            // the same file again (same hash, or the same size without a hash): the same id with a fresh link
            let key = i.sha256 ?? "size\(i.sizeBytes)"
            let id: String
            if let known = rawBySHA[key] { id = known } else { serial += 1; id = "r\(serial)"; rawBySHA[key] = id }
            rawRows[id] = rawRows[id] ?? (i, 0, false)
            let big = i.sizeBytes > rawMultipartAbove
            let plan: RawPlan = big ? .multipart(partSize: rawPartSize, parts: Self.fakeParts(i.sizeBytes, id, part: rawPartSize)) : .post(url: "https://fake.invalid/post/\(id)", fields: ["key": id])
            let done: [Int: String] = big && rawResumeSizes.contains(i.sizeBytes) ? [1: "\"etag-1\""] : [:]
            return .upload(id: id, plan: plan, done: done)
        }
    }

    static func fakeParts(_ size: Int, _ id: String, part: Int) -> [RawPartLink] {
        let n = max(1, (size + part - 1) / part)
        return (1...n).map { RawPartLink(n: $0, url: "https://fake.invalid/part/\(id)/\($0)", bytes: $0 < n ? part : size - part * (n - 1)) }
    }

    // R216: fresh links for an existing slot.
    public private(set) var rawLinksCalls: [String] = []
    /// What the server says already arrived, by video size (the real server asks S3 for the parts).
    public var rawLinksDone: [Int: [Int: String]] = [:]
    public var rawLinksNotFoundSizes: Set<Int> = []
    public var rawLinksError: LibraryAPIError?
    public func setRawLinksDone(size: Int, _ parts: [Int: String]) { rawLinksDone[size] = parts }
    public func setRawLinksNotFound(size: Int) { rawLinksNotFoundSizes.insert(size) }
    public func setRawLinksError(_ e: LibraryAPIError?) { rawLinksError = e }

    public func rawLinks(id: String) async throws -> RawLinks {
        try check(); rawLinksCalls.append(id)
        if let e = rawLinksError { throw e }
        guard let row = rawRows[id], !rawLinksNotFoundSizes.contains(row.req.sizeBytes) else { throw LibraryAPIError.notFound }
        let size = row.req.sizeBytes, big = size > rawMultipartAbove
        let plan: RawPlan = big ? .multipart(partSize: rawPartSize, parts: Self.fakeParts(size, id, part: rawPartSize)) : .post(url: "https://fake.invalid/post/\(id)", fields: ["key": id])
        return .upload(plan: plan, done: big ? (rawLinksDone[size] ?? [:]) : [:])
    }

    public func rawComplete(id: String, parts: [RawPart]) async throws -> RawPoll {
        try check(); rawCompletes.append((id, parts))
        guard let row = rawRows[id] else { throw LibraryAPIError.notFound }
        if let e = rawCompleteErrors[row.req.sizeBytes] { throw e }
        rawRows[id]?.completed = true
        return RawPoll(id: id, status: .processing)
    }

    public func rawPoll(ids: [String]) async throws -> [RawPoll] {
        try check(); rawPollCalls.append(ids)
        precondition((1...RawVideoRules.batch).contains(ids.count))
        return ids.map { id in
            if let o = rawPollOverride[id] { return o }
            guard var row = rawRows[id] else { return RawPoll(id: id, status: .notFound, code: "not_found") }
            guard row.completed else { return RawPoll(id: id, status: .uploading) }
            row.polls += 1; rawRows[id] = row
            if row.polls < rawReadyAfterPolls { return RawPoll(id: id, status: .processing) }
            let item = LibraryPhoto(id: id, taken: row.req.taken, added: "2026-11-29T10:00:00Z", w: 1920, h: 1080, bytes: row.req.sizeBytes, thumbURL: URL(string: "fake://thumb/\(id)"), kind: "video", duration: 42, hasAudio: true, sound: false,
                                original: true, usedSeconds: 5)
            if !photos.contains(where: { $0.id == id }) { photos.append(item) }
            return RawPoll(id: id, status: .ready, item: item)
        }
    }

    public func collections() async throws -> [LibraryCollection] { try check(); refreshCollections(); return collectionList }

    public func createCollection(name: String, emoji: String?) async throws -> LibraryCollection {
        try check()
        guard (1...40).contains(name.count) else { throw LibraryAPIError.invalid("Choose a name of 1 to 40 characters.") }
        serial += 1
        let c = LibraryCollection(id: "c\(100 + serial)", name: name, emoji: emoji, count: 0)
        collectionList.append(c); return c
    }

    public func updateCollection(id: String, name: String?, emoji: String?) async throws -> LibraryCollection {
        try check()
        guard let n = collectionList.firstIndex(where: { $0.id == id }) else { throw LibraryAPIError.notFound }
        if let name { collectionList[n].name = name }
        if let emoji { collectionList[n].emoji = emoji }
        return collectionList[n]
    }

    public func deleteCollection(id: String) async throws {
        try check()
        collectionList.removeAll { $0.id == id }
        for n in photos.indices { photos[n].collections.removeAll { $0 == id } }
    }

    public func organizePreview(since: String?) async throws -> OrganizePreview {
        try check(); organizeCalls.append(("preview", since, nil, nil))
        return script ?? OrganizePreview(total: 0, organized: 0, skipped: 0, groups: [])
    }

    public func organizeApply(mode: String, since: String?, name: String?, collectionID: String?) async throws -> OrganizeApplyResult {
        try check(); organizeCalls.append((mode, since, name, collectionID))
        if organizeDelay != .zero { try? await Task.sleep(for: organizeDelay) }
        guard let script else { return OrganizeApplyResult(applied: 0, remaining: 0) }
        let n = min(scriptChunk, scriptRemaining)
        scriptRemaining -= n
        var created = 0
        if mode == "single" {
            if singleID == nil && collectionID == nil {
                serial += 1; singleID = "c\(500 + serial)"; created = 1
                collectionList.append(LibraryCollection(id: singleID!, name: name ?? "Collection", count: script.organized))
                fixedCounts[singleID!] = script.organized
            }
            return OrganizeApplyResult(applied: n, remaining: scriptRemaining, created: created, collectionID: collectionID ?? singleID)
        }
        if !scriptStarted {
            scriptStarted = true
            for g in script.groups where !g.existing {
                serial += 1; created += 1
                let id = "a\(serial)"
                collectionList.append(LibraryCollection(id: id, name: g.name, count: g.count, auto: true)); fixedCounts[id] = g.count
            }
        }
        return OrganizeApplyResult(applied: n, remaining: scriptRemaining, created: created, updated: script.groups.filter(\.existing).count, skipped: script.skipped)
    }

    public func setOrganizePref(_ p: OrganizePref) async throws { try check(); pref = p }

    public func editCollection(id: String, add: [String], remove: [String]) async throws {
        try check()
        guard collectionList.contains(where: { $0.id == id }) else { throw LibraryAPIError.notFound }
        for n in photos.indices {
            if add.contains(photos[n].id), !photos[n].collections.contains(id) { photos[n].collections.append(id) }
            if remove.contains(photos[n].id) { photos[n].collections.removeAll { $0 == id } }
        }
    }
}

/// Records posts; can be told to fail some of them. For tests.
public actor FakeFilePoster: FilePosting {
    public private(set) var posts: [(url: URL, fields: [String: String], bytes: Int)] = []
    public private(set) var inFlight = 0, peak = 0
    private var failures: [Int: Int] = [:]    // first byte of the file -> how many times it must fail
    private var delay: Duration = .zero
    public init(delay: Duration = .zero) { self.delay = delay }
    public func failing(firstByte: UInt8, times: Int) { failures[Int(firstByte)] = times }
    public func post(_ file: Data, to url: URL, fields: [String: String]) async throws {
        inFlight += 1; peak = max(peak, inFlight)
        if delay != .zero { try? await Task.sleep(for: delay) }
        inFlight -= 1
        if let b = file.first, let left = failures[Int(b)], left > 0 { failures[Int(b)] = left - 1; throw LibraryAPIError.server }
        posts.append((url, fields, file.count))
    }
}

/// Capabilities and the request check for tests and previews. Responses are served in order; the last one repeats.
public actor FakeCreateAPI: CreateServing {
    public private(set) var requests: [BriefRequest] = []
    private var caps: Result<CreateCapabilities, Error>
    private var responses: [BriefResponse]
    private var delay: Duration
    private var fails = false
    private let deckScript: FakeDeckScript
    private var deckPolls: [String: Int] = [:]
    public private(set) var deckCalls: [String] = []          // "slot", "process", "status": what the app asked (never any file content)

    public init(capabilities: Result<CreateCapabilities, Error> = .success(FakeCreateAPI.richCapabilities),
                responses: [BriefResponse] = [.ok(brief: [:])], delay: Duration = .zero, deck: FakeDeckScript = FakeDeckScript()) {
        self.caps = capabilities; self.responses = responses; self.delay = delay; self.deckScript = deck
    }
    public func setFails(_ b: Bool) { fails = b }
    /// R252: how the fake server answers the quote (`VMK_DEBUG_QUOTE=ok|eta|fit|plan|credits|fail|slow`; nil: no quote route, as an older server).
    public private(set) var quoteScript: String?
    public func setQuoteScript(_ s: String?) { quoteScript = s }
    public private(set) var quotes: [QuoteInputs] = []
    public func quote(_ inputs: QuoteInputs, path: String) async throws -> QuoteResult {
        quotes.append(inputs)
        guard let script = quoteScript else { throw APIError.server }
        if script == "slow" { try await Task.sleep(for: .seconds(3)) }
        if script == "fail" { throw APIError.network }
        let items = inputs.declaredPhotos + inputs.declaredVideos.count + inputs.libraryIDs.count + inputs.clipIDs.count
        let autoMinutes: Double? = inputs.auto ? min(12, max(0.5, (Double(items) * 0.1 * 4).rounded() / 4)) : nil      // R289: the fake Auto: about 6 s per item
        let credits = max(1, Int((autoMinutes ?? inputs.minutes).rounded(.up)))
        let fits = PhotoCapacity.capacity(minutes: inputs.minutes)
        let leaveOut = script == "fit" ? max(0, items - fits) : 0
        let suggestion = CreateOptions.lengths.sorted().first { $0 > inputs.minutes && PhotoCapacity.capacity(minutes: $0) >= items }
        let eta: Double = script == "eta" ? 25 * 60 : (script == "fit" ? 8 * 60 : 120)
        var issues: [QuoteIssue] = []
        if script == "plan" { issues = [QuoteIssue(code: "plan_photos", message: "Pro lets you use up to 200", plan: "free", maxItems: 30, canUpgrade: false)] }
        return QuoteResult(credits: credits, balance: script == "credits" ? 0 : 40, enough: script == "credits" ? false : true, etaLowSeconds: eta * 0.6, etaHighSeconds: eta,
                           capacity: QuoteCapacity(fitsAll: leaveOut == 0, photosFit: fits, wouldLeaveOut: leaveOut, suggestedMinutes: suggestion), limits: QuoteLimits(maxTotal: script == "plan" ? 30 : 500, plan: script == "plan" ? "free" : "pro"),
                           allowed: issues.isEmpty, issues: issues, priceToken: "q1.fake.\(credits)", creditScale: 1, model: "v1", minutes: autoMinutes ?? inputs.minutes, auto: autoMinutes.map { AutoQuote(minutes: $0) })
    }
    public func capabilities() async throws -> CreateCapabilities { try caps.get() }
    public func checkRequest(_ request: BriefRequest) async throws -> BriefResponse {
        requests.append(request)
        if delay != .zero { try await Task.sleep(for: delay) }
        if fails { throw APIError.network }
        let i = min(requests.count - 1, responses.count - 1)
        return responses[i]
    }
}

extension FakeCreateAPI {
    /// The capabilities the server now sends: every aspect ready (three of them beta), short lengths, and a recommendation per platform.
    public static var richCapabilities: CreateCapabilities { capabilities(fourK: false) }
    /// The same with 4K switched on: a third resolution at twice the credits, which only YouTube and "Just a video" deliver.
    public static var fourKCapabilities: CreateCapabilities { capabilities(fourK: true) }

    static func capabilities(fourK: Bool) -> CreateCapabilities {
        typealias P0 = CreateCapabilities.Platform
        func P(id: String, label: String, aspect: String, resolution: String, note: String, recommendedMinutes: Double, maxMinutes: Double?, otherAspects: [String]) -> P0 {
            let ok = id == "youtube" || id == "other"
            return P0(id: id, label: label, aspect: aspect, resolution: resolution, note: note, recommendedMinutes: recommendedMinutes, maxMinutes: maxMinutes, otherAspects: otherAspects,
                      supports4K: ok, note4K: ok ? nil : "\(label) publishes at 1080p or lower; 4K would cost twice the credits for no visible gain.")
        }
        return CreateCapabilities(
            aspects: [.init(id: "16:9", label: "Landscape"), .init(id: "9:16", label: "Vertical", ready: true, beta: true), .init(id: "1:1", label: "Square", ready: true, beta: true), .init(id: "4:5", label: "Portrait", ready: true, beta: true)],
            resolutions: [.init(id: "720p"), .init(id: "1080p")] + (fourK ? [.init(id: "2160p", label: "4K", creditsMultiplier: 2, aspects: ["16:9", "9:16", "1:1", "4:5"], note: "4K (2160p) costs twice the credits. Best for YouTube and large screens.")] : []),
            platforms: [
                P(id: "youtube", label: "YouTube", aspect: "16:9", resolution: "1080p", note: "Landscape 16:9 · 1080p · about 3 min", recommendedMinutes: 3, maxMinutes: nil, otherAspects: []),
                P(id: "shorts", label: "YouTube Shorts", aspect: "9:16", resolution: "1080p", note: "Vertical 9:16 · 1080p · about 45 s", recommendedMinutes: 0.75, maxMinutes: 3, otherAspects: []),
                P(id: "tiktok", label: "TikTok", aspect: "9:16", resolution: "1080p", note: "Vertical 9:16 · 1080p · about 45 s", recommendedMinutes: 0.75, maxMinutes: 10, otherAspects: []),
                P(id: "reels", label: "Reels", aspect: "9:16", resolution: "1080p", note: "Vertical 9:16 · 1080p · about 30 s", recommendedMinutes: 0.5, maxMinutes: 3, otherAspects: []),
                P(id: "instagram_feed", label: "Instagram", aspect: "4:5", resolution: "1080p", note: "Portrait 4:5 · 1080p · about 30 s", recommendedMinutes: 0.5, maxMinutes: 1, otherAspects: ["1:1"]),
                P(id: "linkedin", label: "LinkedIn", aspect: "4:5", resolution: "1080p", note: "Portrait 4:5 · 1080p · about 1 min", recommendedMinutes: 1, maxMinutes: 10, otherAspects: ["1:1", "16:9"]),
                P(id: "x", label: "X", aspect: "16:9", resolution: "1080p", note: "Landscape 16:9 · 1080p · about 45 s", recommendedMinutes: 0.75, maxMinutes: 2.3333, otherAspects: ["1:1"]),
                P(id: "other", label: "Just a video", aspect: "16:9", resolution: "1080p", note: "Landscape 16:9 · 1080p · about 3 min", recommendedMinutes: 3, maxMinutes: nil, otherAspects: ["9:16", "1:1", "4:5"]),
            ],
            languages: [.init(id: "en", label: "English"), .init(id: "es", label: "Español")], intake: true,
            lengths: .init(minMinutes: 0.25, maxMinutes: 12, presets: [0.25, 0.5, 0.75, 1, 2, 3, 5, 8, 12]))
    }
}

// MARK: presentation decks (fake)

/// How the fake server treats a deck. `VMK_DEBUG_DECK=ok|slow|uploading|processing|offline|fail:<code>` (see mobile/ios/README.md).
public struct FakeDeckScript: Sendable, Equatable {
    public enum Outcome: Sendable, Equatable { case ready(slides: Int, minutes: Double, credits: Int), document(DocInfo, slides: Int), failed(code: String) }
    public enum Stall: Sendable, Equatable { case uploading, processing }
    public var outcome: Outcome = .ready(slides: 12, minutes: 4, credits: 4)
    /// How many status calls answer "processing" before the outcome.
    public var processingPolls = 2
    /// The upload fails this many times (a lost connection) and then works.
    public var uploadFailures = 0
    public var stall: Stall?
    public init() {}

    public static func parse(_ spec: String) -> FakeDeckScript {
        var s = FakeDeckScript()
        switch spec {
        case "slow": s.processingPolls = 8
        case "uploading": s.stall = .uploading
        case "processing": s.stall = .processing
        case "offline": s.uploadFailures = 1
        case "ok", "": break
        case "short": s.outcome = .ready(slides: 3, minutes: 1, credits: 1)
        case "long": s.outcome = .ready(slides: 48, minutes: 12, credits: 12)
        case "doc": s.outcome = .document(DocInfo(roleSuggested: "reference", pages: 3, words: 900, chars: 5400, hasText: true, canDeck: false, credits: 0), slides: 0)      // R408: a text document
        case "pdf_deck": s.outcome = .document(DocInfo(roleSuggested: "deck", pages: 12, words: 600, chars: 3600, hasText: true, canDeck: true, credits: 0), slides: 12)      // R408: a PDF that reads as slides too
        default:
            if spec.hasPrefix("fail:") { s.outcome = .failed(code: String(spec.dropFirst(5))) }
        }
        return s
    }
}

extension FakeCreateAPI: DeckServing {
    public func requestSlot(format: String, size: Int) async throws -> DeckSlot {
        deckCalls.append("slot")
        return DeckSlot(id: "fakedeck1", format: format, url: URL(string: "https://upload.invalid/deck")!, fields: ["key": "fake"])
    }
    public func process(deckID: String) async throws { deckCalls.append("process") }
    public func status(deckID: String) async throws -> DeckStatus {
        deckCalls.append("status")
        let n = (deckPolls[deckID] ?? 0) + 1
        deckPolls[deckID] = n
        if deckScript.stall == .processing || n <= deckScript.processingPolls { return .processing }
        switch deckScript.outcome {
        case .ready(let slides, let minutes, let credits): return .ready(DeckReady(slides: slides, suggestedMinutes: minutes, suggestedCredits: credits))
        case .document(let info, let slides):
            var d = DeckReady(slides: slides, suggestedMinutes: slides > 0 ? 4 : 0, suggestedCredits: slides > 0 ? 4 : 0)
            d.kind = info.roleSuggested == "deck" ? .deck : .document; d.doc = info
            return .ready(d)
        case .failed(let code): return .failed(code: code, message: "Server message for \(code)")
        }
    }
}

/// An upload that never touches the network: progress in steps, optional stalls and failures.
public final class FakeDeckUploader: DeckUploading, @unchecked Sendable {
    private let lock = NSLock()
    private let script: FakeDeckScript
    private let stepDelay: Double
    private var failuresLeft: Int
    private var _uploads = 0
    public init(_ script: FakeDeckScript = FakeDeckScript(), stepDelay: Double = 0.15) { self.script = script; self.stepDelay = stepDelay; failuresLeft = script.uploadFailures }
    public var uploads: Int { lock.withLock { _uploads } }

    public func upload(file: URL, to slot: DeckSlot, progress: @escaping @Sendable (Double) -> Void) async throws {
        lock.withLock { _uploads += 1 }
        for step in 1...5 {
            try await Task.sleep(for: .seconds(stepDelay))
            progress(Double(step) * 0.2 * (script.stall == .uploading ? 0.45 : 1))
            if script.stall == .uploading, step == 2 { try await Task.sleep(for: .seconds(3600)) }
            if step == 3, lock.withLock({ if failuresLeft > 0 { failuresLeft -= 1; return true } else { return false } }) { throw DeckError(.network) }
        }
    }
}

public extension DeckCapabilities { static var fake: DeckCapabilities { DeckCapabilities(maxMB: 50, maxSlides: 60, formats: ["pptx", "pdf"]) } }

public extension CreateCapabilities {
    /// The same capabilities with the deck feature on (the server sends `deck` only when it is enabled).
    func withDeck(_ deck: DeckCapabilities = .fake) -> CreateCapabilities { var c = self; c.deck = deck; return c }
    func withVideoUpload(_ v: VideoUploadCapabilities? = VideoUploadCapabilities(apiURL: URL(string: "https://fake.invalid"))) -> CreateCapabilities { var c = self; c.videoUpload = v; return c }
}

// MARK: the chosen look (fake)

public extension LookCapabilities {
    /// The picker as docs/CREATE_API.md describes it, without pictures (tiles and faces then draw their placeholders): four looks, ten characters, the board extra.
    /// Screenshot runs load the real thing, pictures included, from a file (`from(file:)`).
    static var fake: LookCapabilities {
        let all = ["16:9", "9:16", "1:1", "4:5"]
        func m(_ id: String, _ name: String, _ role: String, _ kind: String, _ topic: String) -> Member { Member(id: id, name: name, role: role, kind: kind, topic: topic) }
        return LookCapabilities(options: [
            Option(id: "auto", label: "Auto", note: "Picked for your topic", minSeconds: 15, aspects: all, bestAspects: all),
            Option(id: "real", label: "Real", note: "Photos and footage", minSeconds: 15, aspects: all, bestAspects: all),
            Option(id: "whiteboard", label: "Whiteboard", note: "Drawn by hand", withPhotos: false, withDeck: false, minSeconds: 15, aspects: all, bestAspects: ["16:9", "1:1"]),
            Option(id: "cartoon", label: "Cartoon", note: "Characters explain it", withPhotos: false, withDeck: false, minSeconds: 15, aspects: all, bestAspects: ["16:9", "1:1", "4:5"], cast: true,
                   extras: [Extra(id: "board", label: "Characters explain at a board", note: "A board beside them is drawn by hand as they speak.")]),
        ], cast: Cast(min: 1, max: 3, autoLabel: "Auto", autoNote: "We pick for you. Or choose up to 3.", conversationFrom: 2, conversationMinSeconds: 20, conversationNote: "They talk it through.", members: [
            m("ines", "Inés", "Teacher", "person", "Learning"), m("david", "David", "Engineer", "person", "Technology"), m("priya", "Priya", "Doctor", "person", "Health"), m("mateo", "Mateo", "Chef", "person", "Food"),
            m("fox", "Fox", "Guide for children", "animal", "For children"), m("owl", "Otto", "Owl professor", "animal", "Science and history"), m("bear", "Bruno", "Caring bear", "animal", "Feelings and bedtime"),
            m("cat", "Mika", "Curious cat", "animal", "How things work"), m("parrot", "Paco", "Travelling parrot", "animal", "Travel and languages"), m("turtle", "Tula", "Wise turtle", "animal", "Nature"),
        ]))
    }

    /// A capabilities answer saved to a file (`{"looks": {...}}`, the server's own JSON): the fixture of UI tests and screenshots.
    static func from(file path: String) -> LookCapabilities? {
        guard let data = FileManager.default.contents(atPath: path), case .object(let o)? = try? JSONDecoder().decode(AnyJSON.self, from: data) else { return nil }
        return LookCapabilities(json: o["looks"])
    }

    /// Variants for tests and screenshots: `locked` (Cartoon needs the Pro plan), `soon` (this stage has no Whiteboard), `noboard` (the extra is not listed), `short` (Cartoon needs 30 s).
    func variant(_ name: String) -> LookCapabilities {
        var c = self
        func edit(_ id: String, _ change: (inout Option) -> Void) { if let i = c.options.firstIndex(where: { $0.id == id }) { change(&c.options[i]) } }
        for part in name.split(separator: ",") {
            switch part {
            case "locked": edit("cartoon") { $0.allowed = false; $0.requiresPlan = "Pro" }
            case "lockedplain": edit("cartoon") { $0.allowed = false; $0.requiresPlan = nil }
            case "soon": edit("whiteboard") { $0.available = false }
            case "noboard": edit("cartoon") { $0.extras = [] }
            case "short": edit("cartoon") { $0.minSeconds = 30 }
            default: break
            }
        }
        return c
    }
}

public extension CreateCapabilities {
    /// The same capabilities with the look picker (the server sends `looks.look` once the engine has it).
    /// The same capabilities with "continue a failed video from where it stopped" (the server sends `video_recovery` once it is on).
    func withVideoRecovery(_ r: VideoRecoveryCapabilities? = VideoRecoveryCapabilities()) -> CreateCapabilities { var c = self; c.videoRecovery = r; return c }
    func withLooks(_ looks: LookCapabilities? = .fake) -> CreateCapabilities { var c = self; c.looks = looks; c.looks?.withMedia = c.looksWithMedia; return c }
    /// R252: the server's quote and pricing (`quote: true`, `pricing {...}`).
    func withQuote(_ p: PricingCaps = PricingCaps()) -> CreateCapabilities { var c = self; c.quote = true; c.pricing = p; return c }
    /// R252: `looks_with_media: true`.
    func withLooksWithMedia(_ on: Bool = true) -> CreateCapabilities { var c = self; c.looksWithMedia = on; c.looks?.withMedia = on; return c }
}

public enum FakeLook {
    /// What the fake server answers about a chosen look: the contract's cases the app can reach (a conversation in a video that is too short; `force` for screenshots).
    public static func started(videoID: String, options: CreateOptions, photos: Bool, caps: LookCapabilities?, spanish: Bool = false) -> StartedVideo {
        let c = options.lookChoice
        guard !c.isAuto else { return StartedVideo(videoID: videoID) }
        let label = caps?.option(c.look)?.label ?? c.look
        if photos, caps?.option(c.look)?.withPhotos == false {
            return StartedVideo(videoID: videoID, look: AppliedLook(chosen: c.look, applied: "real", reason: "own_photos"),
                                note: spanish ? "Lo hacemos con tus fotos: el estilo \(label) no se usa con tus propias fotos." : "Made from your photos: the \(label) look is not used with your own photos.")
        }
        if c.cast.count >= 2, options.minutes * 60 < (caps?.cast?.conversationMinSeconds ?? 20) {
            return StartedVideo(videoID: videoID, look: AppliedLook(chosen: c.look, applied: c.look, cast: [c.cast[0]], extras: c.extras, reason: "too_short"),
                                note: spanish ? "Presenta un solo personaje. Una conversación necesita 20 s o más." : "One character presents. A conversation needs 20 s or more.")
        }
        return StartedVideo(videoID: videoID, look: AppliedLook(chosen: c.look, applied: c.look, cast: c.cast, extras: c.extras))
    }
}

/// Fake runs (screenshots, UI tests): a library video is "prepared" after a short pause, like a cut the server had made before.
public struct FakeLibraryPrepare: ClipServing {
    public init() {}
    public func createSlot(size: Int, contentType: String, useAudio: Bool, sha256: String?) async throws -> ClipSlotAnswer { throw APIError.server }
    public func analyse(id: String) async throws -> ClipInfo { throw APIError.server }
    public func status(id: String) async throws -> ClipInfo { ClipInfo(id: id, status: "ready", duration: 5) }
    public func delete(id: String) async throws {}
    public func fromLibrary(libraryID: String, start: Double, sound: Bool) async throws -> ClipInfo {
        try await Task.sleep(for: .milliseconds(700))
        return ClipInfo(id: "fake-\(libraryID)-\(Int(start * 10))-\(sound ? "s" : "n")", status: "ready", duration: 5, hasAudio: sound, audioUsed: sound)
    }
}
