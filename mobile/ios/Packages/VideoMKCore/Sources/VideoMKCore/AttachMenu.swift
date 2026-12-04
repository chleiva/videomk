import Foundation

/// The attach menu on Create (tracker R191, R252, R371): three rows, in plain words. "From your phone" is the system photo picker (the common choice, first, photos AND videos);
/// "Files (photos, videos, presentations)" is the Files picker, the ONE door for a presentation (the photo picker cannot return a PowerPoint or PDF), routed by type (`AttachRoute`);
/// "From VideoMK library" is the person's library (All | Photos | Videos, All first). There is no separate "Presentation to video" entry anywhere.
/// R511 (owner, 4 Dec 2026: "From your phone" and "Files" both read as "my phone"): the rows are named by WHAT they bring: "Photos and videos", "Documents" (with the kinds the
/// server reads under it, shown only where presentations or texts are offered) and "My VideoMK media". Same words on Android and web (docs/ATTACH_MENU_R511.md).
public enum AttachMenu {
    public enum Item: String, CaseIterable, Sendable {
        case fromVideoMK, fromPhone, fromFiles
        public var identifier: String { switch self { case .fromVideoMK: "mediaMenuItem"; case .fromPhone: "photosMenuItem"; case .fromFiles: "filesMenuItem" } }
        public var titleKey: String { switch self { case .fromVideoMK: "create.from_videomk"; case .fromPhone: "create.from_phone"; case .fromFiles: "cx.menu.files" } }
    }
    /// All three, the photo picker first.
    public static let items: [Item] = [.fromPhone, .fromFiles, .fromVideoMK]
    /// R511: "Documents" only where the server reads presentations or texts (it would otherwise promise what is refused after the pick).
    public static func items(documentsOffered: Bool) -> [Item] { documentsOffered ? items : [.fromPhone, .fromVideoMK] }
    /// R511: the line under "Documents": the kinds this server reads. Nil when neither is offered.
    public static func docsHintKey(deck: Bool, docs: Bool) -> String? {
        switch (deck, docs) {
        case (true, true): "cx.menu.docs_all"
        case (true, false): "cx.menu.docs_slides"
        case (false, true): "cx.menu.docs_text"
        case (false, false): nil
        }
    }

    /// What "From your phone" lets the picker offer (R203): photos AND videos together whenever there is room for both, whatever the plan says about video clips. The picker never hides
    /// videos (an images-only picker made people ask "where are the videos?"); a video the plan cannot take is answered after the pick with one plain sentence, and the photos still go in.
    public enum PhoneKinds: Equatable, Sendable { case photosAndVideos, photosOnly, videosOnly, nothing }
    public static func phoneKinds(photoRoom: Int, videoRoom: Int) -> PhoneKinds {
        if videoRoom > 0 && photoRoom > 0 { return .photosAndVideos }
        if videoRoom > 0 { return .videosOnly }
        if photoRoom > 0 { return .photosOnly }
        return .nothing
    }

    /// One picker answer split by what each item is, order kept inside each group.
    public static func split<T>(_ picked: [T], isVideo: (T) -> Bool) -> (photos: [T], videos: [T]) {
        var photos: [T] = [], videos: [T] = []
        for p in picked { if isVideo(p) { videos.append(p) } else { photos.append(p) } }
        return (photos, videos)
    }
}

/// The most videos one new video can use: clips from the phone and videos from the VideoMK library TOGETHER. It mirrors the backend's `vidup.MAX_IDS_PER_VIDEO`
/// (backend/lambdas/common/vidup.py, 6); the server refuses more with "'video_assets' must be a list of at most 6 different clip ids", so both pickers stop here, at pick time.
/// The plan's own `clips_per_video` can be lower and still applies on top.
public enum VideoCap {
    /// R230 (owner, 29 Nov: "the same number in total of photos and videos, any number"): photos and videos share ONE total per video, the account's number from the server
    /// (`PhotoLimits.maxPhotos`). There is no separate cap on videos (it was 6).
    public static var max: Int { PhotoLimits.maxPhotos }
    /// How many more photos or videos fit when `attached` (photos and videos together) are already in the video.
    public static func room(attached: Int) -> Int { Swift.max(0, max - attached) }
    /// "Full: 500 of 500" (the attach menu rows, greyed).
    public static func fullMessage(attached: Int) -> String { tr("cx.menu.full", Swift.min(attached, max), max) }
}

/// What a refused video says. The server's own text for a validation error ("'video_assets' must be a list of at most 6 different clip ids") is never shown: a known one
/// becomes a plain sentence, an unknown machine-shaped one a general sentence, and both say the request can be edited (a resend of the same request would fail the same way,
/// so it is never offered). Words a person can read (a moderation reason) pass through as they are.
public enum RejectText {
    public struct Plain: Equatable, Sendable { public let text: String?; public let editable: Bool }

    public static func plain(_ raw: String?) -> Plain {
        let r = (raw ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if r.isEmpty { return Plain(text: nil, editable: false) }
        if let m = r.range(of: #"'?video_assets'?\s+must be a list of at most (\d+)"#, options: [.regularExpression, .caseInsensitive]) {
            let n = Int(r[m].split(separator: " ").last ?? "") ?? VideoCap.max
            return Plain(text: tr("reject.too_many_videos", n), editable: true)
        }
        let machine = [#"'[a-z_]+'"#, #"\b[a-z]+_[a-z_]+\b"#, #"\bmust be\b"#, #"^\s*[\{\[]"#]
        if machine.contains(where: { r.range(of: $0, options: [.regularExpression, .caseInsensitive]) != nil }) { return Plain(text: tr("reject.edit_generic"), editable: true) }
        return Plain(text: r, editable: false)
    }
}
