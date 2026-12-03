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
    var docActive: Bool { activeDoc != nil }
    /// The typed `documents` field of quote, review and Create (nothing without a text).
    var docRefs: [DocRef] { DocRules.field(id: activeDoc == nil ? nil : docs.deckID, mode: docMode) }
    /// The mode the server resolved for this request (the quote), for the chip while the choice is "auto".
    var docResolvedMode: String? { quoteView.result?.documents.first?.mode }
    /// The name the pending row shows when the request has no words.
    var docTitleName: String { pastedText != nil ? tr("deck.doc.pasted", (pastedText ?? "").count.formatted()) : (docs.fileName ?? "") }

    /// A file from Files (a text file, or a PDF read as text): never a question; the photos stay.
    func pickDocument(_ url: URL) {
        guard let c = docCaps else { return }
        resetDocChoices()
        docs.pick(url, caps: c)
        docPreview = DocPreviewReader.read(url)
    }

    /// A file that could not even be read.
    func rejectDocument(name: String, problem: DeckProblem) { resetDocChoices(); docs.reject(name: name, problem: problem) }

    /// A long paste: attached as a text (the box keeps the person's own words).
    func attachPasted(_ text: String) {
        guard let c = docCaps else { return }
        let replaced = docs.isActive
        docMode = .auto; docScript = false; mixedDoc = false; docPreview = nil
        pastedText = text
        docs.pickText(text, caps: c)
        UIAccessibility.post(notification: .announcement, argument: replaced ? tr("deck.doc.replaced", tr("deck.doc.pasted", text.count.formatted())) : tr("deck.doc.a11y_attached", tr("deck.doc.pasted", text.count.formatted())))
    }

    /// The text box changed: a long paste becomes the attached text. Only while the form is open and no presentation is in place.
    func textChanged(old: String, new: String) {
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
    func consumeDoc() { docs.consume(); resetDocChoices() }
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
