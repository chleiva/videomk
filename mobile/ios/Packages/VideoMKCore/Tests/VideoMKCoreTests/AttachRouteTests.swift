import Foundation
import Testing
@testable import VideoMKCore

// R371: ONE attach control. Mirrors frontend attachRoute.test.ts and Android AttachRouteTest.

private func spanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }
private let caps = DeckCapabilities()
private func mime(_ name: String) -> String? {
    switch (name as NSString).pathExtension.lowercased() {
    case "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    case "pdf": "application/pdf"
    case "jpg", "jpeg": "image/jpeg"
    case "mov", "mp4": "video/quicktime"
    default: nil
    }
}
private func plan(_ list: [String], caps c: DeckCapabilities? = caps, attached: Int = 0, deck: Bool = false) -> AttachRoute.Plan<String> {
    AttachRoute.plan(list, caps: c, attached: attached, deckActive: deck, name: { $0 }, mime: mime)
}

@Suite struct AttachRouteTests {
    @Test func aPresentationIsRecognisedByExtensionOrByMimeWhenThereIsNoExtension() {
        #expect(AttachRoute.isDeck(name: "Q3.PPTX", mime: nil, caps: caps))
        #expect(AttachRoute.isDeck(name: "report.pdf", mime: "application/pdf", caps: caps))
        #expect(AttachRoute.isDeck(name: "old.key", mime: nil, caps: caps), "recognised, so the deck flow answers with the export-it-first line")
        #expect(AttachRoute.isDeck(name: "download", mime: "application/pdf", caps: caps))
        #expect(!AttachRoute.isDeck(name: "photo.jpg", mime: "application/pdf", caps: caps), "the extension wins over the MIME type")
        #expect(!AttachRoute.isDeck(name: "clip.mov", mime: "video/quicktime", caps: caps))
        #expect(!AttachRoute.isDeck(name: "Q3.pptx", mime: nil, caps: nil), "no presentations offered: everything is media")
        #expect(!AttachRoute.isDeck(name: "report.pdf", mime: nil, caps: DeckCapabilities(formats: ["pptx"])))
    }

    @Test func picturesAndVideosAreMediaExactlyAsBefore() {
        guard case .media(let f) = plan(["a.jpg", "b.mov"]) else { Issue.record("expected media"); return }
        #expect(f == ["a.jpg", "b.mov"])
        guard case .media(let g) = plan(["a.jpg"], caps: nil, attached: 3) else { Issue.record("expected media"); return }
        #expect(g == ["a.jpg"])
    }

    @Test func aPresentationAloneIsTheDeckFlowAndTheLastOneWins() {
        guard case .deck(let f, let replaced) = plan(["a.pptx"]) else { Issue.record("expected deck"); return }
        #expect(f == "a.pptx" && !replaced)
        guard case .deck(let g, _) = plan(["a.pptx", "b.pdf"]) else { Issue.record("expected deck"); return }
        #expect(g == "b.pdf")
        #expect(AttachRoute.route(["a.pptx", "b.pdf", "c.jpg"], caps: caps, name: { $0 }, mime: mime).extraDecks == 1)
    }

    @Test func aSecondPresentationReplacesTheFirst() {
        guard case .deck(let f, let replaced) = plan(["b.pptx"], deck: true) else { Issue.record("expected deck"); return }
        #expect(f == "b.pptx" && replaced)
    }

    @Test func aPresentationTogetherWithMediaAsksWhichToUse() {
        guard case .ask(let d, let media) = plan(["a.pptx", "x.jpg", "y.mov"]) else { Issue.record("expected ask"); return }
        #expect(d == "a.pptx" && media == ["x.jpg", "y.mov"])
    }

    @Test func aPresentationWhileMediaIsAttachedIsBlocked() {
        guard case .blockedByMedia(let d) = plan(["a.pptx"], attached: 2) else { Issue.record("expected blocked"); return }
        #expect(d == "a.pptx")
    }

    @Test func mixedSelectionWhileSomethingIsAttachedOrADeckIsInPlaceBlocksTheMedia() {
        guard case .deckBlocksMedia(let n) = plan(["a.pptx", "x.jpg"], attached: 1) else { Issue.record("expected deckBlocksMedia"); return }
        #expect(n == 1)
        guard case .deckBlocksMedia(let m) = plan(["a.pptx", "x.jpg", "y.jpg"], deck: true) else { Issue.record("expected deckBlocksMedia"); return }
        #expect(m == 2)
        guard case .deckBlocksMedia(let k) = plan(["x.jpg", "y.mov"], deck: true) else { Issue.record("expected deckBlocksMedia"); return }
        #expect(k == 2, "pictures chosen while a presentation is in place are not added")
    }

    @Test func theStringsReadTheSameAsWebAndAndroidInBothLanguages() {
        #expect(tr("deck.one_mixed") == "A presentation is its own video. You picked it together with photos or videos: which should we use?" || Localization.shared.language == .es)
        #expect(tr("deck.one_use_deck") == "Use the presentation" || Localization.shared.language == .es)
        #expect(tr("deck.one_needs_empty") == "Remove your photos and videos first, or add the presentation on its own." || Localization.shared.language == .es)
        #expect(tr("deck.one_replaced", "X.pptx") == "Replaced your presentation with X.pptx." || Localization.shared.language == .es)
        #expect(tr("deck.one_recognised_a11y", "X.pptx") == "Presentation X.pptx recognised. It becomes its own video." || Localization.shared.language == .es)
        spanish {
            #expect(tr("deck.one_use_media") == "Usar las fotos y videos")
            #expect(tr("create.add_any") == "Agregar fotos, videos o una presentación")
            #expect(tr("deck.one_recognised_a11y", "X.pptx") == "Presentación X.pptx reconocida. Será su propio video.")
        }
    }
}
