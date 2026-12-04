import Foundation
import UIKit
import VideoMKCore

// R407 / R408: the attached text of a video (docs/PROMPT_PASTE_ATTACH_R407.md section 3, docs/REFERENCE_DOCUMENTS_R404.md). The twin of the web Composer's `docs` slot: one journey (upload, read, ready),
// the chip's choices, and the typed `documents` field of quote, review and Create. Nothing here logs a file name or any text.
extension CreateModel {
    /// The server lists documents (`capabilities.documents`): paste-to-file, text files and text PDFs.
    var docsAvailable: Bool { caps.documents != nil }
    /// The journey's capabilities: the document limits dressed as deck limits (`maxSlides` = pages).
    private var docCaps: DeckCapabilities? { caps.documents?.asDeckCaps(deck: caps.deck) }

    /// The ready answer for the text, whatever the server read it as.
    var docReady: DeckReady? { docs.ready }
    /// The text that goes with this request: a document, or a PDF read as slides only after the person said "use the text as the script".
    var activeDoc: DeckReady? { guard let r = docs.ready, r.kind == .document || docScript else { return nil }; return r }
    var docActive: Bool { activeDoc != nil || link.ready != nil }
    /// The typed `documents` field of quote, review and Create (nothing without a text).
    var docRefs: [DocRef] {
        if let r = link.ready { return [WebLink.docRef(r)] }      // R475: a read page is the one reference document of the video
        return DocRules.field(id: activeDoc == nil ? nil : docs.deckID, mode: docMode)
    }
    /// The mode the server resolved for this request (the quote), for the chip while the choice is "auto".
    var docResolvedMode: String? { quoteView.result?.documents.first?.mode }
    /// The name the pending row shows when the request has no words.
    var docTitleName: String { if let r = link.ready { return r.source.title.isEmpty ? r.source.site : r.source.title }; return pastedText != nil ? tr("deck.doc.pasted", (pastedText ?? "").count.formatted()) : (docs.fileName ?? "") }

    /// A file from Files (a text file, or a PDF read as text): never a question; the photos stay.
    func pickDocument(_ url: URL) {
        guard let c = docCaps else { return }
        removeLink()
        resetDocChoices()
        docs.pick(url, caps: c)
        docPreview = DocPreviewReader.read(url)
    }

    /// A file that could not even be read.
    func rejectDocument(name: String, problem: DeckProblem) { resetDocChoices(); docs.reject(name: name, problem: problem) }

    /// A long paste: attached as a text (the box keeps the person's own words).
    func attachPasted(_ text: String) {
        guard let c = docCaps else { return }
        removeLink()      // one source text per video: a text replaces a page
        let replaced = docs.isActive
        docMode = .auto; docScript = false; mixedDoc = false; docPreview = nil
        pastedText = text
        docs.pickText(text, caps: c)
        UIAccessibility.post(notification: .announcement, argument: replaced ? tr("deck.doc.replaced", tr("deck.doc.pasted", text.count.formatted())) : tr("deck.doc.a11y_attached", tr("deck.doc.pasted", text.count.formatted())))
    }

    /// The text box changed: a link pasted on its own becomes the "Use this page" chip (R475); a long paste becomes the attached text. Only while the form is open and no presentation is in place.
    func textChanged(old: String, new: String) {
        if linkAvailable, stage == .form, !capsule.isLocked, let found = WebLink.pastedLink(old: old, new: new) {
            form.text = found.rest
            startLink(found.url)
            return
        }
        guard stage == .form, !capsule.isLocked, !deck.isActive, !docs.isWorking,
              let split = DocRules.pasteSplit(old: old, new: new, threshold: PromptLimits.paste, docsOffered: docsAvailable) else { return }
        form.text = split.rest
        attachPasted(split.pasted)
    }

    func removeDoc() { docs.discard(); resetDocChoices() }

    func resetDocChoices() { docMode = .auto; docScript = false; mixedDoc = false; pastedText = nil; docPreview = nil; docID = "" }

    /// The text was edited (a pasted text): it goes through the same journey (read again).
    func saveDocText(_ text: String) { attachPasted(text) }

    /// "Use as slides" on a PDF the server read as slides too (not with photos attached).
    func docToSlides() {
        guard let r = docs.ready, r.slides > 0, let id = docs.deckID, attachedCount == 0, !deck.isActive else { return }
        adoptAsDeck(id: id, name: docs.fileName ?? "", ready: r)
    }

    private func adoptAsDeck(id: String, name: String, ready: DeckReady) {
        guard caps.deck != nil else { return }
        form.startDeck(caps)
        deck.adopt(id: id, name: name, ready: ready)
        removeDoc()
    }

    /// The text journey changed: a PDF the server read as slides goes to the presentation slot when nothing else is attached, else the one question; a new text starts with the choices reset.
    func syncDocs() {
        guard case .ready(let r) = docs.state, let id = docs.deckID else { return }
        if docID != id { docID = id; docMode = .auto; docScript = false; mixedDoc = false }
        guard r.kind == .deck, !docScript, !mixedDoc else { return }
        if attachedCount == 0, !deck.isActive { adoptAsDeck(id: id, name: docs.fileName ?? "", ready: r) } else { mixedDoc = true }
    }

    /// The answer to the question for a PDF read as slides while photos are attached. "deck": the photos go (the caller clears them), "media": the PDF goes, "script": the text is the script.
    enum MixedDocChoice { case script, deck, media }
    func resolveMixedDoc(_ choice: MixedDocChoice, clearPhotos: () -> Void) {
        mixedDoc = false
        switch choice {
        case .script: docScript = true
        case .media: removeDoc()
        case .deck:
            guard let r = docs.ready, let id = docs.deckID else { return }
            clearPhotos()
            adoptAsDeck(id: id, name: docs.fileName ?? "", ready: r)
        }
    }

    /// The request was accepted: the server deletes the file's copy, the phone forgets the text.
    func consumeDoc() { docs.consume(); resetDocChoices(); removeLink() }
}

// MARK: R475 a web address as the source text (docs/WEB_ADDRESS_INPUT.md section 10)

extension CreateModel {
    /// Links are offered only where the server says `capabilities.web_address`, and never next to a presentation.
    var linkAvailable: Bool { caps.webAddress && !deck.isActive && !form.hasDeck }

    /// A link pasted on its own: the server reads the page now (one call; nothing is charged for any outcome). A page replaces an attached text.
    func startLink(_ url: String) {
        let replaced = docs.isActive
        if replaced { removeDoc() }
        linkTask?.cancel()
        let site = WebLink.host(url)
        link = .reading(url: url, site: site)
        UIAccessibility.post(notification: .announcement, argument: replaced ? tr("deck.link.replaced") : tr("deck.link.a11y_reading", site))
        let reader: (any LinkServing)? = api as? APIClient
        #if DEBUG
        let fake = ProcessInfo.processInfo.environment["VMK_DEBUG_LINK"]
        #endif
        linkTask = Task { [weak self] in
            var result: LinkReadResult = .failed(code: "network")
            #if DEBUG
            if let fake { try? await Task.sleep(for: .milliseconds(900)); result = Self.fakeLink(fake, url: url) }
            else if let reader { result = await reader.readLink(url) }
            #else
            if let reader { result = await reader.readLink(url) }
            #endif
            guard !Task.isCancelled, let self, case .reading(let u, _) = self.link, u == url else { return }
            switch result {
            case .ready(let r):
                self.link = .ready(r)
                UIAccessibility.post(notification: .announcement, argument: tr("deck.link.a11y_ready", r.source.title.isEmpty ? r.source.site : r.source.title))
            case .failed(let code):
                if code == "cancelled" { return }
                self.link = .failed(url: url, site: site, code: code)
                UIAccessibility.post(notification: .announcement, argument: tr(WebLink.problemKey(code)))
            }
        }
    }

    func retryLink() {
        switch link { case .failed(let url, _, _): startLink(url); case .ready(let r): startLink(r.source.url); default: break }
    }

    func removeLink() { linkTask?.cancel(); linkTask = nil; if link != .idle { link = .idle } }

    /// Create or the quote said the stored text is gone (`deck_missing`): the chip says so, with Try again (reads the page again).
    func linkExpired() { if let r = link.ready { link = .failed(url: r.source.url, site: r.source.site, code: "deck_missing") } }

    #if DEBUG
    /// Screenshots: `VMK_DEBUG_LINK=ready|long|<web_code>` answers the read without the network.
    nonisolated static func fakeLink(_ spec: String, url: String) -> LinkReadResult {
        switch spec {
        case "ready": return .ready(LinkReady(id: "0123456789abcdef", source: LinkSource(url: url, title: "How honey bees make honey, from flower to jar", site: WebLink.host(url), published: "2026-11-02", lang: "en"), pages: 3, words: 1240, credits: 0))
        case "long": return .ready(LinkReady(id: "0123456789abcdef", source: LinkSource(url: url, title: "The complete history of beekeeping in Europe", site: WebLink.host(url), published: "", lang: "en"), pages: 24, words: 10_800, credits: 2))
        case "slow": return .failed(code: "cancelled")
        default: return .failed(code: spec)
        }
    }
    #endif
}

/// The first 4 KB of a plain text file for the chip's preview (txt and md only; Word and PDF have no preview on the phone).
enum DocPreviewReader {
    static func read(_ url: URL) -> String? {
        let ext = url.pathExtension.lowercased()
        guard ext == "txt" || ext == "md" else { return nil }
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        guard let h = try? FileHandle(forReadingFrom: url), let data = try? h.read(upToCount: 4096) else { return nil }
        try? h.close()
        return String(data: data, encoding: .utf8) ?? String(decoding: data, as: UTF8.self)
    }
}
