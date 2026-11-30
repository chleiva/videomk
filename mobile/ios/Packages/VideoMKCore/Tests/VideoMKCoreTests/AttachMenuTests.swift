import Foundation
import Testing
@testable import VideoMKCore

// R191: the attach menu on Create is two rows; clips from the phone and videos from the VideoMK library share one cap of 6 (mirrors the backend's MAX_IDS_PER_VIDEO);
// a refused request never shows the server's own validation text.

private func spanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }

private final class NoMedia: ClipMediaTools, @unchecked Sendable {
    func probe(_ file: URL) async -> ClipProbe? { nil }
    func trim(_ src: URL, to dst: URL, seconds: Double, keepAudio: Bool) async -> Bool { false }
    func thumbnail(_ file: URL) async -> Data? { nil }
}

@Suite struct AttachMenuTests {
    @Test func theMenuHasExactlyTwoRowsTheLibraryFirst() {
        #expect(AttachMenu.items == [.fromVideoMK, .fromPhone])
        #expect(Set(AttachMenu.items.map(\.identifier)).count == 2)
    }

    @Test func theTwoRowsReadTheSameInEnglishAndSpanish() {
        #expect(tr("create.from_videomk") == "From VideoMK" || Localization.shared.language == .es)
        #expect(tr("create.from_phone") == "From your phone" || Localization.shared.language == .es)
        spanish {
            #expect(tr("create.from_videomk") == "Desde VideoMK"); #expect(tr("create.from_phone") == "Desde tu teléfono"); #expect(tr("create.library_title") == "Biblioteca de VideoMK")
        }
    }

    @Test func fromYourPhoneAlwaysOffersPhotosAndVideosTogetherWhateverThePlanSaysAboutClips() {
        #expect(AttachMenu.phoneKinds(photoRoom: 50, videoRoom: 2) == .photosAndVideos)
        #expect(AttachMenu.phoneKinds(photoRoom: 50, videoRoom: VideoCap.room(attached: 0)) == .photosAndVideos)   // the room is the one total of photos and videos (R230), never the plan
        #expect(AttachMenu.phoneKinds(photoRoom: 50, videoRoom: 0) == .photosOnly)
        #expect(AttachMenu.phoneKinds(photoRoom: 0, videoRoom: 2) == .videosOnly)
        #expect(AttachMenu.phoneKinds(photoRoom: 0, videoRoom: 0) == .nothing)
        let (photos, videos) = AttachMenu.split(["a", "b.mov", "c", "d.mp4"]) { $0.hasSuffix(".mov") || $0.hasSuffix(".mp4") }
        #expect(photos == ["a", "c"] && videos == ["b.mov", "d.mp4"])
    }

    @Test func aVideoThePlanCannotTakeIsAnsweredInOnePlainSentenceInEnglishAndSpanish() {
        #expect(VideoClipRules.refusal(.hidden, clipsPerVideo: nil) == "Adding videos is not available right now. Photos still work." || Localization.shared.language == .es)
        #expect(VideoClipRules.refusal(.disabled(.paused), clipsPerVideo: 2) == "Adding videos is paused for a while. Photos still work." || Localization.shared.language == .es)
        #expect(VideoClipRules.refusal(.disabled(.requiresPlan, plan: "pro"), clipsPerVideo: 2) == "Available on the Pro plan" || Localization.shared.language == .es)
        spanish { #expect(VideoClipRules.refusal(.hidden, clipsPerVideo: nil) == "Agregar videos no está disponible por ahora. Las fotos siguen funcionando.") }
    }

    /// R230: photos and videos share ONE total per video (the server's number for the account); there is no separate cap on videos (it was 6). The tests of this package run in
    /// parallel, so none of them changes the global limit: they read the default (100) and check the pure rule.
    @Test func photosAndVideosShareOneTotalAndTheCounterSaysNOfMOverBoth() {
        #expect(VideoCap.max == PhotoLimits.maxPhotos && VideoCap.room(attached: 95) == VideoCap.max - 95 && VideoCap.room(attached: VideoCap.max) == 0 && VideoCap.room(attached: VideoCap.max + 40) == 0)
        #expect(VideoCap.counter(attached: 0) == nil)
        #expect(VideoCap.perVideo(plan: 10_000) == VideoCap.max && VideoCap.perVideo(plan: 2) == 2)
        if Localization.shared.language == .en {
            #expect(VideoCap.counter(attached: 84) == "84 of \(VideoCap.max) photos and videos"); #expect(VideoCap.message() == "Up to \(VideoCap.max) photos and videos in one video. Remove one to add another.")
        }
        spanish { #expect(VideoCap.counter(attached: 84) == "84 de \(VideoCap.max) fotos y videos"); #expect(VideoCap.message() == "Hasta \(VideoCap.max) fotos y videos en un video. Quita uno para agregar otro.") }
    }

    @MainActor @Test func clipsAndLibraryVideosShareTheCapAtPickTime() {
        let m = ClipsModel(media: NoMedia(), directory: FileManager.default.temporaryDirectory.appendingPathComponent("clips-\(UUID().uuidString)"))
        m.setCaps(VideoUploadCapabilities(clipsPerDay: 0, clipsLeftToday: 100, clipsPerVideo: 10))
        #expect(m.allowance == 10)                // R230: no separate cap of 6 videos: the plan's total is the limit
        m.libraryVideos = 5
        #expect(m.allowance == 5)
        m.photosAttached = 3                      // photos share the same total
        #expect(m.allowance == 2)
        #expect(m.reserve(3).count == 2)          // five library videos and three photos in: only two more clips are taken, the rest are left out
        #expect(m.allowance == 0 && m.reserve(1).isEmpty)
        m.libraryVideos = 0; m.photosAttached = 0; #expect(m.allowance == 8)
    }

    @Test func theServersValidationSentenceBecomesAPlainOneAndTheCardOffersEdit() {
        let raw = "'video_assets' must be a list of at most 6 different clip ids"
        let p = RejectText.plain(raw)
        #expect(p.editable)
        #expect(!(p.text ?? "").contains("video_assets") && !(p.text ?? "").contains("'"))
        if Localization.shared.language == .en { #expect(p.text == "A video can use up to 6 photos and videos together. Remove some and send it again.") }
        let other = RejectText.plain("'dictation_ids' must be a list of at most 20 dictation ids")
        #expect(other.editable && !(other.text ?? "").contains("dictation_ids"))
        #expect(RejectText.plain("invalid_request: bad field").editable)
        let human = RejectText.plain("This request is not something we can make a video about.")
        #expect(human.text == "This request is not something we can make a video about." && !human.editable)
        #expect(RejectText.plain(nil) == RejectText.Plain(text: nil, editable: false))
        spanish { #expect(RejectText.plain(raw).text == "Un video puede usar hasta 6 fotos y videos juntos. Quita algunos y envíalo de nuevo."); #expect(tr("reject.edit_send") == "Editar y enviar de nuevo") }
    }
}
