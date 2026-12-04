import Foundation
import Testing
@testable import VideoMKCore

// R191/R252: the attach menu on Create is three rows (phone, Files, VideoMK library), the phone first; photos and videos from the phone and from the VideoMK library share ONE total (the server's number, 500 at most);
// a refused request never shows the server's own validation text.

private func spanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }

private final class NoMedia: ClipMediaTools, @unchecked Sendable {
    func probe(_ file: URL) async -> ClipProbe? { nil }
    func trim(_ src: URL, to dst: URL, seconds: Double, keepAudio: Bool) async -> Bool { false }
    func thumbnail(_ file: URL) async -> Data? { nil }
}

@Suite struct AttachMenuTests {
    @Test func theMenuHasExactlyThreeRowsThePhoneFirstAndFilesIsTheDoorForAPresentation() {
        #expect(AttachMenu.items == [.fromPhone, .fromFiles, .fromVideoMK])
        #expect(Set(AttachMenu.items.map(\.identifier)).count == 3)
        #expect(AttachMenu.Item.fromFiles.identifier == "filesMenuItem")
        #expect(tr("cx.menu.files") == "Documents" || Localization.shared.language == .es)
        spanish { #expect(tr("cx.menu.files") == "Documentos") }
    }

    /// R511 (owner, 4 Dec 2026): the rows are named by what they bring, never "phone" or "files"; the library sheet carries the row's name.
    @Test func theRowsAreNamedByWhatTheyBringInEnglishAndSpanish() {
        spanish {
            #expect(tr("create.from_videomk") == "Mi biblioteca de VideoMK"); #expect(tr("create.from_phone") == "Fotos y videos"); #expect(tr("create.library_title") == "Mi biblioteca de VideoMK")
            #expect(tr("create.add_any") == "Agregar fotos, videos o documentos")
        }
        Localization.$override.withValue(.en) {
            #expect(tr("create.from_videomk") == "My VideoMK media"); #expect(tr("create.from_phone") == "Photos and videos"); #expect(tr("create.library_title") == "My VideoMK media")
            #expect(tr("create.add_any") == "Add photos, videos or documents")
        }
        for lang in [AppLanguage.en, .es] {
            Localization.$override.withValue(lang) {
                for item in AttachMenu.items {
                    let t = tr(item.titleKey).lowercased()
                    #expect(t.count <= 24, "\(t) is short")
                    #expect(!["phone", "teléfono", "files", "archivos", "from ", "desde "].contains { t.contains($0) }, "\(t)")
                }
            }
        }
    }

    @Test func documentsIsShownOnlyWhereOfferedAndItsLineNamesTheKindsTheServerReads() {
        #expect(AttachMenu.items(documentsOffered: true) == [.fromPhone, .fromFiles, .fromVideoMK])
        #expect(AttachMenu.items(documentsOffered: false) == [.fromPhone, .fromVideoMK])
        #expect(AttachMenu.docsHintKey(deck: true, docs: true) == "cx.menu.docs_all")
        #expect(AttachMenu.docsHintKey(deck: true, docs: false) == "cx.menu.docs_slides")
        #expect(AttachMenu.docsHintKey(deck: false, docs: true) == "cx.menu.docs_text")
        #expect(AttachMenu.docsHintKey(deck: false, docs: false) == nil)
        Localization.$override.withValue(.en) {
            #expect(tr("cx.menu.docs_all") == "PowerPoint, PDF, Word, text" && tr("cx.menu.docs_slides") == "PowerPoint, PDF" && tr("cx.menu.docs_text") == "PDF, Word, text")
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
        #expect(VideoClipRules.refusal(.hidden) == "Adding videos is not available right now. Photos still work." || Localization.shared.language == .es)
        #expect(VideoClipRules.refusal(.disabled(.paused)) == "Adding videos is paused for a while. Photos still work." || Localization.shared.language == .es)
        #expect(VideoClipRules.refusal(.disabled(.requiresPlan, plan: "pro")) == "Available on the Pro plan" || Localization.shared.language == .es)
        spanish { #expect(VideoClipRules.refusal(.hidden) == "Agregar videos no está disponible por ahora. Las fotos siguen funcionando.") }
    }

    /// R230: photos and videos share ONE total per video (the server's number for the account); there is no separate cap on videos (it was 6). The tests of this package run in
    /// parallel, so none of them changes the global limit: they read the default (100) and check the pure rule.
    @Test func photosAndVideosShareOneTotalAndTheCounterSaysNOfMOverBoth() {
        #expect(VideoCap.max == PhotoLimits.maxPhotos && VideoCap.room(attached: 95) == VideoCap.max - 95 && VideoCap.room(attached: VideoCap.max) == 0 && VideoCap.room(attached: VideoCap.max + 40) == 0)
        if Localization.shared.language == .en { #expect(VideoCap.fullMessage(attached: VideoCap.max) == "Full: \(VideoCap.max) of \(VideoCap.max)") }
        spanish { #expect(VideoCap.fullMessage(attached: VideoCap.max) == "Lleno: \(VideoCap.max) de \(VideoCap.max)") }
    }

    @MainActor @Test func clipsAndLibraryVideosShareTheCapAtPickTime() {
        let m = ClipsModel(media: NoMedia(), directory: FileManager.default.temporaryDirectory.appendingPathComponent("clips-\(UUID().uuidString)"))
        m.setCaps(VideoUploadCapabilities(clipsPerDay: 0, clipsLeftToday: 100, clipsPerVideo: 10))
        #expect(m.allowance == VideoCap.max, "R252: no cap on videos: the one total of photos and videos is the limit, whatever clips_per_video says")
        m.libraryVideos = 5
        #expect(m.allowance == VideoCap.max - 5)
        m.photosAttached = VideoCap.max - 7       // photos share the same total
        #expect(m.allowance == 2)
        #expect(m.reserve(3).count == 2)          // the total is nearly full: only two more videos are taken, the rest are left out
        #expect(m.allowance == 0 && m.reserve(1).isEmpty)
        m.libraryVideos = 0; m.photosAttached = 0; #expect(m.allowance == VideoCap.max - 2)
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
