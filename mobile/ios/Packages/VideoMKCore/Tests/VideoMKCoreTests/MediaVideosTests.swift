import Foundation
import Testing
@testable import VideoMKCore

// Videos in My media (R185, docs/MEDIA_VIDEOS_2026-11-28.md): models, the kind filter and counts, the Add menu, keep, error mapping, labels, selection and attach, the wording gate.

private func spanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }
private func json<T: Decodable>(_ type: T.Type, _ s: String) throws -> T { try JSONDecoder().decode(type, from: Data(s.utf8)) }
private func utc() -> Calendar { var c = Calendar(identifier: .gregorian); c.timeZone = TimeZone(identifier: "UTC")!; c.locale = Locale(identifier: "en_US"); return c }

@Suite struct MediaVideoModelTests {
    @Test func aVideoItemDecodesAndAnOldPhotoStaysAPhoto() throws {
        let v = try json(LibraryPhoto.self, #"{"id":"v1","kind":"video","added":"2026-11-28T09:00:00Z","taken":"2024-07-14T10:00:00","w":1080,"h":1920,"bytes":3200000,"duration":4.0,"has_audio":true,"sound":false,"description":"Waves roll onto a beach.","thumb_url":"https://t.test/v1","collections":["c1"]}"#)
        #expect(v.isVideo && v.duration == 4.0 && v.hasAudio && !v.sound && v.descriptionText == "Waves roll onto a beach." && v.lines.isEmpty && v.url == nil)
        let one = try json(LibraryPhoto.self, #"{"id":"v1","kind":"video","added":"x","w":1,"h":2,"bytes":3,"duration":4.0,"url":"https://m.test/v1.mp4","lines":["a","b","c","d"]}"#)
        #expect(one.url?.absoluteString == "https://m.test/v1.mp4" && one.lines == ["a", "b", "c", "d"])
        let photo = try json(LibraryPhoto.self, #"{"id":"p1","added":"x","w":1,"h":2,"bytes":3}"#)
        #expect(!photo.isVideo && photo.kind == "photo" && photo.duration == nil && !photo.sound)
        let ph = try json(LibraryPhoto.self, #"{"id":"p1","kind":"photo","added":"x","w":1,"h":2,"bytes":3}"#)
        #expect(!ph.isVideo)
    }

    @Test func theSummaryCarriesCountsAndTheVideoStatusAndAnOldServerCarriesNeither() throws {
        let s = try json(LibrarySummary.self, #"{"plan":"free","limit_bytes":2000000000,"used_bytes":5,"count":120,"counts":{"photo":120,"video":8,"all":128},"videos":{"enabled":true,"paused":false,"limit_items":10,"used_items":8,"limit_bytes":100000000,"used_bytes":25600000,"can_add":true}}"#)
        #expect(s.counts == MediaCounts(photo: 120, video: 8, all: 128) && s.count == 120)
        #expect(s.videos == VideoLibraryStatus(enabled: true, paused: false, limitItems: 10, usedItems: 8, limitBytes: 100_000_000, usedBytes: 25_600_000, canAdd: true))
        let old = try json(LibrarySummary.self, #"{"limit_bytes":1,"used_bytes":0,"count":7}"#)
        #expect(old.videos == nil && old.counts == MediaCounts(photo: 7, video: 0, all: 7))
        #expect(!KindSegments.isVisible(old) && KindSegments.isVisible(s))
        let lenient = try json(VideoLibraryStatus.self, #"{"enabled":true}"#)
        #expect(lenient.enabled && !lenient.canAdd && !lenient.paused)       // a missing flag is never "yes"
    }

    @Test func listPagesAndSearchCarryCounts() throws {
        let page = try json(ItemsPage.self, #"{"items":[],"cursor":"c","counts":{"photo":3,"video":2,"all":5,"exact":true}}"#)
        #expect(page.counts == MediaCounts(photo: 3, video: 2, all: 5) && page.cursor == "c")
        let plain = try json(ItemsPage.self, #"{"items":[]}"#)
        #expect(plain.counts == nil)
        let r = try json(SearchResponse.self, #"{"understood":{"places":[],"chips":[]},"items":[],"mode":"semantic","counts":{"photo":1,"video":4,"all":5,"exact":false}}"#)
        #expect(r.counts == MediaCounts(photo: 1, video: 4, all: 5, exact: false))
        let col = try json(LibraryCollection.self, #"{"id":"c1","name":"T","count":4,"counts":{"photo":4,"video":1,"all":5}}"#)
        #expect(col.count == 4 && col.counts?.video == 1)
    }

    @Test func countsMoveWithDeletes() {
        let c = MediaCounts(photo: 120, video: 8)
        #expect(c.all == 128 && c.count(.all) == 128 && c.count(.photo) == 120 && c.count(.video) == 8)
        #expect(c.removing(photos: 3, videos: 1) == MediaCounts(photo: 117, video: 7, all: 124))
        #expect(c.removing(photos: 500, videos: 0).photo == 0)
        #expect(c.adding(videos: 2).all == 130)
    }
}

@Suite struct MediaKindFilterTests {
    @Test func theSegmentsReadAllPhotosVideosWithCountsAnd1kStyle() {
        let segs = KindSegments.segments(counts: MediaCounts(photo: 120, video: 8))
        #expect(segs.map(\.kind) == [.all, .photo, .video])
        #expect(segs.map(\.label) == ["All 128", "Photos 120", "Videos 8"])
        #expect(KindSegments.segments(counts: nil).map(\.label) == ["All", "Photos", "Videos"])
        #expect(MediaCountFormat.short(999) == "999" && MediaCountFormat.short(1000) == "1k" && MediaCountFormat.short(1234, locale: Locale(identifier: "en_US")) == "1.2k" && MediaCountFormat.short(12_345) == "12k" && MediaCountFormat.short(120_000) == "120k")
        #expect(MediaCountFormat.short(1234, locale: Locale(identifier: "es_ES")) == "1,2k")
        #expect(KindSegments.segments(counts: MediaCounts(photo: 1200, video: 8)).first?.label == "All 1.2k" || Localization.shared.language == .es)
    }

    @Test func spokenSegmentsSayTheNumberOfItems() {
        let v = KindSegments.segments(counts: MediaCounts(photo: 120, video: 8))[2]
        #expect(v.spoken == "Videos, 8 items" || Localization.shared.language == .es)
        #expect(KindSegments.segments(counts: MediaCounts(photo: 1, video: 1))[2].spoken == "Videos, 1 item" || Localization.shared.language == .es)
        spanish { #expect(KindSegments.segments(counts: MediaCounts(photo: 1, video: 8))[1].label == "Fotos 1" && KindSegments.segments(counts: MediaCounts(photo: 1, video: 8))[0].label == "Todo 9") }
    }

    @Test func theControlShowsOnlyWhereTheServerSpeaksOfVideos() {
        let old = LibrarySummary(limitBytes: 1, usedBytes: 0, count: 3)
        let new = LibrarySummary(limitBytes: 1, usedBytes: 0, count: 3, counts: MediaCounts(photo: 3, video: 0), videos: VideoLibraryStatus(enabled: false))
        #expect(KindSegments.effective(.video, summary: old) == .all)               // an older server: no filter, photos only come back anyway
        #expect(KindSegments.effective(.video, summary: new) == .video)              // switched off: the filter stays (existing videos stay usable)
        #expect(KindSegments.shownCounts(view: MediaCounts(photo: 1, video: 2), library: MediaCounts(photo: 9, video: 9)) == MediaCounts(photo: 1, video: 2))
        #expect(KindSegments.shownCounts(view: nil, library: MediaCounts(photo: 9, video: 9))?.all == 18)
    }

    @Test func everyListCallSendsAKind() {
        func items(_ f: ItemsFilter, cursor: String? = nil) -> [String: String] { Dictionary(f.queryItems(limit: 60, cursor: cursor).compactMap { q in q.value.map { (q.name, $0) } }, uniquingKeysWith: { a, _ in a }) }
        #expect(items(ItemsFilter())["kind"] == "all" && items(ItemsFilter(kind: .photo))["kind"] == "photo" && items(ItemsFilter(kind: .video))["kind"] == "video")
        #expect(items(ItemsFilter())["counts"] == nil && items(ItemsFilter(counts: true))["counts"] == "1")
        let full = items(ItemsFilter(from: "2024-01-01", collection: "c1", kind: .video, counts: true), cursor: "a+b/c=")
        #expect(full["cursor"] == "a+b/c=" && full["collection"] == "c1" && full["from"] == "2024-01-01" && full["kind"] == "video" && full["limit"] == "60")
        #expect(ItemsFilter(kind: .video).cacheKey != ItemsFilter(kind: .photo).cacheKey && ItemsFilter().cacheKey == "t")      // the cached first page never mixes kinds
    }

    @Test func theFakeServerHonoursTheKindAndTheCounts() async throws {
        let api = FakeLibraryAPI.demo(count: 30, videos: 6)
        let all = try await api.items(limit: 100, cursor: nil, filter: ItemsFilter(kind: .all, counts: true))
        #expect(all.items.count == 36 && all.counts == MediaCounts(photo: 30, video: 6, all: 36))
        let videos = try await api.items(limit: 100, cursor: nil, filter: ItemsFilter(kind: .video, counts: true))
        #expect(videos.items.count == 6 && videos.items.allSatisfy(\.isVideo) && videos.counts?.all == 36, "the chips keep their numbers while a kind is chosen")
        #expect(videos.items.allSatisfy { $0.lines.isEmpty }, "the per-second lines come with the single item only")
        let photos = try await api.items(limit: 100, cursor: nil, filter: ItemsFilter(kind: .photo))
        #expect(photos.items.count == 30 && !photos.items.contains(where: \.isVideo))
        let one = try await api.item(id: "v00000")
        #expect(one.lines.count == 4 && one.url != nil)
        let kinds = await api.itemKinds
        #expect(kinds == [.all, .video, .photo])
        let s = try await api.summary()
        #expect(s.counts == MediaCounts(photo: 30, video: 6) && s.videos?.usedItems == 6 && s.videos?.canAdd == true)
    }

    @Test func searchFindsBothKindsAndRespectsTheFilter() async throws {
        let api = FakeLibraryAPI.demo(count: 30, videos: 6)
        let both = try await api.search(query: "cat sofa", limit: 100, drop: [], cursor: nil)
        #expect(both.items.contains(where: \.isVideo) && both.counts?.video ?? 0 >= 1)
        let only = try await api.search(query: "cat sofa", limit: 100, drop: [], cursor: nil, kind: .video)
        #expect(only.items.allSatisfy(\.isVideo) && only.counts?.all == both.counts?.all)
        let lastKind = await api.searches.last?.kind
        #expect(lastKind == .video)
        let none = try await api.search(query: "zebra crossing", limit: 100, drop: [], cursor: nil, kind: .video)
        #expect(none.items.isEmpty)
    }
}

@Suite struct VideoAddMenuTests {
    private let live = VideoLibraryStatus(enabled: true, paused: false, limitItems: 10, usedItems: 3, limitBytes: 100_000_000, usedBytes: 10_000_000, canAdd: true)

    @Test func theVideosRowIsHiddenWhenNotEnabledAndAnOldServerHasNone() {
        #expect(VideoAddMenu.entry(nil) == .hidden)
        var off = live; off.enabled = false
        #expect(VideoAddMenu.entry(off) == .hidden && !VideoAddMenu.isMenu(.hidden))
        #expect(VideoAddMenu.entry(live) == .enabled && VideoAddMenu.isMenu(.enabled))
        #expect(VideoAddMenu.entry(live, clipCaps: VideoUploadCapabilities(enabled: false)) == .hidden)
    }

    @Test func pausedShowsAPausedStateAndTheLimitsExplainThemselves() {
        var p = live; p.paused = true
        #expect(VideoAddMenu.entry(p) == .paused && VideoAddMenu.entry(p).message == tr("mvid.add.paused") && !VideoAddMenu.entry(p).isEnabled)
        #expect(VideoAddMenu.entry(live, clipCaps: VideoUploadCapabilities(available: false, paused: true)) == .paused)
        var full = live; full.usedItems = 10; full.canAdd = false
        #expect(VideoAddMenu.entry(full) == .explain(.videosFull(limit: 10)) && VideoAddMenu.entry(full).showsVideos && !VideoAddMenu.entry(full).isEnabled)
        var bytes = live; bytes.usedBytes = 100_000_000; bytes.canAdd = false
        #expect(VideoAddMenu.entry(bytes) == .explain(.storageFull))
        #expect(VideoAddMenu.entry(live, readOnly: true) == .explain(.storageFull))
        #expect(VideoAddMenu.entry(live, clipCaps: VideoUploadCapabilities(clipsLeftToday: 0)) == .explain(.dailyLimit))
        #expect(VideoAddMenu.entry(live, clipCaps: VideoUploadCapabilities(clipsLeftToday: 3), leftToday: 0) == .explain(.dailyLimit))
        #expect(VideoAddMenu.entry(full).message == tr("mvid.err.full", 10))
    }

    @Test func theLibraryAdderIsNotLimitedByTheClipsAVideoHolds() {
        let caps = VideoUploadCapabilities(clipsPerVideo: 2)
        #expect(VideoAddMenu.clipCapsForLibrary(caps).clipsPerVideo >= 10 && VideoAddMenu.clipCapsForLibrary(caps).clipsLeftToday == caps.clipsLeftToday)
    }
}

@Suite struct LibraryKeepTests {
    @Test func theKeepBodyIsTheClipIdAndTheTimeOnlyWhenThereIsOne() throws {
        let a = try JSONSerialization.jsonObject(with: JSONEncoder().encode(KeepRequest.body(clipID: "c1"))) as? [String: Any]
        #expect(a?["clip_id"] as? String == "c1" && a?["taken"] == nil && a?.count == 1)
        let b = try JSONSerialization.jsonObject(with: JSONEncoder().encode(KeepRequest.body(clipID: "c1", taken: "2024-07-14T10:00:00"))) as? [String: Any]
        #expect(b?["taken"] as? String == "2024-07-14T10:00:00")
    }

    @Test func theKeepAnswerDecodesAddedAndDuplicate() throws {
        let r = try json(KeepResult.self, #"{"status":"added","item":{"id":"v9","kind":"video","added":"x","w":1,"h":1,"bytes":1,"duration":4}}"#)
        #expect(r.status == .added && r.item.isVideo && r.item.id == "v9")
        #expect(try json(KeepResult.self, #"{"status":"duplicate","item":{"id":"v9","added":"x","w":1,"h":1,"bytes":1}}"#).status == .duplicate)
    }

    @Test func errorsMapByTheirCodeAndKeepTheOldMeaningElsewhere() {
        func map(_ status: Int, _ body: String, retry: Int? = nil) -> LibraryAPIError { LibraryAPIError.map(status: status, body: Data(body.utf8), retryAfter: retry) }
        #expect(map(402, #"{"code":"library_videos_full","limit_items":10,"used_items":10,"requires_plan":"pro","message":"Full."}"#) == .videosFull(message: "Full.", limitItems: 10, usedItems: 10, requiresPlan: "pro"))
        #expect(map(402, #"{"code":"storage_full","used_bytes":9,"limit_bytes":9}"#) == .storageFull(usedBytes: 9, limitBytes: 9))
        #expect(map(402, "") == .storageFull(usedBytes: 0, limitBytes: 0))
        #expect(map(403, #"{"code":"video_upload_plan","message":"Not in your plan."}"#) == .videoPlan("Not in your plan."))
        #expect(map(403, "") == .unauthorized && map(401, "") == .unauthorized)
        #expect(map(503, #"{"code":"video_upload_paused"}"#) == .videoPaused(nil))
        #expect(map(429, #"{"code":"video_upload_quota"}"#) == .videoQuota(nil))
        #expect(map(429, "", retry: 30) == .rateLimited(retryAfter: 30))
        #expect(map(400, #"{"code":"clip_not_ready"}"#) == .clipNotReady)
        #expect(map(400, #"{"message":"Bad."}"#) == .invalid("Bad."))
        #expect(map(502, #"{"code":"keep_failed"}"#) == .keepFailed)
        #expect(map(404, "") == .notFound && map(409, "") == .conflict && map(413, "") == .tooLarge && map(500, "") == .server && map(502, "") == .server)
    }

    @Test func serverSentencesWinAndFallbacksAreCalm() {
        #expect(LibraryAPIError.videosFull(message: "Your videos are full (10 videos). Pro holds more.", limitItems: 10, usedItems: 10, requiresPlan: nil).message == "Your videos are full (10 videos). Pro holds more.")
        #expect(LibraryAPIError.videosFull(message: nil, limitItems: 10, usedItems: 10, requiresPlan: nil).message.contains("10") || Localization.shared.language == .es)
        #expect(LibraryAPIError.videoPlan("  ").message == tr("mvid.err.plan"))
        #expect(LibraryAPIError.videosFull(message: nil, limitItems: 1, usedItems: 1, requiresPlan: nil).isVideoLimit && !LibraryAPIError.keepFailed.isVideoLimit)
        #expect(LibraryAPIError.keepFailed.canRetry && LibraryAPIError.network.canRetry && !LibraryAPIError.clipNotReady.canRetry && !LibraryAPIError.videosFull(message: nil, limitItems: 1, usedItems: 1, requiresPlan: nil).canRetry)
    }

    @Test func theKeeperKeepsOnceAndTreatsADuplicateAsKept() async throws {
        let api = FakeLibraryAPI.demo(count: 3, videos: 1)
        await api.setVideoStatus(VideoLibraryStatus(limitItems: 10))
        let keeper = await LibraryKeeper(api: api)
        let s = await keeper.keep(clipID: "clip1")
        guard case .kept(let id) = s else { Issue.record("not kept: \(s)"); return }
        let again = await keeper.keep(clipID: "clip1")
        #expect(again == .kept(libraryID: id))
        let keeps = await api.keeps
        #expect(keeps == ["clip1"], "a kept clip is not asked about twice")
        let known = ClipInfo(id: "clip2", status: "ready", kept: true, libraryID: "v77")
        #expect(await keeper.keep(clipID: "clip2", info: known) == .kept(libraryID: "v77"))
        #expect(await api.keeps == ["clip1"], "the server said it is kept already: no call")
        let kept2 = await keeper.isKept("clip2"), kept3 = await keeper.isKept("nope")
        #expect(kept2 && !kept3)
    }

    @Test func aFullLibraryAndAPausedServerAnswerCalmly() async throws {
        let api = FakeLibraryAPI.demo(count: 3, videos: 10)
        let keeper = await LibraryKeeper(api: api)
        let full = await keeper.keep(clipID: "x")
        #expect(full == .failed(.videosFull(message: nil, limitItems: 10, usedItems: 10, requiresPlan: nil)))
        await api.setVideoStatus(VideoLibraryStatus(paused: true, limitItems: 50))
        #expect(await keeper.keep(clipID: "y") == .failed(.videoPaused(nil)))
        await api.setFailNext(.network)
        await api.setVideoStatus(VideoLibraryStatus(limitItems: 50))
        #expect(await keeper.keep(clipID: "z") == .failed(.network))
        #expect(await keeper.keep(clipID: "z") != .keeping)       // a failed keep can be asked again
    }

    @Test func theClipViewKnowsWhenItIsAlreadyInTheLibrary() throws {
        let c = try json(ClipInfo.self, #"{"id":"c1","status":"ready","kept":true,"library_id":"m9"}"#)
        #expect(c.kept && c.libraryID == "m9")
        #expect(try json(ClipInfo.self, #"{"id":"c1","status":"ready","kept":"m9"}"#).libraryID == "m9")
        #expect(try json(ClipInfo.self, #"{"id":"c1","status":"ready"}"#).kept == false)
    }
}

// the stub handler is shared: these run inside CoreTests, which is serialized
extension CoreTests {
    @Test func listSearchAndKeepGoToTheRightPlacesWithAKind() async throws {
        nonisolated(unsafe) var seen: [(method: String, url: URL, body: [String: Any])] = []
        StubProtocol.handler = { req in
            seen.append((req.httpMethod ?? "", req.url!, (try? JSONSerialization.jsonObject(with: req.bodyData ?? Data()) as? [String: Any]) ?? [:]))
            if req.url!.path.hasSuffix("/library/items") && req.httpMethod == "POST" { return (200, Data(#"{"status":"added","item":{"id":"v1","kind":"video","added":"x","w":1,"h":1,"bytes":1,"duration":4}}"#.utf8)) }
            if req.url!.path.hasSuffix("/items/delete") { return (200, Data(#"{"deleted":2,"used_bytes":5}"#.utf8)) }
            if req.url!.path.hasSuffix("/search") { return (200, Data(#"{"understood":{"places":[],"chips":[]},"items":[],"mode":"timeline","counts":{"photo":0,"video":0,"all":0}}"#.utf8)) }
            return (200, Data(#"{"items":[],"counts":{"photo":2,"video":1,"all":3}}"#.utf8))
        }
        let client = LibraryClient(api: APIClient(config: config, auth: FixedAuth(), session: stubSession()))
        let page = try await client.items(limit: 60, cursor: nil, filter: ItemsFilter(kind: .video, counts: true))
        let q = URLComponents(url: seen.last!.url, resolvingAgainstBaseURL: false)?.queryItems ?? []
        #expect(q.first { $0.name == "kind" }?.value == "video" && q.first { $0.name == "counts" }?.value == "1" && page.counts?.all == 3)
        _ = try await client.search(query: "cat", limit: 100, drop: [], cursor: nil)            // the old call asks for All
        #expect(seen.last?.body["kind"] as? String == "all")
        _ = try await client.search(query: "cat", limit: 100, drop: [], cursor: nil, kind: .photo)
        #expect(seen.last?.body["kind"] as? String == "photo")
        let r = try await client.keepClip(clipID: "clip-1", taken: nil)
        #expect(seen.last?.method == "POST" && seen.last?.url.path == "/prod/users/user-1/library/items" && seen.last?.body["clip_id"] as? String == "clip-1" && seen.last?.body["taken"] == nil)
        #expect(r.status == .added && r.item.isVideo)
        _ = try await client.delete(ids: ["a", "v1"])      // photos and videos in ONE list
        #expect(seen.last?.url.path.hasSuffix("/items/delete") == true && seen.last?.body["ids"] as? [String] == ["a", "v1"])
    }

    @Test func theKeepErrorsComeThroughTheClient() async throws {
        let client = LibraryClient(api: APIClient(config: config, auth: FixedAuth(), session: stubSession()))
        StubProtocol.handler = { _ in (402, Data(#"{"code":"library_videos_full","limit_items":10,"used_items":10,"message":"Your videos are full (10 videos). Pro holds more. You can also delete some."}"#.utf8)) }
        await #expect(throws: LibraryAPIError.videosFull(message: "Your videos are full (10 videos). Pro holds more. You can also delete some.", limitItems: 10, usedItems: 10, requiresPlan: nil)) { _ = try await client.keepClip(clipID: "c", taken: nil) }
        StubProtocol.handler = { _ in (403, Data(#"{"code":"video_upload_plan"}"#.utf8)) }
        await #expect(throws: LibraryAPIError.videoPlan(nil)) { _ = try await client.keepClip(clipID: "c", taken: nil) }
        StubProtocol.handler = { _ in (503, Data(#"{"code":"video_upload_paused"}"#.utf8)) }
        await #expect(throws: LibraryAPIError.videoPaused(nil)) { _ = try await client.keepClip(clipID: "c", taken: nil) }
        StubProtocol.handler = { _ in (400, Data(#"{"code":"clip_not_ready"}"#.utf8)) }
        await #expect(throws: LibraryAPIError.clipNotReady) { _ = try await client.keepClip(clipID: "c", taken: nil) }
    }

    @Test func aLibraryVideoGoesToCreateAsLibraryMediaAndTheBriefReadsItToo() async throws {
        nonisolated(unsafe) var body: [String: Any] = [:]
        StubProtocol.handler = { req in body = (try? JSONSerialization.jsonObject(with: req.bodyData ?? Data()) as? [String: Any]) ?? [:]; return (202, Data(#"{"video_id":"abc"}"#.utf8)) }
        let api = APIClient(config: config, auth: FixedAuth(), session: stubSession())
        let items = [LibraryPhoto(id: "p1"), LibraryPhoto(id: "v1", kind: "video", duration: 4), LibraryPhoto(id: "p1")]
        _ = try await api.startGeneration(prompt: "A day out with the family", clientRequestID: "r", libraryMedia: LibraryAttach.mediaIDs(items))
        #expect(body["library_media"] as? [String] == ["p1", "v1"] && body["video_assets"] == nil)
        let brief = try JSONSerialization.jsonObject(with: JSONEncoder().encode(BriefRequest(prompt: "A day out with the family", options: CreateOptions(), mediaCount: 1, libraryMedia: ["p1", "v1"]))) as? [String: Any]
        #expect(brief?["library_media"] as? [String] == ["p1", "v1"])
        let none = try JSONSerialization.jsonObject(with: JSONEncoder().encode(BriefRequest(prompt: "A day out with the family", options: CreateOptions(), mediaCount: 0))) as? [String: Any]
        #expect(none?["library_media"] == nil)
    }
}

@Suite struct VideoLabelsTests {
    private let video = LibraryPhoto(id: "v1", taken: "2024-07-14T10:00:00", w: 1080, h: 1920, kind: "video", duration: 4.0, hasAudio: true, sound: true, descriptionText: "Waves roll onto a beach.")

    @Test func theClockIsMinutesAndSeconds() {
        #expect(DurationFormat.clock(4) == "0:04" && DurationFormat.clock(4.6) == "0:05" && DurationFormat.clock(5) == "0:05" && DurationFormat.clock(0.2) == "0:01" && DurationFormat.clock(65) == "1:05" && DurationFormat.clock(nil) == "0:00")
    }

    @Test func aVideoTileIsReadAsVideoSecondsSoundDateAndWhatItShows() {
        let label = VideoLabels.accessibility(video, calendar: utc())
        #expect(label.hasPrefix("Video, 4 seconds, with sound, ") && label.contains("2024") && label.hasSuffix(". Waves roll onto a beach.") || Localization.shared.language == .es)
        #expect(MediaGrouping.accessibilityLabel(video, calendar: utc()) == label, "the grid asks the same function for every tile")
        var dropped = video; dropped.sound = false
        #expect(VideoLabels.accessibility(dropped, calendar: utc()).contains("sound off") || Localization.shared.language == .es)
        var silent = video; silent.hasAudio = false; silent.sound = false
        let s = VideoLabels.accessibility(silent, calendar: utc())
        #expect(!s.contains("sound") || Localization.shared.language == .es)
        #expect(MediaGrouping.accessibilityLabel(LibraryPhoto(id: "p", taken: "2024-07-14T10:00:00", place: "Phuket"), calendar: utc()).hasPrefix(tr("photo.a11y")))
        spanish { #expect(VideoLabels.accessibility(video, calendar: utc()).hasPrefix("Video, 4 segundos, con sonido")) }
    }

    @Test func theSpeakerMarksMatchAndroidKeptSpeakerDroppedMutedNoneWhenSilent() {
        #expect(VideoLabels.showsSoundMark(video) && !VideoLabels.showsMutedMark(video))
        var dropped = video; dropped.sound = false
        #expect(!VideoLabels.showsSoundMark(dropped) && VideoLabels.showsMutedMark(dropped))
        var silent = video; silent.hasAudio = false; silent.sound = false
        #expect(!VideoLabels.showsSoundMark(silent) && !VideoLabels.showsMutedMark(silent))
        #expect(!VideoLabels.showsSoundMark(LibraryPhoto(id: "p", hasAudio: true, sound: true)))
    }

    @Test func theMutedMarkShowsOnlyWhenTheFileHasSoundThePersonDropped() {
        var v = video; v.sound = false
        #expect(VideoLabels.showsMutedMark(v) && !VideoLabels.showsMutedMark(video))
        v.hasAudio = false
        #expect(!VideoLabels.showsMutedMark(v) && !VideoLabels.showsMutedMark(LibraryPhoto(id: "p", hasAudio: true)))
    }
}

@Suite struct MixedSelectionTests {
    private let mix = [LibraryPhoto(id: "p1"), LibraryPhoto(id: "p2"), LibraryPhoto(id: "p3"), LibraryPhoto(id: "v1", kind: "video"), LibraryPhoto(id: "v2", kind: "video")]

    @Test func selectingAcrossKindsSplitsThem() {
        let s = SelectionKinds.split(mix)
        #expect(s == .init(photos: 3, videos: 2) && s.total == 5 && s.hasVideos)
        #expect(SelectionKinds.split(ids: ["p1", "v1", "gone"], lookup: Dictionary(uniqueKeysWithValues: mix.map { ($0.id, $0) })) == .init(photos: 1, videos: 1))
    }

    @Test func deleteSaysTheNumbersByKindAndAsksOnlyWhenAVideoIsIn() {
        #expect(SelectionKinds.deleteTitle(.init(photos: 3, videos: 1)) == "Delete 3 photos and 1 video?" || Localization.shared.language == .es)
        #expect(SelectionKinds.deleteTitle(.init(photos: 0, videos: 2)) == "Delete 2 videos?" || Localization.shared.language == .es)
        #expect(SelectionKinds.deleteTitle(.init(photos: 1, videos: 0)) == "Delete 1 photo?" || Localization.shared.language == .es)
        spanish { #expect(SelectionKinds.deleteTitle(.init(photos: 3, videos: 1)) == "¿Eliminar 3 fotos y 1 video?") }
        #expect(SelectionKinds.deleteNeedsConfirm(.init(photos: 3, videos: 1)) && !SelectionKinds.deleteNeedsConfirm(.init(photos: 30, videos: 0)))
    }

    @Test func theRoomOfAVideoIsTheClipsThePlanAllows() {
        #expect(VideoRoom.verdict(videos: 0, perVideo: 2) == .none)
        #expect(VideoRoom.verdict(videos: 2, perVideo: 2) == .fits(room: 2))
        #expect(VideoRoom.verdict(videos: 3, perVideo: 2) == .over(room: 2, selected: 3))
        #expect(VideoRoom.verdict(videos: 1, perVideo: 2, attachedClips: 2) == .over(room: 0, selected: 1), "clips already attached from the phone use the room too")
        #expect(VideoRoom.line(.fits(room: 2)) == "2 of your videos fit in a video on this plan." || Localization.shared.language == .es)
        #expect(VideoRoom.line(.fits(room: 1)) == "1 of your videos fits in a video on this plan." || Localization.shared.language == .es)
        #expect(VideoRoom.line(.none) == nil && VideoRoom.line(.over(room: 2, selected: 3)) != nil)
    }

    @Test func theAttachedMixKeepsTheOrderAndTheLimitsOfEachKind() {
        let many = (0..<5).map { LibraryPhoto(id: "p\($0)") } + [LibraryPhoto(id: "v1", kind: "video"), LibraryPhoto(id: "v2", kind: "video"), LibraryPhoto(id: "v3", kind: "video")]
        let kept = LibraryAttach.limited(many, maxPhotos: 3, maxVideos: 2)
        #expect(kept.map(\.id) == ["p0", "p1", "p2", "v1", "v2"])
        #expect(LibraryAttach.mediaIDs([LibraryPhoto(id: "a"), LibraryPhoto(id: "b", kind: "video"), LibraryPhoto(id: "a")]) == ["a", "b"])
        #expect(LibraryAttach.addTitle(.init(photos: 0, videos: 0)) == "Add" || Localization.shared.language == .es)
        #expect(LibraryAttach.addTitle(.init(photos: 3, videos: 1)) == "Add 4 (1 video)" || Localization.shared.language == .es)
        #expect(LibraryAttach.addTitle(.init(photos: 2, videos: 2)) == "Add 4 (2 videos)" || Localization.shared.language == .es)
        #expect(LibraryAttach.addTitle(.init(photos: 4, videos: 0)) == tr("attach.add_dot_n", 4))
    }
}

// MARK: adding a video in Media: the clip pipeline, then keep

private final class ScriptedClipAPI: ClipServing, @unchecked Sendable {
    var duplicate: ClipInfo?
    var statuses: [ClipInfo] = [ClipInfo(id: "c1", status: "analysing"), ClipInfo(id: "c1", status: "ready", duration: 4, trimmed: false, hasAudio: false, audioUsed: false, width: 1080, height: 1920)]
    var looks = 0
    func createSlot(size: Int, contentType: String, useAudio: Bool, sha256: String?) async throws -> ClipSlotAnswer {
        if let duplicate { return .duplicate(duplicate) }
        return .slot(id: "c1", url: URL(string: "https://s3.test/in")!, fields: [:], clipsLeftToday: 2)
    }
    func analyse(id: String) async throws -> ClipInfo { ClipInfo(id: id, status: "analysing") }
    func status(id: String) async throws -> ClipInfo { defer { looks += 1 }; return statuses[min(looks, statuses.count - 1)] }
    func delete(id: String) async throws {}
}
private final class OKUploader: ClipUploading, @unchecked Sendable {
    func upload(file: URL, to url: URL, fields: [String: String], contentType: String, progress: @escaping @Sendable (Double) -> Void) async throws { progress(0.5); progress(1) }
}
private final class SilentMedia: ClipMediaTools, @unchecked Sendable {
    func probe(_ file: URL) async -> ClipProbe? { ClipProbe(duration: 4, hasAudio: false, width: 1080, height: 1920, thumbnail: Data([1])) }
    func trim(_ src: URL, to dst: URL, seconds: Double, keepAudio: Bool) async -> Bool { false }
    func thumbnail(_ file: URL) async -> Data? { Data([9]) }
}
private func clipFile() throws -> URL {
    let dir = FileManager.default.temporaryDirectory.appendingPathComponent("MediaVideo-\(UUID().uuidString)", isDirectory: true)
    try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    let url = dir.appendingPathComponent("a.mp4"); try Data((0..<2048).map { UInt8($0 % 251) }).write(to: url); return url
}
@MainActor private func adder(_ api: any LibraryAPI, clipAPI: ScriptedClipAPI = ScriptedClipAPI()) -> LibraryVideoAdder {
    var timing = ClipTiming(); timing.sleep = { _ in await Task.yield() }
    let clips = ClipsModel(media: SilentMedia(), directory: FileManager.default.temporaryDirectory.appendingPathComponent("clips-\(UUID().uuidString)"), uploader: OKUploader(), timing: timing)
    clips.attach(api: clipAPI); clips.setCaps(VideoAddMenu.clipCapsForLibrary(VideoUploadCapabilities()))
    return LibraryVideoAdder(clips: clips, api: api)
}
@MainActor private func settle(_ a: LibraryVideoAdder, until done: (LibraryVideoAdder) -> Bool) async { for _ in 0..<600 where !done(a) { try? await Task.sleep(for: .milliseconds(5)) } }

@Suite struct AddAVideoToMediaTests {
    @Test @MainActor func aSilentClipGoesUpIsPreparedAndKeptWithoutAQuestion() async throws {
        let lib = FakeLibraryAPI.demo(count: 2, videos: 1)
        let a = adder(lib)
        #expect(a.clips.add(file: try clipFile()))
        await settle(a) { $0.entries.first.map { a.state(of: $0) == .done } ?? false }
        #expect(a.entries.first.map { a.state(of: $0) } == .done)
        #expect(await lib.keeps == ["c1"])
        #expect(a.settleKept().count == 1 && a.entries.isEmpty, "the finished tile hands over to the grid")
        #expect(a.clips.entries.isEmpty)
    }

    @Test @MainActor func aClipThatIsAlreadyInTheLibraryIsDoneWithoutAKeepCall() async throws {
        let lib = FakeLibraryAPI.demo(count: 2, videos: 1)
        let api = ScriptedClipAPI(); api.duplicate = ClipInfo(id: "c9", status: "ready", duration: 4, kept: true, libraryID: "v77")
        let a = adder(lib, clipAPI: api)
        #expect(a.clips.add(file: try clipFile()))
        await settle(a) { $0.entries.first.map { a.state(of: $0) == .done } ?? false }
        #expect(a.entries.first.map { a.state(of: $0) } == .done && a.settleKept() == ["v77"])
        #expect(await lib.keeps.isEmpty)
    }

    @Test @MainActor func aFullLibraryShowsItsOwnSentenceAndNoRetry() async throws {
        let lib = FakeLibraryAPI.demo(count: 2, videos: 10)
        let a = adder(lib)
        #expect(a.clips.add(file: try clipFile()))
        await settle(a) { $0.entries.first.map { a.state(of: $0).isFailed } ?? false }
        guard case .failed(let line, let canRetry, let isLimit)? = a.entries.first.map({ a.state(of: $0) }) else { Issue.record("expected a failed tile"); return }
        #expect(isLimit && !canRetry && line.contains("10"))
        #expect(!a.isBusy)
    }

    @Test @MainActor func aFailedKeepCanBeTriedAgain() async throws {
        let lib = FakeLibraryAPI.demo(count: 2, videos: 1)
        await lib.setFailNext(.keepFailed)
        let a = adder(lib)
        #expect(a.clips.add(file: try clipFile()))
        await settle(a) { $0.entries.first.map { a.state(of: $0).isFailed } ?? false }
        guard case .failed(let line, let canRetry, _)? = a.entries.first.map({ a.state(of: $0) }) else { Issue.record("expected a failed tile"); return }
        #expect(canRetry && line == tr("mvid.err.generic"))
        a.retry(a.entries[0].id)
        await settle(a) { $0.entries.first.map { a.state(of: $0) == .done } ?? false }
        #expect(a.entries.first.map { a.state(of: $0) } == .done && a.settleKept().count == 1)
    }

    @Test func theTileStatesAreOneWordAndCalm() {
        func e(_ phase: ClipPhase) -> ClipEntry { ClipEntry(phase: phase, serverID: "c1") }
        #expect(AddingState.of(e(.uploading(0.4)), keep: nil) == .uploading(0.4))
        for p in [ClipPhase.inspecting, .askSound, .preparing, .queued, .analysing(slow: false), .analysing(slow: true)] { #expect(AddingState.of(e(p), keep: nil) == .preparing) }
        #expect(AddingState.of(e(.ready), keep: nil) == .preparing && AddingState.of(e(.ready), keep: .keeping) == .preparing, "saving into the library is still 'Adding'")
        #expect(AddingState.of(e(.ready), keep: .kept(libraryID: "v1")) == .done)
        #expect(AddingState.of(e(.failed(ClipFailure(.stalled))), keep: nil) == .preparing, "slow is not wrong")
        guard case .failed(let line, let retry, let limit) = AddingState.of(e(.failed(ClipFailure(.prepFailed))), keep: nil) else { Issue.record("expected failed"); return }
        #expect(line == tr("mvid.err.generic") && retry && !limit)
        guard case .failed(_, let r2, let l2) = AddingState.of(e(.failed(ClipFailure(.dailyLimit))), keep: nil) else { Issue.record("expected failed"); return }
        #expect(!r2 && l2)
        #expect(AddingSummary.announcement([.preparing, .uploading(0.2)]) == "Adding 2 videos" || Localization.shared.language == .es)
        #expect(AddingSummary.announcement([.done]) == "Added" || Localization.shared.language == .es)
        #expect(AddingSummary.announcement([]) == nil && AddingSummary.announcement([.failed(line: "x", canRetry: true, isLimit: false)]) == nil)
    }
}

// MARK: the wording gate

/// The processing of a video is never described as a check: no string about videos in My media, in any language of the catalog, says check, scan, verify, safe, safety, review or moderation.
@Suite struct MediaVideoWordingGate {
    private let forbidden = try! NSRegularExpression(pattern: #"\b(check|checks|checking|checked|scan|scanning|scanned|verify|verifying|verified|verif|safe|safely|safety|review|reviewing|reviewed|moderat|compru|revis|escane|segur|analiz|chequ)"#, options: [.caseInsensitive])

    @Test func noVideoStringOfMyMediaSaysCheckScanVerifySafeOrReview() {
        var seen = 0, languages = Set<String>()
        for (key, byLanguage) in LocalizationCatalog.shared.entries where key.hasPrefix("mvid.") || key.hasPrefix("vclip.") {
            for (lang, entry) in byLanguage {
                languages.insert(lang)
                for t in ([entry.value].compactMap { $0 } + Array(entry.plural.values)) {
                    seen += 1; #expect(forbidden.firstMatch(in: t, range: NSRange(t.startIndex..., in: t)) == nil, "\(key) [\(lang)]: \(t)")
                }
            }
        }
        #expect(seen > 150 && languages.isSuperset(of: ["en", "es"]))
    }

    @Test func everyNewVideoKeyIsInBothLanguages() {
        let keys = LocalizationCatalog.shared.entries.filter { $0.key.hasPrefix("mvid.") }
        #expect(keys.count > 60)
        for (key, byLanguage) in keys { #expect(byLanguage["en"] != nil && byLanguage["es"] != nil, "\(key) needs English and Spanish") }
    }

    @Test func theErrorsAndLabelsAPersonCanSeeAreCleanInBothLanguages() {
        let errors: [LibraryAPIError] = [.videosFull(message: nil, limitItems: 10, usedItems: 10, requiresPlan: nil), .videosFull(message: nil, limitItems: 1, usedItems: 1, requiresPlan: nil), .videoPaused(nil), .videoPlan(nil), .videoQuota(nil), .clipNotReady, .keepFailed]
        let video = LibraryPhoto(id: "v", taken: "2024-07-14T10:00:00", kind: "video", duration: 4, hasAudio: true, sound: true, descriptionText: "Waves.")
        func texts() -> [String] {
            errors.map(\.message) + [VideoAddEntry.paused, .explain(.videosFull(limit: 10)), .explain(.storageFull), .explain(.dailyLimit)].compactMap(\.message)
                + [VideoLabels.accessibility(video), SelectionKinds.deleteTitle(.init(photos: 3, videos: 1)), VideoRoom.line(.over(room: 2, selected: 3)) ?? "", AddingSummary.title(count: 2), AddingState.failureLine(ClipFailure(.prepFailed))]
        }
        let both = texts() + Localization.$override.withValue(.es, operation: texts)
        do {
            for t in both { #expect(forbidden.firstMatch(in: t, range: NSRange(t.startIndex..., in: t)) == nil, Comment(rawValue: t)) }
        }
    }
}
