import Foundation
import Testing
@testable import VideoMKCore

// R252: guards of the owner's requirement (30 Nov 2026): Create is ONE flow; never the word summary or summarize; no 5-second world; no upload confirmation; no per-video cap. They read the string catalog
// (English and Spanish) and the sources, so the mode cannot come back by accident (Android twin: StringsGuardTest).

private func catalogTexts() -> [(key: String, lang: String, text: String)] {
    var out: [(String, String, String)] = []
    for (key, byLang) in LocalizationCatalog.shared.entries {
        for (lang, e) in byLang {
            if let v = e.value { out.append((key, lang, v)) }
            for (_, v) in e.plural { out.append((key, lang, v)) }
        }
    }
    return out
}

/// `mobile/ios` of this checkout, found from this file.
private var iosRoot: URL { URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent() }
private func source(_ relative: String) -> String? { try? String(contentsOf: iosRoot.appendingPathComponent(relative), encoding: .utf8) }

@Suite struct OneFlowGuardTests {
    @Test func noUserVisibleStringSaysSummaryOrSummarizeInEnglishOrSpanish() {
        let texts = catalogTexts()
        #expect(texts.count > 1500, "the catalog was read")
        let bad = texts.filter { t in
            let l = t.text.lowercased()
            return t.lang == "en" ? l.contains("summar") : (l.contains("resumen") || l.contains("resumir") || l.contains("resumid") || l.contains("resumiendo"))
        }
        #expect(bad.isEmpty, "\(bad.map { "\($0.key) [\($0.lang)]: \($0.text)" })")
    }

    @Test func noStringTalksAboutTheFiveSecondWorldOrAnUploadQuestionOrAPhotosAreNotUsedNotice() {
        let patterns = [#"\b5 ?s\b"#, #"\b5 seconds\b"#, #"first 5"#, #"5 segundos"#, #"primeros 5"#, #"upload this video"#, #"nothing is charged until"#, #"are not used when"#, #"short copy"#]
        let hits = catalogTexts().filter { t in patterns.contains { t.text.range(of: $0, options: [.regularExpression, .caseInsensitive]) != nil } }
        #expect(hits.isEmpty, "\(hits.map { "\($0.key) [\($0.lang)]: \($0.text)" })")
        let gone = ["vclip.sheet.title", "vclip.sheet.keep", "vclip.sheet.none", "vclip.notice.first", "vclip.notice.longer", "vclip.privacy", "vclip.chip.first5", "vclip.chip.5s", "vclip.status.trimmed", "vclip.status.dropped",
                    "mvid.pick.title", "mvid.pick.note", "mvid.prep.change", "mvid.advice.title.one", "mvid.advice.title.n", "mvid.advice.mobile", "mvid.advice.wifi", "mvid.advice.now", "mvid.advice.add", "mvid.advice.cancel",
                    "vcap.counter", "vcap.full", "vclip.reason.full", "vclip.wait_to_create"]
        #expect(gone.allSatisfy { LocalizationCatalog.shared.entries[$0] == nil }, "the keys of the removed world are gone: \(gone.filter { LocalizationCatalog.shared.entries[$0] != nil })")
    }

    @Test func theWordsClipAndClipsStayInsideNoneOfTheOnesAPersonReadsOnCreateSaysIt() {
        let create = catalogTexts().filter { $0.key.hasPrefix("cx.") || $0.key.hasPrefix("vclip.") || $0.key.hasPrefix("videos.made_without") || $0.key.hasPrefix("create.own_media") }
        let hits = create.filter { $0.text.range(of: #"\bclips?\b"#, options: [.regularExpression, .caseInsensitive]) != nil }
        #expect(hits.isEmpty, "\(hits.map { "\($0.key) [\($0.lang)]: \($0.text)" })")
    }

    @Test func everyNewCreateStringHasEnglishAndSpanishWithTheSamePlaceholdersAndTheSpecsWords() {
        let keys = LocalizationCatalog.shared.entries.keys.filter { $0.hasPrefix("cx.") }
        #expect(keys.count >= 60)
        for k in keys {
            let e = LocalizationCatalog.shared.entries[k]!
            #expect(e["en"] != nil && e["es"] != nil, "\(k) has both languages")
        }
        #expect(tr("cx.menu.offline") == "Needs a connection" && tr("cx.up.wifi") == "Waiting for Wi-Fi" && tr("cx.grid.title") == "Photos and videos" && tr("cx.opt.sound") == "Use the sound of my videos")
        #expect(tr("create.from_phone") == "From your phone" && tr("create.from_videomk") == "From VideoMK library")
        Localization.$override.withValue(.es) {
            #expect(tr("cx.opt.sound") == "Usar el sonido de mis videos" && tr("cx.grid.title") == "Fotos y videos" && tr("create.from_videomk") == "Desde la biblioteca de VideoMK")
            #expect(!tr("cx.up.mobile").lowercased().contains("móvil") && !tr("cx.settings.mobile").lowercased().contains("celular"), "docs/I18N.md: never móvil or celular")
        }
    }

    @Test func theSourcesOfTheRemovedWorldAreGoneAndNothingAsksWhetherToUpload() throws {
        guard source("VideoMK/CreateView.swift") != nil else { return }      // run from a checkout that has the app target
        #expect(source("VideoMK/LibraryClipViews.swift") == nil, "the 5-second picker of My media videos is gone")
        let clipViews = try #require(source("VideoMK/ClipViews.swift")), raw = try #require(source("VideoMK/RawUploads.swift")), create = try #require(source("VideoMK/CreateView.swift"))
        #expect(!clipViews.contains("ClipSoundSheet") && !clipViews.contains("askSound") && !clipViews.contains("first5"), "no sound question per video")
        #expect(!raw.contains("confirmationDialog") && !raw.contains("RawOffer") && !raw.contains("rawOfferDialog"), "no confirmation before an upload, at any size")
        #expect(!create.contains("LibraryCutSheet") && !create.contains("confirmationDialog"))
        let core = try #require(source("Packages/VideoMKCore/Sources/VideoMKCore/VideoClip.swift"))
        #expect(!core.contains("askSound") && !core.contains("videoFull") && !core.contains("static let usedSeconds = 5"))
        let advice = try #require(source("Packages/VideoMKCore/Sources/VideoMKCore/RawUploadAdvice.swift"))
        #expect(!advice.contains("needsConfirm"))
    }

    @Test func theAttachButtonCarriesNoNumberAndThePickerIsAskedForNoLimit() throws {
        guard let create = source("VideoMK/CreateView.swift") else { return }
        #expect(create.contains("maxSelectionCount: nil") && create.contains("preferredItemEncoding: .current"), "selectionLimit 0 (unlimited), no transcoding")
        #expect(create.contains(".any(of: [.images, .videos])"))
        #expect(!create.contains("100\""), "no hard-coded 100")
        let photos = try #require(source("Packages/VideoMKCore/Sources/VideoMKCore/Photos.swift"))
        #expect(photos.contains("defaultMaxPhotos = 500") && !photos.contains("= 100\n") && !photos.contains("= 300\n"))
    }
}
