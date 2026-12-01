import Foundation

//  R296 (docs/TIMELINE_AND_REPEATS_2026-11-30.md, section 8 and 12; the server's rule is backend `common/timeline.py`): WHEN an item was filmed or shot, as the server wants it.
//
//  Every road that carries a time sends the same small facts, all optional, none ever required:
//    `taken`  the local wall clock "YYYY-MM-DDTHH:MM:SS" of the best source the phone has;
//    `src`    where `taken` came from: `exif`, `gallery` or `name`. A video time read from a container is sent as the LOCAL wall clock, the `tz` that was used and NO `src`: the server reads a stored
//             `src: container` as the container's own UTC time and moves it by `tz` again, which would shift it twice;
//    `tz`     the UTC offset of `taken`, "+02:00": EXIF OffsetTimeOriginal, the offset the phone wrote beside a video's creation date, or the phone's zone at that very instant (daylight saving included).
//  Never used: the file's modified time and the time of sending. The iPhone's pickers hand over the picked file or its bytes (no file name, and no PhotoKit read: the app has no photo-library read grant
//  and never asks for one), so the sources here are EXIF for photos and the QuickTime creation date for videos. Pure code (Foundation only), so every rule is tested without a phone.

/// When a video was filmed, as the slot wants it. `src` is nil for a time read from the container (see above).
public struct VideoWhen: Sendable, Equatable {
    public var taken: String
    public var src: String?
    public var tz: String?
    /// R352: the approximate place the original file carries (rounded to 2 decimals, about 1 km), read from its QuickTime location tag BEFORE any cut. Only when the "use photo locations" switch is on.
    public var lat: Double?
    public var lon: Double?
    public init(taken: String, src: String? = nil, tz: String? = nil, lat: Double? = nil, lon: Double? = nil) { self.taken = taken; self.src = src; self.tz = tz; self.lat = lat; self.lon = lon }
    /// The same time with a place (nil leaves it as it was).
    public func with(place: (lat: Double, lon: Double)?) -> VideoWhen { var w = self; if let place { w.lat = place.lat; w.lon = place.lon }; return w }
}

/// R352: a video's place from its container (QuickTime `com.apple.quicktime.location.ISO6709`, "+41.9028+012.4964+021.000/"). Pure; the file is read in the app target (`RawProbe`).
public enum VideoPlace {
    /// (lat, lon) rounded to 2 decimals, or nil for anything that is not a real fix (garbage, out of range, 0,0).
    public static func parse(iso6709 raw: String?) -> (lat: Double, lon: Double)? {
        guard let t = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !t.isEmpty,
              let re = try? NSRegularExpression(pattern: #"^([+-]\d{1,2}(?:\.\d+)?)([+-]\d{1,3}(?:\.\d+)?)(?:[+-]\d+(?:\.\d+)?)?(?:CRS\w+)?/?$"#),
              let m = re.firstMatch(in: t, range: NSRange(t.startIndex..., in: t)), m.numberOfRanges >= 3,
              let a = Range(m.range(at: 1), in: t), let b = Range(m.range(at: 2), in: t),
              let lat = Double(t[a]), let lon = Double(t[b]),
              (-90.0...90.0).contains(lat), (-180.0...180.0).contains(lon), !(lat == 0 && lon == 0) else { return nil }
        func r(_ v: Double) -> Double { (v * 100).rounded() / 100 }
        return (r(lat), r(lon))
    }
}

public enum CaptureTime {
    public static let srcExif = "exif"

    /// A time before this is an unset clock (1904, 1970, 1980); the same bound the server uses.
    private static let minYear = 2000
    /// More than this far in the future is not a capture time (the server's two days).
    private static let ahead: TimeInterval = 2 * 24 * 3600

    /// "+02:00" from seconds east of UTC (the seconds of a historic zone are cut).
    public static func offsetText(seconds: Int) -> String {
        let m = seconds / 60
        return (m < 0 ? "-" : "+") + String(format: "%02d:%02d", abs(m) / 60, abs(m) % 60)
    }

    /// An offset as the phone or the camera wrote it ("+02:00", "-0330", "+0200", "Z") as "+HH:MM", or nil when it is not a real offset (the EXIF tag is often blank or garbage).
    public static func normalizeOffset(_ raw: String?) -> String? {
        guard let t = raw?.trimmingCharacters(in: .whitespaces), !t.isEmpty else { return nil }
        if t == "Z" { return "+00:00" }
        let chars = Array(t)
        guard let sign = chars.first, sign == "+" || sign == "-" else { return nil }
        let digits = chars.dropFirst().filter { $0 != ":" }
        guard digits.count == 4, digits.allSatisfy({ $0.isASCII && $0.isNumber }), chars.count == 6 || chars.count == 5,
              let h = Int(String(digits.prefix(2))), let mi = Int(String(digits.suffix(2))), h <= 14, mi <= 59, !(h == 14 && mi > 0) else { return nil }
        if chars.count == 6, chars[3] != ":" { return nil }
        return String(format: "%@%02d:%02d", String(sign), h, mi)
    }

    private static func sane(_ date: Date, now: Date) -> Bool {
        var cal = Calendar(identifier: .gregorian); cal.timeZone = TimeZone(secondsFromGMT: 0)!
        return cal.component(.year, from: date) >= minYear && date <= now.addingTimeInterval(ahead)
    }

    private static func text(_ date: Date, offsetSeconds: Int) -> String {
        var cal = Calendar(identifier: .gregorian); cal.timeZone = TimeZone(secondsFromGMT: offsetSeconds)!
        let c = cal.dateComponents([.year, .month, .day, .hour, .minute, .second], from: date)
        return String(format: "%04d-%02d-%02dT%02d:%02d:%02d", c.year!, c.month!, c.day!, c.hour!, c.minute!, c.second!)
    }

    /// An instant as the local wall clock of `zone` AT THAT INSTANT, with the offset that was in force then. Nil for an unset or unbelievable date.
    public static func localOf(_ date: Date?, zone: TimeZone, now: Date) -> (taken: String, tz: String)? {
        guard let date, sane(date, now: now) else { return nil }
        let off = zone.secondsFromGMT(for: date)
        return (text(date, offsetSeconds: off), offsetText(seconds: off))
    }

    /// "2026-07-14T10:12:03+0200" (what the phone writes beside a video: the wall clock where it was filmed and its offset): the first 19 characters ARE the local time and the suffix is the zone.
    /// A text with no offset reads as the wall clock with no zone (`tz` nil). Nil when it is not a believable date.
    public static func wallClock(_ raw: String?, now: Date) -> (taken: String, tz: String?)? {
        guard let s = raw?.trimmingCharacters(in: .whitespaces), s.count >= 19 else { return nil }
        let head = String(s.prefix(19))
        guard let date = parseLocal(head) else { return nil }
        var tail = String(s.dropFirst(19))
        if tail.hasPrefix(".") { tail = String(tail.dropFirst().drop(while: { $0.isNumber })) }      // fractions of a second
        if tail == "Z" { return nil }                                                                // "Z" says UTC: an instant to move to local time, not a wall clock (a phone in London writes +0000)
        let tz: String? = tail.isEmpty ? nil : normalizeOffset(tail)
        if !tail.isEmpty, tz == nil { return nil }                                                   // a suffix that is not an offset: not a date this phone wrote
        // believability: the wall clock read as if it were UTC is at most a day off the bounds
        guard sane(date, now: now) else { return nil }
        return (head, tz)
    }

    private static func parseLocal(_ head: String) -> Date? {
        let p = head.split(whereSeparator: { "-T:".contains($0) }).map(String.init)
        guard p.count == 6, p[0].count == 4, p[1...5].allSatisfy({ $0.count == 2 }), let y = Int(p[0]), let mo = Int(p[1]), let d = Int(p[2]), let h = Int(p[3]), let mi = Int(p[4]), let s = Int(p[5]) else { return nil }
        var cal = Calendar(identifier: .gregorian); cal.timeZone = TimeZone(secondsFromGMT: 0)!
        var c = DateComponents(); c.year = y; c.month = mo; c.day = d; c.hour = h; c.minute = mi; c.second = s
        guard (1...12).contains(mo), (1...31).contains(d), h < 24, mi < 60, s < 60, let date = cal.date(from: c),
              cal.dateComponents([.year, .month, .day], from: date) == DateComponents(year: y, month: mo, day: d) else { return nil }
        return date
    }

    /// "2026-07-14T08:12:03Z" (or with fractions) as the instant it names.
    static func utcInstant(_ raw: String?) -> Date? {
        guard let s = raw?.trimmingCharacters(in: .whitespaces), s.hasSuffix("Z"), s.count >= 20, let d = parseLocal(String(s.prefix(19))) else { return nil }
        return d
    }

    /// A whole video's (or clip's) capture time, best source first: (1) the creation date the phone wrote with its offset (`wallClock`), (2) the container's creation instant (UTC), moved to the local clock
    /// of `zone` at that date. The source is never named (a time from a container); `tz` is the offset the phone wrote or the zone's offset at that instant. Nil when no source has a believable time:
    /// the video then keeps its place in the order attached, and the file's modified time is never a substitute.
    public static func forVideo(creationText: String?, creationInstant: Date?, zone: TimeZone, now: Date) -> VideoWhen? {
        if let w = wallClock(creationText, now: now) { return VideoWhen(taken: w.taken, tz: w.tz) }      // as written; with no offset the time stands with no zone (nothing is guessed)
        // an instant: the creation date the container holds (UTC), or the same read from a "...Z" text
        if let l = localOf(creationInstant ?? utcInstant(creationText), zone: zone, now: now) { return VideoWhen(taken: l.taken, tz: l.tz) }
        return nil
    }
}
