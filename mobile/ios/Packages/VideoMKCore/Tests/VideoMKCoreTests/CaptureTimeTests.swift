import CoreGraphics
import Foundation
import ImageIO
import Testing
import UniformTypeIdentifiers
@testable import VideoMKCore

// R296 (app side, iPhone): the capture time the phone sends. Pure: the order of the sources, the zone AT THAT INSTANT (a summer date and a winter date of a zone with daylight saving), the creation date
// the phone writes with its offset, "Z" texts, missing and absurd data, the request bodies, and the saved forms an older build can still read. USD 0, no phone.

private let madrid = TimeZone(identifier: "Europe/Madrid")!
private let now = ISO8601DateFormatter().date(from: "2026-12-01T12:00:00Z")!
private func at(_ iso: String) -> Date { ISO8601DateFormatter().date(from: iso)! }
private func json(_ e: some Encodable) throws -> [String: Any] { try JSONSerialization.jsonObject(with: JSONEncoder().encode(e)) as? [String: Any] ?? [:] }

@Suite struct CaptureTimeZoneTests {
    @Test func anInstantBecomesTheLocalClockWithTheOffsetOfThatMoment() {
        #expect(CaptureTime.localOf(at("2026-07-15T07:30:00Z"), zone: madrid, now: now)! == (taken: "2026-07-15T09:30:00", tz: "+02:00"))      // CEST
        #expect(CaptureTime.localOf(at("2026-01-15T07:30:00Z"), zone: madrid, now: now)! == (taken: "2026-01-15T08:30:00", tz: "+01:00"))      // CET
        // the night the clocks change (29 Mar 2026, 01:00 UTC)
        #expect(CaptureTime.localOf(at("2026-03-29T00:30:00Z"), zone: madrid, now: now)! == (taken: "2026-03-29T01:30:00", tz: "+01:00"))
        #expect(CaptureTime.localOf(at("2026-03-29T01:30:00Z"), zone: madrid, now: now)! == (taken: "2026-03-29T03:30:00", tz: "+02:00"))
        #expect(CaptureTime.localOf(at("2026-07-15T07:30:00Z"), zone: TimeZone(identifier: "America/New_York")!, now: now)! == (taken: "2026-07-15T03:30:00", tz: "-04:00"))
        #expect(CaptureTime.localOf(at("2026-07-15T07:30:00Z"), zone: TimeZone(identifier: "Asia/Kolkata")!, now: now)! == (taken: "2026-07-15T13:00:00", tz: "+05:30"))
    }

    @Test func absurdInstantsAreNotCaptureTimes() {
        #expect(CaptureTime.localOf(nil, zone: madrid, now: now) == nil)
        #expect(CaptureTime.localOf(at("1999-12-31T23:59:59Z"), zone: madrid, now: now) == nil)      // an unset clock
        #expect(CaptureTime.localOf(Date(timeIntervalSince1970: 0), zone: madrid, now: now) == nil)
        #expect(CaptureTime.localOf(at("2026-12-10T00:00:00Z"), zone: madrid, now: now) == nil)      // more than two days ahead
        #expect(CaptureTime.localOf(at("2026-12-02T12:00:00Z"), zone: madrid, now: now)! == (taken: "2026-12-02T13:00:00", tz: "+01:00"))
    }

    @Test func offsetsAreNormalisedAndJunkIsDropped() {
        #expect(CaptureTime.normalizeOffset("+02:00") == "+02:00"); #expect(CaptureTime.normalizeOffset("-0330") == "-03:30"); #expect(CaptureTime.normalizeOffset("+0200") == "+02:00")
        #expect(CaptureTime.normalizeOffset("Z") == "+00:00"); #expect(CaptureTime.normalizeOffset(" +05:30 ") == "+05:30"); #expect(CaptureTime.normalizeOffset("+14:00") == "+14:00")
        for bad in ["", "   ", "garbage", "+15:00", "+02:75", "+2:00", "+0:200", "0200", "+02"] { #expect(CaptureTime.normalizeOffset(bad) == nil) }
        #expect(CaptureTime.normalizeOffset(nil) == nil)
        #expect(CaptureTime.offsetText(seconds: 3600) == "+01:00"); #expect(CaptureTime.offsetText(seconds: -4 * 3600) == "-04:00"); #expect(CaptureTime.offsetText(seconds: 19800) == "+05:30")
    }
}

@Suite struct CaptureTimeVideoTests {
    @Test func theCreationDateTheIPhoneWritesKeepsItsOffset() {
        // "2026-07-14T10:12:03+0200": the first 19 characters ARE the local time and the suffix is the zone (it used to be cut off)
        #expect(CaptureTime.wallClock("2026-07-14T10:12:03+0200", now: now)! == (taken: "2026-07-14T10:12:03", tz: "+02:00"))
        #expect(CaptureTime.wallClock("2026-07-14T10:12:03+02:00", now: now)! == (taken: "2026-07-14T10:12:03", tz: "+02:00"))
        #expect(CaptureTime.wallClock("2026-01-14T10:12:03-0500", now: now)! == (taken: "2026-01-14T10:12:03", tz: "-05:00"))
        #expect(CaptureTime.wallClock("2026-07-14T10:12:03.000+0200", now: now)! == (taken: "2026-07-14T10:12:03", tz: "+02:00"))      // fractions of a second
        #expect(CaptureTime.wallClock("2026-01-14T10:12:03+0000", now: now)! == (taken: "2026-01-14T10:12:03", tz: "+00:00"))      // a phone in London writes +0000: that IS the local time
        #expect(CaptureTime.wallClock("2026-07-14T10:12:03", now: now)! == (taken: "2026-07-14T10:12:03", tz: nil))                  // no offset: the time stands, no zone is guessed
        #expect(CaptureTime.wallClock("2026-07-14T08:12:03Z", now: now) == nil)                                                       // "Z" is an instant, not a wall clock
        for bad in ["", "garbage", "2026-13-14T10:12:03+0200", "2026-02-31T10:12:03+0200", "1904-01-01T00:00:00+0000", "2030-01-01T00:00:00+0000", "2026-07-14T10:12:03 junk", "2026-07-14"] { #expect(CaptureTime.wallClock(bad, now: now) == nil) }
        #expect(CaptureTime.wallClock(nil, now: now) == nil)
    }

    @Test func aVideoTakesTheWrittenWallClockFirstThenTheInstantMovedToLocalTimeThenNothing() {
        // the phone's own text wins over the instant
        #expect(CaptureTime.forVideo(creationText: "2026-07-14T10:12:03+0200", creationInstant: at("2026-01-01T00:00:00Z"), zone: madrid, now: now) == VideoWhen(taken: "2026-07-14T10:12:03", tz: "+02:00"))
        // a "Z" text, or a bare instant: UTC moved to the local clock of the phone's zone AT THAT DATE; the source is never named (a time from a container)
        #expect(CaptureTime.forVideo(creationText: "2026-07-15T07:30:00Z", creationInstant: nil, zone: madrid, now: now) == VideoWhen(taken: "2026-07-15T09:30:00", tz: "+02:00"))
        #expect(CaptureTime.forVideo(creationText: "2026-01-15T07:30:00.000Z", creationInstant: nil, zone: madrid, now: now) == VideoWhen(taken: "2026-01-15T08:30:00", tz: "+01:00"))
        #expect(CaptureTime.forVideo(creationText: nil, creationInstant: at("2026-07-15T07:30:00Z"), zone: madrid, now: now) == VideoWhen(taken: "2026-07-15T09:30:00", tz: "+02:00"))
        #expect(CaptureTime.forVideo(creationText: "2026-07-15T07:30:00Z", creationInstant: at("2026-07-15T07:30:00Z"), zone: madrid, now: now)?.src == nil)
        // a wall clock with no offset stands as written, with no zone
        #expect(CaptureTime.forVideo(creationText: "2026-07-14T10:12:03", creationInstant: at("2026-07-14T08:12:03Z"), zone: madrid, now: now) == VideoWhen(taken: "2026-07-14T10:12:03"))
        // nothing believable: no time at all (never the modified time, never now)
        #expect(CaptureTime.forVideo(creationText: nil, creationInstant: nil, zone: madrid, now: now) == nil)
        #expect(CaptureTime.forVideo(creationText: "1904-01-01T00:00:00Z", creationInstant: at("1904-01-01T00:00:00Z"), zone: madrid, now: now) == nil)
        #expect(CaptureTime.forVideo(creationText: "garbage", creationInstant: nil, zone: madrid, now: now) == nil)
    }
}

@Suite struct CaptureTimeBodyTests {
    @Test func photoMetaSaysExifAndTheZoneOnlyWithATime() {
        #expect(PhotoMeta(taken: "2026-07-15T09:30:00", lat: 48.86, lon: 2.29, src: "exif", tz: "+02:00").json as NSDictionary == ["taken": "2026-07-15T09:30:00", "src": "exif", "tz": "+02:00", "lat": 48.86, "lon": 2.29] as NSDictionary)
        #expect(PhotoMeta(taken: "2025-01-02T03:04:05").json as NSDictionary == ["taken": "2025-01-02T03:04:05"] as NSDictionary)      // the old shape, key for key
        #expect(PhotoMeta(lat: 1, lon: 2, src: "exif", tz: "+02:00").json as NSDictionary == ["lat": 1.0, "lon": 2.0] as NSDictionary)      // a zone with no time says nothing
    }

    @Test func theWholeVideoSlotCarriesTimeZoneAndSource() throws {
        let full = try json(RawInit(sizeBytes: 5, contentType: "video/mp4", sha256: "ab", taken: "2026-07-15T09:30:00", tz: "+02:00"))
        #expect(full as NSDictionary == ["size_bytes": 5, "content_type": "video/mp4", "sha256": "ab", "taken": "2026-07-15T09:30:00", "tz": "+02:00"] as NSDictionary)      // a container time: no src
        let named = try json(RawInit(sizeBytes: 5, contentType: "video/mp4", taken: "2026-11-30T12:00:00", src: "name"))
        #expect(named["src"] as? String == "name" && named["tz"] == nil)
        let none = try json(RawInit(sizeBytes: 5, contentType: "video/mp4", src: "exif", tz: "+02:00"))
        #expect(none as NSDictionary == ["size_bytes": 5, "content_type": "video/mp4"] as NSDictionary)      // no time: neither a source nor a zone
        let body = RawRequests.initBody([RawInit(sizeBytes: 5, contentType: "video/mp4", taken: "2026-07-15T09:30:00", tz: "+02:00"), RawInit(sizeBytes: 6, contentType: "video/quicktime")])["items"] as? [[String: Any]]
        #expect(body?[0] as NSDictionary? == ["size_bytes": 5, "content_type": "video/mp4", "taken": "2026-07-15T09:30:00", "tz": "+02:00"] as NSDictionary)
        #expect(body?[1] as NSDictionary? == ["size_bytes": 6, "content_type": "video/quicktime"] as NSDictionary)
    }

    @Test func theClipSlotCarriesTheTimeOfTheOriginal() {
        let b = VideoClipRules.createBody(size: 10, contentType: "video/mp4", useAudio: false, sha256: "aa", filmed: VideoWhen(taken: "2026-07-15T09:30:00", tz: "+02:00"))
        #expect(b as NSDictionary == ["size_bytes": 10, "content_type": "video/mp4", "use_audio": false, "sha256": "aa", "taken": "2026-07-15T09:30:00", "tz": "+02:00"] as NSDictionary)
        #expect(VideoClipRules.createBody(size: 10, contentType: "video/mp4", useAudio: true, sha256: nil) as NSDictionary == ["size_bytes": 10, "content_type": "video/mp4", "use_audio": true] as NSDictionary)      // the old shape
    }

    @Test func theMyMediaPhotoSlotCarriesTheSameFacts() throws {
        #expect(try json(UploadRequestItem(size: 10, sha256: "aa", taken: "2026-07-15T09:30:00", lat: nil, lon: nil, src: "exif", tz: "+02:00")) as NSDictionary == ["size": 10, "sha256": "aa", "taken": "2026-07-15T09:30:00", "src": "exif", "tz": "+02:00"] as NSDictionary)
        #expect(try json(UploadRequestItem(size: 10, sha256: "aa", taken: "2025-01-02T03:04:05")) as NSDictionary == ["size": 10, "sha256": "aa", "taken": "2025-01-02T03:04:05"] as NSDictionary)      // the old shape
    }
}

@Suite struct CaptureTimeSavedFormsTests {
    @Test func aSavedWholeVideoKeepsItsFactsAndAnOldOneStillReads() throws {
        let item = RawItem(file: "a.mov", size: 10, mime: "video/quicktime", taken: "2026-07-15T09:30:00", src: nil, tz: "+02:00")
        let back = try JSONDecoder().decode(RawItem.self, from: JSONEncoder().encode(item))
        #expect(back.taken == "2026-07-15T09:30:00" && back.tz == "+02:00" && back.src == nil)
        #expect(back.toInit() == RawInit(sizeBytes: 10, contentType: "video/quicktime", taken: "2026-07-15T09:30:00", tz: "+02:00"))
        let old = try JSONDecoder().decode(RawItem.self, from: Data(#"{"id":"i","file":"a.mov","size":10,"mime":"video/mp4","taken":"2025-01-02T03:04:05"}"#.utf8))
        #expect(old.taken == "2025-01-02T03:04:05" && old.src == nil && old.tz == nil)
        let keys = Set((try JSONSerialization.jsonObject(with: JSONEncoder().encode(RawItem(file: "a.mov", size: 1, mime: "video/mp4", taken: "2026-07-15T09:30:00"))) as? [String: Any] ?? [:]).keys)
        let newKeys = Set((try JSONSerialization.jsonObject(with: JSONEncoder().encode(item)) as? [String: Any] ?? [:]).keys)
        #expect(newKeys.subtracting(keys) == ["tz"])      // an older build reads the new file: only an optional key is new
    }

    @Test func aQueuedMyMediaPhotoAndASavedCreateRequestKeepTheirFacts() throws {
        let q = QueueItem(id: "i", file: "i.jpg", size: 10, sha256: "aa", taken: "2026-07-15T09:30:00", state: .queued, src: "exif", tz: "+02:00")
        let back = try JSONDecoder().decode(QueueItem.self, from: JSONEncoder().encode(q))
        #expect(back.src == "exif" && back.tz == "+02:00")
        let old = try JSONDecoder().decode(QueueItem.self, from: Data(#"{"id":"i","file":"i.jpg","size":10,"sha256":"aa","taken":"2025-01-02T03:04:05","lat":1.0,"lon":2.0,"state":"queued"}"#.utf8))
        #expect(old.taken == "2025-01-02T03:04:05" && old.src == nil && old.tz == nil)
        let f = QueuedFile(ref: "r/p0.jpg", taken: "2026-07-15T09:30:00", src: "exif", tz: "+02:00")
        #expect(f.meta == PhotoMeta(taken: "2026-07-15T09:30:00", src: "exif", tz: "+02:00"))
        let oldFile = try JSONDecoder().decode(QueuedFile.self, from: Data(#"{"ref":"r/p0.jpg","taken":"2025-01-02T03:04:05","lat":1.0,"lon":2.0}"#.utf8))
        #expect(oldFile.meta == PhotoMeta(taken: "2025-01-02T03:04:05", lat: 1.0, lon: 2.0))
    }

    @Test func theDatesSwitchCoversTheExifFactsAndTheZoneIsReadFromTheFile() throws {
        let jpeg = taggedJPEG(date: "2026:07:15 09:30:00", offset: "+02:00")
        let m = try #require(PhotoMetaReader.read(from: jpeg, dates: true, locations: true))
        #expect(m.taken == "2026-07-15T09:30:00" && m.src == "exif")
        #expect(m.tz == "+02:00")      // OffsetTimeOriginal, written and read back through ImageIO
        #expect(PhotoMetaReader.read(from: jpeg, dates: false, locations: true) == nil)
    }
}

private func taggedJPEG(date: String, offset: String) -> Data {
    let ctx = CGContext(data: nil, width: 40, height: 30, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    ctx.setFillColor(CGColor(red: 0.2, green: 0.5, blue: 0.8, alpha: 1)); ctx.fill(CGRect(x: 0, y: 0, width: 40, height: 30))
    let out = NSMutableData()
    let dest = CGImageDestinationCreateWithData(out, UTType.jpeg.identifier as CFString, 1, nil)!
    let exif: [CFString: Any] = [kCGImagePropertyExifDateTimeOriginal: date, "OffsetTimeOriginal" as CFString: offset]
    CGImageDestinationAddImage(dest, ctx.makeImage()!, [kCGImagePropertyExifDictionary: exif] as CFDictionary)
    precondition(CGImageDestinationFinalize(dest))
    return out as Data
}

/// R352: a video's place. Invented coordinates only (Rome and Zermatt).
@Suite struct VideoPlaceTests {
    @Test func theIPhoneLocationTagIsReadAndRoundedToAboutOneKilometre() {
        let rome = VideoPlace.parse(iso6709: "+41.9028+012.4964+021.000/")!
        #expect(rome.lat == 41.9 && rome.lon == 12.5)
        let zermatt = VideoPlace.parse(iso6709: "+46.0207+007.7491/")!
        #expect(zermatt.lat == 46.02 && zermatt.lon == 7.75)
        let sydney = VideoPlace.parse(iso6709: "-33.8688+151.2093/")!
        #expect(sydney.lat == -33.87 && sydney.lon == 151.21)
    }
    @Test func notAFixIsNoPlace() {
        for bad in [nil, "", "garbage", "+91.0000+010.0000/", "+00.0000+000.0000/", "+41.9028"] { #expect(VideoPlace.parse(iso6709: bad) == nil) }
    }
    @Test func theSlotsCarryThePlaceOnlyWhenThereIsOne() throws {
        let w = VideoWhen(taken: "2026-07-15T09:30:00", tz: "+02:00").with(place: (41.9, 12.5))
        let b = VideoClipRules.createBody(size: 10, contentType: "video/mp4", useAudio: false, sha256: "aa", filmed: w)
        #expect(b["lat"] as? Double == 41.9 && b["lon"] as? Double == 12.5 && b["taken"] as? String == "2026-07-15T09:30:00")
        #expect(VideoClipRules.createBody(size: 10, contentType: "video/mp4", useAudio: false, sha256: "aa", filmed: VideoWhen(taken: "2026-07-15T09:30:00"))["lat"] == nil)
        let body = RawRequests.initBody([RawInit(sizeBytes: 10, contentType: "video/mp4", taken: "2026-07-15T09:30:00", lat: 41.9, lon: 12.5)])
        let item = (body["items"] as! [[String: Any]])[0]
        #expect(item["lat"] as? Double == 41.9 && item["lon"] as? Double == 12.5)
        let none = (RawRequests.initBody([RawInit(sizeBytes: 10, contentType: "video/mp4")])["items"] as! [[String: Any]])[0]
        #expect(none["lat"] == nil)      // no place, nothing sent (the switch off = the app never read it)
        // the queue keeps it across a restart
        let saved = try JSONEncoder().encode(RawItem(file: "a.mov", size: 10, mime: "video/quicktime", taken: "2026-07-15T09:30:00", lat: 41.9, lon: 12.5))
        let back = try JSONDecoder().decode(RawItem.self, from: saved)
        #expect(back.lat == 41.9 && back.lon == 12.5)
    }
}
