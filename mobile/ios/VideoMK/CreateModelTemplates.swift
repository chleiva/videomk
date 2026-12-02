import SwiftUI
import VideoMKCore

/// Templates on Create (R387, docs/TEMPLATES_R387.md; rules in VideoMKCore `TemplateRules`, the twin of Android's ComposerViewModel template block). The gallery is drawn from `capabilities.templates`, a template's
/// values become the Create form (SOFT), what the person changes afterwards is remembered as HARD (`form.template.touched`), and the request carries `template {id, version, touched}` plus only the touched settings.
/// Nothing here is used unless the server lists templates AND the redesigned Create is on: otherwise no state exists and every request is what it always was.
extension CreateModel {
    /// The server lists templates (knob on, at least one usable item) and the redesigned Create (the one settings sheet "Change this" opens) is on.
    var templatesCaps: TemplatesCaps? { v2On ? caps.templates : nil }
    /// The chosen template's catalog entry, or nil (none chosen, or the server withdrew it).
    var templateItem: TplItem? { templatesCaps?.find(form.template?.id) }
    /// What the requests carry: the choice only while the server still lists the template.
    var activeTemplate: TemplateChoice? { templateItem == nil ? nil : form.template }

    // MARK: what the person changed

    /// A change of the form while a template is chosen: a setting the template governs that the PERSON changed is remembered as HARD. The template's own application and the app's own corrections never count.
    func trackTemplate(from old: CreateForm) {
        guard !templateApplying, let t = form.template, old.template?.id == t.id else { return }
        let names = TemplateRules.changed(old, form)
        guard !names.isEmpty else { return }
        let next = t.touch(names)
        if next != t { form.template = next }
    }

    /// A setting changed on purpose outside the form (Only use my media): remembered as HARD. Nothing without a template.
    func touchTemplate(_ names: String...) {
        guard let t = form.template, templateItem != nil else { return }
        let next = t.touch(names)
        if next != t { form.template = next }
    }

    /// The app's own corrections (the look sent back to Auto when a deck is attached, the server's list changing) are not the person's choices.
    func withoutTouching(_ change: () -> Void) {
        let was = templateApplying
        templateApplying = true
        change()
        templateApplying = was
    }

    // MARK: what is missing

    private var templateCounts: TemplateRules.AttachCounts {
        TemplateRules.AttachCounts(photos: max(0, v2Env.items - v2Env.videos), videos: v2Env.videos, total: v2Env.items, deck: form.hasDeck || deck.isActive, text: form.text)
    }
    /// The first unmet required slot or unreplaced [placeholder] of the chosen template (blocks Create with one inline line); nil without a template or when nothing is missing.
    var templateBlock: TemplateRules.Block? { templateItem.flatMap { TemplateRules.block($0, templateCounts) } }
    /// The dashed "add" tiles: what the template needs and is not attached yet.
    var templateEmptySlots: [TplSlot] { templateItem.map { TemplateRules.emptySlots($0, templateCounts) } ?? [] }

    // MARK: choose, remove, reset

    /// Choosing a template lays its values into the Create form; the scaffold fills an EMPTY prompt (never overwrites what was typed).
    func chooseTemplate(_ item: TplItem) {
        if templatePrev == nil { templatePrev = form; templatePrevOwnMedia = OwnMediaPreference.isOn() }      // switching template keeps the very first "before" snapshot
        let sc = TemplateRules.scaffoldInsert(text: form.text, scaffold: item.scaffold, previous: templateInserted)
        withoutTouching {
            var f = TemplateRules.apply(item, to: form, caps: caps)
            f.text = sc.text
            form = f
            form.normalize(caps)
            if let own = item.flag("own_media_only") { OwnMediaPreference.set(own) }
        }
        templateInserted = sc.inserted
        lookNotice = nil; templateNote = nil; templateError = nil
        UIAccessibility.post(notification: .announcement, argument: tr("tpl.chosen_a11y", item.name))
    }

    /// Removing a template takes the values it laid in back to what was there, and the scaffold it inserted out of the prompt (only while untouched).
    func removeTemplate(keepText: Bool = false) {
        guard form.template != nil else { return }
        withoutTouching {
            var f = form
            if let p = templatePrev { f.lookChoice = p.lookChoice; f.v2 = p.v2; f.platform = p.platform; f.aspect = p.aspect; f.captions = p.captions }
            f.template = nil
            if !keepText { f.text = TemplateRules.scaffoldRemove(text: f.text, inserted: templateInserted) }
            form = f
            if let own = templatePrevOwnMedia { OwnMediaPreference.set(own) }
        }
        templateInserted = nil; templatePrev = nil; templatePrevOwnMedia = nil; templateNote = nil; lookNotice = nil
        UIAccessibility.post(notification: .announcement, argument: tr("tpl.removed_a11y"))
    }

    /// "Reset to the template": its values again, nothing the person's.
    func resetToTemplate() {
        guard let item = templateItem, let t = form.template else { return }
        withoutTouching {
            var f = TemplateRules.apply(item, to: form, caps: caps)
            f.template = t.untouched()
            form = f
            form.normalize(caps)
            if let own = item.flag("own_media_only") { OwnMediaPreference.set(own) }
        }
        lookNotice = nil; templateError = nil
    }

    // MARK: suggestions and refusals

    func dismissTemplateSuggestion(_ id: String) { if !templateDismissed.contains(id) { templateDismissed.append(id) } }

    /// The one quiet suggestion (a template id and its line, or nil): the server's from the quote, else the app's own pure rules over what is attached and typed (`TemplateRules.suggest`). Never while a template is
    /// chosen, a setting was changed, or an upload is going; "No thanks" holds for the session. `typed` is the prompt as it was 600 ms after the last key.
    func templateSuggestion(typed: String, changedCount: Int, uploading: Bool, line: (_ rule: String, _ name: String) -> String) -> (id: String, line: String)? {
        guard let templates = templatesCaps, form.template == nil, changedCount == 0, !uploading else { return nil }
        let ids = templates.items.map(\.id)
        if !quoteView.loading, !quoteView.failed, let sv = quoteView.result?.templateSuggestion, ids.contains(sv.template), !templateDismissed.contains(sv.template) { return (sv.template, sv.line) }
        let videos = (0..<v2Env.videos).map { _ in TemplateRules.Video(0, nil) }
        let facts = TemplateRules.Facts(photos: max(0, v2Env.items - v2Env.videos), decks: form.hasDeck || deck.isActive ? 1 : 0, videos: videos)
        guard let local = TemplateRules.suggest(facts, prompt: typed, items: templates.items, opts: .init(available: ids, dismissed: templateDismissed)) else { return nil }
        return (local.template, line(local.rule, templates.find(local.template)?.name ?? local.template))
    }

    /// A `template_*` refusal (quote, request check or Create): one plain line, the draft intact; a choice that cannot be used as it is is dropped (the text stays) so the person starts again from the gallery.
    func templateFailed(code: String, text: String?, showLine: Bool = true) {
        if showLine { templateError = text.flatMap { $0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : $0 } ?? tr(Self.errorKey(code)) }
        if TemplateRules.clearsTemplate(code) {
            removeTemplate(keepText: true)
            if code == "template_version_old" || code == "template_unknown" { Task { await loadCapabilities(userID: userID) } }      // read the fresh list once
        }
    }

    static func errorKey(_ code: String) -> String {
        switch code {
        case "template_unknown": "tpl.err_unknown"
        case "template_version_old": "tpl.err_version_old"
        case "template_touched_invalid": "tpl.err_touched_invalid"
        case "template_untouched_value": "tpl.err_untouched_value"
        case "template_slot_missing": "tpl.err_slot_missing"
        case "template_slot_too_many": "tpl.err_slot_too_many"
        case "template_slot_kind": "tpl.err_slot_kind"
        default: "tpl.err_invalid"
        }
    }

    // MARK: words

    /// The length a chosen template says on the chip until the person picks one ("about 4 min"); nil: say the usual length.
    var templateLengthText: String? {
        guard let item = templateItem, let t = form.template, !t.touched.contains("length"), item.settings["length"] != nil else { return nil }
        switch TemplateRules.length(item.text("length")) {
        case .recording: return tr("tpl.len_recording")
        case .media: return tr("tpl.len_media")
        case .deck: return tr("tpl.len_deck")
        case .about(let text): return tr("tpl.len_about", text)
        case .auto: return nil
        }
    }
}
